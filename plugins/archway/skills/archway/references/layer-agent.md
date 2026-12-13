# Agent / LLM layer

## Contents
1. Start simple: pick the least agentic pattern that works
2. Building blocks
3. Tools and MCP
4. Memory, context and RAG
5. Autonomy, guardrails and human-in-the-loop
6. Model gateway, cost and latency
7. Evals and observability
8. Multi-agent systems
9. Agentic threat catalogue
10. LLD checklist for agentic components

## 1. Start simple

Each step up this ladder adds cost, latency and failure modes, so climb only when
an eval shows the simpler option falls short:

1. **Single LLM call** with good context (retrieval, examples)
2. **Prompt chaining**: fixed steps, with programmatic checks between them
3. **Routing**: classify, then send to a specialised prompt or model (small model for routing)
4. **Parallelisation**: sectioning (independent subtasks) or voting (same task, several samples)
5. **Orchestrator–workers**: an LLM decomposes dynamically and workers execute
6. **Evaluator–optimiser**: generate → critique → refine loop with a clear stop criterion
7. **Autonomous agent**: LLM chooses tools in a loop until done, with step, time and budget limits

Workflows (1–6) have predefined code paths and are predictable. Agents (7) decide
their own path and suit open-ended tasks where the steps can't be known ahead of
time. Record the choice in an ADR that cites the eval or QA driving it.

## 2. Building blocks

| Block | kind | Design notes |
|---|---|---|
| Agent runtime | service | Hosts loops, enforces step/time/token limits, tool policy, checkpointing for long tasks, cancellation |
| Agent | agent | System prompt (versioned in git), tools list, autonomy level, model, stop conditions |
| Tool | tool | Narrow, typed, documented for the model; declares side effects; validates its own inputs |
| MCP server | mcp-server | Groups tools/resources/prompts for a domain; auth per client; runs with least privilege |
| Model gateway | gateway | Single egress to providers: auth, quotas, budgets, redaction, caching, fallback, metering |
| LLM | llm | Provider endpoint and region, data retention terms, model version pinning |
| Vector store | vector-store | Embedding model + version, chunking strategy, metadata filters for tenancy, re-index plan |
| Memory store | datastore | Long-term facts/preferences with TTL, user-visible and deletable (GDPR) |
| Eval harness | ci-cd | Golden sets, red-team sets, graders, thresholds that gate deploys |

## 3. Tools and MCP

- **Design tools for the model.** Clear names, a one-line purpose, typed params with examples, and errors that tell the model what to do next. Fewer, well-scoped tools beat many overlapping ones.
- **Take identity from the session, never from model output.** Tenant, customer and user ids are injected by the runtime from the authenticated session. This single rule kills most confused-deputy bugs.
- **Classify side effects** as `none`, `reversible` or `irreversible`. Irreversible tools (payments, deletes, sending external email, prod deploys) need `human_approval: true`, or a redesign into propose/execute (the agent proposes and a human or deterministic service executes).
- **Use scoped credentials per tool**: read-only where possible, short-lived, from a secret store. Never give one broad service token to the whole agent.
- **Make tools idempotent** with keys, so retries and replays are safe.
- **MCP**: use stdio for local, Streamable HTTP for remote. For remote servers, use OAuth 2.1 with per-client tokens. Pin server versions and review tool descriptions (they enter the prompt, so a malicious description is an injection vector). Keep an allowlist of servers.
- **Agent-to-agent (A2A or similar)**: treat other agents as untrusted external systems, with authenticated channels, schema-validated messages, and no transitive authority.

## 4. Memory, context and RAG

- **Context budget**: system prompt + tools + retrieved context + history must fit with headroom. Summarise or compact long histories, and store the full transcript outside the context.
- **RAG pipeline**: ingest → clean → chunk (structure-aware, 300–800 tokens typical) → embed (pinned model) → index with metadata (tenant, ACL, version, source). Retrieval: hybrid (BM25 + vector) → rerank → top-k with citations.
- **Retrieval must respect permissions.** Filter by the caller's ACL at query time. Never rely on the model to withhold data it was given.
- **Freshness**: plan the re-index trigger (on publish, nightly) and how deleted documents leave the index.
- **Long-term memory**: write only what is useful later, give the user visibility and deletion, set a TTL, and don't store sensitive categories without a lawful basis.

## 5. Autonomy, guardrails and human-in-the-loop

| Autonomy | Meaning | Typical controls |
|---|---|---|
| assistive | Suggests; a human acts | Output review UI |
| supervised | Acts on reversible steps; a human approves irreversible ones | Approval queue, limits per role, audit |
| autonomous | Acts end to end within a sandbox | Hard budgets, sandboxed env, kill switch, anomaly alerts, post-hoc review sampling |

