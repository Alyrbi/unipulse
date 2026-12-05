# ADR-0001: Modular monolith in one process

- **Status:** Accepted. Updates A1 ADR-01.
- **Area:** overall system structure

## Context

A1 chose a modular monolith (FastAPI) over microservices, and its container diagram added
Redis for caching and for fanning WebSocket messages out across several backend replicas.
The first release has to start from a fresh clone on a grader's laptop using only the
README. It serves a single campus demo, not 1,000 concurrent users.

## Options considered

1. Microservices (rejected in A1: too much operational and distributed-transaction cost
   for a four-person team).
2. Modular monolith **with Redis** pub/sub and caching, as in the A1 container diagram.
3. Modular monolith **in one process**: connections, rate limits and the AI circuit
   breaker held in memory.

## Decision

Option 3. One FastAPI process holds:
- the routers (`app/api`) and the WebSocket channel (`app/realtime`);
- the business rules (`app/services`) and the single access-rule module
  (`app/policies.py`);
- the AI service (`app/ai`) and the data layer (`app/models.py`, `app/db.py`).

The in-memory pieces sit behind small interfaces: `DraftRoomManager` for WebSockets,
`RateLimiter`, and `CircuitBreaker`.

## Consequences

- **+** Nothing to install beyond Python and Node; one command starts the backend.
- **+** In-process calls and one database transaction per request keep moderation actions
  and their audit records atomic.
- **−** No horizontal scaling: WebSocket rooms, rate limits and breaker state live in one
  process. Scaling out means moving `DraftRoomManager.broadcast` and `RateLimiter` to Redis.
  The rest of the code would not change, because handlers only call those interfaces.
- **−** Module boundaries are a convention, not enforced by deployment. Code review and the
  rule that routers never query the database directly keep them intact.
