# ADR-0003: LangGraph for agent orchestration

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Founder, Tech lead

## Context

Audits are loops (find → reproduce → fix → verify → retry), must survive crashes, pause for humans, and stay model-agnostic.

## Decision

LangGraph `StateGraph` with the official MongoDB checkpointer. Interrupts for human review.

## Alternatives considered

- CrewAI: faster prototypes, less control of loops/state
- AutoGen/AG2: conversation-centric, less deterministic
- Claude Agent SDK: strong tool use but ties orchestration to one vendor (can be used inside a node)
- Custom state machine: months of work

## Consequences

- + Resumable, inspectable state
- + Human-in-the-loop built in
- - Framework churn: pin versions, upgrades gated by evals
