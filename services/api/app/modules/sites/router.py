"""Free website scan: add a site, prove you own it, scan what the internet can already see.

Ownership is proven by a token placed either in a file (/.well-known/attestra-verification.txt) or in a DNS TXT
record (_attestra.<host>). Verification lasts 30 days. Scans run in the worker, never in the API process.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.auth import AnyMember, Engineer
from app.core.config import Settings, get_settings
from app.core.db import TenantRepo, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import utcnow
from app.modules.audits.queue import JobQueue, get_queue
from app.modules.sites.safe_http import FetchError, SafeFetcher, _blocked

router = APIRouter(prefix="/sites", tags=["sites"])
Cfg = Annotated[Settings, Depends(get_settings)]
Queue = Annotated[JobQueue, Depends(get_queue)]
VERIFY_PATH = "/.well-known/attestra-verification.txt"
VERIFY_TTL = timedelta(days=30)
SCAN_COOLDOWN = timedelta(minutes=10)


def allow_private(s: Settings) -> bool:
    return s.sites_allow_private and s.attestra_env in ("local", "test")


def sites(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "sites", tenant_id)


def scans(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "site_scans", tenant_id)


def _private_ip(host: str) -> bool:
    try:
        return _blocked(host.strip("[]"))
    except ValueError:
        return False  # a name, not an IP literal: resolved and checked at fetch time


def normalize(url: str, s: Settings) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise AppError(422, "invalid_url", "enter a website address such as https://shop.example.com")
    if u.scheme == "http" and not allow_private(s):
        u = u._replace(scheme="https")
    host = u.hostname.lower()
    if not allow_private(s) and (host == "localhost" or host.endswith((".local", ".internal")) or "." not in host.strip("[]")
                                 or _private_ip(host)):
        raise AppError(422, "invalid_url", "enter a public website address")
    port = f":{u.port}" if u.port and u.port not in (80, 443) else ""
    return f"{u.scheme}://{host}{port}"


def instructions(site: dict) -> dict:
    host = urlparse(site["origin"]).hostname
    return {"file": {"url": site["origin"] + VERIFY_PATH, "content": site["token"]},
            "dns": {"name": f"_attestra.{host}", "type": "TXT", "value": f"attestra-verification={site['token']}"}}


def out(site: dict) -> dict:
    d = public(site)
    d["verification"] = instructions(site)
    exp = site.get("verified_at") and site["verified_at"] + VERIFY_TTL
    d["verified"] = bool(exp and exp > utcnow())
    d.pop("token", None)
    return d


class SiteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=3, max_length=300)


@router.post("", status_code=201)
async def add_site(body: SiteIn, p: Engineer, s: Cfg):
    origin = normalize(body.url, s)
    doc = {"_id": new_id("sit"), "tenant_id": p.tenant_id, "origin": origin, "token": f"att-{secrets.token_hex(16)}",
           "verified_at": None, "verified_by": None, "created_by": p.user_id, "created_at": utcnow(), "last_scan": None}
    try:
        await get_db().sites.insert_one(doc)
    except DuplicateKeyError:
        raise AppError(409, "site_exists", "this website is already added") from None
    return out(doc)


@router.get("")
async def list_sites(p: AnyMember):
    docs = await sites(p.tenant_id).find({}, sort=[("_id", DESCENDING)], limit=100)
    return {"items": [out(d) for d in docs], "next_cursor": None}


@router.get("/{site_id}")
async def get_site(site_id: str, p: AnyMember):
    doc = await sites(p.tenant_id).get(site_id)
    if doc is None:
        raise not_found("site")
    return out(doc)


@router.delete("/{site_id}", status_code=204)
async def delete_site(site_id: str, p: Engineer):
    if await sites(p.tenant_id).get(site_id) is None:
        raise not_found("site")
    await get_db().sites.delete_one({"_id": site_id, "tenant_id": p.tenant_id})
    await get_db().site_scans.delete_many({"site_id": site_id, "tenant_id": p.tenant_id})


async def _file_has_token(site: dict, s: Settings) -> bool:
    try:
        r = await SafeFetcher(allow_private=allow_private(s), max_requests=5).get(site["origin"] + VERIFY_PATH)
    except FetchError:
        return False
    return r.status == 200 and r.text.strip() == site["token"]


async def _dns_has_token(site: dict) -> bool:
    import ipaddress

    import dns.asyncresolver
    import dns.exception
    try:
        ipaddress.ip_address((urlparse(site["origin"]).hostname or "").strip("[]"))
        return False  # an IP address has no DNS name to put a record on
    except ValueError:
        pass
    try:
        answer = await dns.asyncresolver.resolve(f"_attestra.{urlparse(site['origin']).hostname}", "TXT", lifetime=5)
    except (dns.exception.DNSException, ValueError):
        return False
    want = f"attestra-verification={site['token']}"
    return any(b"".join(r.strings).decode("utf-8", "replace").strip() == want for r in answer)


@router.post("/{site_id}/verify")
async def verify_site(site_id: str, p: Engineer, s: Cfg):
    site = await sites(p.tenant_id).get(site_id)
    if site is None:
        raise not_found("site")
    method = "file" if await _file_has_token(site, s) else ("dns" if await _dns_has_token(site) else None)
    if method is None:
        raise AppError(422, "verification_failed", "we could not find the verification token yet; DNS changes can take a few minutes",
                       {"checked": ["file", "dns"], **instructions(site)})
    await get_db().sites.update_one({"_id": site_id, "tenant_id": p.tenant_id},
                                    {"$set": {"verified_at": utcnow(), "verified_by": p.user_id, "verified_method": method}})
    return out(await sites(p.tenant_id).get(site_id))


@router.post("/{site_id}/scans", status_code=202)
async def start_scan(site_id: str, p: Engineer, q: Queue):
    site = await sites(p.tenant_id).get(site_id)
    if site is None:
        raise not_found("site")
    # Unverified sites get the public check only: what any visitor's browser loads. Probing hidden files needs ownership.
    depth = "full" if out(site)["verified"] else "public"
    recent = await scans(p.tenant_id).find({"site_id": site_id, "created_at": {"$gt": utcnow() - SCAN_COOLDOWN},
                                            "status": {"$ne": "failed"}}, limit=1)
    if recent:
        raise AppError(429, "scan_rate_limited", "this website was scanned in the last 10 minutes")
    scan = {"_id": new_id("scn"), "tenant_id": p.tenant_id, "site_id": site_id, "origin": site["origin"],
            "status": "queued", "depth": depth,
            "findings": [], "counts": {}, "created_by": p.user_id, "created_at": utcnow(), "finished_at": None, "error": None}
    await get_db().site_scans.insert_one(scan)
    last = {"id": scan["_id"], "status": "queued", "at": scan["created_at"]}
    await get_db().sites.update_one({"_id": site_id}, {"$set": {"last_scan": last}})
    await q.enqueue_site_scan(scan["_id"], p.tenant_id)
    return public(scan)


@router.get("/{site_id}/scans")
async def list_scans(site_id: str, p: AnyMember):
    docs = await scans(p.tenant_id).find({"site_id": site_id}, sort=[("_id", DESCENDING)], limit=20)
    return {"items": [public(d) for d in docs], "next_cursor": None}


@router.get("/{site_id}/scans/{scan_id}")
async def get_scan(site_id: str, scan_id: str, p: AnyMember):
    doc = await scans(p.tenant_id).get(scan_id)
    if doc is None or doc["site_id"] != site_id:
        raise not_found("scan")
    return public(doc)
