#!/usr/bin/env python3
"""Validate an architecture model (YAML or JSON) against the archway rules.

Usage:
    python validate_model.py model.yaml [--level hla|lld] [--json] [--repo PATH]

Exit code 0 when there are no ERRORs (WARNs allowed), 1 otherwise.
Rules are documented in references/model-schema.md.
"""
import argparse
import json
import sys
from pathlib import Path

AGENTIC_KINDS = {"agent", "llm", "tool", "mcp-server"}
INTERFACE_KINDS = {"service", "agent", "tool", "gateway", "function", "bff", "mcp-server"}
DATA_KINDS = {"datastore", "vector-store", "object-store", "cache", "stream", "queue"}
CLASS_RANK = {"public": 0, "internal": 1, "confidential": 2, "restricted": 3}
WAIVABLE_ERRORS = {"flow-auth", "flow-encryption"}


def load(path):
    text = Path(path).read_text(encoding="utf-8")
    if path.endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            sys.exit("PyYAML is not installed: pip install pyyaml (or use a .json model)")
        return yaml.safe_load(text) or {}
    return json.loads(text)


class Report:
    def __init__(self, waivers):
        self.items = []
        self.waived = []
        self.waivers = {(w.get("rule"), w.get("target")) for w in waivers or []}

    def add(self, severity, rule, target, msg):
        if (rule, target) in self.waivers and (severity == "WARN" or rule in WAIVABLE_ERRORS):
            self.waived.append({"severity": severity, "rule": rule, "target": target, "message": msg})
            return
        self.items.append({"severity": severity, "rule": rule, "target": target, "message": msg})

    @property
    def errors(self):
        return [i for i in self.items if i["severity"] == "ERROR"]

    @property
    def warns(self):
        return [i for i in self.items if i["severity"] == "WARN"]


def unknown(v):
    """Missing, or explicitly not known yet ("unknown (verify)", "TODO", "not configured")."""
    t = str(v or "").strip().lower()
    return t in ("", "none", "n/a") or t.startswith(("unknown", "todo", "tbd", "not configured", "none (", "none,"))


def empty(v):
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def check_evidence(model, repo):
    """Living-architecture drift check: every cited evidence path must still exist in the repo."""
    import glob
    out = []
    root = Path(repo).resolve()
    for c in model.get("components") or []:
        for ev in c.get("evidence") or []:
            rel = str(ev).split("#")[0].split(":")[0].strip()
            if not rel:
                continue
            if Path(rel).is_absolute() or ".." in Path(rel).parts:
                out.append((c.get("id", "?"), rel + " (must be a path inside the repo)"))
                continue
            hits = glob.glob(str(root / rel), recursive=True) if any(ch in rel for ch in "*?[") else \
                ([rel] if (root / rel).exists() else [])
            if not hits:
                out.append((c.get("id", "?"), rel))
    return out


