# 09 · Quality attributes

How each non-functional requirement from the SRS is met by the architecture, and how we prove it.

| NFR | Requirement | Architectural mechanism | Evidence |
|---|---|---|---|
| NFR-01 | Code isolation | gVisor sandbox, no egress, one per audit ([07](07-security-architecture.md)) | Red-team escape suite weekly; pentest |
| NFR-02 | No code retention | Code only in sandbox tmpfs; snippets ≤ 20 lines with TTL | Automated scan of DB for large text fields; retention job metrics |
| NFR-03 | LLM privacy | LiteLLM gateway only, zero-retention providers, self-hosted option | Contract register; gateway logs show provider per call |
| NFR-04 | Data residency | Cluster per region, global directory holds no customer data | Terraform policy tests; data-flow review |
| NFR-05 | Encryption | TLS 1.3, Atlas + S3 with KMS CMKs, Queryable Encryption for tokens | AWS Config rules; Atlas settings export |
| NFR-06 | Performance | Deterministic tools first, parallel security/reliability branches, warm sandbox pool, cached dependency mirror | Load test (k6); audit duration histogram |
| NFR-07 | Availability 99.9% | Multi-AZ EKS, Atlas replica sets, stateless API, checkpointed audits | SLO dashboard; error budget |
| NFR-08 | Accuracy FP < 5% (GA) | Reproduction required, deterministic referee | Nightly benchmark; held-out set |
| NFR-09 | Accessibility | Design-system components built on Radix, axe in CI | axe reports; manual audit |
| NFR-10 | i18n | ICU messages (FormatJS), RTL-ready layouts, locale on user | Pseudo-locale build in CI |
| NFR-11 | Auditability | `audit_log`, prompt versions on findings, immutable reviews, signed certificates | Sample trace from certificate → model calls |
| NFR-12 | Our compliance | Vanta/Drata evidence collection, IaC, access reviews | SOC 2 Type I (M9), Type II (M18) |
| NFR-13 | Cost control | Cost meter per node, plan caps, cheap models for triage | Cost per audit dashboard; budget alerts |

## Capacity assumptions (first 12 months)

| Metric | Assumption | Design headroom |
|---|---|---|
| Paying agencies | 40 (M8) → 150 (M12) | 1,000 |
| Audits / day (all regions) | 300 | 5,000 |
| Concurrent audits / region | 20 | 200 (KEDA + sandbox node autoscaling) |
| Findings stored | ~2 M / year | Atlas M30 → M50; shard by `tenant_id` past 50 M |
| Model spend / audit | $3–5 (full) | Capped by plan |
