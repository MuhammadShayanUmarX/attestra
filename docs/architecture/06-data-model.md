# 06 · Data model (MongoDB)

Models in code: [`services/api/app/domain/models.py`](../../services/api/app/domain/models.py). One Atlas cluster per region; database `attestra`.

```mermaid
erDiagram
    TENANT ||--o{ USER : has
    TENANT ||--o{ CLIENT : serves
    CLIENT ||--o{ PROJECT : owns
    PROJECT ||--o{ AUDIT : runs
    AUDIT ||--o{ FINDING : produces
    FINDING ||--o{ REVIEW : receives
    PROJECT ||--o{ CERTIFICATE : earns
    AUDIT ||--o| CERTIFICATE : basis
    TENANT ||--o{ LEDGER_ENTRY : billed
    AUDIT ||--o{ CHECKPOINT : "graph state"
```

## Collections

| Collection | Key fields | Indexes | Retention |
|---|---|---|---|
| `tenants` | `name, kind (agency/direct), region, plan, branding{}, settings.retention{}` | `slug` unique | life of account |
| `users` | `tenant_id, email, name, role, locale, mfa, sso_id` | `(tenant_id, email)` unique | life of account |
| `clients` | `tenant_id, name, contact_email, portal_enabled` | `(tenant_id, name)` | life of account |
| `projects` | `tenant_id, client_id, repo{provider, full_name, default_branch, installation_id}, schedule, monitoring` | `(tenant_id, client_id)`, `repo.full_name` | life of account |
| `audits` | `tenant_id, project_id, ref, commit_sha, depth, status, steps[], counts{}, cost{usd, tokens}, credits{reserved, settled}, prompt_versions{}` | `(tenant_id, project_id, created_at -1)`, `status` | 2 years |
| `findings` | `tenant_id, audit_id, project_id, fingerprint, title, summary, category, severity, confidence, location{file, start, end}, snippet (≤20 lines), evidence[], repro{test_path, before, after}, fix{diff, verdict, reason}, mappings[], status, pr{}` | `(tenant_id, audit_id, severity)`, `(project_id, fingerprint)`, text index on `title` | tenant setting (default 90 d for snippet; finding metadata 2 y) |
| `reviews` | `tenant_id, finding_id, reviewer_id, decision, checklist{}, note, signed_at` | `(finding_id)` | 7 years (evidence) |
| `certificates` | `tenant_id, project_id, audit_id, slug, status, issued_at, expires_at, revoked{at, reason}, payload, signature, key_id` | `slug` unique, `(project_id, status)` | 7 years |
| `ledger` | `tenant_id, kind (grant/reserve/settle/refund/purchase), credits, amount_minor, currency, ref, created_at` | `(tenant_id, created_at)` | 10 years (tax) |
| `credit_balances` | `tenant_id, balance, version` | `tenant_id` unique | — |
| `checkpoints`, `checkpoint_writes` | LangGraph state | managed; TTL 30 days | 30 d |
| `audit_log` | `tenant_id, actor, action, target, at, ip, meta` | `(tenant_id, at)` | 2 years |
| `eval_runs` | `prompt_versions, benchmark_version, recall, fp_rate, fix_rate, cost, duration` | `(created_at)` | forever (no customer data) |

## Rules

- **Tenant isolation:** every document carries `tenant_id`; the repository base class adds it to every filter. A unit test fails the build if any repository method queries without it.
- **Finding fingerprint:** `sha256(category + rule_id + normalised file path + normalised code)` — lets us track the same issue across audits ("still open", "regressed").
- **Money:** integers in minor units (`amount_minor`) plus ISO currency. Never floats.
- **Credits:** reserve and settle are each one **multi-document transaction** updating `credit_balances` (optimistic `version`) and inserting a `ledger` entry.
- **Code never persists:** only `snippet` (≤ 20 lines, deleted per retention setting), hashes and paths. Full source lives only in the sandbox.
- **Encryption:** Atlas encryption at rest with customer-managed KMS keys; Queryable Encryption on `projects.repo.token_ref` and `users.mfa`.
- **Residency:** the tenant's region decides the cluster at signup. The global directory stores only `tenant_id → region` and `cert slug → region`.
