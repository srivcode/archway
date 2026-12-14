# Changelog

## 1.1.1 — 2026-12-14
Security and quality release, from an internal review of 1.1.0 (security, correctness and product reviews).

**Security**
- Renderer: `meta.level` is restricted to `hla`/`lld` and escaped, closing a stored XSS in the gate chip; flow ids are escaped in Mermaid output
- Page hardening: Content-Security-Policy with hashes of the inline scripts and exact CDN URLs only, Mermaid loaded as a pinned UMD build with SRI, `no-referrer`
- `render.py --public` writes a shareable map without threats, findings, evidence links, auth/encryption details, identities or the source location
- Discovery never leaks credentials: endpoint descriptions keep only scheme, host and port; passwords containing `/`, JDBC `user/pass@`, secret-looking keys and git remote tokens (any scheme) are removed; a final redaction pass covers every string written; the local absolute path is no longer recorded
- Discovery resists hostile repos: linear-time Terraform and XML parsing, bounded URL matching, YAML alias limits ("billion laughs"), deep-nesting and FIFO protection, a capped file cache and a 512 MB read budget
- `serve.py`: Host-header check against DNS rebinding, at most 32 live-reload clients, serves only the rendered files (no directory listing)
- `validate_model.py --repo`: evidence that resolves outside the repo through a symlink counts as drift
- Viewer: ids such as `constructor` or `__proto__` and parent cycles can no longer blank the map
- Release pipeline: manual `workflow_dispatch` on `main` only, hash-locked test dependencies, reproducible `archway.skill`, `SHA256SUMS`, build provenance attestation, least-privilege jobs

**Validator**
- Model is normalised first: malformed sections, list-valued references and unknown enum values are errors instead of crashes or silently skipped rules; lone strings in list fields are accepted
- Threat categories accept OWASP Agentic `ASI01`–`ASI10`; waivers need `owner` and may `expire`
- Irreversible `mcp-server` components need `human_approval: true` too; evidence drift is checked on flows
- `--drift-only` for as-is maps in CI; new `transitions` and `compliance` sections

**Repo explorer**
- Merges a service across compose files and follows `extends`; finds `service:port` addresses in env and config and labels gRPC from `.proto` services
- Parses dependency sections (package.json, PEP 621/Poetry, requirements, csproj) instead of matching raw text; ignores commented-out endpoints; localhost endpoints are low confidence
- Skips example, test and docs modules; UI packages need real app signals; infrastructure images never claim a code module; .NET project names from `AssemblyName`
- Kubernetes `List` objects and LoadBalancer/NodePort Services; Terraform filtered before the 60-resource cap with unique ids; actor/zone ids reserved; new MCP SDK package names
- Notes uncommitted changes in local scans; timing excludes the clone

**Live map**
- Accessibility: keyboard-focusable flows, panning to the focused node, ARIA roles and pressed/selected states, labelled controls, live regions, contrast fixes in both themes, reduced motion opens journeys paused
- Phones: compact toolbar, details panel closed by default
- Large maps (over 90 boxes or 150 links) switch motion off and use the fast layout; empty models and empty filters explain themselves; no more "null" text in panels

**Docs**
- Agent playbook: OWASP Agentic Top 10 mapping, MCP authorization MUSTs (RFC 9728, RFC 8707, audience validation, no token passthrough), per-tool scopes, rug-pull detection, sandboxed local servers, agent identity, LLM residency/retention, tenancy, SLOs and evals
- SKILL.md: audience check before publishing an as-is map, `--drift-only` in CI, fully offline pages need `--elk` and `--mermaid`, monorepo scoping, unattended-run HLA checkpoint
- Living-architecture CI snippet rewritten (pinned, full history, no `|| true`, injection-safe)
- Microsoft Foundry naming, OpenAPI 3.1/3.2, ASVS 5.0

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
