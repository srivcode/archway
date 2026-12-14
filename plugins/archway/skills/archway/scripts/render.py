#!/usr/bin/env python3
"""Compile an architecture model into ARCHITECTURE.md and an interactive architecture.html (live map + document).

Usage:
    python render.py model.yaml --out out/ [--baseline asis.yaml] [--title "..."]

Views produced: system context (C4 L1), containers by trust zone (C4 L2), one view per
layer, component views (C4 L3) for containers with children, sequences, flow and threat
tables, ADRs, SDLC, a traceability matrix, and a delta view when --baseline is given.
Diagrams are compiled from the model, so they always match the document.
"""
import argparse
import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from validate_model import Report, load, normalize, validate  # noqa: E402

STATUS_STYLE = {
    "new": "fill:#e6f4ea,stroke:#1e8e3e,stroke-width:2px",
    "changed": "fill:#fef7e0,stroke:#f29900,stroke-width:2px",
    "removed": "fill:#fce8e6,stroke:#d93025,stroke-dasharray:5 3",
    "existing": "fill:#f1f3f4,stroke:#5f6368",
    "unverified": "fill:#ffffff,stroke:#9aa0a6,stroke-dasharray:2 2",
    "actor": "fill:#e8f0fe,stroke:#1a73e8",
    "external": "fill:#f3e8fd,stroke:#8430ce",
}
SHAPES = {  # mermaid flowchart shapes by kind
    "datastore": ('[("', '")]'), "vector-store": ('[("', '")]'), "object-store": ('[("', '")]'),
    "cache": ('[("', '")]'), "queue": ('[/"', '"/]'), "stream": ('[/"', '"/]'),
    "agent": ('{{"', '"}}'), "llm": ('(["', '"])'), "tool": ('>"', '"]'), "mcp-server": ('[["', '"]]'),
    "ui": ('("', '")'), "gateway": ('[["', '"]]'),
}


def mid(s):
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", str(s))


def esc(s):
    """Mermaid label text: no quotes, line breaks or pipes that could close the label and start new statements."""
    return re.sub(r"[\r\n\t]+", " ", str(s or "")).replace('"', "'").replace("|", "/")


def cell(v):
    if isinstance(v, list):
        v = "; ".join(str(x) for x in v)
    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ")


def table(headers, rows):
    if not rows:
        return "_None._\n"
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return "\n".join(out) + "\n"


