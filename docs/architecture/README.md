# Attestra — System Design

Status: **Draft for Gate G2** · Owner: Tech lead · Last updated: 2026-12-08

This folder is the engineering source of truth for how Attestra works. Diagrams are written in Mermaid so they live next to the code and are reviewed in pull requests. Any change to a decision here needs a new ADR in [`docs/adr`](../adr/README.md).

| # | Document | Answers |
|---|---|---|
| 01 | [System context](01-system-context.md) | Who and what Attestra talks to |
| 02 | [Containers](02-containers.md) | The deployable parts and how they connect |
| 03 | [Components](03-components.md) | Modules inside the API and the agent runtime |
| 04 | [Agent graph](04-agent-graph.md) | How the 7 agents cooperate, state, budgets, human interrupts |
| 05 | [Key flows](05-key-flows.md) | Sequence diagrams: audit, fix PR, certificate, verify |
| 06 | [Data model](06-data-model.md) | MongoDB collections, indexes, retention, residency |
| 07 | [Security architecture](07-security-architecture.md) | Trust boundaries, sandbox, threat model (STRIDE) |
| 08 | [Deployment](08-deployment.md) | AWS regions, Kubernetes, CI/CD, environments |
| 09 | [Quality attributes](09-quality-attributes.md) | How each NFR is met and measured |

## Architecture in one paragraph

A **React** app talks to a **FastAPI** service over REST and WebSocket. Starting an audit enqueues a job on **Redis**; an **agent worker** picks it up and runs a **LangGraph** graph whose state is checkpointed to **MongoDB**, so audits resume after a crash and pause for human review. Agents never call model providers directly: every call goes through a **LiteLLM gateway** that enforces per-tenant budgets and can switch providers. Client code is cloned into a **single-use gVisor sandbox** with no internet access, analysed, tested, and destroyed. Only findings, short snippets and hashes are stored. Each tenant's data lives in one **region** (EU, US or India) chosen at signup and never leaves it.

## Guiding principles

1. **Client code is hostile input.** It is never executed outside a sandbox, and its text is never treated as instructions to an agent.
2. **Proof over opinion.** A finding is "confirmed" only with a reproducing test; a fix is "verified" only when that test flips from fail to pass and the existing suite still passes.
3. **Deterministic first, models second.** Free, explainable tools (Semgrep, Gitleaks, OSV) run first; models only see what those tools and the code map point at.
4. **Everything is auditable.** Every agent step, prompt version, model call and human decision is recorded and linked to the certificate.
5. **Region is a hard boundary.** One tenant, one region, one database cluster.
6. **Boring infrastructure.** Managed services where possible; the novelty is in the agents, not the plumbing.
