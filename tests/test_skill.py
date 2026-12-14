"""Tests for the validator, renderer and packaging. Run with:  pytest -q"""
import copy
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "plugins" / "archway" / "skills" / "archway"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

from validate_model import validate, check_evidence  # noqa: E402

EXAMPLE = ROOT / "examples" / "support-copilot" / "model.yaml"
BASELINE = ROOT / "examples" / "support-copilot" / "baseline-v0.3.yaml"
STARTER = ROOT / "templates" / "model.starter.yaml"


def load(p):
    return yaml.safe_load(Path(p).read_text())


def rules(report):
    return {i["rule"] for i in report.errors}


@pytest.fixture
def model():
    return copy.deepcopy(load(EXAMPLE))


# ---------- validator ----------
@pytest.mark.parametrize("path,level", [(EXAMPLE, "lld"), (BASELINE, "hla"), (STARTER, "hla"),
                                        (SKILL / "assets" / "example-model.yaml", "lld")])
def test_shipped_models_pass(path, level):
    assert validate(load(path), level).errors == []


def test_zone_crossing_flow_without_auth_fails(model):
    next(f for f in model["flows"] if f["id"] == "F-06")["auth"] = "none"
    assert "flow-auth" in rules(validate(model, "hla"))


def test_waiver_silences_flow_auth(model):
    next(f for f in model["flows"] if f["id"] == "F-06")["auth"] = "none"
    model["waivers"].append({"rule": "flow-auth", "target": "F-06", "reason": "test", "owner": "tester"})
    rep = validate(model, "hla")
    assert "flow-auth" not in rules(rep) and any(w["rule"] == "flow-auth" for w in rep.waived)


def test_irreversible_tool_needs_human_approval(model):
    tool = next(c for c in model["components"] if c["id"] == "refund-propose-tool")
    tool["side_effects"], tool["human_approval"] = "irreversible", False
    assert "irreversible-tool-approval" in rules(validate(model, "hla"))


def test_agentic_component_needs_llm_threat(model):
    model["threats"] = [t for t in model["threats"] if t["target"] != "order-lookup-tool"]
    assert "agent-threats" in rules(validate(model, "hla"))


def test_high_residual_needs_owner(model):
    t = model["threats"][0]
    t["residual"] = "high"
    t.pop("owner", None)
    assert "high-residual-owner" in rules(validate(model, "hla"))


def test_dangling_reference(model):
    model["flows"][0]["to"] = "does-not-exist"
    assert "dangling-ref" in rules(validate(model, "hla"))


def test_scenario_must_reference_flows(model):
    model["scenarios"][0]["steps"].append({"flow": "F-404"})
    assert "dangling-ref" in rules(validate(model, "hla"))


def test_as_is_mode_requires_evidence(model):
    model["meta"]["mode"] = "as-is"
    assert "evidence" in rules(validate(model, "hla"))


def test_evidence_drift(tmp_path):
    (tmp_path / "svc").mkdir()
    (tmp_path / "svc" / "pom.xml").write_text("<project/>")
    m = {"components": [{"id": "a", "evidence": ["svc/pom.xml"]}, {"id": "b", "evidence": ["gone/**/*.java"]}]}
    assert check_evidence(m, tmp_path) == [("b", "gone/**/*.java")]
    outside = {"components": [{"id": "c", "evidence": ["../../etc/passwd"]}]}
    assert check_evidence(outside, tmp_path)[0][0] == "c"


def test_payload_has_no_raw_angle_brackets(tmp_path):
    out = render(tmp_path)
    html = (out / "architecture.html").read_text()
    payload = re.search(r'id="model-data">(.*?)</script>', html, re.S).group(1)
    assert "<" not in payload and ">" not in payload


# ---------- renderer ----------
def render(tmp_path, *extra):
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(SKILL / "scripts" / "render.py"), str(EXAMPLE), "--out", str(out), *extra],
                   check=True, capture_output=True)
    return out


