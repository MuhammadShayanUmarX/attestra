# 05 · Key flows

## 1. Run an audit

```mermaid
sequenceDiagram
    autonumber
    actor U as Tech lead
    participant W as Web app
    participant A as API
    participant DB as MongoDB
    participant Q as Redis queue
    participant K as Agent worker
    participant S as Sandbox (gVisor)
    participant G as LiteLLM gateway

    U->>W: Start audit (project, ref, depth)
    W->>A: POST /v1/audits
    A->>DB: txn: reserve credits (ledger) + insert audit{queued}
    A->>Q: enqueue run_audit(audit_id)
    A-->>W: 202 {audit_id}
    W->>A: WS /v1/audits/{id}/stream
    K->>Q: take job
    K->>DB: audit.status = running
    K->>S: create sandbox, clone ref (short-lived token)
    loop each graph node
        K->>S: exec tools / tests
        K->>G: model call (tenant budget)
        K->>DB: checkpoint state, upsert findings
        K->>Q: publish progress event
        Q-->>A: pub/sub
        A-->>W: progress over WebSocket
    end
    K->>S: destroy sandbox
    K->>DB: audit.status = completed, final cost
    K->>DB: txn: settle credits (refund unused)
    A-->>W: completed event
```

## 2. Approve a verified fix and open a pull request

```mermaid
sequenceDiagram
    autonumber
    actor U as Tech lead
    participant A as API
    participant DB as MongoDB
    participant GH as GitHub

    U->>A: POST /v1/findings/{id}/pr
    A->>DB: check finding.verdict == verified and role >= engineer
    A->>DB: idempotency key = finding_id (return existing PR if any)
    A->>GH: request installation token (repo-scoped, contents:write)
    A->>GH: create branch attestra/fix-{finding}, commit diff + repro test
    A->>GH: open PR with summary + proof
    A->>DB: finding.pr = {url, number}; audit_log append
    A-->>U: 201 {pr_url}
    GH-->>A: webhook pull_request.closed(merged)
    A->>DB: finding.status = fixed
```

## 3. Sign findings and issue a certificate

```mermaid
sequenceDiagram
    autonumber
    actor R as Reviewer
    participant A as API
    participant DB as MongoDB
    participant KMS as AWS KMS
    participant DIR as Global directory

    R->>A: POST /v1/findings/{id}/review {decision, checklist, note}
    A->>DB: insert review (immutable), finding.review_state
    Note over A: when no open critical/high remain and all signed
    R->>A: POST /v1/certificates {project_id, audit_id}
    A->>A: build canonical JSON (project, commit, counts, reviewer, expiry)
    A->>KMS: sign (Ed25519 key per region)
    A->>DB: insert certificate {slug, signature, status: valid}
    A->>DIR: put slug → region
    A-->>R: 201 {verify_url, badge_url}
```

## 4. Public verification

```mermaid
sequenceDiagram
    autonumber
    actor P as Visitor
    participant V as Verify service (edge cached 60 s)
    participant DIR as Global directory
    participant A as Regional API

    P->>V: GET verify.attestra.dev/{slug}
    V->>DIR: lookup slug → region
    V->>A: GET /internal/verify/{slug} (mTLS)
    A-->>V: public summary + signature
    V->>V: verify signature with region public key
    V-->>P: status page (valid / expiring / revoked)
```

## 5. Auto-revoke on new critical issue (monitoring)

Push webhook → monitoring audit (quick) → new confirmed critical on a certified project → certificate `status = revoked`, reason stored → badge turns grey within cache TTL (60 s) → email to agency owner and client viewer.
