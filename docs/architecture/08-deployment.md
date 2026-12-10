# 08 · Deployment

## Topology per region

```mermaid
flowchart TB
    CF[CloudFront + AWS WAF] --> ALB[Application Load Balancer]
    subgraph VPC["VPC (3 AZs)"]
        subgraph EKS["EKS cluster"]
            subgraph ns_app["namespace: app"]
                API[api ×3+ HPA]
                WH[webhooks ×2]
                LLM[litellm ×2]
            end
            subgraph ns_work["namespace: workers"]
                WK[agent-workers<br/>KEDA on queue depth]
            end
            subgraph ns_sbx["namespace: sandbox (gVisor node pool, tainted)"]
                SB[sandbox pods<br/>warm pool + on demand]
                MIR[package mirror]
            end
        end
        EC[(ElastiCache Redis)]
    end
    ATLAS[(MongoDB Atlas<br/>PrivateLink)]
    S3[(S3 + KMS)]
    ALB --> API & WH
    API --> EC & ATLAS & S3
    WK --> EC & ATLAS & S3 & LLM
    WK --> SB
```

| Region | AWS | Atlas | Launch |
|---|---|---|---|
| EU | eu-central-1 (Frankfurt) | AWS Frankfurt | MVP |
| US | us-east-1 (Virginia) | AWS N. Virginia | MVP |
| India | ap-south-1 (Mumbai) | AWS Mumbai | MVP |

Global: marketing site and docs (Vercel or CloudFront + S3), verify service (Lambda@Edge or small EKS deployment in each region behind latency routing), global directory (DynamoDB global table).

## Environments

| Env | Purpose | Data | Deploy |
|---|---|---|---|
| local | Developer machine | Docker Compose: Mongo, Redis, LiteLLM mock, sandbox via Docker (no gVisor on Windows/macOS) | — |
| dev | Integration | Synthetic | every merge to `main` |
| staging | Release candidate, pentest target | Synthetic + benchmark repos | every merge, after dev smoke tests |
| prod-{eu,us,in} | Customers | Real | manual promotion, canary 10% → 100% |

## CI/CD (GitHub Actions)

```mermaid
flowchart LR
    PR[Pull request] --> L[lint + types<br/>ruff, mypy, eslint, tsc]
    L --> T[unit + integration tests<br/>pytest, Vitest, Testcontainers]
    T --> S[security<br/>Semgrep, Gitleaks, OSV, Trivy image]
    S --> E{agents changed?}
    E -- yes --> EV[benchmark evals<br/>block if recall ↓ or FP ↑]
    E -- no --> B
    EV --> B[build images<br/>sign with cosign, SBOM]
    B --> M[merge to main]
    M --> D1[deploy dev] --> D2[deploy staging] --> P{manual approve}
    P --> C[prod canary 10%] --> F[prod 100%]
```

- Infrastructure as code: Terraform (AWS, Atlas provider), Helm charts per service, Argo CD for GitOps sync.
- Images: distroless Python base, non-root, read-only root FS; signed with cosign; SBOM attached.
- Migrations: Beanie migrations run as a pre-deploy job; must be backward compatible for one release.

## Disaster recovery

| Item | Target |
|---|---|
| RPO (data loss) | ≤ 5 min (Atlas continuous backup) |
| RTO (recovery) | ≤ 4 h per region |
| Backups | Atlas point-in-time 7 d + daily snapshots 35 d; S3 versioning |
| Drill | Restore to a scratch cluster quarterly (Phase 6) |
| Audits in flight | Resume from LangGraph checkpoints after worker loss |
