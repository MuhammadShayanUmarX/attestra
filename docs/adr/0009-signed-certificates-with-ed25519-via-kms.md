# ADR-0009: Signed certificates with Ed25519 via KMS

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Certificates are the product's trust mark and must be unforgeable and publicly checkable.

## Decision

Canonical JSON payload signed with an Ed25519 key in AWS KMS per region; public keys published at `/.well-known/attestra-keys.json`; verify service checks signatures.

## Alternatives considered

- Database flag only: forgeable by anyone with DB access
- X.509 PKI: overkill for now

## Consequences

- + Tamper-evident, verifiable offline
- - Key rotation process required (yearly, keep old public keys)
