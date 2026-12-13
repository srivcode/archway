# Designing a paved path (golden path)

A paved path is the supported, opinionated route for building a certain kind of
thing (a Spring Boot service, an agent with MCP tools, a React app, a data
pipeline), so that doing it the right way is also the easiest way. Teams may
leave the path, but then they own what the path would have given them.

## Contents
1. What a paved path contains
2. Design steps
3. Template repository layout
4. Guardrails: enforced vs recommended
5. Scorecard
6. Catalogue of common paths
7. Deliverables

## 1. What a paved path contains

| Element | Example |
|---|---|
| Scope statement | "Synchronous JVM microservice exposing REST, owning one Postgres DB, deployed on ECS Fargate" |
| Reference architecture | An architecture model (`model.yaml`) of the path's standard shape, validated by this skill |
| Template repo / scaffolder | Backstage software template, cookiecutter, Spring Initializr customisation, or `gh repo create --template` |
| Platform building blocks | Versioned IaC modules, base images, reusable CI workflows, Helm charts, MCP server template |
| Secure defaults | Auth wired in, secrets from the secret manager, TLS, logging without PII, security headers, SAST/SCA in the pipeline |
| Operational defaults | OpenTelemetry, health endpoints, dashboards and SLO templates, runbook template, alert rules |
| Docs | Quick start (< 30 min to first deploy), how-tos, ADRs explaining the choices, an FAQ |
| Escape hatches | How to deviate, what you then own, and how to request a path change |
| Scorecard | Automated checks showing whether a service is still on the path |
| Ownership | The platform team owns the path, with a support channel, version policy and deprecation policy |

## 2. Design steps

1. **Pick the target**: the most common kind of thing teams build, the most painful setup, or the riskiest place for inconsistency.
2. **Interview 3–5 teams**: what do they build, what slows them down, what breaks in production?
3. **Write the reference architecture** with this skill's normal HLA → LLD flow, at the level of "every service on this path looks like this". Use `meta.mode: paved-path`.
4. **Separate decisions**: fixed by the path (language version, auth, observability, pipeline), defaulted but overridable (database engine, sizing), and left to the team (domain design).
5. **Build the template** (section 3) and the reusable pieces it references. Keep logic in versioned modules, not copied into every repo, so fixes propagate.
6. **Define guardrails and the scorecard** (sections 4–5).
7. **Pilot** with one or two teams, measure time to first prod deploy, then iterate.
8. **Plan the lifecycle**: versioning, upgrades (automated PRs to adopters), and deprecation.

## 3. Template repository layout (example: Java service path)

```
service-template/
├── README.md                     quick start, links to path docs
├── catalog-info.yaml             Backstage entity: owner, system, lifecycle, links
├── docs/
│   ├── architecture/model.yaml   this service's architecture model (starts from the path's)
│   ├── adr/0001-record-architecture-decisions.md
│   └── runbook.md
├── api/openapi.yaml              contract-first API
├── src/main/java/.../            hexagonal layout: domain/ application/ adapters/ config/
├── src/test/java/.../            unit, slice, ArchUnit rules, Testcontainers ITs
├── db/migration/                 Flyway migrations
├── Dockerfile                    distroless, non-root, read-only FS
├── deploy/
│   ├── terraform/main.tf         calls versioned platform modules only
│   └── env/{dev,staging,prod}.tfvars
├── .github/
│   ├── workflows/ci.yml          `uses: org/platform-workflows/.github/workflows/java-service.yml@v3`
│   ├── CODEOWNERS
│   └── dependabot.yml / renovate.json
├── observability/
│   ├── dashboards/service.json
│   └── alerts/slo-burn.yaml
└── .pre-commit-config.yaml       format, lint, secret scan
```

For an **agent path**, add: `prompts/` (versioned system prompts),
`tools/` (MCP server with typed tool schemas and side-effect declarations),
`evals/golden/` and `evals/redteam/` with thresholds, gateway config
(models, budgets, redaction), and a kill-switch flag.

For a **frontend path**: the design system dependency, the BFF package, CSP and
security header config, performance budgets in CI, axe tests, and RUM setup.

## 4. Guardrails: enforced vs recommended

| Enforced (pipeline or policy fails) | Recommended (scorecard nudges) |
|---|---|
| Secret scan, SCA critical/high, SAST high | Test coverage thresholds |
| Signed images, SBOM present | Latest minor framework version |
| No public data stores, encryption on, region allowlist | Dashboards customised beyond the default |
| Owner tag and catalog entry present | ADRs for deviations |
| Agent: irreversible tools need approval; eval gate passes | Load test in the last 90 days |

Enforce as little as possible and as much as necessary. Each enforced rule needs
a clear error message that says how to fix it.

## 5. Scorecard

Score each service automatically (Backstage Tech Insights, OpsLevel, Cortex, or
a script over the repo and cloud APIs):

| Category | Checks |
|---|---|
| Ownership | catalog entry, owner team, on-call rotation |
| Security | scans enabled, no open criticals, secrets in the manager, deps updated < 30 days |
| Reliability | SLOs defined, alerts link to runbooks, DR tier declared and drilled |
| Delivery | uses the path pipeline version ≥ N-1, deploy frequency, change failure rate |
| Docs | README quick start, architecture model validates, ADRs present |
| Agentic | eval suites present, budgets configured, kill switch, tool side effects declared |

Levels: Bronze (minimum to go live), Silver (expected for production),
Gold (exemplary). Show the score on the service's catalog page.

## 6. Catalogue of common paths

- REST/gRPC microservice (Java/Spring Boot, Python/FastAPI, Node)
- Event consumer/producer service (Kafka/SQS, with outbox)
- Agent service (runtime + MCP tools + gateway + evals)
- MCP server (tool/resource server with OAuth and audit)
- RAG pipeline (ingest → index → retrieval API)
- Web app (SSR/SPA + BFF)
- Scheduled/batch job and data pipeline
- Serverless function

## 7. Deliverables for `paved-path` mode

1. The reference architecture document and `model.yaml` (validated at LLD level)
2. The template tree with the key files written out: README quick start, CI workflow, Dockerfile, IaC entry point, ArchUnit or lint rules, observability defaults, catalog entry, and, for agents, the prompt, tool and eval skeletons
3. Guardrail list (enforced vs recommended), with the policy or check that implements each
4. Scorecard definition
5. Adoption plan: pilot teams, success metrics (time to first deploy, % services on path), upgrade and deprecation policy
