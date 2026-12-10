# ADR-0010: Contract-first API with OpenAPI

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Frontend and backend are built in parallel; agencies will use the public API and CLI.

## Decision

`contracts/openapi.yaml` is the source of truth. Frontend generates a typed client (openapi-typescript); backend tests assert responses match the contract; Prism mock server for UI work.

## Alternatives considered

- Code-first generation from FastAPI: contract drifts with implementation details

## Consequences

- + Parallel work, stable public API
- - Contract changes need review like code
