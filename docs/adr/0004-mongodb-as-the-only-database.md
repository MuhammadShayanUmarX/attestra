# ADR-0004: MongoDB as the only database

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Founder decision: React + Python + MongoDB. Findings are document-shaped; billing needs exactness.

## Decision

MongoDB Atlas, one cluster per region. Money handled with integer minor units, an append-only `ledger` and multi-document transactions with optimistic versioning on balances. LangGraph checkpoints in the same cluster.

## Alternatives considered

- PostgreSQL for billing: stronger relational guarantees, rejected to keep one database

## Consequences

- + One operational system, flexible schemas
- + Atlas multi-region, Queryable Encryption
- - Must enforce transaction discipline in code review; reconciliation job nightly against Stripe
