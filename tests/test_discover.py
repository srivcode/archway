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


def _map(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    d = Discovery(Repo(tmp_path), "t")
    d.run()
    m = d.model({"path": str(tmp_path)})
    return m, {c["id"]: c for c in m["components"]}, {(f["from"], f["to"]): f for f in m["flows"]}


def test_odd_yaml_never_crashes(tmp_path):
    m, comps, _ = _map(tmp_path, {
        "docker-compose.yml": "services:\n  123: {image: redis}\n  bad: notadict\n",
        "ops/docker-compose.yml": "services:\n  - web: {image: nginx}\n",
        "broken/compose.yaml": "services: [\n",
        "k8s/a.yaml": "apiVersion: v1\nkind: List\nitems:\n- kind: Deployment\n  metadata: {name: 42}\n"
                      "  spec: {template: {spec: {containers: [{image: x}]}}}\n- kind: Service\n  metadata: [oops]\n",
        "k8s/b.yaml": "apiVersion: v1\nkind: Deployment\nmetadata: null\n---\n- just\n- a list\n",
        "k8s/c.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: c}\nspec: [1, 2]\n---\n"
                      "apiVersion: v1\nkind: Ingress\nmetadata: {name: i}\nspec: {rules: [x, {http: {paths: [1]}}]}\n",
    })
    assert {"123", "42", "web", "c"} <= set(comps)


def test_compose_files_merge_and_extends(tmp_path):
    _, comps, flows = _map(tmp_path, {
        "docker-compose.yml": "services:\n  api:\n    build: ./api\n    environment: {REDIS_URL: 'redis://cache:6379'}\n"
                              "  cache: {image: redis:7}\n",
        "docker-compose.override.yml": "services:\n  api:\n    ports: ['8080:8080']\n",
        "docker-compose.worker.yml": "services:\n  worker:\n    extends: {file: docker-compose.yml, service: api}\n",
        "api/requirements.txt": "fastapi\n", "api/main.py": "app = FastAPI()\n",
    })
    assert ("api", "cache") in flows, "override file must not wipe the base file's environment"
    assert ("worker", "cache") in flows, "extends must inherit the base service's environment"


def test_service_addr_without_scheme_and_grpc(tmp_path):
    _, _, flows = _map(tmp_path, {
        "docker-compose.yml": "services:\n  frontend:\n    build: ./frontend\n    environment:\n"
                              "      CATALOG_SERVICE_ADDR: catalog:3550\n  catalog: {build: ./catalog}\n",
        "frontend/go.mod": "module frontend\n", "frontend/main.go": "package main\n",
        "catalog/go.mod": "module catalog\n", "catalog/main.go": "package main\n",
        "protos/demo.proto": "service Catalog { rpc List(Empty) returns (Empty); }\n",
    })
    assert flows[("frontend", "catalog")]["protocol"] == "gRPC"


def test_reserved_ids_do_not_collide_with_actors_or_zones(tmp_path):
    m, comps, _ = _map(tmp_path, {
        "docker-compose.yml": "services:\n  user: {build: ./user}\n  data: {image: postgres:16}\n",
        "user/go.mod": "module user\n", "user/main.go": "package main\n",
    })
    assert "user-svc" in comps and "data-svc" in comps and "user" not in comps
    ids = [c["id"] for c in m["components"]] + [a["id"] for a in m["actors"]] + [z["id"] for z in m["zones"]]
    assert len(ids) == len(set(ids))


def test_dependency_names_in_comments_or_metadata_do_not_count(tmp_path):
    _, comps, _ = _map(tmp_path, {
        "svc/package.json": json.dumps({"name": "svc", "description": "not an openai or langchain app",
                                        "dependencies": {"express": "4"}, "scripts": {"start": "node index.js"}}),
        "svc/index.js": "app.listen(3000)\n",
        "py/requirements.txt": "# anthropic  (removed)\nflask\n", "py/app.py": "app = Flask(__name__)\n",
    })
    assert not any(c["kind"] == "llm" for c in comps.values())
    assert comps["svc"]["kind"] == "service"


def test_examples_tests_and_commented_endpoints_are_ignored(tmp_path):
    _, comps, flows = _map(tmp_path, {
        "api/requirements.txt": "fastapi\n",
        "api/main.py": "# OLD = 'http://legacy:9000'\napp = FastAPI()\n",
        "api/settings.yaml": "# cache: redis://old-cache:6379\n",
        "examples/demo/requirements.txt": "flask\n", "examples/demo/app.py": "app = Flask(__name__)\n",
        "e2e/package.json": json.dumps({"dependencies": {"react": "18"}}),
        "legacy/go.mod": "module legacy\n", "legacy/main.go": "package main\n",
    })
    assert "demo" not in comps and "e2e" not in comps
    assert ("api", "legacy") not in flows


def test_root_module_with_agent_survives_and_csproj_names(tmp_path):
    _, comps, _ = _map(tmp_path, {
        "pyproject.toml": "[project]\nname = 'helper'\ndependencies = ['anthropic', 'langgraph']\n",
        "agent.py": "if __name__ == '__main__':\n    pass\n",
        "svc/package.json": json.dumps({"name": "svc", "dependencies": {"express": "4"}}),
        "svc/index.js": "app.listen(1)\n",
        "Billing/Billing.Api.csproj": "<Project><PropertyGroup><AssemblyName>BillingApi</AssemblyName></PropertyGroup>"
                                      "<ItemGroup><PackageReference Include=\"Microsoft.AspNetCore.App\" /></ItemGroup></Project>",
        "Billing/Program.cs": "public static void Main(string[] a) {}\n",
    })
    assert any(c["kind"] == "agent" for c in comps.values()), "root agent module was dropped"
    assert "billingapi" in comps


def test_infra_images_never_become_code_modules(tmp_path):
    _, comps, _ = _map(tmp_path, {
        "docker-compose.yml": "services:\n  postgres: {image: 'postgres:16'}\n",
        "postgres/package.json": json.dumps({"name": "postgres", "dependencies": {"express": "4"}}),
        "postgres/index.js": "app.listen(1)\n",
    })
    assert comps["postgres"]["kind"] == "datastore"


def test_kubernetes_loadbalancer_is_exposed(tmp_path):
    m, comps, flows = _map(tmp_path, {
        "k8s/app.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: shop}\nspec:\n  template:\n    metadata: {labels: {app: shop}}\n"
                        "    spec: {containers: [{name: shop, image: 'shop:1'}]}\n---\n"
                        "kind: Service\nmetadata: {name: shop-lb}\nspec: {type: LoadBalancer, selector: {app: shop}}\n",
    })
    assert any(f["to"] == "shop" and f["from"] in {a["id"] for a in m["actors"]} for f in m["flows"])


def test_terraform_filters_before_cap_and_unique_ids(tmp_path):
    tf = "".join(f'resource "aws_iam_policy" "p{i}" {{}}\n' for i in range(80))
    tf += 'resource "aws_s3_bucket" "this" {}\nresource "aws_sqs_queue" "this" {}\n'
    _, comps, _ = _map(tmp_path, {"infra/main.tf": tf})
    kinds = sorted(c["kind"] for c in comps.values())
    assert "object-store" in kinds and "queue" in kinds and len({c["id"] for c in comps.values()}) == len(comps)


def test_passwords_with_slashes_and_remote_tokens_never_leak(tmp_path):
    from discover import normalize_url
    _, comps, flows = _map(tmp_path, {
        "docker-compose.yml": "services:\n  api:\n    build: ./api\n    environment:\n"
                              "      DB: postgresql://admin:FAKE/b64+pw@db:5432/app?sslmode=disable\n"
                              "      Q: amqp://guest:gu/est@mq:5672\n      ORA: jdbc:oracle:thin:scott/FAKEtiger@ora:1521/x\n"
                              "      TOKEN_URL: https://h/x?api_key=FAKEKEY\n"
                              "  db: {image: postgres:16}\n  mq: {image: rabbitmq:3}\n",
        "api/requirements.txt": "flask\n", "api/app.py": "app = Flask(__name__)\n",
    })
    dumped = yaml.safe_dump({"c": comps, "f": list(flows.values())})
    for secret in ("FAKE/b64", "gu/est", "FAKEtiger", "FAKEKEY", "admin:"):
        assert secret not in dumped, secret
    assert ("api", "db") in flows
    for url in ("http://deploy:ghp_FAKE@git.internal/acme/shop.git", "HTTPS://u:p@github.com/a/b",
                "ssh://git:pw@example.com:2222/a/b.git", "git@github.com:a/b.git"):
        out = normalize_url(url)
        assert "@" not in out and "ghp_" not in out and out.startswith("https://"), out


def test_hostile_files_do_not_stall_or_exhaust_memory(tmp_path):
    import time
    bomb = "a: &a [x,x,x,x,x,x,x,x,x]\n" + "".join(
        f"{chr(98 + i)}: &{chr(98 + i)} [*{chr(97 + i)},*{chr(97 + i)},*{chr(97 + i)},*{chr(97 + i)},*{chr(97 + i)},"
        f"*{chr(97 + i)},*{chr(97 + i)},*{chr(97 + i)},*{chr(97 + i)}]\n" for i in range(8))
    t0 = time.time()
    _map(tmp_path, {
        "docker-compose.yml": bomb + "services:\n  api:\n    image: x\n    environment: {X: *i}\n",
        "infra/main.tf": 'resource "aws_s3_bucket" "b" {\n' * 20000,
        "svc/pom.xml": "<project>" + "<parent>" * 50000 + "<!--" * 50000,
        "svc/src/main/java/A.java": "class A { String u = \"" + "http://a:" * 20000 + "\"; }\n",
        "nest/compose.yaml": "services: " + "[" * 5000,
    })
    assert time.time() - t0 < 30


def test_java_packages_named_example_or_samples_are_source(tmp_path):
    _, _, flows = _map(tmp_path, {
        "docker-compose.yml": "services:\n  a: {build: ./a}\n  b: {build: ./b}\n",
        "a/pom.xml": "<project><artifactId>a</artifactId><dependencies><dependency><artifactId>spring-boot-starter-web"
                     "</artifactId></dependency></dependencies></project>",
        "a/src/main/java/com/example/samples/Client.java": 'class Client { String u = "http://b:8080/api"; }\n',
        "b/pom.xml": "<project><artifactId>b</artifactId></project>", "b/src/main/java/B.java": "class B {}\n",
    })
    assert ("a", "b") in flows
