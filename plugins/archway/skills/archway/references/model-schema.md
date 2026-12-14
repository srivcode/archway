# Architecture model schema

One YAML file holds the whole architecture. Fields marked (HLA) are required
from the HLA gate onward. Fields marked (LLD) become required at the LLD gate.
See `assets/example-model.yaml` for a complete worked example (an agentic
customer-support platform).

Ids are short and stable (`api-gw`, `orders-svc`, `F-03`, `T-07`, `ADR-002`).
Every reference must point at an existing id, and the validator checks this.

```yaml
meta:
  name: Order Platform                # (HLA)
  version: 0.3.0
  mode: greenfield                    # greenfield | as-is | delta | paved-path | review
  level: hla                          # hla | lld
  status: draft                       # draft | review | approved
  owners: [platform-team]
  date: 2026-12-14

context:
  problem: "..."                      # (HLA)
  goals: ["..."]                      # (HLA)
  non_goals: ["..."]
  constraints: ["AWS eu-west-1 only (data residency)"]
  assumptions: ["Peak 500 RPS, 3x growth in 12 months"]

requirements:                         # functional, optional but feeds traceability
  - id: FR-1
    text: Customers can place an order
    priority: must                    # must | should | could

quality_attributes:                   # (HLA) at least one
  - id: QA-1
    attribute: performance            # performance | availability | security | scalability | cost | maintainability | accessibility | privacy | observability | resilience
    target: "p95 < 300 ms at 500 RPS"
    measure: "k6 load test in CI + prod RUM/APM"
    rank: 1                           # top 3 drive trade-offs

actors:
  - id: customer
    name: Customer
    type: person                      # person | external-system
    zone: internet

zones:                                # trust boundaries (HLA)
  - id: internet
    name: Public internet
    trust: 0                          # 0 untrusted … 3 most trusted
  - id: app
    name: Private app subnets
    trust: 2

components:
  - id: orders-svc                    # (HLA)
    name: Orders Service
    layer: backend                    # agent | cloud | backend | frontend | data | platform
    kind: service                     # see kinds below
    tech: "Java 21, Spring Boot 3.3"
    zone: app
    owner: orders-team
    responsibility: "Order lifecycle, pricing snapshot, outbox events"
    status: new                       # new | existing | changed | removed | unverified
    parent: null                      # set for LLD components nested in a container
    external: false                   # true = outside the system boundary (shown in the context view; kinds external and llm are always outside)
    data_classification: confidential # public | internal | confidential | restricted
    evidence: ["services/orders/pom.xml", "services/orders/src/main/java/.../OrderController.java"]   # required in as-is mode
    interfaces:                       # (LLD) for service, agent, tool, gateway, function
      - name: "POST /v1/orders"
        style: rest                   # rest | grpc | graphql | event | mcp-tool | ui-route | sql
        contract: "openapi/orders.yaml"
    # agent-only fields (kind: agent):
    autonomy: supervised              # assistive | supervised | autonomous
    tools: [refund-tool]              # component ids of kind tool
    model: "claude-sonnet-x via model-gateway"
    identity: "spiffe://prod/support-agent"   # the agent's own workload identity
    acts_on_behalf_of: user           # user | service | none (user: token exchange, RFC 8693)
    scopes: ["orders:read", "refunds:propose"]
    slo: "task success ≥ 92% on eval set; p95 first token < 1.5 s; ≤ €0.04 per task"
    # llm-only fields (kind: llm): where data goes and what the provider keeps
    region: eu-central-1
    retention: "zero data retention; not used for training (enterprise terms)"
    # any component in a multi-tenant system:
    tenancy: "row-level tenant_id + per-tenant index namespace"
    # datastore-only fields:
    encryption_at_rest: "KMS CMK"
    backup: "PITR 7d, daily snapshot 35d"
    # tool-only fields (kind: tool):
    side_effects: irreversible        # none | reversible | irreversible
    human_approval: true              # required true when irreversible

flows:
  - id: F-01                          # (HLA)
    from: customer
    to: web-app
    protocol: HTTPS                   # HTTPS | gRPC | AMQP | Kafka | SQL | MCP | WebSocket | …
    sync: true
    auth: "OIDC (Auth Code + PKCE)"   # required when zones differ; "none" only with a waiver
    encryption: "TLS 1.3"             # required when zones differ or data >= confidential
    data_classification: confidential
    description: "Browse and checkout"

threats:
  - id: T-01                          # (HLA)
    target: F-01                      # component or flow id
    category: S                       # STRIDE letter S T R I D E, LLM01..LLM10, ASI01..ASI10, or AGENT-<name>
    description: "Session token theft via XSS"
    likelihood: medium                # low | medium | high
    impact: high
    controls: ["Tokens only in httpOnly SameSite cookies via BFF", "Strict CSP + Trusted Types"]
    residual: low                     # low | medium | high
    owner: web-team                   # required when residual is high
    tests: [TEST-05]

decisions:                            # ADRs
  - id: ADR-001
    title: "Modular monolith first, extract services later"
    status: accepted                  # proposed | accepted | superseded | rejected
    context: "..."
    options: ["Microservices", "Modular monolith"]
    decision: "..."
    consequences: ["..."]
    drivers: [QA-2, QA-4]             # quality attributes it serves
    affects: [orders-svc]

tests:                                # how QAs and threats are verified
  - id: TEST-01
    type: load                        # unit | contract | integration | e2e | load | chaos | security-sast | security-dast | pentest | eval | accessibility | dr-drill
    description: "k6 500 RPS 15 min, assert p95 < 300 ms"
    verifies: [QA-1]
    stage: ci-nightly

deployment:
  environments: [dev, staging, prod]
  regions: [eu-west-1]
  topology: "Multi-AZ (3), single region; warm standby in eu-central-1 for RTO 4h"

sequences:                            # (LLD) Mermaid sequence diagrams for critical flows
  - id: SEQ-01
    title: Place order (happy path + payment timeout)
    mermaid: |
      sequenceDiagram
        participant C as Customer
        ...

scenarios:                            # journeys the live map plays step by step (optional;
  - id: J-1                           # without them the viewer auto-traces from each actor)
    title: "Customer places an order"
    steps:
      - {flow: F-01, note: "Customer opens the shop"}
      - {flow: F-03, note: "Order submitted with an idempotency key"}

transitions:                          # delta mode: how to get from the baseline to this model safely
  - id: TR-1
    title: "Strangle the legacy refunds endpoint"
    steps: ["Route 5% of refunds through refund-tool behind a flag", "Compare outcomes for 2 weeks", "Cut over, keep legacy read-only 30 days"]
    rollback: "Flag off; legacy path untouched until cut-over"
    affects: [refund-tool, legacy-refunds]

compliance:                           # optional: map regulations or frameworks to the controls that satisfy them
  - framework: GDPR
    requirement: "Art. 32 security of processing"
    controls: ["T-03 controls", "encryption_at_rest on orders-db"]
    evidence: ["ADR-004", "TEST-07"]

sdlc:                                 # see references/sdlc.md
  branching: trunk-based, short-lived branches, PR + 1 review
  pipeline: [build, unit, sast, sca, secrets, container-scan, contract, deploy-staging, dast, e2e, deploy-prod-canary]
  release: "canary 5% → 25% → 100%, auto-rollback on SLO burn"

waivers:                              # accepted validator warnings: rule, target, reason and owner are required
  - rule: flow-auth
    target: F-09
    reason: "Health-check endpoint, no data, network-restricted to ALB"
    owner: platform-team
    expires: 2027-06-30               # optional; an expired waiver stops applying and is reported
```

