"""Cartographer probe across frameworks. The probe never imports repo code, so these fixtures are just text."""
import json
import subprocess
import sys
from pathlib import Path

PROBE = Path(__file__).parents[1] / "app" / "runner" / "agents" / "probe.py"


def probe(tmp_path: Path, files: dict[str, str]) -> dict:
    repo = tmp_path / "repo"
    for name, body in files.items():
        f = repo / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
    out = tmp_path / "map.json"
    subprocess.run([sys.executable, "-I", str(PROBE), str(repo), str(out)], check=True)
    return json.loads(out.read_text())


def by_path(m):
    return {(r["method"], r["path"]): r for r in m["routes"]}


def test_fastapi_routers_prefix_and_depends(tmp_path):
    m = probe(tmp_path, {
        "pyproject.toml": '[project]\nname="x"\ndependencies=["fastapi>=0.1","stripe"]\n[project.optional-dependencies]\ndev=["pytest"]\n',
        "app/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
        "app/billing.py": (
            "from fastapi import APIRouter, Depends\n"
            "router = APIRouter(prefix='/billing')\n"
            "@router.post('/refund')\nasync def refund(user=Depends(get_current_user)): ...\n"
            "@router.get('/plans')\nasync def plans(): ...\n"
            "@router.delete('/admin/users/{id}', dependencies=[Depends(require_admin)])\nasync def drop(id: int): ...\n"),
        "tests/test_billing.py": "@router.get('/not-a-route')\ndef t(): ...\n",
    })
    r = by_path(m)
    assert r[("POST", "/billing/refund")]["auth"] == "present" and r[("POST", "/billing/refund")]["guards"] == ["get_current_user"]
    assert r[("POST", "/billing/refund")]["tags"] == ["payments"]
    assert r[("GET", "/billing/plans")]["auth"] == "absent"
    assert r[("DELETE", "/billing/admin/users/{id}")]["auth"] == "present"
    assert "admin" in r[("DELETE", "/billing/admin/users/{id}")]["tags"]
    assert ("GET", "/not-a-route") not in r  # test files are not routes
    assert m["frameworks"] == ["FastAPI", "Stripe"] and m["tests"]["command"] == "python -m pytest -q"
    assert m["entry_points"] == ["app/main.py:2"]


def test_flask_and_django(tmp_path):
    m = probe(tmp_path, {
        "requirements.txt": "flask==3.0\n# comment\ndjango>=5\n",
        "web.py": ("from flask import Flask\napp = Flask(__name__)\n"
                   "@app.route('/login', methods=['GET', 'POST'])\ndef login(): ...\n"
                   "@app.route('/account')\n@login_required\ndef account(): ...\n"),
        "shop/urls.py": "from django.urls import path\nurlpatterns = [path('checkout/', views.checkout)]\n",
    })
    r = by_path(m)
    assert {("GET", "/login"), ("POST", "/login")} <= r.keys()
    assert r[("GET", "/account")]["auth"] == "present"
    assert r[("ANY", "/checkout/")]["auth"] == "unknown" and r[("ANY", "/checkout/")]["tags"] == ["payments"]
    assert m["frameworks"] == ["Django", "Flask"]


def test_express_nest_and_next(tmp_path):
    m = probe(tmp_path, {
        "package.json": json.dumps({"dependencies": {"express": "4", "next": "15", "@nestjs/core": "10"},
                                    "devDependencies": {"vitest": "2"}, "scripts": {"test": "vitest"}}),
        "src/server.ts": ("const app = express();\n"
                          "app.post('/api/orders/:id/refund', requireAuth, async (req, res) => {});\n"
                          "app.get(\"/health\", (req, res) => res.send('ok'));\n"
                          "app.listen(3000);\n"),
        "src/users.controller.ts": ("@Controller('users')\n@UseGuards(JwtGuard)\nexport class U {\n"
                                    "  @Get(':id')\n  one() {}\n  @Post()\n  create() {}\n}\n"),
        "app/api/(shop)/checkout/route.ts": "export async function POST(req) { return Response.json({}) }\n",
        "pages/api/upload/index.ts": "export default function handler(req, res) {}\n",
        "node_modules/evil/index.js": "app.get('/ignored', h)\n",
    })
    r = by_path(m)
    assert r[("POST", "/api/orders/:id/refund")]["auth"] == "present"
    assert r[("POST", "/api/orders/:id/refund")]["guards"] == ["requireAuth"]
    assert r[("GET", "/health")]["auth"] == "absent"
    assert r[("GET", "/users/:id")]["auth"] == "present" and ("POST", "/users") in r
    assert r[("POST", "/api/checkout")]["auth"] == "absent" and "payments" in r[("POST", "/api/checkout")]["tags"]
    assert ("ANY", "/api/upload") in r
    assert ("GET", "/ignored") not in r  # node_modules skipped
    assert m["frameworks"] == ["Express", "NestJS", "Next.js"]
    assert m["tests"] == {"files": 0, "frameworks": ["Vitest"], "command": "npm test --silent"}
    assert any(e.startswith("src/server.ts:") for e in m["entry_points"])


def test_hostile_inputs_do_not_break_the_probe(tmp_path):
    m = probe(tmp_path, {
        "broken.py": "def (:\n",                      # syntax error
        "bad.json": "{",
        "package.json": "{not json",
        "pyproject.toml": "[[[",
        "big.js": "app.get('/x', h)\n" + "x" * 1_100_000,  # over the parse limit: skipped
        "secrets/.env.production": "KEY=1",
        "deploy/id_rsa": "-----BEGIN",
    })
    assert m["routes"] == [] and m["files"] == 7
    assert m["secret_files"] == ["deploy/id_rsa", "secrets/.env.production"]
