# ADR-0012: Bring your own model key (BYOK)

- Status: Accepted (amends ADR-0005 for launch)
- Date: 2026-12-08
- Deciders: Founder

## Context
Attestra is model-agnostic. At launch we do not want to resell model usage or carry model spend on our books,
and agencies already hold accounts with one or more providers.

## Decision
Each workspace connects its own provider key in **Settings → AI models**: Anthropic, OpenAI, Google Gemini, Mistral,
OpenRouter, or a self-hosted OpenAI-compatible endpoint (vLLM, Ollama, LM Studio). One connection is the default.
- Keys are validated with one read-only call (list models) before they are stored; nothing else is sent.
- Stored encrypted (Fernet, `SECRETS_KEY`; KMS data key in production), returned only as the last four characters.
- Only owners and leads manage keys; every member sees which provider and model are in use.
- Decryption happens in one place (`app/modules/models/resolve.py`), in the model-call layer, never in the sandbox.
- Self-hosted endpoints: https and public addresses only outside local (SSRF guard).
- A banner on every page asks new workspaces to add a key; audits that need a model will refuse with `model_key_required`.

The LiteLLM gateway (ADR-0005) still sits in front: each call carries the workspace's key, so budgets, fallbacks and
logging work the same.

## Consequences
- + No model cost or resale margin for us at launch; customers choose their model and data terms.
- + The self-hosted option is the path to fully offline installs (licensed per year with a signed licence file, ADR to follow).
- - Audit quality varies with the model the customer picks; we will publish a recommended-models list from our evals.
- - Support must handle provider errors (quota, revoked keys) clearly in the UI.
