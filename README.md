<div align="center">

# ArchWay

**The paved way through your architecture.**

An agent skill that designs professional-grade architectures from HLA to LLD
across agent, cloud, backend and frontend layers, with security and SDLC built in,
explores existing repositories to map what is really there,
and compiles it all into a **live, animated architecture map**.

[![CI](https://github.com/srivcode/archway/actions/workflows/ci.yml/badge.svg)](https://github.com/srivcode/archway/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)](#install)

[**Live demo**](https://srivcode.github.io/archway/) · [Install](#install) · [Usage](#usage) · [Map any repository](#map-any-repository) · [The live map](#the-live-map) · [How it works](#how-it-works)

<img src="docs/images/journey.gif" alt="A request journey playing step by step across the live architecture map" width="900">

</div>

---

## Why ArchWay

Most AI diagram tools draw boxes. ArchWay **designs the system**, then draws it from
a model that can be checked:

- **One typed model, many views.** The architecture lives in a single YAML file. A validator gates it and a compiler turns it into the live map and the design document. Nothing is drawn freehand, so the diagrams can't drift from the design.
- **HLA → LLD in gated stages.** Context and containers first, then components, contracts, data, sequences and resilience. Each stage must pass before the next.
- **Four specialist layers.** Agent/LLM (RAG, MCP tools, guardrails, evals), cloud, backend and frontend, each with patterns, decision guides and failure modes.
- **Security that blocks the design.** Trust zones, auth and encryption on every boundary-crossing flow, STRIDE plus the OWASP LLM Top 10 and agentic threats. A design that crosses a boundary unauthenticated, or lets an agent take an irreversible action without a human, **fails the gate**.
- **SDLC and traceability.** Requirement → quality attribute → ADR → component → threat → test. Also covers CI/CD security gates and a phased delivery plan.
- **Map any repository.** Point it at a folder or a GitHub URL and get an as-is map in seconds. Every box and arrow links to the file and line that prove it.
- **Living architecture.** Live-reload editing, before/after review on every PR, and a CI drift check that fails when the code moves away from the model.
- **Paved paths.** Turns a design into a reusable golden path: template repo, guardrails, scorecard and adoption plan.

## Install

### Claude Code (plugin, recommended)

```text
/plugin marketplace add srivcode/archway
/plugin install archway@srivcode
```

Or from your shell:

```bash
claude plugin marketplace add srivcode/archway
claude plugin install archway@srivcode
```

### Claude apps (claude.ai, desktop)

Download **`archway.skill`** from the [latest release](https://github.com/srivcode/archway/releases/latest)
and upload it where you manage skills in Claude.

### As a plain skill folder

Copy `plugins/archway/skills/archway/` into `~/.claude/skills/archway/` (all your projects)
or `.claude/skills/archway/` (one repo). Any agent that reads `SKILL.md` folders can use it.

### Just the tools, no AI

The validator, renderer and live server are plain Python 3.10+ with one dependency:

```bash
pip install pyyaml
S=plugins/archway/skills/archway/scripts
python $S/validate_model.py templates/model.starter.yaml          # gate check
python $S/render.py templates/model.starter.yaml --out out/       # out/architecture.html
python $S/serve.py templates/model.starter.yaml                   # live editing on :8765
```

## Usage

Ask in plain language. ArchWay picks the mode:

| You say | Mode | You get |
|---|---|---|
| *"Design a multi-tenant RAG assistant for a bank on AWS. Start with the HLA."* | greenfield | Questions only where a wrong guess is expensive, then HLA → checkpoint → LLD |
| *"Map out github.com/spring-petclinic/spring-petclinic-microservices."* | as-is | The repo explored with `discover.py`, then verified and enriched: a live map where every element links to its evidence |
| *"We want to split payments out of the monolith. Show me the impact."* | delta | Before and after models, with a Before / Delta / After switch on the map |
| *"Create a paved path for Spring Boot services that expose MCP tools."* | paved-path | Reference architecture, template repo tree, guardrails and scorecard |
| *"Review this design doc."* | review | Findings by severity against a review rubric, backed by a validated model |

Every run delivers `architecture.html` (live map + document), `ARCHITECTURE.md` and the
`model.yaml` your team keeps editing.

## Map any repository

```bash
python plugins/archway/skills/archway/scripts/discover.py spring-petclinic/spring-petclinic-microservices --out map/ --render
#   or a local folder:  discover.py ~/code/my-service --out map/ --render
```

<img src="docs/images/repo-map.png" alt="As-is map of Spring PetClinic Microservices discovered from GitHub" width="900">

**What it reads:**
- Build manifests: Maven, Gradle, npm, Python, Go, Cargo, .NET
- Deployment: docker-compose (including Traefik labels and `env_file`), Kubernetes manifests, Terraform
- CI workflows
- API contracts: OpenAPI, AsyncAPI, `.proto`
- Application config
- Source code: REST routes, Feign/WebClient targets, `lb://` routes, Kafka/RabbitMQ listeners and producers, LLM SDKs (Anthropic, OpenAI, Gemini, Spring AI, LangChain4j and more), agent frameworks, MCP servers and their tools, and cloud/SaaS SDKs

**What you get:**
- **`model.yaml`**: an as-is model. Components, LLD packages with their endpoints, in-process dependencies from imports, and flows with protocol, sync/async, and auth and encryption when the config proves them. Every element carries **evidence** (`file#Lline`), which becomes a clickable link to the exact line on GitHub. Flows are tagged high, medium or low confidence, and inferred ones are drawn dotted.
- **`discovery-report.md`**: what was found and a **verify-before-trusting checklist**. It flags unknown auth on boundary-crossing flows, data stores used but not deployed, state-changing MCP tools, agentic components that need threat analysis, and missing CI security scanners.
- **The live map**, with every interactive feature below.

It is safe on untrusted code. It only reads files: no builds, installs or scripts run, symlinks aren't followed, and
README prose never enters the model. Inside Claude, the skill then verifies the checklist against the code, adds
threats and decisions, and delivers the finished as-is architecture. See [`examples/spring-petclinic-microservices`](examples/spring-petclinic-microservices)
and [`examples/full-stack-fastapi-template`](examples/full-stack-fastapi-template). Both were generated straight from GitHub
without hand edits.

## The live map

<table>
<tr>
<td width="50%"><img src="docs/images/failure-sim.png" alt="Failure simulation"><br><b>Failure simulation</b>: fail a component and see sync callers degrade, async producers buffer, and which users are hit.</td>
<td width="50%"><img src="docs/images/delta.png" alt="Delta view"><br><b>Before / Delta / After</b>: new, changed and removed components and flows, with old vs new values.</td>
</tr>
<tr>
<td><img src="docs/images/security.png" alt="Security overlay"><br><b>Security overlay</b>: trust zones, plus 🔒 or ⚠ on every boundary-crossing flow.</td>
<td><img src="docs/images/live-map.png" alt="LLD drill-down"><br><b>HLA → LLD drill-down</b>: open a container into its components with an animated re-layout.</td>
</tr>
</table>

| Control | What it does |
|---|---|
| Click a component or flow | Details: tech, owner, interfaces, threats and controls, ADRs, tests, evidence, flows in and out |
| ⊕ / double-click, or **HLA ⇄ LLD** | Drill into components, or expand and collapse everything |
| **Play a journey** | Watch a request travel hop by hop with auth and encryption at each step (`Space`, `←` `→`) |
| **💥 Failure sim** | Click components to fail or restore them and see the blast radius |
| **Overlay** | Layers, trust zones, threat risk, data classification, ownership, change status |
| Search `/`, fit `F`, minimap, deep links | Find and share any component (`#n=<id>`) |
| **⤓ SVG**, ☾ | Export the current view and switch light or dark mode |
| **Document** tab | The full design doc: context, QAs, ADRs, threat model, sequences, SDLC, traceability |

## How it works

```mermaid
flowchart LR
  A[Discovery<br/>problem, scale, data, constraints] --> B[Quality attributes<br/>measurable, ranked]
  B --> C[HLA<br/>context, containers, zones, flows, ADRs]
  C --> G1{{HLA gate<br/>validate_model}}
  G1 --> D[LLD<br/>components, contracts, data,<br/>sequences, resilience, controls]
  D --> G2{{LLD gate}}
  G2 --> E[SDLC<br/>pipeline, tests, release, ops]
  E --> F[render.py<br/>live map + document]
  F --> H[serve.py / CI<br/>living architecture]
```

The model is plain YAML. Here is a small slice of it:

```yaml
components:
  - id: refund-propose-tool
    name: refund_propose
    layer: agent
    kind: tool
    zone: app
    side_effects: reversible
    human_approval: true          # irreversible tools without this fail the gate
flows:
  - {id: F-06, from: model-gateway, to: llm, protocol: HTTPS,
     auth: "API key from Secrets Manager", encryption: "TLS 1.3", data_classification: confidential}
threats:
  - {id: T-01, target: policy-search-tool, category: LLM01, residual: low,
     description: "Indirect prompt injection via a poisoned policy document",
     controls: ["Retrieved text carries no authority", "Refunds need human approval"]}
scenarios:
  - {id: J-1, title: "Customer asks for a refund", steps: [{flow: F-01}, {flow: F-02}, {flow: F-03}]}
```

Start from [`templates/model.starter.yaml`](templates/model.starter.yaml) or read the full
worked example in [`examples/support-copilot/`](examples/support-copilot/). Field reference:
[`model-schema.md`](plugins/archway/skills/archway/references/model-schema.md).

## Living architecture in CI

Keep `docs/architecture/model.yaml` next to the code and let CI keep it honest:

```bash
python validate_model.py docs/architecture/model.yaml --repo .                # designed systems: full gate + evidence drift
python validate_model.py docs/architecture/model.yaml --repo . --drift-only   # as-is maps: evidence drift only
python render.py docs/architecture/model.yaml --baseline /tmp/main.yaml --out site/   # PR delta map
python render.py docs/architecture/model.yaml --public --out share/           # shareable copy for outside readers
```

An as-is map's full gate lists what is still unverified, so it isn't expected to pass. Use `--drift-only` in CI for
those. Before publishing a map of a private system outside the owning team, render it with `--public`: it drops the
threat model, findings, evidence links, auth/encryption details and the source location.

**Offline pages.** By default the page loads ELK and Mermaid from jsDelivr, pinned with integrity hashes under a
Content-Security-Policy. For a page that works with no network, inline both:
`render.py model.yaml --elk node_modules/elkjs/lib/elk.bundled.js --mermaid node_modules/mermaid/dist/mermaid.min.js`.

The full GitHub Actions workflow is in [`references/sdlc.md`](plugins/archway/skills/archway/references/sdlc.md#9-living-architecture-architecture-as-code).

## Repository layout

```text
.claude-plugin/marketplace.json        Claude Code marketplace (srivcode)
plugins/archway/
  .claude-plugin/plugin.json           plugin manifest
  skills/archway/
    SKILL.md                           the workflow Claude follows
    references/                        layer playbooks, security, SDLC, paved paths, schema
    scripts/                           discover.py · validate_model.py · render.py · serve.py
    assets/                            live map viewer (JS/CSS) + example model
examples/support-copilot/              worked example + v0.3 baseline for the delta demo
examples/spring-petclinic-microservices/, examples/full-stack-fastapi-template/   as-is maps discovered from GitHub
templates/model.starter.yaml           start here
tests/                                 pytest suite
tools/                                 build_skill.py (release package) · build_site.py (demo site)
```

## Development

```bash
pip install -r requirements-dev.txt
pytest -q                          # validator, renderer, packaging (+ live map tests if Playwright is installed)
pip install playwright && python -m playwright install chromium   # optional: browser smoke tests
python tools/build_skill.py        # dist/archway.skill
python tools/build_site.py         # site/ (the GitHub Pages demo)
claude plugin validate .           # marketplace + plugin manifests
```

Releases: bump the version in `plugins/archway/.claude-plugin/plugin.json`, add a CHANGELOG section, then run
**Actions → Release → Run workflow** on `main` with that version. The workflow runs the tests on hash-locked
dependencies, builds `archway.skill` reproducibly, attests its provenance and publishes the GitHub release with
`SHA256SUMS`. Verify a download with `gh attestation verify archway.skill --repo srivcode/archway`.

## Roadmap

- Exporters: Structurizr DSL, draw.io, PlantUML C4
- Deeper discovery: Helm charts, CDK/Pulumi, GraphQL schemas, gRPC client calls, runtime traces (OpenTelemetry) to confirm inferred flows
- More examples: event-driven commerce, data platform, multi-region active-active
- Cost overlay from per-component estimates

Ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgements

- Inspired by [Archify](https://github.com/tt-a1i/archify) and its idea of compiling diagrams from a typed intermediate representation instead of drawing them freehand.
- Layout by [Eclipse Layout Kernel (elkjs)](https://github.com/kieler/elkjs), EPL-2.0, and document diagrams by [Mermaid](https://mermaid.js.org/), MIT: both loaded from jsDelivr with integrity hashes, or inlined with `--elk` / `--mermaid`.
- Built on the [C4 model](https://c4model.com/), [OWASP](https://owasp.org/) ASVS 5.0 and the Top 10 lists (web, API, LLM, agentic), the MCP authorization spec, NIST SSDF, and DORA research.

## License

[MIT](LICENSE) © Harshit Srivastav