class Model:
    def __init__(self, data, baseline=None):
        self.d = data
        self.zones = {z["id"]: z for z in data.get("zones") or []}
        self.actors = {a["id"]: a for a in data.get("actors") or []}
        self.comps = {c["id"]: dict(c) for c in data.get("components") or []}
        self.flows = {f["id"]: dict(f) for f in data.get("flows") or []}
        self.delta = None
        if baseline is not None:
            self._apply_delta(baseline)

    def _apply_delta(self, base):
        bc = {c["id"]: c for c in base.get("components") or []}
        bf = {f["id"]: f for f in base.get("flows") or []}
        keys = ("name", "layer", "kind", "tech", "zone", "responsibility", "parent")
        added, removed, changed = [], [], []
        for cid, c in self.comps.items():
            if cid not in bc:
                c["status"] = "new"; added.append(cid)
            else:
                diffs = [k for k in keys if (c.get(k) or "") != (bc[cid].get(k) or "")]
                if diffs:
                    c["status"] = "changed"; changed.append((cid, diffs))
                    c["_before"] = {k: bc[cid].get(k) for k in diffs}
                elif c.get("status") in (None, "new"):
                    c["status"] = "existing"
        for cid, c in bc.items():
            if cid not in self.comps:
                rc = dict(c); rc["status"] = "removed"; self.comps[cid] = rc; removed.append(cid)
        fadd = [f for f in self.flows if f not in bf]
        for f in fadd:
            self.flows[f]["_new"] = True
        frem = []
        for fid, f in bf.items():
            if fid not in self.flows:
                rf = dict(f); rf["_removed"] = True; self.flows[fid] = rf; frem.append(fid)
        self.delta = {"added": added, "removed": removed, "changed": changed,
                      "flows_added": fadd, "flows_removed": frem}

    # ---- helpers ----
    def top(self, nid):
        seen = set()
        while nid in self.comps and self.comps[nid].get("parent") and nid not in seen:
            seen.add(nid)
            nid = self.comps[nid]["parent"]
        return nid

    def zone_of(self, nid):
        n = self.comps.get(nid) or self.actors.get(nid) or {}
        return n.get("zone")

    def node(self, nid, label_extra=True):
        if nid in self.actors:
            a = self.actors[nid]
            return f'{mid(nid)}(["{esc(a.get("name", nid))}<br/><small>{esc(a.get("type", "actor"))}</small>"])'
        c = self.comps[nid]
        o, cl = SHAPES.get(c.get("kind"), ('["', '"]'))
        tech = f"<br/><small>{esc(c.get('tech'))}</small>" if label_extra and c.get("tech") else ""
        return f'{mid(nid)}{o}{esc(c.get("name", nid))}{tech}{cl}'

    def style_lines(self, ids):
        lines = [f"classDef {k} {v}" for k, v in STATUS_STYLE.items()]
        for nid in ids:
            if nid in self.actors:
                lines.append(f"class {mid(nid)} actor")
            elif nid in self.comps:
                c = self.comps[nid]
                st = "external" if c.get("kind") == "external" and c.get("status") in (None, "existing") \
                    else c.get("status") or "existing"
                lines.append(f"class {mid(nid)} {st if st in STATUS_STYLE else 'existing'}")
        return lines

    def edge(self, f, a, b):
        label = esc(f.get("protocol") or "")
        if f.get("sync") is False:
            label += " (async)"
        arrow = "-.->" if f.get("sync") is False or f.get("_removed") else "-->"
        if f.get("_removed"):
            label = "REMOVED " + label
        return f'{mid(a)} {arrow}|"{esc(f.get("id"))} {label}"| {mid(b)}'

    # ---- views ----
    def context_view(self):
        name = esc((self.d.get("meta") or {}).get("name", "System"))
        ext = [c for c in self.comps if not self.comps[c].get("parent") and
               (self.comps[c].get("kind") in ("external", "llm") or self.comps[c].get("external"))]
        lines = ["flowchart LR", f'SYS[["{name}"]]']
        ids = list(self.actors) + ext
        for i in ids:
            lines.append(self.node(i, label_extra=False))
        pairs = set()
        for f in self.flows.values():
            a, b = self.top(f.get("from")), self.top(f.get("to"))
            a = a if a in ids else "SYS"
            b = b if b in ids else "SYS"
            if a != b and (a, b) not in pairs:
                pairs.add((a, b))
                lines.append(f'{mid(a) if a != "SYS" else "SYS"} --> {mid(b) if b != "SYS" else "SYS"}')
        lines += self.style_lines(ids)
        lines.append("style SYS fill:#1a73e8,color:#fff,stroke:#174ea6")
        return "\n".join(lines)

    def container_view(self, only=None, title_layer=None):
        """Top-level components grouped by trust zone. `only` restricts to a set of ids (+ neighbours)."""
        tops = [c for c in self.comps if not self.comps[c].get("parent")]
        edges, used = [], set()
        for f in self.flows.values():
            a, b = self.top(f.get("from")), self.top(f.get("to"))
            if a == b or a is None or b is None:
                continue
            if only is not None and a not in only and b not in only:
                continue
            edges.append((f, a, b)); used.update([a, b])
        members = (set(tops) if only is None else set(only)) | used
        lines = ["flowchart LR"]
        by_zone = {}
        for nid in members:
            by_zone.setdefault(self.zone_of(nid) or "unzoned", []).append(nid)
        order = sorted(by_zone, key=lambda z: (self.zones.get(z, {}).get("trust", 9), z))
        for z in order:
            zl = self.zones.get(z, {})
            lines.append(f'subgraph {mid("zone_" + z)}["{esc(zl.get("name", z))} · trust {zl.get("trust", "?")}"]')
            for nid in sorted(by_zone[z]):
                lines.append("  " + self.node(nid))
            lines.append("end")
        for f, a, b in edges:
            lines.append(self.edge(f, a, b))
        lines += self.style_lines(members)
        return "\n".join(lines)

    def component_view(self, parent):
        kids = [c for c in self.comps if self.comps[c].get("parent") == parent]
        kidset = set(kids)
        lines = ["flowchart LR", f'subgraph {mid("box_" + parent)}["{esc(self.comps[parent].get("name"))}"]']
        lines += ["  " + self.node(k) for k in kids]
        lines.append("end")
        outside = set()
        for f in self.flows.values():
            a, b = f.get("from"), f.get("to")
            ain, bin_ = a in kidset, b in kidset
            if not (ain or bin_):
                continue
            a2 = a if ain else self.top(a)
            b2 = b if bin_ else self.top(b)
            if a2 == parent or b2 == parent:
                continue
            for o in (a2, b2):
                if o not in kidset:
                    outside.add(o)
            lines.append(self.edge(f, a2, b2))
        lines[1:1] = [self.node(o) for o in sorted(outside) if o in self.comps or o in self.actors]
        lines += self.style_lines(list(kidset | outside))
        return "\n".join(lines)


