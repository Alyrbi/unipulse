# Architecture decision records

Each record states the context, the options considered, the decision and its
consequences. ADR-0001 to ADR-0004 update the four ADRs of the Assignment 1 report to match
the code as built; ADR-0005 onwards record decisions taken during implementation.

| ADR | Decision | Status | A1 |
|---|---|---|---|
| [0001](0001-modular-monolith-single-process.md) | Modular monolith in one process; no Redis yet | Accepted (updated) | ADR-01 |
| [0002](0002-optimistic-concurrency-per-field.md) | Optimistic concurrency with one version per field group | Accepted (updated) | ADR-02 |
| [0003](0003-audience-rules-in-one-policy-module.md) | All access rules in one policy module; hidden content answers 404 | Accepted (updated) | ADR-03 |
| [0004](0004-ai-isolation-and-output-checks.md) | PulseDigest isolated behind timeout and breaker; server checks output; no heuristic fallback | Accepted (updated) | ADR-04 |
| [0005](0005-sqlite-for-the-first-release.md) | SQLite instead of PostgreSQL for the first release | Accepted (new) | — |
| [0006](0006-rich-text-as-sanitised-html.md) | Store rich text as allow-listed HTML, sanitised twice | Accepted (new) | — |
| [0007](0007-websocket-auth-in-first-message.md) | WebSocket token in the first message; custom close codes | Accepted (new) | — |
| [0008](0008-llm-via-openai-compatible-api.md) | Call the LLM through Pydantic AI and any OpenAI-compatible API | Accepted (new) | — |
| [0009](0009-session-tokens-with-version.md) | Signed session tokens with a revocation counter, user reloaded per request | Accepted (new) | — |