def embedded_model(html):
    m = re.search(r'<script type="application/json" id="model-data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1))


def test_render_outputs(tmp_path):
    out = render(tmp_path)
    md = (out / "ARCHITECTURE.md").read_text()
    html = (out / "architecture.html").read_text()
    assert "## 16. Traceability" in md and "```mermaid" in md
    data = embedded_model(html)
    assert len(data["components"]) == len(load(EXAMPLE)["components"])
    assert data["hasBaseline"] is False and data["report"]["errors"] == []
    assert "elkjs@" in html and 'id="map"' in html


def test_render_delta(tmp_path):
    out = render(tmp_path, "--baseline", str(BASELINE))
    data = embedded_model((out / "architecture.html").read_text())
    status = {c["id"]: c.get("status") for c in data["components"]}
    assert data["hasBaseline"] is True
    assert status["model-gateway"] == "new" and status["conversation-svc"] == "changed"
    assert "## 17. Delta against baseline" in (out / "ARCHITECTURE.md").read_text()


def test_render_escapes_script_tags(tmp_path):
    m = load(EXAMPLE)
    m["context"]["problem"] = "</script><script>alert(1)</script>"
    p = tmp_path / "evil.yaml"
    p.write_text(yaml.safe_dump(m))
    out = tmp_path / "o"
    subprocess.run([sys.executable, str(SKILL / "scripts" / "render.py"), str(p), "--out", str(out)], check=True)
    html = (out / "architecture.html").read_text()
    payload = re.search(r'id="model-data">(.*?)</script>', html, re.S).group(1)
    assert "</script>" not in payload and embedded_model(html)["context"]["problem"].startswith("</script>")


# ---------- packaging ----------
def test_build_skill(tmp_path):
    from build_skill import build
    names = zipfile.ZipFile(build(tmp_path)).namelist()
    assert "archway/SKILL.md" in names
    assert "archway/assets/viewer.js" in names
    assert not any("__pycache__" in n for n in names)


def test_skill_frontmatter():
    text = (SKILL / "SKILL.md").read_text()
    fm = yaml.safe_load(text.split("---")[1])
    assert fm["name"] == "archway" and 50 < len(fm["description"]) <= 1024


def test_manifests_agree():
    mp = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    pj = json.loads((ROOT / "plugins" / "archway" / ".claude-plugin" / "plugin.json").read_text())
    entry = mp["plugins"][0]
    assert entry["name"] == pj["name"] == "archway"
    assert (ROOT / entry["source"]).is_dir()


def test_build_skill_is_reproducible(tmp_path):
    from build_skill import build
    a = build(tmp_path / "a").read_bytes()
    b = build(tmp_path / "b").read_bytes()
    assert a == b


# ---------- validator hardening (review findings) ----------
def _rules_after(model, level="hla"):
    rep = validate(model, level)
    return {i["rule"] for i in rep.errors}, rep


def test_enums_are_case_insensitive_and_unknown_values_fail(model):
    agent = next(c for c in model["components"] if c["id"] == "support-agent")
    agent["kind"] = "Agent"
    model["threats"] = [t for t in model["threats"] if t["target"] != "support-agent"]
    rules, _ = _rules_after(model)
    assert "agent-threats" in rules  # "Agent" no longer skips the agentic-threat rule
    model["components"][0]["layer"] = "dta"
    model["meta"]["mode"] = "asis"
    model["threats"][0]["category"] = "Q"
    rules, _ = _rules_after(model)
    assert {"unknown-value", "threat-category"} <= rules


def test_irreversible_mcp_server_and_capitalised_side_effects(model):
    tool = next(c for c in model["components"] if c["id"] == "refund-propose-tool")
    tool["side_effects"], tool["human_approval"] = "Irreversible", False
    assert "irreversible-tool-approval" in _rules_after(model)[0]
    tool["kind"], tool["human_approval"] = "MCP-Server", "yes"   # not the boolean true
    assert "irreversible-tool-approval" in _rules_after(model)[0]


def test_weak_auth_and_encryption_values_fail(model):
    f = next(f for f in model["flows"] if f["id"] == "F-06")
    f["auth"], f["encryption"] = "anonymous", "plaintext"
    rules, _ = _rules_after(model)
    assert {"flow-auth", "flow-encryption"} <= rules
    f["auth"], f["encryption"] = "public key (mTLS client cert)", "TLS 1.3"
    rules, _ = _rules_after(model)
    assert "flow-auth" not in rules and "flow-encryption" not in rules


def test_uppercase_level_runs_lld_rules(model):
    model["sequences"] = []
    _, rep = _rules_after(model, "LLD")
    assert any(i["rule"] == "lld-sequences" for i in rep.warns)


def test_waivers_need_reason_owner_and_expire(model):
    f = next(f for f in model["flows"] if f["id"] == "F-06")
    f["auth"] = "none"
    model["waivers"] = [{"rule": "flow-auth", "target": "F-06"}]
    rules, _ = _rules_after(model)
    assert {"waiver-incomplete", "flow-auth"} <= rules
    model["waivers"] = [{"rule": "flow-auth", "target": "F-06", "reason": "r", "owner": "o", "expires": "2001-01-01"}]
    rules, rep = _rules_after(model)
    assert "flow-auth" in rules and any(i["rule"] == "waiver-expired" for i in rep.warns)


def test_malformed_input_does_not_crash():
    rep = validate({"meta": {"name": "x"}, "components": ["oops", {"id": 7, "kind": "service"}], "flows": "nope"}, "hla")
    assert "malformed" in {i["rule"] for i in rep.errors}
    assert validate([], "hla").errors


def test_drift_only_cli(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    m = {"meta": {"name": "x", "mode": "as-is"}, "components": [{"id": "c", "evidence": ["a.txt", "gone.txt"]}]}
    p = tmp_path / "m.json"
    p.write_text(json.dumps(m))
    r = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate_model.py"), str(p), "--repo", str(tmp_path),
                        "--drift-only"], capture_output=True, text=True)
    assert r.returncode == 1 and "gone.txt" in r.stdout and "qa-measurable" not in r.stdout
    (tmp_path / "gone.txt").write_text("back")
    r = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate_model.py"), str(p), "--repo", str(tmp_path),
                        "--drift-only"], capture_output=True, text=True)
    assert r.returncode == 0