def mermaid(code):
    return f"```mermaid\n{code}\n```\n"


def build_markdown(m, report, level, baseline_name=None, public=False):
    d = m.d
    meta = d.get("meta") or {}
    ctx = d.get("context") or {}
    out = []
    w = out.append
    w(f"# {meta.get('name', 'Architecture')} — Architecture ({level.upper()})\n")
    w(table(["Version", "Mode", "Level", "Status", "Owners", "Date"],
            [[meta.get("version", ""), meta.get("mode", ""), meta.get("level", level), meta.get("status", ""),
              meta.get("owners", ""), meta.get("date", "")]]))
    w("> Generated from the architecture model by ArchWay. Edit the model, not the diagrams.\n")
    src = meta.get("source") or {}
    if src.get("url") or src.get("path"):
        w(f"**Source:** {src.get('url') or src.get('path')}" + (f" @ `{str(src['ref'])[:12]}`" if src.get("ref") else "")
          + (f" (subfolder `{src['subdir']}`)" if src.get("subdir") else "") + "\n")

    w("## 1. Context\n")
    w(f"**Problem.** {ctx.get('problem', '')}\n")
    for key, label in (("goals", "Goals"), ("non_goals", "Non-goals"), ("constraints", "Constraints"),
                       ("assumptions", "Assumptions")):
        if ctx.get(key):
            w(f"**{label}**\n")
            w("\n".join(f"- {x}" for x in ctx[key]) + "\n")
    if d.get("requirements"):
        w("### Functional requirements\n")
        w(table(["Id", "Requirement", "Priority"], [[r["id"], r.get("text"), r.get("priority")]
                                                     for r in d["requirements"]]))

    w("## 2. Quality attributes\n")
    qas = sorted(d.get("quality_attributes") or [], key=lambda q: q.get("rank", 99))
    w(table(["Id", "Rank", "Attribute", "Target", "Measure"],
            [[q["id"], q.get("rank", ""), q.get("attribute"), q.get("target"), q.get("measure")] for q in qas]))

    w("## 3. System context (C4 level 1)\n")
    w(mermaid(m.context_view()))

    w("## 4. Containers by trust zone (C4 level 2)\n")
    w("Legend: green = new, amber = changed, red dashed = removed, grey = existing. "
      "Dotted arrows are asynchronous.\n")
    w(mermaid(m.container_view()))
    tops = [c for c in m.comps.values() if not c.get("parent")]
    w(table(["Id", "Name", "Layer", "Kind", "Tech", "Zone", "Owner", "Responsibility", "Status"],
            [[c["id"], c.get("name"), c.get("layer"), c.get("kind"), c.get("tech"), c.get("zone"),
              c.get("owner"), c.get("responsibility"), c.get("status", "")] for c in tops]))

    layers = []
    for c in m.comps.values():
        if c.get("layer") and c["layer"] not in layers:
            layers.append(c["layer"])
    if len(layers) > 1:
        w("## 5. Layer views\n")
        for layer in layers:
            ids = {c["id"] for c in tops if c.get("layer") == layer}
            if not ids:
                continue
            w(f"### {layer.capitalize()} layer\n")
            w(mermaid(m.container_view(only=ids)))

    parents = sorted({c["parent"] for c in m.comps.values() if c.get("parent") in m.comps})
    if parents:
        w("## 6. Component views (C4 level 3)\n")
        for p in parents:
            w(f"### {m.comps[p].get('name', p)}\n")
            w(mermaid(m.component_view(p)))
            kids = [c for c in m.comps.values() if c.get("parent") == p]
            w(table(["Id", "Name", "Kind", "Responsibility", "Interfaces"],
                    [[c["id"], c.get("name"), c.get("kind"), c.get("responsibility"),
                      [f"{i.get('name')} ({i.get('style', '')})" for i in c.get("interfaces") or []]]
                     for c in kids]))

    ifaces = [(c, i) for c in m.comps.values() for i in c.get("interfaces") or []]
    if ifaces:
        w("## 7. Interfaces\n")
        w(table(["Component", "Interface", "Style", "Contract"],
                [[c["id"], i.get("name"), i.get("style"), i.get("contract", "")] for c, i in ifaces]))

    agents = [c for c in m.comps.values() if c.get("kind") in ("agent", "tool", "mcp-server", "llm")]
    if agents:
        w("## 8. Agent and tool controls\n")
        w(table(["Id", "Kind", "Autonomy", "Tools", "Model", "Side effects", "Human approval"],
                [[c["id"], c.get("kind"), c.get("autonomy", ""), c.get("tools", ""), c.get("model", ""),
                  c.get("side_effects", ""), c.get("human_approval", "")] for c in agents]))
        ident = [c for c in agents if any(c.get(k) for k in ("identity", "acts_on_behalf_of", "scopes", "region",
                                                                 "retention", "slo"))]
        if ident:
            w(table(["Id", "Identity", "On behalf of", "Scopes", "Region", "Retention", "SLO"],
                    [[c["id"], c.get("identity", ""), c.get("acts_on_behalf_of", ""), c.get("scopes", ""),
                      c.get("region", ""), c.get("retention", ""), c.get("slo", "")] for c in ident]))

    w("## 9. Flows and trust boundaries\n")
    rows = []
    for f in m.flows.values():
        za, zb = m.zone_of(f.get("from")), m.zone_of(f.get("to"))
        rows.append([f["id"], f"{f.get('from')} → {f.get('to')}", f.get("protocol"),
                     "sync" if f.get("sync", True) else "async", "yes" if za != zb else "",
                     f.get("auth"), f.get("encryption"), f.get("data_classification"), f.get("description")])
    w(table(["Id", "From → To", "Protocol", "Mode", "Crosses zone", "Auth", "Encryption", "Data", "Purpose"], rows))

    data = [c for c in m.comps.values() if c.get("kind") in
            ("datastore", "vector-store", "object-store", "cache", "stream", "queue")]
    if data:
        w("## 10. Data stores\n")
        w(table(["Id", "Tech", "Classification", "Encryption at rest", "Backup"],
                [[c["id"], c.get("tech"), c.get("data_classification"), c.get("encryption_at_rest", ""),
                  c.get("backup", "")] for c in data]))

    dep = d.get("deployment") or {}
    if dep:
        w("## 11. Deployment\n")
        for k, v in dep.items():
            w(f"- **{k.replace('_', ' ').capitalize()}:** {cell(v)}")
        w("")

    w("## 12. Architecture decisions\n")
    for a in d.get("decisions") or []:
        w(f"### {a['id']}: {a.get('title', '')} — _{a.get('status', '')}_\n")
        if a.get("context"):
            w(f"**Context.** {a['context']}\n")
        if a.get("options"):
            w("**Options considered:** " + "; ".join(a["options"]) + "\n")
        if a.get("decision"):
            w(f"**Decision.** {a['decision']}\n")
        if a.get("consequences"):
            w("**Consequences**\n")
            w("\n".join(f"- {x}" for x in a["consequences"]) + "\n")
        if a.get("drivers") or a.get("affects"):
            w(f"_Drivers:_ {cell(a.get('drivers', []))} · _Affects:_ {cell(a.get('affects', []))}\n")

    if public:
        w("## 13. Threat model\n")
        w("_Omitted from this public version._\n")
    else:
        w("## 13. Threat model\n")
    th = [] if public else (d.get("threats") or [])
    sev = {"high": 0, "medium": 1, "low": 2}
    th = sorted(th, key=lambda t: (sev.get(str(t.get("residual")).lower(), 3), t.get("id")))
    if not public:
        w(table(["Id", "Target", "Category", "Threat", "L / I", "Controls", "Residual", "Owner", "Tests"],
            [[t.get("id"), t.get("target"), t.get("category"), t.get("description"),
              f"{t.get('likelihood', '?')} / {t.get('impact', '?')}", t.get("controls"), t.get("residual"),
              t.get("owner", ""), t.get("tests", "")] for t in th]))

    if d.get("sequences"):
        w("## 14. Key sequences\n")
        for s in d["sequences"]:
            w(f"### {s.get('id')}: {s.get('title', '')}\n")
            w(mermaid(str(s.get("mermaid", "")).strip()))

    if d.get("sdlc"):
        w("## 15. SDLC and delivery\n")
        for k, v in d["sdlc"].items():
            if isinstance(v, list):
                w(f"**{k.replace('_', ' ').capitalize()}**\n")
                w("\n".join(f"- {cell(x) if not isinstance(x, dict) else json.dumps(x)}" for x in v) + "\n")
            else:
                w(f"- **{k.replace('_', ' ').capitalize()}:** {cell(v)}")
        w("")
    if d.get("tests"):
        w("### Verification\n")
        w(table(["Id", "Type", "Stage", "Verifies", "Description"],
                [[t["id"], t.get("type"), t.get("stage", ""), t.get("verifies"), t.get("description")]
                 for t in d["tests"]]))

    if d.get("transitions"):
        w("### Transition plan\n")
        for tr in d["transitions"]:
            w(f"**{cell(tr.get('id'))} {cell(tr.get('title', ''))}**\n")
            w("\n".join(f"{i}. {cell(x)}" for i, x in enumerate(tr.get("steps") or [], 1)) + "\n")
            w(f"- **Rollback:** {cell(tr.get('rollback', 'not stated'))}\n- **Affects:** {cell(tr.get('affects', ''))}\n")
    if d.get("compliance") and not public:
        w("### Compliance mapping\n")
        w(table(["Framework", "Requirement", "Controls", "Evidence"],
                [[x.get("framework"), x.get("requirement"), x.get("controls"), x.get("evidence")] for x in d["compliance"]]))

    w("## 16. Traceability\n")
    w("Driver → decisions → components → threats on those components → tests.\n")
    decisions = d.get("decisions") or []
    tests = d.get("tests") or []
    rows = []
    for item in list(d.get("requirements") or []) + qas:
        iid = item["id"]
        adrs = [a["id"] for a in decisions if iid in (a.get("drivers") or [])]
        comps = sorted({c for a in decisions if a["id"] in adrs for c in a.get("affects") or []})
        thr = [t["id"] for t in d.get("threats") or [] if t.get("target") in comps]
        tst = [t["id"] for t in tests if iid in (t.get("verifies") or [])]
        gap = "⚠ gap" if not adrs or not tst else ""
        rows.append([iid, item.get("text") or item.get("target"), adrs, comps, thr, tst, gap])
    w(table(["Driver", "Statement", "ADRs", "Components", "Threats", "Tests", ""], rows))

    if m.delta:
        dl = m.delta
        w(f"## 17. Delta against baseline ({baseline_name})\n")
        w(table(["Change", "Items"], [
            ["Components added", dl["added"]], ["Components removed", dl["removed"]],
            ["Components changed", [f"{c} ({', '.join(f)})" for c, f in dl["changed"]]],
            ["Flows added", dl["flows_added"]], ["Flows removed", dl["flows_removed"]]]))

    if public:
        return "\n".join(out)
    w("## Validation\n")
    w(f"Gate **{level.upper()}**: {len(report.errors)} error(s), {len(report.warns)} warning(s), "
      f"{len(report.waived)} waived.\n")
    if report.errors or report.warns:
        w(table(["Severity", "Rule", "Target", "Message"],
                [[i["severity"], i["rule"], i["target"], i["message"]] for i in report.errors + report.warns]))
    if d.get("waivers"):
        w("### Waivers\n")
        w(table(["Rule", "Target", "Reason", "Owner"],
                [[x.get("rule"), x.get("target"), x.get("reason"), x.get("owner", "")] for x in d["waivers"]]))
    return "\n".join(out)


