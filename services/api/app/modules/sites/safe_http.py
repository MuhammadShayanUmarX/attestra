"""Outbound HTTP to customer websites, with SSRF protection (threat T7).

- Every request's host is resolved first; private, loopback, link-local, reserved and multicast addresses are refused
  (cloud metadata endpoints such as 169.254.169.254 included). The connection is then pinned to the checked address,
  so a second DNS answer cannot redirect it (DNS rebinding).
- Redirects are followed by hand, at most 3, and only within the same site.
- Bodies are capped; total requests per scan are capped. One identifying User-Agent, no cookies kept.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

USER_AGENT = "AttestraScanner/1.0 (+https://attestra.dev/scanner; owner-verified scan)"
MAX_BODY = 2 * 1024 * 1024
MAX_REDIRECTS = 3


class FetchError(Exception):
    pass


@dataclass
class Response:
    url: str
    status: int
    headers: httpx.Headers
    body: bytes
    truncated: bool

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


def _blocked(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified


async def resolve_public(host: str, port: int, allow_private: bool) -> str:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("this host name does not resolve") from None
    addrs = [i[4][0] for i in infos]
    if not allow_private and any(_blocked(a) for a in addrs):
        raise FetchError("private or internal addresses are not allowed")
    return addrs[0]


def same_site(a: str, b: str) -> bool:
    ha, hb = urlparse(a).hostname or "", urlparse(b).hostname or ""
    strip = lambda h: h.removeprefix("www.")  # noqa: E731
    return strip(ha) == strip(hb)


class SafeFetcher:
    def __init__(self, allow_private: bool = False, max_requests: int = 60, timeout: float = 10):
        self.allow_private, self.max_requests, self.timeout = allow_private, max_requests, timeout
        self.count = 0

    async def get(self, url: str, headers: dict | None = None, follow: bool = True, method: str = "GET") -> Response:
        start = url
        for _ in range(MAX_REDIRECTS + 1):
            r = await self._one(method, url, headers or {})
            if follow and r.status in (301, 302, 303, 307, 308) and "location" in r.headers:
                nxt = urljoin(url, r.headers["location"])
                if not same_site(start, nxt):
                    return r  # leaving the site: report the redirect itself, don't follow
                url = nxt
                continue
            return r
        raise FetchError("too many redirects")

    async def _one(self, method: str, url: str, headers: dict) -> Response:
        self.count += 1
        if self.count > self.max_requests:
            raise FetchError("request budget for this scan used up")
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise FetchError("only http and https URLs can be scanned")
        port = u.port or (443 if u.scheme == "https" else 80)
        ip = await resolve_public(u.hostname, port, self.allow_private)
        # pin the checked address; keep the real host name for TLS (SNI + certificate check) and the Host header
        transport = httpx.AsyncHTTPTransport(retries=0)
        async with httpx.AsyncClient(transport=transport, timeout=self.timeout, follow_redirects=False, verify=True) as c:
            req = c.build_request(method, url, headers={"User-Agent": USER_AGENT, **headers})
            req.extensions["sni_hostname"] = u.hostname
            pinned = req.url.copy_with(host=ip) if not self.allow_private else req.url
            req.url = pinned
            req.headers["Host"] = u.netloc
            try:
                resp = await c.send(req, stream=True)
            except httpx.HTTPError as e:
                raise FetchError(f"could not connect: {type(e).__name__}") from None
            try:
                body, truncated = bytearray(), False
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BODY:
                        body, truncated = body[:MAX_BODY], True
                        break
            finally:
                await resp.aclose()
        return Response(url, resp.status_code, resp.headers, bytes(body), truncated)
