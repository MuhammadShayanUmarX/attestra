# 01 · System context (C4 level 1)

Who uses Attestra, and which outside systems it depends on.

```mermaid
flowchart TB
    subgraph People
        AO[Agency owner<br/><i>buys, manages clients</i>]
        TL[Tech lead / engineer<br/><i>runs audits, merges fixes</i>]
        RV[Security reviewer<br/><i>signs findings & certificates</i>]
        CV[End client<br/><i>reads reports, shows badge</i>]
        PB[Public / buyer<br/><i>verifies a certificate</i>]
    end

    ATT[[Attestra platform<br/>audit · reproduce · fix · verify · certify]]

    subgraph External systems
        GIT[Git hosts<br/>GitHub · GitLab · Bitbucket]
        LLM[Model providers<br/>Anthropic · OpenAI · Google · self-hosted]
        PAY[Stripe / Razorpay<br/>payments, tax]
        IDP[WorkOS<br/>SSO, SAML, SCIM]
        MAIL[Postmark<br/>email]
        PKG[Package mirrors<br/>npm · PyPI (proxied)]
        VULN[Vulnerability data<br/>OSV · GitHub Advisories]
    end

    AO & TL --> ATT
    RV --> ATT
    CV --> ATT
    PB -->|verify.attestra.dev| ATT

    ATT <-->|App install, clone, webhooks, PRs| GIT
    ATT -->|via LiteLLM gateway, zero retention| LLM
    ATT <--> PAY
    ATT <--> IDP
    ATT --> MAIL
    ATT -->|allow-listed proxy only| PKG
    ATT --> VULN
```

## Actors

| Actor | Main goals | Main screens |
|---|---|---|
| Agency owner | See portfolio risk, sell verification, manage billing | U-01, U-02, U-14, U-16 |
| Tech lead / engineer | Run audits, triage, merge verified fixes | U-05–U-09 |
| Security reviewer | Check agent work, sign findings | U-10, U-21 |
| End client (viewer) | Understand status, share badge | U-20 |
| Public / buyer | Confirm a certificate is genuine | M-15 |

## External dependencies and failure behaviour

| Dependency | Used for | If it is down |
|---|---|---|
| Git hosts | Repo access, webhooks, PRs | Audits queue and retry with backoff; UI shows provider status |
| Model providers | Agent reasoning | LiteLLM falls back to the next provider in the tenant's allowed list |
| Stripe / Razorpay | Billing | Audits continue on existing credits; billing retries |
| WorkOS | SSO login | Email/password and existing sessions keep working |
| Postmark | Email | Queued; in-app notifications unaffected |
| Package mirrors | Installing dependencies in sandbox | Cached mirror (Artifactory/Verdaccio) serves; audit marks "deps partial" |
| OSV / advisories | Dependency vulnerabilities | Nightly-synced local copy is used |