# ---------- minimal markdown → HTML for the document we generate ----------
def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])_(.+?)_(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def md_body(md):
    """Convert the generated markdown (headings, tables, lists, mermaid blocks) to HTML."""
    lines = md.split("\n")
    body, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```mermaid"):
            j = i + 1
            buf = []
            while j < len(lines) and not lines[j].startswith("```"):
                buf.append(lines[j]); j += 1
            body.append(f'<pre class="mermaid">{html.escape(chr(10).join(buf))}</pre>')
            i = j + 1; continue
        m = re.match(r"^(#{1,3}) (.*)", ln)
        if m:
            lvl, txt = len(m.group(1)), m.group(2)
            anchor = re.sub(r"[^a-z0-9]+", "-", txt.lower()).strip("-")
            body.append(f'<h{lvl} id="{anchor}">{inline(txt)}</h{lvl}>'); i += 1; continue
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i]); i += 1
            cells = [re.split(r"(?<!\\)\|", r.strip().strip("|")) for r in rows]
            head, data = cells[0], cells[2:]
            t = ["<div class='tw'><table><thead><tr>"] + [f"<th>{inline(c.strip())}</th>" for c in head] + \
                ["</tr></thead><tbody>"]
            for r in data:
                t.append("<tr>" + "".join(f"<td>{inline(c.strip().replace(chr(92) + '|', '|'))}</td>"
                                          for c in r) + "</tr>")
            t.append("</tbody></table></div>")
            body.append("".join(t)); continue
        if ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>"); i += 1
            body.append("<ul>" + "".join(items) + "</ul>"); continue
        if ln.startswith("> "):
            body.append(f"<blockquote>{inline(ln[2:])}</blockquote>"); i += 1; continue
        if ln.strip():
            body.append(f"<p>{inline(ln)}</p>")
        i += 1
    return "\n".join(body)


