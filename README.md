# Attestra

Independent verification for AI-built software. A multi-agent platform that audits a repository, proves each defect with a failing test, proposes a fix that the test verifies, and issues a certificate signed by a human reviewer.

> Working name. Trademark check pending (Phase 0).

## Repository layout

```
.
├── apps/
│   └── web/                 React 19 + TypeScript (Vite) — product app          [Sprint 0]
├── services/
│   ├── api/                 FastAPI — tenants, projects, audits, findings, billing
│   └── agents/              LangGraph agent runtime + sandbox orchestration
├── contracts/
│   └── openapi.yaml         API contract (source of truth; write this first)
├── infra/                   Terraform + Kubernetes manifests                     [Sprint 0]
└── docs/
    ├── architecture/        System design (C4, agent graph, data, security, deploy)
    ├── adr/                 Architecture Decision Records
    ├── srs/                 Software Requirements Specification (PDF + source)
    └── phases/              SDLC phase playbooks + UI/UX design pack (PDF)
```

## Start here

1. [System design overview](docs/architecture/README.md)
2. [Architecture decisions](docs/adr/README.md)
3. [API contract](contracts/openapi.yaml)
4. [SRS](docs/srs/Attestra-SRS-v1.0.pdf) · [UI/UX Design Pack](docs/phases/Attestra-Phase-2-UI-UX-Design-Pack.pdf)

## Stack

React · FastAPI (Python 3.12) · MongoDB Atlas · LangGraph · LiteLLM · Redis · gVisor · AWS (EU, US, India)

## GitHub App (Sprint 1)

Local demo: leave `GITHUB_APP_ID` empty and set `GITHUB_FAKE=true` (local env only). "Install the GitHub App" then skips github.com and shows four sample repos.

Real app: create one at <https://github.com/settings/apps/new> with
- **Permissions:** Repository → Contents: *Read*, Metadata: *Read*. Nothing else.
- **Setup URL:** `<APP_URL>/github/callback` and tick *Redirect on update*.
- **Webhook URL:** `<API_URL>/webhooks/github`. Events: *Installation*, *Installation repositories*.

Then set `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_PRIVATE_KEY` (PEM; `\n` escapes allowed) and `GITHUB_WEBHOOK_SECRET`, and set `GITHUB_FAKE=false`.

## Audit worker (Sprint 1)

```bash
docker build -t attestra/sandbox:dev infra/sandbox   # sandbox image with Semgrep + Gitleaks
cd services/api && python -m app.runner
```

Each audit gets a throwaway container: no network, read-only root, all capabilities dropped, non-root user, CPU/memory/pid
limits. The repo is cloned on the worker host (the token never enters the sandbox) and deleted afterwards, whatever the
outcome. Production sets `SANDBOX_RUNTIME=runsc` (gVisor, ADR-0006). With `GITHUB_FAKE=true` a small sample app stands in for the clone.

## Security agent (Sprint 2)

Runs Semgrep (`services/api/app/runner/agents/rules/security.yml`) and Gitleaks inside the sandbox, adds the
Cartographer's unguarded sensitive routes, and asks the workspace's own model (BYOK) to triage each flagged region.
Survivors are stored as `unconfirmed` findings until the Reproducer proves them. Audits can't start without a model key.
