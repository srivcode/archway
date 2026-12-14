# Changelog

## 1.1.0 — 2026-12-14
- **Repo explorer** (`discover.py`): map any local folder or GitHub repo into an as-is model in seconds
  - Reads build manifests, docker-compose (Traefik labels, `env_file`, Dockerfile hints), Kubernetes, Terraform (with encryption/backup per resource), CI, OpenAPI/AsyncAPI/proto, config and source
  - Detects REST routes, Feign/`lb://`/URL targets, JDBC, Kafka/RabbitMQ listeners and producers, LLM SDKs, agent frameworks, MCP servers and tools, SaaS and AWS SDKs
  - LLD packages per service with in-process dependencies from imports
  - Every element carries file#line evidence and a confidence level; `discovery-report.md` gives a review checklist
  - Read-only and safe on untrusted repos: nothing executed, symlinks skipped, README prose never copied
- Live map: evidence links to the exact line on GitHub/GitLab, flow confidence, dotted inferred flows, "as-is map · N to verify" header
- Validator: as-is mode treats missing QAs as warnings; "unknown"/"TODO"/"not configured" auth or encryption count as missing
- Examples: Spring PetClinic Microservices and Full Stack FastAPI Template, discovered from GitHub

## 1.0.0 — 2026-12-14
First public release.

- Skill workflow: greenfield, as-is, delta, paved-path and review modes, HLA → LLD with gates
- Layer playbooks: agent/LLM, cloud, backend, frontend. Security, SDLC and paved-path references
- `validate_model.py`: ids and references, required fields, measurable QAs, auth and encryption on zone-crossing flows, agentic threat coverage, human approval for irreversible tools, risk ownership, traceability, scenarios, evidence and drift (`--repo`)
- `render.py`: interactive live map (animated flows, HLA ⇄ LLD drill-down, journeys, failure simulation, overlays, before/delta/after, minimap, search, deep links, SVG export, dark mode) plus the design document as HTML and Markdown
- `serve.py`: live-reload editing that keeps view state
- Claude Code plugin marketplace, `.skill` release package, GitHub Pages demo