ASSETS = HERE.parent / "assets"
ELK_CDN = "https://cdn.jsdelivr.net/npm/elkjs@0.12.2/lib/elk.bundled.js"
ELK_SRI = "sha384-G7RH8ez7kpffN3O+tRxwnt/61VCdW5K2Ul6vdYDqeTaTn4qE2hfnIQhqVgjN6eXJ"  # pinned file hash
MERMAID_CDN = "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js"  # SRI lives in viewer.js


def public_view(data):
    """A shareable copy: no threat model, waivers, evidence paths, auth/encryption details, security notes,
    source URL or validation findings. Use for audiences outside the team that owns the system."""
    d = json.loads(json.dumps(data, default=str))
    for k in ("threats", "waivers", "compliance"):
        d.pop(k, None)
    (d.get("meta") or {}).pop("source", None)
    for c in d.get("components") or []:
        for k in ("evidence", "security_notes", "human_approval", "identity", "scopes", "tenancy"):
            c.pop(k, None)
        for i in c.get("interfaces") or []:
            i.pop("contract", None)
    for f in d.get("flows") or []:
        for k in ("auth", "encryption", "evidence"):
            f.pop(k, None)
    if isinstance(d.get("sdlc"), dict):
        d["sdlc"].pop("security_tools", None)
    return d


