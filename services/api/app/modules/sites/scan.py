"""Free website scan: what anyone on the internet can already see. Passive and polite; owner-verified sites only.

Checks (each confirms what it found, so "page not found" pages served with status 200 are not reported):
- HTTPS: served over https, http redirects to https, certificate valid and not about to expire.
- Security headers: HSTS, content security policy / frame protection, nosniff, referrer policy; version disclosure.
- Cookies: Secure, HttpOnly, SameSite on cookies set by the home page.
- CORS: does the site let any other website read responses with the visitor's login?
- Exposed files: .env, .git, backups, source maps, server status pages.
- Secrets in JavaScript: API keys shipped to every visitor's browser (Stripe, AWS, OpenAI, Supabase service role, ...).

Secret values are masked before they are stored; only a short prefix is kept.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import socket
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse

from app.modules.sites.safe_http import FetchError, Response, SafeFetcher, same_site

SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


@dataclass
class SiteFinding:
    check: str
    severity: str
    title: str
    summary: str
    fix: str
    evidence: str = ""
    url: str = ""

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class ScanResult:
    findings: list[SiteFinding] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)
    pages: int = 0
    scripts: int = 0
    errors: list[str] = field(default_factory=list)

    def add(self, *f: SiteFinding) -> None:
        self.findings.extend(f)


def mask(secret: str) -> str:
    return secret[:6] + "…" + "*" * 8


# ----------------------------------------------------------------------------- secrets in client code
def _jwt_role(token: str) -> str | None:
    try:
        payload = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data.get("role") if isinstance(data, dict) else None
    except (ValueError, IndexError):
        return None


SECRET_PATTERNS: list[tuple[str, str, str, re.Pattern]] = [
    ("stripe-live-secret", "critical", "Stripe live secret key",
     re.compile(r"\b(?:sk|rk)_live_[0-9a-zA-Z]{20,}\b")),
    ("aws-access-key", "critical", "AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("openai-key", "critical", "OpenAI API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b")),
    ("anthropic-key", "critical", "Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{32,}\b")),
    ("github-token", "critical", "GitHub token", re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{30,}\b")),
    ("slack-token", "high", "Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{20,}\b")),
    ("private-key", "critical", "Private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("sendgrid-key", "high", "SendGrid API key", re.compile(r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b")),
]
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")


def secrets_in(text: str, url: str) -> list[SiteFinding]:
    out, seen = [], set()
    for rid, sev, name, pat in SECRET_PATTERNS:
        for m in pat.finditer(text):
            if m.group(0) in seen:
                continue
            seen.add(m.group(0))
            out.append(SiteFinding(f"secret:{rid}", sev, f"{name} is visible to every visitor",
                                   f"Your website sends a {name} to every visitor's browser. Anyone can copy it and use "
                                   "your account: run up charges, read data or act as you.",
                                   "Revoke this key now and create a new one. Keep it on the server only; the browser "
                                   "should call your own backend, which uses the key.", mask(m.group(0)), url))
    for m in JWT.finditer(text):
        if m.group(0) in seen:
            continue
        seen.add(m.group(0))
        if _jwt_role(m.group(0)) == "service_role":  # Supabase: bypasses all row-level security
            out.append(SiteFinding("secret:supabase-service-role", "critical", "Supabase service-role key is visible to every visitor",
                                   "This key skips all of your database's access rules. Anyone who copies it from your "
                                   "website can read, change or delete every row in your database.",
                                   "Rotate the service-role key in Supabase now. In the browser use only the anon key, "
                                   "and protect tables with row-level security.", mask(m.group(0)), url))
    return out


# ----------------------------------------------------------------------------- checks
def check_headers(r: Response, https: bool) -> list[SiteFinding]:
    h, out = r.headers, []
    csp = h.get("content-security-policy", "")
    if https and "strict-transport-security" not in h:
        out.append(SiteFinding("header:hsts", "medium", "Browsers are not told to always use HTTPS",
                               "Without HSTS, a visitor on public Wi-Fi can be pushed to an unencrypted version of your site.",
                               "Send Strict-Transport-Security: max-age=31536000; includeSubDomains", url=r.url))
    if "x-frame-options" not in h and "frame-ancestors" not in csp:
        out.append(SiteFinding("header:framing", "medium", "Other websites can embed your pages",
                               "An attacker's site can show your page invisibly and trick visitors into clicking buttons on it "
                               "(clickjacking).", "Send X-Frame-Options: DENY or a CSP frame-ancestors rule.", url=r.url))
    if not csp:
        out.append(SiteFinding("header:csp", "low", "No content security policy",
                               "A content security policy limits the damage if an attacker manages to inject script into a page.",
                               "Add a Content-Security-Policy header, starting with default-src 'self'.", url=r.url))
    if h.get("x-content-type-options", "").lower() != "nosniff":
        out.append(SiteFinding("header:nosniff", "low", "Browsers may guess file types",
                               "Without nosniff, a browser may run an uploaded file as script.",
                               "Send X-Content-Type-Options: nosniff", url=r.url))
    for name in ("server", "x-powered-by", "x-aspnet-version"):
        v = h.get(name, "")
        if re.search(r"\d+\.\d+", v):
            out.append(SiteFinding(f"header:version:{name}", "low", "Server software version is public",
                                   f"The {name} header says “{v[:60]}”. Exact versions help attackers pick known exploits.",
                                   f"Remove the version from the {name} header.", evidence=f"{name}: {v[:60]}", url=r.url))
    return out


def check_cookies(r: Response, https: bool) -> list[SiteFinding]:
    out = []
    for raw in r.headers.get_list("set-cookie"):
        name = raw.split("=", 1)[0].strip()
        attrs = raw.lower()
        sensitive = bool(re.search(r"sess|auth|token|jwt|sid|login", name, re.I))
        missing = [a for a, ok in (("Secure", "secure" in attrs or not https), ("HttpOnly", "httponly" in attrs),
                                   ("SameSite", "samesite" in attrs)) if not ok]
        if missing and sensitive:
            out.append(SiteFinding(f"cookie:{name}", "medium", f"Login cookie “{name}” is missing protections",
                                   f"The cookie lacks {', '.join(missing)}. That makes it easier to steal a visitor's session.",
                                   "Set the cookie with Secure; HttpOnly; SameSite=Lax.", evidence=name, url=r.url))
    return out


async def check_cors(f: SafeFetcher, url: str) -> list[SiteFinding]:
    evil = "https://attestra-cors-check.example"
    r = await f.get(url, headers={"Origin": evil}, follow=False)
    acao, acac = r.headers.get("access-control-allow-origin", ""), r.headers.get("access-control-allow-credentials", "")
    if acao == evil and acac.lower() == "true":
        return [SiteFinding("cors:reflect-credentials", "high", "Any website can read your pages as a logged-in visitor",
                            "Your server copies any Origin into Access-Control-Allow-Origin and allows credentials. A malicious "
                            "site can read your users' private data while they are logged in.",
                            "Allow only your own domains in CORS, never echo the request's Origin.", url=url)]
    return []


EXPOSED = [
    # path, check id, severity, title, confirm(response) -> bool
    ("/.env", "file:env", "critical", "Your .env file is public",
     lambda r: r.status == 200 and bool(re.search(r"^[A-Z][A-Z0-9_]{2,}=.+$", r.text, re.M)) and "<html" not in r.text[:500].lower()),
    ("/.git/HEAD", "file:git", "high", "Your source code history (.git) is public",
     lambda r: r.status == 200 and r.text.startswith("ref: refs/")),
    ("/.git/config", "file:git-config", "high", "Your git configuration is public",
     lambda r: r.status == 200 and "[core]" in r.text),
    ("/backup.zip", "file:backup", "high", "A backup archive is downloadable",
     lambda r: r.status == 200 and r.body[:4] == b"PK\x03\x04"),
    ("/server-status", "file:server-status", "medium", "The web server's status page is public",
     lambda r: r.status == 200 and "Apache Server Status" in r.text),
    ("/phpinfo.php", "file:phpinfo", "medium", "A PHP information page is public",
     lambda r: r.status == 200 and "phpinfo()" in r.text),
]


async def check_files(f: SafeFetcher, base: str) -> list[SiteFinding]:
    out = []
    for path, cid, sev, title, confirm in EXPOSED:
        try:
            r = await f.get(urljoin(base, path), follow=False)
        except FetchError:
            continue
        if confirm(r):
            ev = ""
            if cid == "file:env":  # show only variable NAMES, never values
                ev = ", ".join(re.findall(r"^([A-Z][A-Z0-9_]{2,})=", r.text, re.M)[:8])
            out.append(SiteFinding(cid, sev, title, f"Anyone can download {path} from your site. "
                                   + ("It usually holds passwords and API keys." if cid == "file:env" else
                                      "It reveals how your system is built and can contain credentials."),
                                   f"Block {'/.git/' if cid.startswith('file:git') else path} on the web server and remove it "
                                   "from the public folder; rotate any "
                                   "credentials it contains.", ev, urljoin(base, path)))
    return out


def script_urls(html: str, base: str) -> list[str]:
    urls = []
    for src in re.findall(r"<script[^>]+src=[\"']([^\"']+)[\"']", html, re.I):
        u = urljoin(base, src)
        if same_site(base, u) and u not in urls:
            urls.append(u)
    return urls[:15]


async def check_scripts(f: SafeFetcher, html: str, base: str, result: ScanResult) -> None:
    result.add(*secrets_in(html, base))
    maps = []
    for u in script_urls(html, base):
        try:
            r = await f.get(u)
        except FetchError:
            continue
        if r.status != 200:
            continue
        result.scripts += 1
        result.add(*secrets_in(r.text, u))
        m = re.search(r"//# sourceMappingURL=(\S+)\s*$", r.text[-500:])
        if m and not m.group(1).startswith("data:"):
            maps.append(urljoin(u, m.group(1)))
    for mu in maps[:3]:
        try:
            r = await f.get(mu)
        except FetchError:
            continue
        if r.status == 200 and '"sources"' in r.text[:2000]:
            result.add(SiteFinding("file:sourcemap", "low", "Your original source code is downloadable (source maps)",
                                   "Source maps let anyone read your front-end code as you wrote it, including comments.",
                                   "Don't publish .map files in production, or restrict them to your team.", url=mu))
            result.add(*secrets_in(r.text, mu))
            break


def cert_days_left(host: str, port: int = 443) -> int | None:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=8) as s, ctx.wrap_socket(s, server_hostname=host) as t:
            exp = datetime.strptime(t.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
        return (exp - datetime.now(UTC)).days
    except (OSError, ssl.SSLError, KeyError, ValueError):
        return None


async def scan_site(origin: str, fetcher: SafeFetcher, full: bool = True) -> ScanResult:
    """full=False is the public check: only what a visitor's browser loads (home page, its scripts, TLS).
    No probing of hidden paths, no cross-origin probes; those need proven ownership."""
    res = ScanResult()
    u = urlparse(origin)
    https = u.scheme == "https"

    home = await fetcher.get(origin + "/")  # goes through the SSRF guard first; later direct checks reuse a vetted host
    res.pages = 1
    res.checks_run.append("https")
    if not https:
        res.add(SiteFinding("tls:no-https", "high", "Your site is not served over HTTPS",
                            "Everything visitors send, including passwords, travels unencrypted.",
                            "Turn on HTTPS (free certificates from Let's Encrypt) and redirect all http traffic to it.", url=origin))
    else:
        try:
            plain = await fetcher.get(f"http://{u.netloc}/", follow=False)
            loc = plain.headers.get("location", "")
            if plain.status not in (301, 302, 307, 308) or not loc.startswith("https://"):
                res.add(SiteFinding("tls:no-redirect", "medium", "The http version of your site does not redirect to https",
                                    "Visitors who type your address without https stay on an unencrypted connection.",
                                    "Redirect every http request to https with a 301.", url=f"http://{u.netloc}/"))
        except FetchError:
            pass  # port 80 closed is fine
        days = None if fetcher.allow_private else await asyncio.to_thread(cert_days_left, u.hostname or "", u.port or 443)
        if days is not None and days < 14:
            res.add(SiteFinding("tls:expiring", "high" if days < 3 else "medium", f"Your certificate expires in {max(days, 0)} days",
                                "When it expires, browsers block your site with a security warning.",
                                "Renew the certificate, and turn on automatic renewal.", url=origin))

    res.checks_run += ["headers", "cookies"]
    res.add(*check_headers(home, https), *check_cookies(home, https))
    deep = (("cors", check_cors(fetcher, origin + "/")), ("exposed-files", check_files(fetcher, origin + "/"))) if full else ()
    for name, coro in deep:
        res.checks_run.append(name)
        try:
            res.add(*await coro)
        except FetchError as e:
            res.errors.append(f"{name}: {e}")
    res.checks_run.append("secrets-in-javascript")
    if "html" in home.headers.get("content-type", ""):
        await check_scripts(fetcher, home.text, origin + "/", res)
    res.findings.sort(key=lambda x: -SEV_RANK[x.severity])
    return res
