# ADR-0005: LiteLLM gateway for all model calls

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Model-agnostic requirement; per-tenant budgets; provider fallback; keys must not live in workers.

## Decision

All model calls go through a LiteLLM proxy per region with virtual keys per tenant, budgets, fallbacks and Langfuse logging.

## Alternatives considered

- Direct SDK calls per provider: no central budgets or fallback
- Commercial gateways: data leaves our boundary

## Consequences

- + Swap models per agent via config
- + Central spend control
- - Extra hop (~10–30 ms), another service to run
