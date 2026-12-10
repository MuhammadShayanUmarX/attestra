# 02 · Containers (C4 level 2)

The separately deployable parts. One full stack runs **per region** (EU, US, IN); only the marketing site and the public verify page are global.

```mermaid
flowchart LR
    subgraph Browser
        WEB[Web app<br/>React 19 + Vite<br/>app.attestra.dev]
        SITE[Marketing site<br/>Next.js SSG<br/>attestra.dev]
    end

    subgraph Region["Region stack (eu-central-1 · us-east-1 · ap-south-1)"]
        GW[Edge / API gateway<br/>CloudFront + ALB, WAF]
        API[API service<br/>FastAPI, Python 3.12<br/>REST + WebSocket]
        WH[Webhook receiver<br/>FastAPI, isolated]
        Q[(Redis<br/>job queue + pub/sub)]
        WK[Agent workers<br/>LangGraph runtime<br/>Celery consumers]
        SBX[Sandbox pool<br/>gVisor pods, no egress]
        LLMGW[Model gateway<br/>LiteLLM proxy]
        DB[(MongoDB Atlas<br/>regional cluster)]
        OBJ[(S3<br/>reports, PDFs, logs<br/>SSE-KMS)]
        MIR[Package mirror<br/>Verdaccio / devpi]
    end

    subgraph Global
        VER[Verify service<br/>verify.attestra.dev<br/>read-only, cached]
        DIR[(Global directory<br/>tenant → region map)]
    end

    WEB --> GW --> API
    SITE --> VER
    API <--> DB
    API --> Q
    API -->|pub/sub progress| WEB
    WH --> Q
    Q --> WK
    WK <--> DB
    WK --> LLMGW --> EXT[(Model providers)]
    WK -->|create / exec / destroy| SBX
    SBX --> MIR
    WK --> OBJ
    API --> OBJ
    VER --> DIR
    VER -->|signed lookup| API
```

## Container responsibilities

| Container | Tech | Responsibility | Scales by |
|---|---|---|---|
| Web app | React 19, TS, Vite, TanStack Router/Query, Radix, Tailwind v4 | Product UI | CDN |
| Marketing site | Next.js (SSG), React Three Fiber | Public pages, 3D hero | CDN |
| API service | FastAPI, Pydantic v2, Beanie | Auth, tenants, projects, findings, reviews, certificates, billing, WebSocket progress | Pods (CPU) |
| Webhook receiver | FastAPI | Verify signatures from Git hosts and Stripe, enqueue events | Pods; isolated so floods can't hurt the API |
| Redis | ElastiCache | Celery broker, progress pub/sub, rate limits | Vertical |
| Agent workers | Python, LangGraph, Celery | Execute the audit graph; talk to sandboxes and the model gateway | Queue depth (KEDA) |
| Sandbox pool | Kubernetes + gVisor (`runsc`) | Run untrusted client code: clone, install, build, test | Warm pool size per region |
| Model gateway | LiteLLM proxy | Route to providers, budgets per tenant, fallbacks, logging to Langfuse | Pods |
| MongoDB | Atlas, one cluster per region | All business data and LangGraph checkpoints | Atlas tier / sharding later |
| Object storage | S3 + KMS | PDFs, exported reports, build logs (short TTL) | — |
| Package mirror | Verdaccio (npm), devpi (PyPI) | Only network path out of the sandbox | Cache |
| Verify service | FastAPI, edge cached | Public certificate lookup across regions | CDN |
| Global directory | DynamoDB global table | Maps tenant → region, certificate slug → region. **No customer data.** | — |

## Communication rules

- Browser ↔ API: HTTPS REST (`/v1`), WebSocket for live audit progress. Auth: short-lived JWT (15 min) + refresh cookie.
- API → workers: **only** through the queue. The API never runs agent code.
- Workers → sandbox: Kubernetes API with a dedicated service account that can only create/exec/delete pods in the `sandbox` namespace.
- Workers → models: **only** through LiteLLM. Provider keys live in the gateway, never in workers.
- Sandbox → outside: **only** the package mirror. Everything else is denied by network policy.
- Cross-region: never for customer data. The verify service asks the owning region's API for a signed, public summary.
