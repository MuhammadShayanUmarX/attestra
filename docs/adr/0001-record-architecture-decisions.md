# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

We need a durable record of why the system looks the way it does, for new engineers, auditors (SOC 2) and investors.

## Decision

Keep short Markdown ADRs in `docs/adr`, numbered, never edited after acceptance; superseded by new ADRs.

## Alternatives considered

- Heavy design docs only: go stale, nobody reads them
- Decisions in chat/issues: lost

## Consequences

- + Cheap, reviewable in PRs
- - Requires discipline: every major change needs an ADR
