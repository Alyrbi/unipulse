# ADR-0004: PulseDigest isolation, output checks and failure handling

- **Status:** Accepted. Updates A1 ADR-04.
- **Area:** AI feature

## Context

A1 isolated the LLM behind a 3.0 s timeout and a circuit breaker. On failure it served a
heuristic extractive summary marked `is_fallback: true`. Building and testing against a real
model (Gemini) showed three problems:

- Real calls take about 3–8 s, so a 3 s timeout fails most of them.
- The heuristic in the proof of concept invented dates.
- The model itself makes plausible mistakes. On 1 December 2026 Gemini answered
  `2027-12-15` for "December 15", in two separate tests.

## Options considered

1. Keep A1: 3 s timeout plus heuristic fallback.
2. Trust the model and rely only on the author's review.
3. **Check every answer on the server before the author sees it**, give a clear error
   instead of a guessed fallback, and keep the timeout and breaker.

## Decision

Option 3 (`app/ai/pulsedigest.py`).

- **Isolation:** the browser calls only the backend. The service checks access first, then
  sends only the title and plain-text body.
- **Timeout and breaker:** every call has a timeout (default 10 s). Three consecutive
  failures pause calls for 30 s. Posting never depends on the AI.
- **Failures** map to distinct errors: `AI_TIMEOUT` (504), `AI_UNAVAILABLE` (503, including
  rate limit and bad key), `AI_BAD_OUTPUT` (502) and `AI_NOT_CONFIGURED` (503). The UI shows
  each message, and the author writes the summary manually.
- **Output checks** (`check_output`):
  - the answer must match a schema (one retry if it doesn't);
  - the summary is cut to two sentences of plain text, and links not in the source are removed;
  - the venue, date and time must appear in the text;
  - dates must be plausible;
  - when the text gives no year, the **server** picks the next matching date.
  Everything removed or changed is reported to the author with a reason.
- **Human in the loop:** nothing is saved until the author accepts, and accepted values go
  through normal validation.

## Consequences

- **+** Invented venues, dates and links never reach users. The year bug found in live
  testing is fixed in code and covered by tests.
- **+** Every failure gives a clear, distinct message; the product works with no model at all.
- **−** Relative dates ("next Friday") are dropped, because they cannot be checked against
  the text. The author enters them.
- **−** A 10 s wait is noticeable. The UI shows progress, and the breaker stops repeated
  waits.
