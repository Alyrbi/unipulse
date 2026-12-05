# ADR-0008: Call the LLM through Pydantic AI and any OpenAI-compatible API

- **Status:** Accepted (new).
- **Area:** AI feature, configuration

## Context

The brief requires the model name, API base URL and API key to come from environment
variables, so that changing settings alone switches models. The team has a Google AI Studio
(Gemini) key; graders may have a different provider, a local model, or none. Tests must
replace the model with a fake that returns fixed answers.

## Options considered

1. Google's own SDK (`google-genai`): Gemini-only; switching providers needs code changes.
2. Raw HTTP calls: we would write schema handling, retries and test doubles ourselves.
3. **Pydantic AI with its OpenAI-compatible model.** Gemini, LM Studio, Ollama and OpenAI all
   expose this API.

## Decision

Option 3.
- `build_model()` creates `OpenAIChatModel(LLM_MODEL)` with
  `OpenAIProvider(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)`.
- The agent requests a typed `DigestOutput`. `LLM_OUTPUT_MODE` chooses how: tool calling
  (default), a native JSON schema, or prompted JSON for small local models.
- The feature counts as configured only when a model and URL are set, and also a key for
  hosted providers (localhost needs none).
- Tests swap in `FunctionModel` and `TestModel` through FastAPI dependency overrides.

## Consequences

- **+** Switching to LM Studio or another provider means editing three lines in `backend/.env`.
- **+** Tests need no network and no key. They cover success, invented details, timeouts,
  unusable output and the circuit breaker.
- **+** Copying `.env.example` without a key shows "not set up" rather than failing on every
  call.
- **−** Google's OpenAI-compatible layer is a translation layer, and its structured-output
  support could differ from OpenAI's. The output-mode setting is the escape hatch.
- **−** The Gemini free tier may keep prompts, which contradicts A1 NFR-PRIV-01 (zero
  retention). It is acceptable only because all data is fictional.