## Component kinds

`ui`, `bff`, `gateway`, `service`, `function`, `agent`, `llm`, `tool`,
`mcp-server`, `vector-store`, `datastore`, `cache`, `queue`, `stream`,
`object-store`, `idp`, `secret-store`, `observability`, `cdn`, `waf`,
`network`, `ci-cd`, `external`.

## Validator rules (summary)

| Rule | Level | Severity |
|---|---|---|
| unique-ids, dangling-ref | all | ERROR |
| component-required-fields (layer, kind, zone, owner, responsibility) | hla | ERROR |
| qa-measurable (target + measure) | hla | ERROR |
| flow-auth: a zone-crossing flow needs auth ≠ none | hla | ERROR (waivable) |
| flow-encryption: zone-crossing or ≥ confidential needs encryption | hla | ERROR (waivable) |
| agent-threats: every agent/llm/tool/mcp-server needs an LLM, ASI or AGENT threat | hla | ERROR |
| irreversible-tool-approval: an irreversible tool or mcp-server needs `human_approval: true` | hla | ERROR |
| unknown-value: enums (kind, layer, status, mode, level, ratings, classification) and threat categories must be known values | all | ERROR |
| malformed: sections are lists of mappings; references are single ids | all | ERROR |
| waiver-incomplete / waiver-expired | all | ERROR / WARN |
| agent-autonomy: an agent declares autonomy and tools | hla | WARN |
| high-residual-owner: residual high needs owner | hla | ERROR |
| zone-crossing-threat: each zone-crossing flow is the target of ≥1 threat (directly or via an endpoint) | hla | WARN |
| datastore-protection: encryption_at_rest + backup | lld | WARN |
| evidence: as-is mode needs evidence on every component | all | ERROR |
| top-qa-traced: rank 1–3 QAs appear in an ADR's drivers and a test's verifies | lld | WARN |
| lld-interfaces: service/agent/tool/gateway/function/bff/mcp-server need interfaces | lld | WARN |
| lld-sequences: at least one sequence | lld | WARN |
| threat-controls: every threat has ≥1 control | hla | WARN |
| scenario steps reference existing flows | all | ERROR |
| evidence-drift: cited evidence paths (components and flows) must exist inside the repo (only with `--repo PATH`; `--drift-only` runs just this check) | all | ERROR |

Waivers silence WARNs and waivable ERRORs for the named target, and they are
listed in the rendered document so reviewers see them.
