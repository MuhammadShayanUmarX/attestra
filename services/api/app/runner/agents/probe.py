"""Cartographer probe. Runs INSIDE the sandbox (no network, untrusted repo), stdlib only.

usage: python probe.py <repo_dir> <out_json>

Never imports or executes repository code: Python is read with `ast`, everything else with bounded regexes.
Output is a compact JSON repo map; the host validates it before use (it is untrusted output).
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", "out", "coverage",
             ".mypy_cache", ".pytest_cache", ".ruff_cache", "vendor", "target", ".tox", ".idea", ".vscode", "site-packages"}
LANG = {".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
        ".cjs": "JavaScript", ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".rb": "Ruby", ".php": "PHP", ".rs": "Rust",
        ".cs": "C#", ".sql": "SQL", ".html": "HTML", ".css": "CSS", ".scss": "CSS", ".vue": "Vue", ".svelte": "Svelte"}
MAX_FILES, MAX_PARSE_BYTES, MAX_ROUTES = 50_000, 1_000_000, 2_000
METHODS = ("get", "post", "put", "patch", "delete", "options", "head", "all")

AUTH_RE = re.compile(r"auth|login|current_?user|get_?user|token|jwt|session|verify|permission"
                     r"|require_?(user|role|admin)|protect|guard|admin", re.I)
TAGS = {
    "payments": re.compile(r"stripe|payment|pay\b|refund|charge|checkout|invoice|billing|subscription|payout|wallet|order", re.I),
    "auth": re.compile(r"login|logout|signin|signup|register|password|reset|token|oauth|session|2fa|otp|verify", re.I),
    "admin": re.compile(r"admin|staff|internal|superuser|manage", re.I),
    "uploads": re.compile(r"upload|file|attachment|avatar|import", re.I),
    "personal_data": re.compile(r"user|profile|account|customer|email|address|phone|export", re.I),
    "webhooks": re.compile(r"webhook|callback|hook", re.I),
}
SECRET_FILES = re.compile(r"(^|/)(\.env(\..+)?|.*\.pem|.*\.key|id_rsa|credentials(\.json)?|secrets?\.(json|ya?ml))$", re.I)
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$", re.I)


def tags_for(*texts: str) -> list[str]:
    blob = " ".join(t for t in texts if t)
    return sorted(k for k, rx in TAGS.items() if rx.search(blob))


def walk(root: Path):
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if (d not in SKIP_DIRS and not d.startswith(".")) or d in (".github",)]
        for f in filenames:
            n += 1
            if n > MAX_FILES:
                return
            p = Path(dirpath) / f
            if p.is_symlink():  # never follow links out of the repo
                continue
            yield p


def read(p: Path) -> str | None:
    try:
        if p.stat().st_size > MAX_PARSE_BYTES:
            return None
        return p.read_text("utf-8", errors="replace")
    except OSError:
        return None


# ----------------------------------------------------------------------------- manifests
def python_deps(root: Path) -> set[str]:
    deps: set[str] = set()
    for req in root.glob("requirements*.txt"):
        for line in (read(req) or "").splitlines():
            m = re.match(r"\s*([A-Za-z0-9_.\-]+)", line)
            if m and not line.strip().startswith(("#", "-")):
                deps.add(m.group(1).lower())
    pp = root / "pyproject.toml"
    if pp.is_file():
        try:
            data = tomllib.loads(read(pp) or "")
        except tomllib.TOMLDecodeError:
            data = {}
        proj = data.get("project", {})
        items = list(proj.get("dependencies", []))
        for extra in proj.get("optional-dependencies", {}).values():
            items += extra
        items += list(data.get("tool", {}).get("poetry", {}).get("dependencies", {}).keys())
        items += list(data.get("tool", {}).get("poetry", {}).get("group", {}).get("dev", {}).get("dependencies", {}).keys())
        for d in items:
            m = re.match(r"\s*([A-Za-z0-9_.\-]+)", d)
            if m:
                deps.add(m.group(1).lower())
    return deps


def node_pkg(root: Path) -> dict:
    p = root / "package.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(read(p) or "{}")
    except ValueError:
        return {}


FRAMEWORKS_PY = {"fastapi": "FastAPI", "django": "Django", "flask": "Flask", "starlette": "Starlette", "sqlalchemy": "SQLAlchemy",
                 "pymongo": "PyMongo", "motor": "Motor", "stripe": "Stripe", "celery": "Celery", "pydantic": "Pydantic"}
FRAMEWORKS_JS = {"next": "Next.js", "express": "Express", "@nestjs/core": "NestJS", "fastify": "Fastify", "koa": "Koa",
                 "react": "React", "vue": "Vue", "svelte": "Svelte", "prisma": "Prisma", "@prisma/client": "Prisma",
                 "mongoose": "Mongoose", "stripe": "Stripe", "next-auth": "NextAuth", "jsonwebtoken": "jsonwebtoken",
                 "passport": "Passport", "@supabase/supabase-js": "Supabase", "firebase": "Firebase"}
TESTS_PY = {"pytest": "pytest"}
TESTS_JS = {"jest": "Jest", "vitest": "Vitest", "mocha": "Mocha", "@playwright/test": "Playwright", "cypress": "Cypress"}


# ----------------------------------------------------------------------------- python routes
def _str(node) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _name(node.func)
    return ""


def _depends_names(node) -> list[str]:
    """Names inside Depends(...)/Security(...) anywhere under node."""
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and _name(n.func) in ("Depends", "Security") and n.args:
            out.append(_name(n.args[0]))
    return out


def python_routes(rel: str, src: str) -> tuple[list[dict], list[str]]:
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return [], []
    routes, entry = [], []
    router_prefix: dict[str, str] = {}
    for n in ast.walk(tree):
        # app = FastAPI() / router = APIRouter(prefix="/x") / app = Flask(__name__)
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and n.targets and isinstance(n.targets[0], ast.Name):
            ctor = _name(n.value.func)
            if ctor in ("FastAPI", "Flask", "Starlette"):
                entry.append(f"{rel}:{n.lineno}")
            if ctor in ("APIRouter", "Blueprint"):
                for kw in n.value.keywords:
                    if kw.arg in ("prefix", "url_prefix") and _str(kw.value):
                        router_prefix[n.targets[0].id] = _str(kw.value) or ""
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decos = [_name(d) for d in fn.decorator_list]
        param_deps = []
        for d in fn.args.defaults + fn.args.kw_defaults:
            if d is not None:
                param_deps += _depends_names(d)
        for d in fn.decorator_list:
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)):
                continue
            verb, owner = d.func.attr.lower(), _name(d.func.value)
            path = _str(d.args[0]) if d.args else None
            if path is None:
                continue
            methods: list[str] = []
            if verb in METHODS:
                methods = [verb.upper()]
            elif verb in ("route", "api_route"):
                for kw in d.keywords:
                    if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                        methods = [(_str(e) or "").upper() for e in kw.value.elts if _str(e)]
                methods = methods or ["GET"]
            else:
                continue
            deco_deps = _depends_names(d)
            guards = [x for x in [*param_deps, *deco_deps, *decos] if x and AUTH_RE.search(x)]
            full = router_prefix.get(owner, "") + path
            for m in methods:
                routes.append({"method": m, "path": full, "file": rel, "line": fn.lineno, "handler": fn.name,
                               "auth": "present" if guards else "absent", "guards": sorted(set(guards))[:5],
                               "tags": tags_for(full, fn.name, rel)})
    # Django: path("x/", view) / re_path(...)
    if rel.endswith("urls.py"):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and _name(n.func) in ("path", "re_path", "url") and n.args and _str(n.args[0]) is not None:
                view = _name(n.args[1]) if len(n.args) > 1 else ""
                p = "/" + (_str(n.args[0]) or "").lstrip("^")
                routes.append({"method": "ANY", "path": p, "file": rel, "line": n.lineno, "handler": view,
                               "auth": "unknown", "guards": [], "tags": tags_for(p, view, rel)})
    return routes, entry


# ----------------------------------------------------------------------------- js/ts routes
JS_ROUTE = re.compile(r"\b(app|router|server|api|[a-zA-Z_]+Router)\s*\.\s*(get|post|put|patch|delete|all|options)\s*"
                      r"\(\s*(['\"`])([^'\"`]{1,300})\3\s*(,[^;]{0,400}?)?\)", re.S)
JS_USE_AUTH = re.compile(r"\.\s*use\s*\(\s*(?:['\"`][^'\"`]*['\"`]\s*,\s*)?([A-Za-z_$][\w$]*)")
NEST_CTRL = re.compile(r"@Controller\(\s*['\"`]?([^'\"`)]*)")
NEST_ROUTE = re.compile(r"@(Get|Post|Put|Patch|Delete|All)\(\s*(?:['\"`]([^'\"`]*)['\"`])?\s*\)")
NEXT_EXPORT = re.compile(r"export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b")


def _line(src: str, idx: int) -> int:
    return src.count("\n", 0, idx) + 1


def js_routes(rel: str, src: str) -> tuple[list[dict], list[str]]:
    routes, entry = [], []
    file_guards = [m.group(1) for m in JS_USE_AUTH.finditer(src) if AUTH_RE.search(m.group(1))]
    for m in JS_ROUTE.finditer(src):
        args = m.group(5) or ""
        idents = re.findall(r"[A-Za-z_$][\w$]*", args)
        guards = [i for i in idents[:-1] if AUTH_RE.search(i)] + file_guards  # last arg is the handler
        handler = idents[-1] if idents else ""
        path = m.group(4)
        routes.append({"method": m.group(2).upper().replace("ALL", "ANY"), "path": path, "file": rel, "line": _line(src, m.start()),
                       "handler": handler, "auth": "present" if guards else "absent", "guards": sorted(set(guards))[:5],
                       "tags": tags_for(path, handler, rel)})
    ctrl = NEST_CTRL.search(src)
    if ctrl:
        base = "/" + ctrl.group(1).strip("/")
        guarded = "@UseGuards" in src
        for m in NEST_ROUTE.finditer(src):
            sub = (m.group(2) or "").strip("/")
            path = base.rstrip("/") + ("/" + sub if sub else "")
            routes.append({"method": m.group(1).upper().replace("ALL", "ANY"), "path": path or "/", "file": rel,
                           "line": _line(src, m.start()), "handler": "", "auth": "present" if guarded else "absent",
                           "guards": ["UseGuards"] if guarded else [], "tags": tags_for(path, rel)})
    # Next.js app router: app/**/route.ts exporting GET/POST...; pages/api/**
    norm = rel.replace("\\", "/")
    nxt = re.search(r"(?:^|/)app/(.*)/route\.[jt]sx?$", norm)
    if nxt:
        path = "/" + re.sub(r"\(([^)]*)\)/?", "", nxt.group(1))
        guarded = bool(re.search(r"getServerSession|auth\(\)|currentUser|getToken|clerk|withAuth", src))
        for m in NEXT_EXPORT.finditer(src):
            routes.append({"method": m.group(1), "path": path, "file": rel, "line": _line(src, m.start()), "handler": m.group(1),
                           "auth": "present" if guarded else "absent", "guards": [], "tags": tags_for(path, rel)})
    api = re.search(r"(?:^|/)pages/(api/.*)\.[jt]sx?$", norm)
    if api:
        path = "/" + re.sub(r"/index$", "", api.group(1))
        guarded = bool(re.search(r"getServerSession|getSession|getToken|withAuth|verify", src))
        routes.append({"method": "ANY", "path": path, "file": rel, "line": 1, "handler": "default",
                       "auth": "present" if guarded else "absent", "guards": [], "tags": tags_for(path, rel)})
    if re.search(r"\.listen\s*\(|createServer\s*\(|NestFactory\.create", src):
        entry.append(f"{rel}:{_line(src, (re.search(r'listen|createServer|NestFactory', src) or re.search('', src)).start())}")
    return routes, entry


# ----------------------------------------------------------------------------- main
def build(root: Path) -> dict:
    files = 0
    langs: dict[str, dict] = {}
    routes: list[dict] = []
    entry: list[str] = []
    secrets: list[str] = []
    tests = 0
    truncated = False
    for p in walk(root):
        rel = p.relative_to(root).as_posix()
        files += 1
        if SECRET_FILES.search(rel):
            secrets.append(rel)
        if TEST_FILE.search(rel):
            tests += 1
        lang = LANG.get(p.suffix.lower())
        if not lang:
            continue
        src = read(p)
        if src is None:
            continue
        stat = langs.setdefault(lang, {"files": 0, "lines": 0})
        stat["files"] += 1
        stat["lines"] += src.count("\n") + 1
        if TEST_FILE.search(rel):
            continue
        if lang == "Python":
            r, e = python_routes(rel, src)
        elif lang in ("TypeScript", "JavaScript"):
            r, e = js_routes(rel, src)
        else:
            continue
        routes += r
        entry += e
        if len(routes) > MAX_ROUTES:
            routes, truncated = routes[:MAX_ROUTES], True

    py, pkg = python_deps(root), node_pkg(root)
    js = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})} if isinstance(pkg, dict) else {}
    frameworks = sorted({v for k, v in FRAMEWORKS_PY.items() if k in py} | {v for k, v in FRAMEWORKS_JS.items() if k in js})
    test_fw = sorted({v for k, v in TESTS_PY.items() if k in py} | {v for k, v in TESTS_JS.items() if k in js})
    if not test_fw and any(p.name.startswith("test_") for p in root.rglob("test_*.py") if not set(p.parts) & SKIP_DIRS):
        test_fw = ["pytest"]
    test_cmd = None
    if "pytest" in test_fw:
        test_cmd = "python -m pytest -q"
    elif isinstance(pkg.get("scripts"), dict) and "test" in pkg["scripts"]:
        test_cmd = "npm test --silent"

    flows: dict[str, list[int]] = {}
    for i, r in enumerate(routes):
        for t in r["tags"]:
            flows.setdefault(t, []).append(i)
    manifests = [m for m in ("package.json", "pyproject.toml", "requirements.txt", "Pipfile", "go.mod", "pom.xml", "Gemfile",
                             "composer.json", "Cargo.toml", "Dockerfile", "docker-compose.yml") if (root / m).is_file()]
    return {
        "version": 1,
        "files": files,
        "languages": dict(sorted(langs.items(), key=lambda kv: -kv[1]["lines"])),
        "manifests": manifests,
        "frameworks": frameworks,
        "tests": {"files": tests, "frameworks": test_fw, "command": test_cmd},
        "entry_points": sorted(set(entry))[:50],
        "routes": routes,
        "routes_truncated": truncated,
        "flows": dict(sorted(flows.items())),
        "secret_files": sorted(secrets)[:200],
    }


if __name__ == "__main__":
    repo, out = Path(sys.argv[1]), Path(sys.argv[2])
    Path(out).write_text(json.dumps(build(repo), separators=(",", ":")), "utf-8")
