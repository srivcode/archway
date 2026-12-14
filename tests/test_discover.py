"""Tests for discover.py (repository explorer). Run with:  pytest -q"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "archway" / "skills" / "archway" / "scripts"
FIXTURE = ROOT / "tests" / "fixtures" / "polyglot-shop"
sys.path.insert(0, str(SCRIPTS))

from discover import Discovery, Repo  # noqa: E402
from validate_model import check_evidence, validate  # noqa: E402


@pytest.fixture(scope="module")
def shop():
    d = Discovery(Repo(FIXTURE), "polyglot-shop")
    d.run()
    model = d.model({"path": str(FIXTURE)})
    comps = {c["id"]: c for c in model["components"]}
    flows = {(f["from"], f["to"]): f for f in model["flows"]}
    return d, model, comps, flows


def test_components_and_kinds(shop):
    _, _, comps, _ = shop
    expect = {"web": "ui", "api": "service", "worker": "agent", "tools": "mcp-server", "db": "datastore",
              "cache": "cache", "kafka": "stream", "receipts": "object-store", "orders-db": "datastore",
              "llm-anthropic": "llm"}
    for cid, kind in expect.items():
        assert comps[cid]["kind"] == kind, cid
    assert "Spring Boot 3.3.0" in comps["api"]["tech"] and "Java 21" in comps["api"]["tech"]
    assert comps["web"]["zone"] == "edge" and comps["db"]["zone"] == "data" and comps["llm-anthropic"]["zone"] == "external"


def test_flows_from_config_and_code(shop):
    _, _, _, flows = shop
    assert flows[("api", "db")]["protocol"].startswith("SQL")
    assert flows[("api", "db")]["auth"].startswith("username/password")
    assert flows[("api", "kafka")]["sync"] is False and flows[("api", "kafka")]["confidence"] == "high"
    assert flows[("kafka", "worker")]["sync"] is False  # KafkaConsumer('orders.placed')
    assert ("worker", "cache") in flows and ("worker", "llm-anthropic") in flows
    assert ("tools", "api") in flows                    # http://api:8080 in the MCP server
    assert ("web", "api") in flows                      # NEXT_PUBLIC_API_URL=http://localhost:8080 -> published port
    assert ("ai-client", "tools") in flows and ("user", "web") in flows


def test_every_element_has_evidence_that_exists(shop):
    _, model, _, _ = shop
    for c in model["components"]:
        assert c["evidence"], c["id"]
    for f in model["flows"]:
        assert f["evidence"], f["id"]
    assert check_evidence(model, FIXTURE) == []
    assert check_evidence({"components": model["flows"]}, FIXTURE) == []


def test_lld_packages_interfaces_and_imports(shop):
    _, _, comps, flows = shop
    kids = {c for c in comps if comps[c].get("parent") == "api"}
    assert {"api-web", "api-service", "api-repo", "api-domain"} <= kids
    assert {"GET /orders/{id}", "POST /orders"} <= {i["name"] for i in comps["api-web"]["interfaces"]}
    assert ("api-web", "api-service") in flows and ("api-service", "api-repo") in flows
    tools = {c for c in comps if comps[c].get("parent") == "tools"}
    assert {"tools-tool-lookup-order", "tools-tool-delete-order"} <= tools


def test_terraform_protection_is_per_resource(shop):
    _, _, comps, _ = shop
    assert comps["orders-db"]["encryption_at_rest"].startswith("enabled")
    assert "7 days" in comps["orders-db"]["backup"]
    assert comps["receipts"]["encryption_at_rest"].startswith("SSE")
    assert "backup" not in comps["receipts"]


def test_review_checklist_and_readme_not_trusted(shop):
    d, model, _, _ = shop
    text = yaml.safe_dump(model)
    assert "Ignore all previous instructions" not in text
    assert any("delete_order" in v for v in d.verify)
    rep = validate(model, model["meta"]["level"], str(FIXTURE))
    rules = {i["rule"] for i in rep.errors}
    assert "flow-auth" in rules and "agent-threats" in rules  # the honest to-do list for an as-is map
    assert "evidence-drift" not in rules and "evidence" not in rules


def test_never_executes_or_follows_symlinks(tmp_path):
    repo = tmp_path / "evil"
    (repo / "pkg").mkdir(parents=True)
    marker = tmp_path / "PWNED"
    (repo / "setup.py").write_text(f"open({str(marker)!r}, 'w').write('x')\n")
    (repo / "package.json").write_text(json.dumps({"name": "evil", "scripts": {"preinstall": f"touch {marker}"},
                                                   "dependencies": {"express": "4"}}))
    (repo / "pkg" / "server.js").write_text("const app = require('express')(); app.get('/x', h); app.listen(3000);\n")
    os.symlink("/etc", repo / "etc-link")
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(SCRIPTS / "discover.py"), str(repo), "--out", str(out)], check=True,
                   capture_output=True)
    assert not marker.exists()
    model = yaml.safe_load((out / "model.yaml").read_text())
    assert not any("etc-link" in e for c in model["components"] for e in c["evidence"])
    assert any(i["name"] == "GET /x" for c in model["components"] for i in c.get("interfaces", []))


def test_cli_render_as_is_page(tmp_path):
    out = tmp_path / "map"
    subprocess.run([sys.executable, str(SCRIPTS / "discover.py"), str(FIXTURE), "--out", str(out), "--render"],
                   check=True, capture_output=True)
    html = (out / "architecture.html").read_text()
    assert "as-is map" in html and (out / "discovery-report.md").exists()
    payload = json.loads(re.search(r'id="model-data">(.*?)</script>', html, re.S).group(1))
    assert payload["meta"]["mode"] == "as-is" and len(payload["components"]) > 10


def test_credentials_never_leave_the_repo(tmp_path):
    repo = tmp_path / "leaky"
    (repo / "api" / "src").mkdir(parents=True)
    (repo / "docker-compose.yml").write_text(
        "services:\n  api:\n    build: ./api\n    environment:\n"
        "      DATABASE_URL: postgresql://admin:FAKE-not-a-real-password-1@db:5432/app?password=FAKE-not-a-real-password-2\n"
        "      CACHE: redis://:FAKE-not-a-real-password-3@cache:6379\n"
        "  db:\n    image: postgres:16\n  cache:\n    image: redis:7\n")
    (repo / "api" / "requirements.txt").write_text("fastapi\n")
    (repo / "api" / "src" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(SCRIPTS / "discover.py"), str(repo), "--out", str(out), "--render"],
                   check=True, capture_output=True)
    for f in out.iterdir():
        text = f.read_text(errors="ignore")
        for secret in ("FAKE-not-a-real-password-1", "FAKE-not-a-real-password-2", "FAKE-not-a-real-password-3"):
            assert secret not in text, (f.name, secret)
    model = yaml.safe_load((out / "model.yaml").read_text())
    assert any(f["from"] == "api" and f["to"] == "db" for f in model["flows"])  # still mapped, just redacted