def validate(model, level, repo=None):
    lld = level == "lld"
    r = Report(model.get("waivers"))
    meta = model.get("meta") or {}
    mode = meta.get("mode", "greenfield")

    zones = {z["id"]: z for z in model.get("zones") or [] if "id" in z}
    actors = {a["id"]: a for a in model.get("actors") or [] if "id" in a}
    comps = {c["id"]: c for c in model.get("components") or [] if "id" in c}
    flows = {f["id"]: f for f in model.get("flows") or [] if "id" in f}
    threats = model.get("threats") or []
    decisions = model.get("decisions") or []
    tests = model.get("tests") or []
    qas = {q["id"]: q for q in model.get("quality_attributes") or [] if "id" in q}

    # ---- ids ----
    seen = {}
    for section in ("zones", "actors", "components", "flows", "threats", "decisions",
                    "tests", "quality_attributes", "requirements", "sequences", "scenarios"):
        for item in model.get(section) or []:
            iid = item.get("id")
            if not iid:
                r.add("ERROR", "unique-ids", section, f"an item in '{section}' has no id")
                continue
            if iid in seen:
                r.add("ERROR", "unique-ids", iid, f"id '{iid}' used in both {seen[iid]} and {section}")
            seen[iid] = section

    nodes = {**actors, **comps}
    all_ids = set(seen)

    # ---- meta/context ----
    if empty(meta.get("name")):
        r.add("ERROR", "meta", "meta", "meta.name is required")
    ctx = model.get("context") or {}
    if empty(ctx.get("problem")):
        r.add("ERROR", "context", "context", "context.problem is required")
    if empty(ctx.get("goals")):
        r.add("ERROR", "context", "context", "context.goals is required")
    if empty(ctx.get("assumptions")) and mode != "as-is":
        r.add("WARN", "context", "context", "no assumptions recorded; hidden assumptions are the commonest review finding")

    # ---- QAs ----
    if not qas:
        r.add("WARN" if mode == "as-is" else "ERROR", "qa-measurable", "quality_attributes",
              "at least one quality attribute is required" + (" (as-is: add the ones the system must meet)" if mode == "as-is" else ""))
    for q in qas.values():
        if empty(q.get("target")) or empty(q.get("measure")):
            r.add("ERROR", "qa-measurable", q["id"], "quality attribute needs a measurable target and a measure")

    # ---- zones ----
    if not zones:
        r.add("ERROR", "zones", "zones", "define at least one trust zone")

    # ---- actors ----
    for a in actors.values():
        if a.get("zone") and a["zone"] not in zones:
            r.add("ERROR", "dangling-ref", a["id"], f"actor zone '{a['zone']}' does not exist")

    # ---- components ----
    for c in comps.values():
        cid = c["id"]
        for f in ("layer", "kind", "zone", "owner", "responsibility"):
            if empty(c.get(f)):
                r.add("ERROR", "component-required-fields", cid, f"component missing '{f}'")
        if c.get("zone") and c["zone"] not in zones:
            r.add("ERROR", "dangling-ref", cid, f"zone '{c['zone']}' does not exist")
        if c.get("parent") and c["parent"] not in comps:
            r.add("ERROR", "dangling-ref", cid, f"parent '{c['parent']}' does not exist")
        if mode == "as-is" and c.get("status") != "unverified" and empty(c.get("evidence")):
            r.add("ERROR", "evidence", cid, "as-is mode: cite evidence (file paths) or mark status: unverified")
        kind = c.get("kind")
        if kind == "agent":
            if empty(c.get("autonomy")):
                r.add("WARN", "agent-autonomy", cid, "agent should declare autonomy (assistive|supervised|autonomous)")
            if empty(c.get("tools")):
                r.add("WARN", "agent-autonomy", cid, "agent should list its tools (or [] explicitly via waiver)")
            for t in c.get("tools") or []:
                if t not in comps:
                    r.add("ERROR", "dangling-ref", cid, f"tool '{t}' is not a component")
        if kind == "tool":
            if c.get("side_effects") == "irreversible" and not c.get("human_approval"):
                r.add("ERROR", "irreversible-tool-approval", cid,
                      "irreversible tool needs human_approval: true (or a scoped, reversible redesign)")
            if empty(c.get("side_effects")):
                r.add("WARN", "tool-side-effects", cid, "tool should declare side_effects (none|reversible|irreversible)")
        if lld and kind in DATA_KINDS and kind not in ("queue",):
            if empty(c.get("encryption_at_rest")) or (kind not in ("cache",) and empty(c.get("backup"))):
                r.add("WARN", "datastore-protection", cid, "declare encryption_at_rest and backup")
        if lld and kind in INTERFACE_KINDS and empty(c.get("interfaces")) and c.get("status") != "removed":
            r.add("WARN", "lld-interfaces", cid, "LLD: describe interfaces (name, style, contract)")

    # ---- flows ----
    def zone_of(nid):
        n = nodes.get(nid) or {}
        return n.get("zone")

    def cls(v):
        return CLASS_RANK.get(str(v).lower(), 1) if v else 1

    crossing = set()
    for f in flows.values():
        fid = f["id"]
        for end in ("from", "to"):
            if f.get(end) not in nodes:
                r.add("ERROR", "dangling-ref", fid, f"flow {end} '{f.get(end)}' is not an actor or component")
        za, zb = zone_of(f.get("from")), zone_of(f.get("to"))
        crosses = za and zb and za != zb
        if crosses:
            crossing.add(fid)
            if unknown(f.get("auth")):
                r.add("ERROR", "flow-auth", fid, f"crosses {za}→{zb} without known authentication ({f.get('auth') or 'none'})")
        if (crosses or cls(f.get("data_classification")) >= 2) and unknown(f.get("encryption")):
            r.add("ERROR", "flow-encryption", fid, f"zone-crossing or confidential flow needs encryption in transit "
                                                   f"({f.get('encryption') or 'none'})")
        if empty(f.get("protocol")):
            r.add("WARN", "flow-protocol", fid, "flow has no protocol")

    # ---- threats ----
    targeted = set()
    agentic_covered = set()
    for t in threats:
        tid = t.get("id", "?")
        tgt = t.get("target")
        if tgt not in all_ids:
            r.add("ERROR", "dangling-ref", tid, f"threat target '{tgt}' does not exist")
        targeted.add(tgt)
        cat = str(t.get("category") or "").upper()
        if not cat:
            r.add("ERROR", "threat-category", tid, "threat needs a category (STRIDE letter, LLMxx or AGENT-*)")
        if cat.startswith("LLM") or cat.startswith("AGENT"):
            agentic_covered.add(tgt)
            if tgt in flows:
                agentic_covered.update({flows[tgt].get("from"), flows[tgt].get("to")})
        if empty(t.get("controls")):
            r.add("WARN", "threat-controls", tid, "threat has no controls")
        if str(t.get("residual", "")).lower() == "high" and empty(t.get("owner")):
            r.add("ERROR", "high-residual-owner", tid, "high residual risk needs an accountable owner")
        for test in t.get("tests") or []:
            if test not in all_ids:
                r.add("ERROR", "dangling-ref", tid, f"test '{test}' does not exist")

    for c in comps.values():
        if c.get("kind") in AGENTIC_KINDS and c["id"] not in agentic_covered and c.get("status") != "removed":
            r.add("ERROR", "agent-threats", c["id"],
                  "agentic component needs at least one LLMxx/AGENT-* threat (e.g. prompt injection, excessive agency)")

    for fid in crossing:
        f = flows[fid]
        if not ({fid, f.get("from"), f.get("to")} & targeted):
            r.add("WARN", "zone-crossing-threat", fid, "zone-crossing flow has no threat analysed on it or its endpoints")

    # ---- decisions ----
    driven, tested = set(), set()
    for d in decisions:
        did = d.get("id", "?")
        for q in d.get("drivers") or []:
            if q not in all_ids:
                r.add("ERROR", "dangling-ref", did, f"driver '{q}' does not exist")
            driven.add(q)
        for a in d.get("affects") or []:
            if a not in all_ids:
                r.add("ERROR", "dangling-ref", did, f"affects '{a}' does not exist")
        if empty(d.get("options")) and d.get("status") != "superseded":
            r.add("WARN", "adr-options", did, "ADR lists no alternatives considered")

    for t in tests:
        for v in t.get("verifies") or []:
            if v not in all_ids:
                r.add("ERROR", "dangling-ref", t.get("id", "?"), f"verifies '{v}' does not exist")
            tested.add(v)

    for sc in model.get("scenarios") or []:
        for step in sc.get("steps") or []:
            fid = step.get("flow") if isinstance(step, dict) else step
            if fid not in flows:
                r.add("ERROR", "dangling-ref", sc.get("id", "?"), f"scenario step flow '{fid}' does not exist")

    if lld:
        for q in qas.values():
            if q.get("rank") in (1, 2, 3):
                if q["id"] not in driven:
                    r.add("WARN", "top-qa-traced", q["id"], "top-ranked QA is not a driver of any ADR")
                if q["id"] not in tested:
                    r.add("WARN", "top-qa-traced", q["id"], "top-ranked QA is not verified by any test")
        if empty(model.get("sequences")):
            r.add("WARN", "lld-sequences", "sequences", "LLD: add sequence diagrams for critical flows")
        if empty(model.get("sdlc")):
            r.add("WARN", "sdlc", "sdlc", "LLD: add the sdlc section (pipeline, tests, release)")

    if repo:
        for cid, rel in check_evidence(model, repo):
            r.add("ERROR", "evidence-drift", cid, f"evidence '{rel}' no longer exists in the repo; update the model")

    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--level", choices=["hla", "lld"], default=None,
                    help="gate level (defaults to meta.level, else hla)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--repo", help="repo root: fail when cited evidence paths no longer exist (drift check for CI)")
    args = ap.parse_args()

    model = load(args.model)
    level = args.level or (model.get("meta") or {}).get("level", "hla")
    rep = validate(model, level, args.repo)

    if args.json:
        print(json.dumps({"level": level, "errors": rep.errors, "warnings": rep.warns,
                          "waived": rep.waived}, indent=2))
    else:
        print(f"Validating {args.model} at {level.upper()} gate")
        for i in rep.errors + rep.warns:
            print(f"  {i['severity']:5} [{i['rule']}] {i['target']}: {i['message']}")
        for i in rep.waived:
            print(f"  WAIVED [{i['rule']}] {i['target']}: {i['message']}")
        print(f"Result: {len(rep.errors)} error(s), {len(rep.warns)} warning(s), {len(rep.waived)} waived")
        print("PASS" if not rep.errors else "FAIL")
    sys.exit(1 if rep.errors else 0)


if __name__ == "__main__":
    main()
