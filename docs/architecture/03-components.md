# 03 · Components (C4 level 3)

## API service (`services/api`)

Modular monolith: one deployable, strict internal modules. Modules talk through service interfaces, never through each other's collections.

```mermaid
flowchart TB
    subgraph api["services/api/app"]
        R[routers/<br/>HTTP + WS endpoints]
        subgraph modules
            IAM[identity<br/>users, sessions, roles, SSO]
            TEN[tenancy<br/>tenants, clients, branding, region]
            PRJ[projects<br/>repos, schedules, Git integration]
            AUD[audits<br/>create, status, progress stream]
            FND[findings<br/>triage, PRs, mappings]
            REV[reviews<br/>queue, signatures]
            CRT[certificates<br/>issue, revoke, verify, badge]
            RPT[reports<br/>render, export, share]
            BIL[billing<br/>plans, credits, ledger, Stripe]
            NTF[notifications<br/>email, Slack, in-app]
            ASK[ask<br/>RAG over findings]
        end
        CORE[core/<br/>config, db, auth deps, errors, logging, tenancy context]
    end
    R --> modules --> CORE
    AUD -->|enqueue| Q[(Redis)]
    CRT -->|sign| KMS[(AWS KMS)]
    BIL --> STR[Stripe]
```

| Module | Owns collections | Key rules |
|---|---|---|
| identity | `users`, `sessions`, `api_keys` | Role checks via dependency `require(role)`; API keys hashed (argon2) |
| tenancy | `tenants`, `clients` | Every query is scoped by `tenant_id` through a repository base class — no raw queries in routers |
| projects | `projects` | Repo tokens stored in KMS-encrypted fields; never returned by the API |
| audits | `audits` | State machine (below); credit reservation before enqueue |
| findings | `findings` | Status transitions validated; PR creation is idempotent per finding |
| reviews | `reviews` | Append-only; signed reviews immutable |
| certificates | `certificates` | Ed25519 signature over canonical JSON; public slug unguessable (≥ 96 bits) |
| billing | `ledger`, `subscriptions` | Ledger append-only, written inside Mongo transactions with credit balance update |
| ask | — (reads findings) | Answers only from retrieved findings; returns citations |

### Audit state machine

```mermaid
stateDiagram-v2
    [*] --> queued: POST /audits (credits reserved)
    queued --> running: worker picked up
    running --> awaiting_review: graph interrupt (human sign-off requested)
    awaiting_review --> running: reviewer decisions submitted
    running --> completed: reporter done
    running --> failed: unrecoverable error (credits refunded)
    queued --> cancelled: user cancels
    running --> cancelled: user cancels (partial credits)
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

## Agent runtime (`services/agents`)

```mermaid
flowchart TB
    subgraph agents["services/agents/attestra_agents"]
        TASK[tasks.py<br/>Celery entrypoint run_audit]
        GRAPH[graph.py<br/>LangGraph StateGraph]
        STATE[state.py<br/>AuditState schema]
        subgraph nodes
            N1[cartographer]
            N2[security]
            N3[reliability]
            N4[reproducer]
            N5[fixer]
            N6[referee]
            N7[reporter]
        end
        TOOLS[tools/<br/>semgrep, gitleaks, osv, trivy,<br/>tree-sitter, test runners]
        SBX[sandbox/<br/>SandboxClient: create, exec, read_file, destroy]
        LLM[llm/<br/>gateway client, prompt registry, cost meter]
        PROG[progress.py<br/>publish events to Redis]
        CKPT[(MongoDB checkpointer)]
    end
    TASK --> GRAPH --> nodes
    GRAPH <--> CKPT
    nodes --> TOOLS --> SBX
    nodes --> LLM
    nodes --> PROG
```

| Component | Responsibility |
|---|---|
| `SandboxClient` | The only way to touch client code. Methods: `create(repo, ref)`, `exec(cmd, timeout)`, `read_file(path, max_bytes)`, `write_file`, `destroy()`. Enforces CPU/mem/time limits. |
| Prompt registry | Versioned prompts (`security.v7`). Version recorded on every finding for auditability and A/B evals. |
| Cost meter | Tracks tokens and USD per node; raises `BudgetExceeded` before the cap, so the graph can degrade gracefully. |
| Tool adapters | Wrap each CLI tool, parse output to typed `Candidate` objects. Deterministic, unit-tested. |
