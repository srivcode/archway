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
- **MCP transport**: stdio for local servers, Streamable HTTP for remote ones. Keep an allowlist of servers and pin their versions.
- **MCP authorization (remote servers).** The MCP authorization spec makes these MUSTs, so the design should show each one:
  - OAuth 2.1, with the server publishing Protected Resource Metadata (RFC 9728) so clients find its authorization server
  - clients send the `resource` parameter (RFC 8707) so every token is bound to one MCP server
  - the server validates the token's audience and rejects tokens issued for anything else
  - **no token passthrough**: the server never forwards the client's token to upstream APIs. It uses its own
    credentials (or a token exchange, RFC 8693) for downstream calls
- **Per-tool scopes.** Map each tool to the narrowest OAuth scope or credential it needs, so a read-only session
  can't call a write tool.
- **Tool descriptions are prompt input.** Review them like code, and detect "rug pulls": pin a hash of each server's
  tool list and descriptions, and alert or block when it changes between sessions.
- **Sandbox local servers.** A stdio server runs with the user's rights: run it in a container or sandbox with no
  network or filesystem access beyond what its tools need.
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

Use these categories in the model's `threats`: OWASP Top 10 for LLM Applications 2025 (`LLM01`–`LLM10`), the
OWASP Top 10 for Agentic Applications (`ASI01`–`ASI10`, December 2025), or `AGENT-<name>` for anything neither
list covers. Prefer the OWASP ids, so findings line up with other tools and audits; the validator accepts all three.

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
| ASI01 | Agent goal hijack (injected content redirects the agent's objective) | Untrusted-content separation, goal and plan checks, approval for out-of-scope actions |
| ASI02 | Tool misuse and exploitation (legitimate tools used for unintended goals) | Policy checks in the tool, per-tool scopes, anomaly detection, approval thresholds |
| ASI03 | Identity and privilege abuse (confused deputy, inherited or over-broad credentials) | Agent identity, on-behalf-of tokens, per-call authorisation, short-lived scoped creds |
| ASI04 | Agentic supply chain (models, MCP servers, tools, prompts, other agents) | Allowlists, pinned versions and tool-list hashes, provenance, review |
| ASI05 | Unexpected code execution (generated code, shell, eval) | Sandboxed execution, no network by default, resource limits, no secrets in the sandbox |
| ASI06 | Memory and context poisoning (malicious content stored and replayed) | Memory write policy, provenance, TTL, user review, tenant isolation |
| ASI07 | Insecure inter-agent communication | Authenticated channels, signed and schema-validated messages, no transitive authority |
| ASI08 | Cascading failures (one agent's error spreads through a chain) | Validation between agents, circuit breakers, global budget |
| ASI09 | Human-agent trust exploitation (persuasive or misleading output gets approved) | Show evidence and effects at approval time, approval fatigue limits, second reviewer for high impact |
| ASI10 | Rogue agents (acting outside intended behaviour, looping, escalating) | Step and time limits, behaviour monitoring, kill switch, signed audit trail |

The older `AGENT-*` names map like this (still accepted): `AGENT-tool-misuse` → ASI02,
`AGENT-confused-deputy` → ASI03, `AGENT-memory-poisoning` → ASI06, `AGENT-cascading-failure` → ASI08,
`AGENT-rogue-loop` → ASI10. `AGENT-repudiation` has no ASI equivalent: keep it, with signed audit events that
record agent id, model version, prompt version and trace id.

## 9a. Identity, data handling and evaluation

- **Agent identity.** Give each agent its own workload identity, and record it on the component: `identity`
  (the service principal or workload id), `acts_on_behalf_of` (`user`, `service` or `none`) and `scopes`. When it
  acts for a user, use token exchange (RFC 8693) so downstream services see both the user and the agent.
- **LLM data residency and retention.** For every `llm` component, state the provider region, whether prompts and
  outputs are retained or used for training, and the zero-retention or enterprise terms relied on. Put this in
  `security_notes` and in an ADR when it constrains the provider choice.
- **Tenancy.** Say how tenants are isolated in prompts, retrieval indexes, memory, caches and logs.
- **SLOs and evals.** Give agentic flows SLOs (latency, task success rate, cost per task) and name the eval suites
  that gate releases (offline regression set, red-team set for injection, online sampling).
- **Model risk.** Record which decisions the model makes on its own, the harm if it is wrong, and the control
  that bounds that harm. Regulated uses (credit, hiring, health) need a compliance mapping (`compliance` in the model).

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
- [ ] Threats from section 9 (OWASP LLM and ASI ids), each with controls and tests
- [ ] Agent identity, on-behalf-of model and scopes (section 9a)
- [ ] LLM provider region, retention and training terms
- [ ] Remote MCP servers: RFC 9728 metadata, RFC 8707 resource binding, audience validation, no token passthrough
