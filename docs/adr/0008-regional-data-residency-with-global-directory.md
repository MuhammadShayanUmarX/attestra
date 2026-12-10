# ADR-0008: Regional data residency with global directory

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

EU, US and Indian customers require data to stay in-region (GDPR, DPDP).

## Decision

Full stack per region; tenant picks region at signup (immutable). A global DynamoDB table maps only `tenant_id → region` and `cert slug → region`.

## Alternatives considered

- Single global cluster with region tags: fails residency promises

## Consequences

- + Clear compliance story
- - Three stacks to operate; cross-region features must use the directory
