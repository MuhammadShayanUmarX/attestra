# 07 · Security architecture

Attestra handles other companies' source code. A breach here ends the company. Security is designed in, reviewed at Gate G2, and tested every week (Phase 4 red-team suite).

## Trust boundaries

```mermaid
flowchart LR
    subgraph TB0["Untrusted: Internet"]
        BR[Browsers]
        GHW[Git host webhooks]
    end
    subgraph TB1["Boundary 1: Edge (WAF, TLS 1.3, rate limits)"]
        API[API]
        WH[Webhook receiver<br/>HMAC verified]
    end
    subgraph TB2["Boundary 2: Private services"]
        WK[Agent workers]
        DB[(MongoDB)]
        R[(Redis)]
        LLM[LiteLLM gateway<br/>holds provider keys]
    end
    subgraph TB3["Boundary 3: Hostile code zone (gVisor, no egress)"]
        SBX[Sandbox pods<br/>client code runs here]
    end
    MIR[Package mirror<br/>read-only proxy]

    BR --> API
    GHW --> WH
    API --> DB & R
    WH --> R
    R --> WK
    WK --> DB
    WK --> LLM
    WK -->|k8s exec only| SBX
    SBX -->|only allowed egress| MIR
```

## Sandbox design (Boundary 3)

| Control | Setting |
|---|---|
| Runtime | gVisor `runsc` RuntimeClass; separate node pool with no other workloads |
| Lifetime | One sandbox per audit; destroyed at end or after 45 min hard limit |
| Network | Kubernetes NetworkPolicy: deny all egress except package mirror; no access to cloud metadata (169.254.169.254 blocked), no cluster DNS for internal services |
| Identity | No service account token mounted; no cloud credentials |
| Filesystem | Read-only root; writable `/work` tmpfs with size limit |
| Resources | CPU, memory, PID (fork bomb) and ephemeral storage limits |
| Clone | Workers clone with a short-lived, repo-scoped, read-only installation token; token never enters the sandbox environment |
| Output | Workers read results via `read_file` with byte limits; outputs parsed as data, never executed on workers |

## STRIDE threat model (summary)

| # | Threat | Category | Mitigation | Backlog |
|---|---|---|---|---|
| T1 | Malicious repo escapes sandbox and reads other tenants' code | Elevation | gVisor, dedicated node pool, no tokens, one sandbox per audit, node recycling every 24 h | ATT-SEC-01 |
| T2 | Repo exfiltrates data over network | Info disclosure | Egress deny-all except mirror; mirror is read-only and logs requests | ATT-SEC-02 |
| T3 | Prompt injection in repo changes a verdict | Tampering | Verdicts from deterministic tests; no agent tools outside sandbox; injection red-team suite | ATT-SEC-03 |
| T4 | Forged certificate or badge | Spoofing | Ed25519 signature via KMS; verify page checks signature; slugs unguessable | ATT-SEC-04 |
| T5 | Tenant A reads tenant B's findings | Info disclosure | `tenant_id` enforced in repository layer; automated test; per-tenant authz tests in CI | ATT-SEC-05 |
| T6 | Stolen Git token gives write access | Elevation | Installation tokens minted per action, 1 h expiry, repo-scoped; write only for PR creation | ATT-SEC-06 |
| T7 | Forged webhook triggers audits / billing events | Spoofing | HMAC signature verification; replay window 5 min; idempotency keys | ATT-SEC-07 |
| T8 | Model provider retains client code | Info disclosure | Zero-retention contracts; only flagged regions sent; snippets capped; enterprise self-hosted option | ATT-SEC-08 |
| T9 | Credit or billing manipulation | Tampering | Server-side pricing; ledger append-only in transactions; Stripe webhooks verified | ATT-SEC-09 |
| T10 | Denial of service via huge repos | DoS | Repo size limit (2 GB, 200k files), per-tenant concurrency limits, queue priorities by plan | ATT-SEC-10 |
| T11 | Reviewer signs without reviewing | Repudiation | Checklist required, time-on-task logged, 10% second review, immutable audit log | ATT-SEC-11 |
| T12 | Insider access to customer data | Info disclosure | No standing prod access; break-glass with approval and logging; quarterly access review | ATT-SEC-12 |

## Identity and access

- Users: WorkOS (SSO/SAML/SCIM) or email + password (argon2id) + TOTP. Sessions: 15-min access JWT, rotating refresh cookie (`HttpOnly`, `Secure`, `SameSite=Lax`).
- Roles: `owner`, `lead`, `engineer`, `client_viewer`, `reviewer` (marketplace). Checked server-side on every endpoint.
- API keys: prefix `att_live_`, shown once, stored hashed, scoped, rotatable.

## Secrets

AWS Secrets Manager; injected at runtime via the External Secrets operator. Gitleaks in pre-commit and CI. No secrets in images or env files in the repo.
