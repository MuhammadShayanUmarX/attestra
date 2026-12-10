# ADR-0011: Plain Redis list worker before Celery

- Status: Accepted (amends ADR-0007 for the MVP)
- Date: 2026-12-08

## Context
ADR-0007 chose Celery on Redis. The API already enqueues audits as JSON on two Redis lists (`audits:high`, `audits:low`).
The worker is fully async (PyMongo async, asyncio subprocesses for Docker), and Celery's async support is still
indirect. All durable state already lives in MongoDB, as ADR-0007 requires.

## Decision
Until we run more than a handful of workers, `python -m app.runner` consumes the lists directly with `BRPOP`
(high before low). Durability comes from MongoDB, not the broker:
- a job is claimed with a conditional `queued → running` update, so duplicates and cancelled jobs are skipped;
- a lease (`lease_until`, renewed every 40 s) lets a restarted worker fail and refund audits whose worker died;
- the cancel flag stays `audits:cancel:{id}` in Redis, as the API already writes it.

## Consequences
- One less dependency; the worker code is a plain asyncio loop and is tested end to end.
- A job popped by a worker that dies before claiming it is lost. The audit then stays `queued`; a sweeper that
  re-enqueues audits queued for more than 10 minutes is planned for Sprint 2.
- KEDA can still scale on list length. Revisit Celery (or Redis Streams with consumer groups) when we need
  retries with back-off, rate limits per tenant, or more than ~20 workers.
