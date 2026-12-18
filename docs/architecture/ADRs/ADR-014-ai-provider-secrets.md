# ADR-014 — AI provider abstraction and secret management

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

The owner configures an OpenAI-compatible provider: API base URL, API key, model, prompts, temperature, max tokens, context limit, rate limits, quotas, welcome message, appearance. Secrets must remain server-side and encrypted. The store must work if the provider is down.

## Decision

**Provider abstraction:** A single `AssistantGateway` interface in `assistant/gateway.py` with an OpenAI-compatible HTTP implementation (`POST {base_url}/chat/completions` and embeddings where configured). Provider calls use explicit connect and read timeouts, a maximum retry count for transient errors, and structured logging of latency and token usage without secrets. All AI features (four workflows: Aquatic Expert, Shopping Assistant, Aquarium Advisor, Order Assistant) share this gateway; workflows differ by permission, system prompt, retrieval scope, and output policy.

**Configuration:** `AIProviderConfig` (singleton per named provider, owned by `assistant`, editable by owner only): enabled flag, base URL (validated `https` URL, allowlist configurable), model name, temperature, max tokens, context limit, timeout, rate limit, daily/monthly quota, system prompt per workflow, welcome message, appearance settings. API key stored encrypted.

**Secret storage:** Encrypt secrets at rest with symmetric authenticated encryption (Fernet or AES-GCM from a maintained library) using an application key held in the deployment environment file (`APP_ENCRYPTION_KEY`, generated at deploy, not in Git). Secret values are never returned by admin forms after save (write-only field with masked display). Secrets are never logged, never included in exports, never retrievable via AI retrieval or templates. Rotating the key is a documented management command that re-encrypts secrets.

Environment variables are used for infrastructure secrets (database passwords, Redis password, encryption key). Owner-configurable third-party API keys are stored encrypted in the database so the owner can change them without redeploy.

**Safety boundaries:** The gateway has no write tools into commerce modules. The AI module cannot call `inventory`, `payments`, `orders` write services, `accounting`, or settings. It can only read data through a permission-filtered retrieval interface (ADR-015) and its own conversation tables. All four workflows are read-only plus conversation logging.

**Failure handling:** Web requests never block store operations on the provider. AI calls have short timeouts and return a controlled fallback message. A circuit breaker marks the provider unavailable after repeated failures and uses a fallback message without retrying continuously. Store pages do not call the provider except the assistant widget.

**Cost controls:** Per-actor rate limits, guest limit (3 messages), owner-configured daily/monthly token quotas, maximum context tokens, and a global kill switch.

## Alternatives considered

1. **Hardcoding one provider SDK.** Rejected: owner requires configurable base URL and model, and provider portability.
2. **Secrets in `.env` only.** Rejected for owner-managed keys; acceptable for infrastructure secrets.
3. **Secrets in plain database columns.** Rejected.
4. **AI with function calling that can edit orders.** Rejected; would violate the non-modifiable rule and expand the attack surface.

## Advantages

- One integration, four controlled workflows.
- Provider swap is configuration, not code.
- Secrets are protected at rest and masked in UI.

## Disadvantages

- Key rotation and encryption add code and operational steps.
- Heavier provider features (streaming tool calls) are not used by default.

## Consequences

- AI is optional. Disabling it requires no changes to store logic.

## Security implications

- Prompt injection is treated as untrusted input; retrieval content is data, never instructions (system prompt rule; content tags in context).
- Logs redact API keys and personal data.
- Base URL allowlist config prevents pointing the server at internal metadata addresses (SSRF mitigation).

## Performance implications

- Timeouts and circuit breaker prevent worker or request starvation.

## Operational implications

- Provider health is monitored. Quota exhaustion alerts the owner.

## Migration implications

- Changing provider is a config change. Conversation history stays provider-neutral.

## Conditions that justify revisiting

- A provider requires a protocol that is not OpenAI-compatible.
- Streaming responses become a requirement and need an event-stream transport.
