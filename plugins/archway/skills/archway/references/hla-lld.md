# HLA → LLD: what each level must contain

## Contents
1. The levels at a glance
2. HLA checklist
3. LLD checklist
4. Design document outline
5. ADR guidance
6. Review rubric (also used in `review` mode)

## 1. The levels at a glance

| | HLA (high-level architecture) | LLD (low-level design) |
|---|---|---|
| Audience | Architects, leads, security, product, management | Engineers who build it, reviewers, testers |
| Answers | What are the parts, who owns them, how do they talk, where are the trust boundaries, why this shape? | How does each part work inside: contracts, data, sequences, failure handling, code layout? |
| C4 level | L1 context + L2 containers | L3 components (+ L4 code only for tricky parts) |
| Decisions | Architecture style, hosting, data ownership, integration style, build vs buy | Libraries, schemas, retry policies, module boundaries, config |
| Threat model | STRIDE per zone-crossing flow, plus agentic threats | Concrete controls per threat, mapped to code or config, with tests |
| Typical size | 6–15 containers, 3–8 ADRs | Per container: 3–12 components, contracts, 2–5 sequences |

The LLD refines the HLA and must not contradict it. If the LLD reveals that the
HLA is wrong, update the HLA model and its ADR first, then continue.

## 2. HLA checklist

- [ ] Problem, goals, non-goals, constraints and assumptions written down
- [ ] Ranked, measurable quality attributes (top 3 marked)
- [ ] Actors and external systems (context view)
- [ ] Containers with layer, kind, tech, zone, owner, responsibility
- [ ] Trust zones defined, and every zone-crossing flow has auth and encryption
- [ ] Data classification on flows and stores, and where PII lives
- [ ] Integration style per flow (sync vs async) with the reason
- [ ] Deployment topology: environments, regions/AZs, RTO/RPO
- [ ] Architecture style ADR (monolith, modular monolith, microservices, serverless, event-driven)
- [ ] Build vs buy for the major capabilities
- [ ] Threat model at boundary level, plus LLM/agent threats for agentic parts
- [ ] Cost envelope at launch and at 10x
- [ ] Key risks and open questions with owners

## 3. LLD checklist (per container)

- [ ] Components (C4 L3) with single responsibilities
- [ ] Interfaces: endpoints and events with request/response shapes, versioning, error model, idempotency, pagination, rate limits
- [ ] Data model: entities, keys, indexes, ownership, migrations strategy, retention, encryption, PII fields
- [ ] Sequences: happy path plus the most likely and the most damaging failure path
- [ ] Resilience: timeouts per dependency, retry policy (only for idempotent operations), circuit breaker, bulkhead, fallback or degradation, backpressure
- [ ] Concurrency and consistency: transactions, locking, outbox/saga where state spans services
- [ ] Security controls: authn/z per endpoint, input validation, output encoding, secrets, audit events
- [ ] Observability: structured log fields, RED/USE metrics, trace spans, SLOs and alerts, dashboards
- [ ] Config: what is configurable, where it lives, and feature flags
- [ ] Code layout: modules and packages, dependency rules (for example, domain does not depend on adapters)
- [ ] Test strategy for this container, mapped to QAs and threats
- [ ] Operational notes: scaling triggers, runbook entries, known limits

## 4. Design document outline

`render.py` generates sections marked (gen) from the model. Write the rest as
prose around them. Link the live map (`architecture.html`) near the top, since most
readers will explore the map before they read the document.

1. Summary: one paragraph on what we build and why, plus the 3 decisions that matter most
2. Context (gen) and scope
3. Quality attributes (gen) with a short trade-off narrative
4. Architecture overview: context and container views (gen), plus a walk-through of the main flow in prose
5. Layer views (gen) with design notes per layer
6. Component designs (gen views + prose per container)
7. Interfaces and data (gen tables + contract links)
8. Security: trust zones, threat model (gen), key controls in prose
9. Deployment and operations (gen + prose): environments, scaling, DR, SLOs
10. Decisions (gen ADRs)
11. SDLC and delivery plan (gen + phased roadmap)
12. Traceability (gen)
13. Risks, open questions, and the follow-up decisions they need
14. Appendix: glossary, validation result (gen), waivers (gen)

## 5. ADR guidance

Write an ADR when a decision is expensive to reverse, surprising to a newcomer,
or trades one QA against another. Format: context → options (at least 2, and
"do nothing" counts) → decision → consequences (good and bad) → drivers (QA
ids) → what would make us revisit. Keep each to under a page. Superseded ADRs
stay in the record, marked `superseded`, so readers can see how thinking changed.

## 6. Review rubric

Use this to self-check and as the structure for `review` mode findings. Severity:
**Blocker** (unsafe or will not meet a top QA), **Major** (significant risk or
cost), **Minor** (clarity, consistency), **Nit**.

| Area | Questions |
|---|---|
| Fit | Does the design meet the top 3 QAs? Is anything over-engineered for the team size and scale? |
| Boundaries | Are responsibilities cohesive? Is data owned by exactly one component? Any shared databases between services? |
| Coupling | Are there chatty synchronous chains (> 3 hops on the hot path)? Distributed monolith smells? |
| Failure | What happens when each dependency is slow or down? Are retries safe (idempotent)? Any single points of failure? |
| Security | Does every boundary have authn/z? Least privilege? Secrets handling? Can an agent take irreversible action alone? |
| Data | Is PII minimised and classified? Are retention, residency, backup and restore tested? |
| Operability | Can on-call tell what's broken from dashboards? Are there runbooks, SLOs and alerts with owners? |
| Evolvability | Can parts be replaced? Are contracts versioned? Is there an escape hatch from vendors? |
| Cost | Are cost drivers known at 1x and 10x? Any unbounded costs (LLM tokens, egress, logs)? |
| Delivery | Is there a walking skeleton? Are the riskiest assumptions tested first? |