def build_view(m, data, report, level):
    """The JSON the live viewer reads: the model plus delta flags and validation results."""
    view = {k: v for k, v in data.items() if k not in ("components", "flows")}
    view["components"] = list(m.comps.values())
    view["flows"] = list(m.flows.values())
    view["hasBaseline"] = m.delta is not None
    view["delta"] = m.delta
    view["level"] = level
    view["report"] = {"errors": report.errors, "warns": report.warns, "waived": report.waived}
    return view


def page(m, data, report, level, md, title, live=False, elk_path=None, mermaid_path=None):
    view = build_view(m, data, report, level)
    # Escape <, > and & so no model text can end the script block or open a comment/CDATA state.
    payload = (json.dumps(view, default=str)
               .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))
    css = (ASSETS / "viewer.css").read_text(encoding="utf-8")
    js = (ASSETS / "viewer.js").read_text(encoding="utf-8")
    if elk_path:
        elk = Path(elk_path).read_text(encoding="utf-8").replace("</script", "<\\/script")
        elk_tag = f"<script>{elk}</script>"
    else:
        elk_tag = f'<script src="{ELK_CDN}" integrity="{ELK_SRI}" crossorigin="anonymous"></script>'
    mermaid = Path(mermaid_path).read_text(encoding="utf-8").replace("</script", "<\\/script") if mermaid_path else None
    mermaid_tag = f"<script>{mermaid}</script>" if mermaid else ""
    meta = data.get("meta") or {}
    live_js = f'window.__LIVE__={"true" if live else "false"};'
    inline_scripts = [live_js, js] + ([elk] if elk_path else []) + ([mermaid] if mermaid else [])
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(x.encode("utf-8")).digest()).decode() + "'"
                      for x in inline_scripts)
    # Defence in depth: only our own inline scripts and pinned jsDelivr files may run; no network calls
    # except the live-reload stream, no forms, no plugins, no <base> tricks.
    cdn = " ".join(u for u, local in ((ELK_CDN, elk_path), (MERMAID_CDN, mermaid)) if not local)
    csp = (f"default-src 'none'; script-src {hashes} {cdn}; style-src 'unsafe-inline'; "
           f"img-src data: blob:; font-src data:; connect-src {chr(39) + 'self' + chr(39) if live else chr(39) + 'none' + chr(39)}; "
           "base-uri 'none'; form-action 'none'; object-src 'none'")
    ok = not report.errors
    if meta.get("mode") == "as-is":
        todo = len(report.errors) + len(report.warns)
        gate = (f'<span class="chip {"ok" if not todo else "warn"}">🔎 as-is map · '
                f'{todo} item{"s" if todo != 1 else ""} to verify</span>')
    else:
        gate = (f'<span class="chip {"ok" if ok else "bad"}">{"✔" if ok else "✖"} {html.escape(level.upper())} gate · '
                f'{len(report.errors)} errors · {len(report.warns)} warnings</span>')
    chips = "".join(f'<span class="chip">{html.escape(str(v))}</span>' for v in
                    (meta.get("mode"), meta.get("status"),
                     (f"v{meta['version']}" if str(meta["version"])[:1].isdigit() else str(meta["version"])) if meta.get("version") else None)
                    if v)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="referrer" content="no-referrer">
