# Changelog

## 1.0.0 — 2026-12-14
First public release.

- Skill workflow: greenfield, as-is, delta, paved-path and review modes, HLA → LLD with gates
- Layer playbooks: agent/LLM, cloud, backend, frontend. Security, SDLC and paved-path references
- `validate_model.py`: ids and references, required fields, measurable QAs, auth and encryption on zone-crossing flows, agentic threat coverage, human approval for irreversible tools, risk ownership, traceability, scenarios, evidence and drift (`--repo`)
- `render.py`: interactive live map (animated flows, HLA ⇄ LLD drill-down, journeys, failure simulation, overlays, before/delta/after, minimap, search, deep links, SVG export, dark mode) plus the design document as HTML and Markdown
- `serve.py`: live-reload editing that keeps view state
- Claude Code plugin marketplace, `.skill` release package, GitHub Pages demo
