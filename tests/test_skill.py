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
    model["waivers"].append({"rule": "flow-auth", "target": "F-06", "reason": "test"})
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