<title>{html.escape(title)}</title>
<style>{css}</style>
{elk_tag}
{mermaid_tag}
</head><body>
<div class="app">
<header class="top"><h1>{html.escape(meta.get("name", "Architecture"))}</h1>{chips}{gate}
<span class="chip live" id="liveChip" style="display:none">live</span>
<div class="tabs" role="tablist" aria-label="View"><button class="on" role="tab" aria-selected="true" aria-controls="main" data-t="map">Live map</button><button role="tab" aria-selected="false" aria-controls="doc" tabindex="-1" data-t="doc">Document</button></div></header>
<div class="toolbar" id="toolbar">
<span class="lbl" id="lvlLbl">Level</span><div class="seg" id="lvl" role="group" aria-labelledby="lvlLbl"><button data-v="hla">HLA</button><button data-v="lld">LLD</button></div>
<label class="lbl" for="ov">Overlay</label><select id="ov"><option value="layer">Layers</option><option value="security">Security &amp; trust zones</option><option value="risk">Threat risk</option><option value="data">Data classification</option><option value="owner">Ownership</option><option value="delta">Change status</option></select>
<div class="layerchips" id="layers" role="group" aria-label="Layers shown"></div>
<span id="deltaWrap" style="display:none"><span class="lbl" id="dLbl">Compare</span> <span class="seg" id="delta" role="group" aria-labelledby="dLbl"><button data-v="before">Before</button><button data-v="delta">Delta</button><button data-v="after">After</button></span></span>
<select id="scSel" aria-label="Journeys"></select>
<button class="tb-btn danger" id="btnFail" title="Click components to simulate failure" aria-pressed="false">💥 Failure sim</button>
<span class="spacer"></span>
<input type="search" id="q" placeholder="Search ( / )" aria-label="Search components">
<button class="tb-btn" id="btnLabels" title="Show all flow labels">Labels</button><button class="tb-btn" id="btnAnim" title="Animate data flows">Motion</button><button class="tb-btn" id="btnPanel" title="Details panel">Panel</button><button class="tb-btn" id="btnTheme" title="Light / dark" aria-label="Switch light or dark theme">☾</button><button class="tb-btn" id="btnExport" title="Download the current view as SVG" aria-label="Download the current view as SVG">⤓ SVG</button>
</div>
<div class="main" id="main">
<div class="canvas"><svg id="map" role="group" aria-roledescription="architecture map" aria-label="Architecture map: Tab moves between components and flows, Enter opens details"><g id="vp"></g></svg>
<div class="busy" id="busy" role="status">Laying out…</div>
<div class="note" id="note" role="status" aria-live="polite"></div>
<div class="zoomctl"><button id="zin" title="Zoom in" aria-label="Zoom in">+</button><button id="zout" title="Zoom out" aria-label="Zoom out">−</button><button id="zfit" title="Fit (F)" aria-label="Fit to screen">⤢</button></div>
<div class="legend" id="legend" title="Click to collapse"></div>
<div class="minimap" aria-hidden="true"><svg id="mini" width="220" height="100"></svg></div>
<div class="banner" id="banner" role="status" aria-live="polite">Failure simulation: click components to fail or restore them</div>
<div class="player" id="player"><div class="ph"><b id="phTitle"></b><span id="phStep"></span><button id="phPrev" title="Previous (←)" aria-label="Previous step">◀</button><button id="phPlay" title="Play/pause (Space)" aria-label="Play or pause">❚❚</button><button id="phNext" title="Next (→)" aria-label="Next step">▶</button><button id="phClose" title="Close (Esc)" aria-label="Close journey">✕</button></div><div class="cap" id="phCap" aria-live="polite"></div><div class="bar"><i id="phBar"></i></div></div>
</div>
<aside class="panel" id="panel" aria-label="Details"><div class="inner" aria-live="polite"></div></aside>
</div>
<div class="doc" id="doc"><div class="dw">{md_body(md)}</div></div>
</div>
<div class="tip" id="tip"></div>
<script type="application/json" id="model-data">{payload}</script>
<script>{live_js}</script>
<script>{js}</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--out", default="out")
    ap.add_argument("--baseline", help="baseline model for a delta view")
    ap.add_argument("--level", choices=["hla", "lld"])
    ap.add_argument("--title")
    ap.add_argument("--live", action="store_true", help="add auto-reload hook (used by serve.py)")
    ap.add_argument("--elk", help="path to elk.bundled.js to inline (with --mermaid: fully offline pages)")
    ap.add_argument("--mermaid", help="path to mermaid.min.js to inline (Document tab diagrams offline)")
    ap.add_argument("--public", action="store_true",
                    help="shareable version: strips threats, waivers, evidence, auth/encryption and findings")
    args = ap.parse_args()

    raw = load(args.model)
    report = validate(raw, args.level or (raw.get("meta") or {}).get("level", "hla"))
    data = normalize(raw, Report([]))  # lower-cased enums so the viewer and document see clean values
    level = str(args.level or data["meta"].get("level") or "hla").lower()
    level = level if level in ("hla", "lld") else "hla"  # the value reaches HTML: never pass anything else through
    base = normalize(load(args.baseline), Report([])) if args.baseline else None
    if args.public:
        data = public_view(data)
        base = public_view(base) if base else None
        report = Report([])
    m = Model(data, base)
    md = build_markdown(m, report, level, Path(args.baseline).name if args.baseline else None, public=args.public)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ARCHITECTURE.md").write_text(md, encoding="utf-8")
    title = args.title or f"{(data.get('meta') or {}).get('name', 'Architecture')} — Architecture"
    (out / "architecture.html").write_text(page(m, data, report, level, md, title, args.live, args.elk, args.mermaid),
                                           encoding="utf-8")
    print(f"Wrote {out / 'ARCHITECTURE.md'} and {out / 'architecture.html'}")
    print(f"Validation: {len(report.errors)} error(s), {len(report.warns)} warning(s)")
    if report.errors:
        print("Note: the model has validation errors; they are listed at the end of the document.")


if __name__ == "__main__":
    main()
