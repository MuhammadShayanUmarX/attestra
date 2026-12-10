# ADR-0006: gVisor sandboxes on Kubernetes

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

We execute untrusted client code (installs, builds, tests). Container escape would expose other tenants.

## Decision

One gVisor (`runsc`) pod per audit on a dedicated, tainted node pool; egress denied except the package mirror; no credentials inside. E2B managed sandboxes allowed as an MVP fallback behind the same `SandboxClient` interface.

## Alternatives considered

- Plain Docker: weak isolation
- Firecracker microVMs: strongest, more ops work (revisit at scale)
- E2B only: fastest start, data leaves our cloud

## Consequences

- + Strong isolation with container ergonomics
- - Some syscalls slower; certain toolchains need tuning
