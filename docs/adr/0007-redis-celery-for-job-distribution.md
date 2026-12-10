# ADR-0007: Redis + Celery for job distribution

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

API must not run agents; audits are long jobs needing retries and priorities.

## Decision

Celery workers on ElastiCache Redis; queues per priority (`audit.high` for paid plans, `audit.low` for free); KEDA autoscaling on queue depth. Durable progress lives in MongoDB checkpoints, so lost Redis messages are recoverable.

## Alternatives considered

- Temporal: excellent durability, heavier; revisit if multi-day workflows appear
- SQS: fine, but Redis also serves pub/sub and rate limits

## Consequences

- + Simple, well-known
- - Redis is not durable; rely on checkpoints + a reaper that re-queues stuck audits