Guardrails are layered, and no single layer is trusted:
1. **Input**: authn, rate limits, size limits, injection classifiers on untrusted content (a signal, not a guarantee)
2. **Context hygiene**: mark retrieved and tool output as data, keep instructions separate, and give retrieved text no authority
3. **Policy in code**: allowlists, amount/scope limits and ownership checks run deterministically in tools and services, outside the model
4. **Output**: schema validation (structured output), PII/secret scanning, groundedness or citation checks for factual answers
5. **Runtime limits**: max steps, wall time, tokens and cost per task, with loop detection
6. **Human approval** for irreversible or high-impact actions, showing the human what will happen and why

## 6. Model gateway, cost and latency

- **Route by task**: a small fast model for classification and extraction, a frontier model for reasoning. Re-evaluate quarterly.
- **Prompt caching** for stable prefixes (system prompt, tools, documents). This lowers both cost and latency.
- **Stream tokens** to users. Measure time to first token separately from completion time.
- **Budgets** per request, conversation, tenant and day, with alerts at 80%. Unbounded consumption is an OWASP LLM risk.
- **Fallback**: a secondary model or provider, with graceful degradation ("I can't do that right now", or a handoff to a human).
- **Pin model versions**, and run the eval suite before switching.
- **Batch APIs** for offline workloads.

## 7. Evals and observability

- **Golden set** (50–500 real, anonymised cases) with graders: exact match or schema checks for structured output, model-graded rubrics for open text, human spot checks.
- **Red-team set**: injections (direct and indirect), cross-tenant access, jailbreaks, tool abuse, PII extraction. These gate deploys at 100%.
- **Gate CI** on eval thresholds and treat prompts as code: version them, review them, and run the eval in CI.
- **Online**: sample production traffic for grading. Track task success, groundedness, escalation rate, cost per task, latency, and tool error rate.
- **Tracing**: one trace per task, with spans for each model call (model, tokens, latency, cost) and each tool call (args redacted, result status). Use OpenTelemetry GenAI semantic conventions where possible.

## 8. Multi-agent systems

Use multiple agents only when the work truly divides (different tools or
permissions, parallel research, separation of duties). Costs: more tokens, harder
debugging, and error compounding. Patterns: supervisor/orchestrator with workers,
pipelines, and a debate or critic pair. Rules: each agent gets its own least-privilege
toolset, messages between agents are schema-validated, one component owns the
final decision, and a global budget covers the whole run.

## 9. Agentic threat catalogue

Use these categories in the model's `threats` (OWASP Top 10 for LLM Applications
2025 ids, plus AGENT-* for agent-specific ones):

| Id | Threat | Primary controls |
|---|---|---|
| LLM01 | Prompt injection (direct and indirect via documents, web, tool output, tool descriptions) | Untrusted-content separation, no authority from retrieved text, deterministic policy in tools, human approval, classifiers |
| LLM02 | Sensitive information disclosure | Data minimisation, redaction at the gateway, ACL-filtered retrieval, provider zero-retention terms |
| LLM03 | Supply chain (models, datasets, MCP servers, plugins) | Pinned versions, provenance, allowlists, review of tool descriptions |
| LLM04 | Data and model poisoning | Curated ingestion with review, signed sources, anomaly checks on index updates |
| LLM05 | Improper output handling | Treat output as untrusted: encode, validate against schema, never `eval` or build SQL/shell from it |
| LLM06 | Excessive agency | Minimal tools, scoped creds, identity from session, approval for irreversible actions |
| LLM07 | System prompt leakage | No secrets in prompts; assume prompts are public |
| LLM08 | Vector and embedding weaknesses | Tenant filters, access control on the index, embedding inversion awareness |
| LLM09 | Misinformation | Grounding with citations, groundedness evals, "don't know" behaviour |
| LLM10 | Unbounded consumption | Budgets, rate limits, step limits, timeouts |
| AGENT-tool-misuse | Agent uses a legitimate tool for an unintended goal | Policy checks in the tool, anomaly detection, approval thresholds |
| AGENT-confused-deputy | Agent's privileges used on behalf of the wrong principal | Identity propagation, per-call authorisation |
| AGENT-memory-poisoning | Malicious content stored in long-term memory, replayed later | Memory write policy, provenance, TTL, user review |
| AGENT-cascading-failure | One agent's error spreads through a multi-agent chain | Validation between agents, circuit breakers, global budget |
| AGENT-rogue-loop | Agent loops or escalates without progress | Step and time limits, loop detection, kill switch |
| AGENT-repudiation | Can't tell which agent or human did what | Signed audit events with agent id, model version, prompt version, trace id |

## 10. LLD checklist for agentic components

- [ ] Pattern chosen from the ladder, with the eval that justifies it
- [ ] System prompt location and versioning, plus the prompt change process
- [ ] Tool list with schema, side effects, credentials, approval need, and rate limit
- [ ] Context assembly order and token budget per section
- [ ] Retrieval design: chunking, embedding model, filters, rerank, top-k, citations
- [ ] Stop conditions: max steps, timeouts, budget; what the user sees when a limit is hit
- [ ] Human handoff path and approval UX
- [ ] Gateway config: models, routing, fallback, caching, redaction rules
- [ ] Eval suites with thresholds and where they run
- [ ] Trace and metric design, plus cost dashboards
- [ ] Threats from section 9, each with controls and tests
