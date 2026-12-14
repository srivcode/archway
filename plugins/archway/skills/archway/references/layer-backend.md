# Backend layer

## Contents
1. Architecture style
2. Service boundaries and data ownership
3. API design
4. Integration and events
5. Consistency patterns
6. Resilience
7. Code structure
8. Stack notes (Java/Spring Boot, Python, Node)
9. LLD checklist

## 1. Architecture style

| Style | Choose when | Avoid when |
|---|---|---|
| Modular monolith | Default for new products and teams under ~20 engineers. Clear module boundaries, one deployable | Parts need very different scaling, runtimes or release cadence |
| Microservices | Several autonomous teams, independent deploys needed, clear bounded contexts, platform maturity exists | Small team, unclear domain, no observability or CI/CD maturity (you get a distributed monolith) |
| Serverless / functions | Event-driven glue, spiky workloads, low ops budget | Long-running or chatty workloads, tight latency SLOs |
| Event-driven | Many consumers of the same facts, temporal decoupling, audit/replay | Simple request/response with one consumer |

The usual path: start with a modular monolith with enforced module boundaries
(ArchUnit, import-linter), then extract a service when a concrete driver appears
(scale, team ownership, compliance isolation). Record that driver in an ADR.

## 2. Service boundaries and data ownership

- Draw boundaries along **bounded contexts** (DDD). The same word meaning different things ("order" in sales vs fulfilment) signals a boundary.
- **One owner per piece of data.** Others read it through APIs or events, never through the owner's database. Shared databases couple deploys and schemas.
- Aim for high cohesion inside and low coupling across. If two services must always change together, merge them.
- Use an **anti-corruption layer** in front of legacy systems, so their model doesn't leak into yours.

## 3. API design

- **Contract first**: OpenAPI 3.1 or 3.2 for REST, AsyncAPI 3 for events, `.proto` for gRPC. Review contracts before code and generate clients from them.
- **Style**: REST for public and resource-oriented APIs, gRPC for internal low-latency calls, GraphQL behind a BFF when clients need flexible shapes (with depth and cost limits).
- **Versioning**: additive changes are non-breaking. For breaking changes, use a new version (`/v2` or a media type) with a deprecation window and a `Sunset` header.
- **Errors**: RFC 9457 Problem Details (`type`, `title`, `status`, `detail`, `instance`), with no stack traces or internal ids in responses.
- **Idempotency**: an `Idempotency-Key` header for POSTs with side effects, keys stored with the result for 24 h or more.
- **Pagination**: cursor-based for large or changing sets, with a max page size.
- **Validation**: at the edge (schema) and in the domain (invariants), and reject unknown fields on write.
- **Rate limits** per client, returning 429 with `Retry-After`.
- **Authorisation** checked per request on object level (BOLA is the top OWASP API risk), not just "is logged in".

## 4. Integration and events

- **Sync** (HTTP/gRPC) when the caller needs the answer now. Keep hot-path chains to 3 hops or fewer.
- **Async** (queue/event) when the caller doesn't need to wait, when work can be retried, or when many consumers care.
- **Event design**: past-tense facts (`OrderPlaced`), versioned schema (schema registry), an id, a timestamp, a correlation id, and the producer. Prefer "fat enough" events so consumers don't call back immediately.
- **Delivery**: assume at-least-once. Consumers are idempotent (dedupe on event id), with a DLQ plus alerting and a replay procedure.
- **Ordering**: only where needed, partitioned by aggregate id.

## 5. Consistency patterns

- **Transactional outbox**: write state and the event in one DB transaction, and a relay publishes it. This prevents the "saved but event lost" class of bug. Debezium CDC or a polling publisher both work.
- **Saga** (orchestrated or choreographed) for multi-service workflows, with compensating actions. Orchestration is easier to reason about and observe.
- **CQRS** only when read and write models differ significantly in shape or scale. It adds eventual consistency the UI must handle.
- **Optimistic locking** (version column) for concurrent updates, and pessimistic locks only for short critical sections.

## 6. Resilience

Set these per dependency in the LLD:
- **Timeout**: always set. Use connect and read timeouts tuned to the dependency's p99 plus a margin, and keep the total under the caller's deadline (propagate deadlines).
- **Retry**: only idempotent operations, using exponential backoff with jitter and a max of 2–3 attempts. Never retry on 4xx except 429.
- **Circuit breaker**: open after an error-rate threshold, half-open probing.
- **Bulkhead**: separate pools per dependency so one slow dependency can't exhaust all threads.
- **Fallback**: cached or stale data, a degraded feature, or a queued request, along with what the user sees.
- **Backpressure and load shedding**: bounded queues, and reject early (503) rather than collapse.

## 7. Code structure

Hexagonal (ports and adapters) works well for services:

```
service/
  domain/         entities, value objects, domain services, domain events (no framework imports)
  application/    use cases; ports (interfaces) for persistence, messaging, external APIs
  adapters/
    in/web/       controllers, request/response DTOs, validation, error mapping
    in/messaging/ consumers
    out/persistence/ repositories (JPA/JDBC), migrations
    out/clients/  HTTP/gRPC clients with resilience config
  config/         wiring, properties, security config
```

Rules: domain depends on nothing, application depends on domain, adapters depend
inward. Enforce them in tests (ArchUnit for Java, import-linter for Python,
dependency-cruiser for TS).

## 8. Stack notes

**Java 21 + Spring Boot 3.x**: virtual threads for I/O-heavy services
(`spring.threads.virtual.enabled=true`), Spring Security resource server for JWT,
Resilience4j for resilience, Spring Modulith for modular monolith boundaries,
Flyway/Liquibase for migrations, Testcontainers for integration tests,
Micrometer + OpenTelemetry for observability, springdoc for OpenAPI, and
GraalVM native only when startup time matters (functions, scale-to-zero).
Spring AI or LangChain4j for agent runtimes.

**Python (FastAPI)**: Pydantic v2 models as contracts, async SQLAlchemy 2 or
asyncpg, Alembic migrations, `tenacity` for retries, OpenTelemetry
auto-instrumentation, uv for dependency management, Ruff + mypy in CI, and pytest
+ Testcontainers. A good fit for ML-adjacent and agent services.

**Node/TypeScript**: Fastify or NestJS, zod for validation, Prisma or Drizzle,
and strict TS settings. A good fit for BFFs and real-time edge services.

## 9. LLD checklist (backend)

- [ ] Style ADR and module or service boundaries
- [ ] Contracts per interface (links to OpenAPI/AsyncAPI/proto) with version policy
- [ ] Error model, idempotency, pagination, rate limits
- [ ] AuthN/AuthZ per endpoint (roles/scopes, object-level checks)
- [ ] Data model: tables, keys, indexes, constraints, migrations, retention, PII columns flagged
- [ ] Consistency approach (outbox, saga, locking)
- [ ] Resilience settings per dependency (timeout, retry, breaker, fallback)
- [ ] Package layout and enforced dependency rules
- [ ] Observability: metrics, spans, log fields, SLOs
- [ ] Tests: unit, slice, integration (Testcontainers), contract (Pact or schema), load