def test_list_valued_refs_and_string_lists_do_not_crash(tmp_path):
    m = yaml.safe_load(EXAMPLE.read_text())
    m["components"][0]["zone"] = ["a", "b"]
    m["components"][0]["evidence"] = "src/main.py"
    m["flows"][0]["from"] = {"x": 1}
    rep = validate(m, "hla")
    assert sum(1 for e in rep.errors if e["rule"] == "malformed") == 2


def test_evidence_with_brackets_is_a_literal_path(tmp_path):
    (tmp_path / "app" / "[slug]").mkdir(parents=True)
    (tmp_path / "app" / "[slug]" / "page.tsx").write_text("x")
    assert check_evidence({"components": [{"id": "w", "evidence": ["app/[slug]/page.tsx#L1"]}]}, tmp_path) == []
    assert check_evidence({"components": [{"id": "w", "evidence": "app/missing.tsx"}]}, tmp_path) == [("w", "app/missing.tsx")]


def test_evidence_through_a_symlink_out_of_the_repo_is_drift(tmp_path):
    (tmp_path / "rootlink").symlink_to("/")
    assert check_evidence({"components": [{"id": "x", "evidence": ["rootlink/etc/hostname"]}]}, tmp_path) != []


def test_flow_ids_cannot_inject_mermaid(tmp_path):
    m = yaml.safe_load(EXAMPLE.read_text())
    m["flows"][0]["id"] = 'F-1"| n_x\nclick n_api href "javascript:alert(1)"\n%%'
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(m))
    subprocess.run([sys.executable, str(SKILL / "scripts" / "render.py"), str(p), "--out", str(tmp_path / "o")], check=True,
                   capture_output=True)
    md = (tmp_path / "o" / "ARCHITECTURE.md").read_text()
    assert "\nclick n_api" not in md and 'javascript:alert(1)"\n' not in md
