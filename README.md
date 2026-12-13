<div align="center">

# ArchWay

**The paved way through your architecture.**

An agent skill that designs professional-grade architectures from HLA to LLD
across agent, cloud, backend and frontend layers, with security and SDLC built in,
then compiles them into a **live, animated architecture map**.

[![CI](https://github.com/srivcode/archway/actions/workflows/ci.yml/badge.svg)](https://github.com/srivcode/archway/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)](#install)

[**Live demo**](https://srivcode.github.io/archway/) · [Install](#install) · [Usage](#usage) · [The live map](#the-live-map) · [How it works](#how-it-works)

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
| *"Document the architecture of this repo."* | as-is | A model where every component cites the files that prove it exists |
| *"We want to split payments out of the monolith. Show me the impact."* | delta | Before and after models, with a Before / Delta / After switch on the map |
| *"Create a paved path for Spring Boot services that expose MCP tools."* | paved-path | Reference architecture, template repo tree, guardrails and scorecard |
| *"Review this design doc."* | review | Findings by severity against a review rubric, backed by a validated model |

Every run delivers `architecture.html` (live map + document), `ARCHITECTURE.md` and the
`model.yaml` your team keeps editing.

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
python validate_model.py docs/architecture/model.yaml --repo .   # gate + evidence drift
python render.py docs/architecture/model.yaml --baseline /tmp/main.yaml --out site/   # PR delta map
```

The full GitHub Actions workflow is in [`references/sdlc.md`](plugins/archway/skills/archway/references/sdlc.md#9-living-architecture-architecture-as-code).

## Repository layout

```text
.claude-plugin/marketplace.json        Claude Code marketplace (srivcode)
plugins/archway/
  .claude-plugin/plugin.json           plugin manifest
  skills/archway/
    SKILL.md                           the workflow Claude follows
    references/                        layer playbooks, security, SDLC, paved paths, schema
    scripts/                           validate_model.py · render.py · serve.py
    assets/                            live map viewer (JS/CSS) + example model
examples/support-copilot/              worked example + v0.3 baseline for the delta demo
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

Releases: publish a GitHub release (or push a tag like `v1.0.0`). The release workflow runs the tests and attaches
`archway.skill` to the GitHub release.

## Roadmap

- Exporters: Structurizr DSL, draw.io, PlantUML C4
- As-is discovery helpers: OpenAPI, Terraform and docker-compose importers
- More examples: event-driven commerce, data platform, multi-region active-active
- Cost overlay from per-component estimates

Ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgements

- Inspired by [Archify](https://github.com/tt-a1i/archify) and its idea of compiling diagrams from a typed intermediate representation instead of drawing them freehand.
- Layout by [Eclipse Layout Kernel (elkjs)](https://github.com/kieler/elkjs), EPL-2.0, loaded from jsDelivr (or inlined with `--elk`). Document diagrams by [Mermaid](https://mermaid.js.org/), MIT.
- Built on the [C4 model](https://c4model.com/), [OWASP](https://owasp.org/) ASVS and the Top 10 lists (web, API, LLM), NIST SSDF, and DORA research.

## License

[MIT](LICENSE) © Harshit Srivastav
