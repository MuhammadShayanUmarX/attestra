# ADR-0002: Modular monolith for the API

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Small team (3–5 engineers), many domains (tenancy, audits, billing...). Microservices would multiply ops work.

## Decision

One FastAPI deployable with strict internal modules (`app/modules/*`), each owning its collections. The agent runtime is a separate service because it scales and fails differently.

## Alternatives considered

- Microservices per domain: too much ops overhead now
- Single undivided app: tangles billing with audits

## Consequences

- + Fast to build and deploy
- + Modules can be extracted later
- - Need lint rules to stop cross-module collection access
