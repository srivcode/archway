"""Browser smoke tests for the live map. Skipped when Playwright or Chrome/Chromium is unavailable.

CI installs Playwright and uses the runner's Chrome. Locally:
    pip install playwright && python -m playwright install chromium
"""
import copy
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pw = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "plugins" / "archway" / "skills" / "archway"
EXAMPLE = ROOT / "examples" / "support-copilot" / "model.yaml"
BASELINE = ROOT / "examples" / "support-copilot" / "baseline-v0.3.yaml"
CHROME = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        except Exception as e:  # no browser available
            pytest.skip(f"no browser: {e}")
        yield b
        b.close()


def render(tmp_path, model, *extra):
    src = tmp_path / "model.yaml"
    src.write_text(yaml.safe_dump(model, sort_keys=False))
    out = tmp_path / "out"
    cmd = [sys.executable, str(SKILL / "scripts" / "render.py"), str(src), "--out", str(out), *extra]
    if os.environ.get("ELK_PATH"):
        cmd += ["--elk", os.environ["ELK_PATH"]]
    subprocess.run(cmd, check=True, capture_output=True)
    return out / "architecture.html"


def open_page(browser, path):
    page = browser.new_page(viewport={"width": 1400, "height": 850})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: (errors.append("DIALOG " + d.message), d.dismiss()))
    page.goto(path.as_uri())
    page.locator(".node").first.wait_for(timeout=15000)
    return page, errors


def test_example_interactions(browser, tmp_path):
    page, errors = open_page(browser, render(tmp_path, yaml.safe_load(EXAMPLE.read_text())))
    if os.environ.get("REQUIRE_ELK"):  # CI: the CDN script must load and pass its integrity check
        assert page.evaluate("typeof ELK") == "function"
    assert page.locator(".node").count() >= 10 and page.locator(".edge").count() >= 10
    page.keyboard.press("f")
    page.click('.node[data-id="agent-runtime"] .xpand')
    page.locator('.node[data-id="support-agent"]').wait_for()
    page.click('.node[data-id="refund-propose-tool"]')
    assert "refund_propose" in page.inner_text("#panel")
    page.select_option("#scSel", "J-1")
    assert page.is_visible("#player")
    page.keyboard.press("Escape")
    page.click("#btnFail")
    page.click('.node[data-id="conv-db"]')
    page.locator(".node.degraded").first.wait_for()
    for ov in ["security", "risk", "data", "owner", "delta"]:
        page.select_option("#ov", ov)
    page.click('#lvl button[data-v="lld"]')
    page.click('.tabs button[data-t="doc"]')
    assert page.is_visible("#doc")
    assert errors == []


def test_model_without_scenarios_auto_traces(browser, tmp_path):
    model = yaml.safe_load(EXAMPLE.read_text())
    model.pop("scenarios")
    page, errors = open_page(browser, render(tmp_path, model))
    options = page.eval_on_selector_all("#scSel option", "els => els.map(e => e.value)")
    assert any(v.startswith("trace:") for v in options)
    page.keyboard.press("f")
    page.click('.node[data-id="approval-svc"]')
    page.get_by_text("Trace journeys from here").click()
    assert page.is_visible("#player")
    assert errors == []


def test_model_text_is_never_html(browser, tmp_path):
    model = copy.deepcopy(yaml.safe_load(EXAMPLE.read_text()))
    evil = '<img src=x onerror="window.__pwned=1">'
    for c in model["components"]:
        c["name"] = c["name"] + evil
        c["responsibility"] = evil
    for f in model["flows"]:
        f["auth"] = (f.get("auth") or "") + evil
    page, errors = open_page(browser, render(tmp_path, model))
    page.keyboard.press("f")
    node = page.locator('.node[data-id="conversation-svc"]')
    node.hover()
    node.click()
    page.locator(".edge .hit").first.dispatch_event("mousemove", {"clientX": 300, "clientY": 300})
    assert page.is_visible("#tip")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__pwned") is None
    assert page.locator("#tip img, #panel img, #doc img").count() == 0
    assert errors == []


def test_delta_compare(browser, tmp_path):
    out = render(tmp_path, yaml.safe_load(EXAMPLE.read_text()), "--baseline", str(BASELINE))
    page, errors = open_page(browser, out)
    assert page.is_visible("#deltaWrap")
    before = page.locator(".node").count()
    page.click('#delta button[data-v="before"]')
    page.locator('.node[data-id="model-gateway"]').wait_for(state="detached")
    assert page.locator(".node").count() != before
    assert errors == []


def _as_is_page(tmp_path, url):
    from discover import Discovery, Repo  # noqa: E402
    fixture = ROOT / "tests" / "fixtures" / "polyglot-shop"
    d = Discovery(Repo(fixture), "polyglot-shop")
    d.run()
    model = d.model({"url": url, "ref": "abc123", "subdir": "tests/fixtures/polyglot-shop"})
    return render(tmp_path, model)


def test_as_is_evidence_links(browser, tmp_path):
    sys.path.insert(0, str(SKILL / "scripts"))
    page, errors = open_page(browser, _as_is_page(tmp_path, "https://github.com/srivcode/archway"))
    assert "as-is map" in page.inner_text("header.top")
    page.keyboard.press("f")
    page.click('.node[data-id="api"]')
    hrefs = page.eval_on_selector_all("#panel a.lnk[href^='https://github.com/']", "els => els.map(e => e.href)")
    assert any(h.startswith("https://github.com/srivcode/archway/blob/abc123/tests/fixtures/polyglot-shop/") for h in hrefs)
    assert page.locator(".edge.inferred").count() >= 1
    assert errors == []


def test_hostile_source_url_is_not_linked(browser, tmp_path):
    sys.path.insert(0, str(SKILL / "scripts"))
    page, errors = open_page(browser, _as_is_page(tmp_path, "javascript:alert(document.domain)"))
    page.keyboard.press("f")
    page.click('.node[data-id="api"]')
    assert page.locator("#panel a[href^='javascript']").count() == 0
    assert page.locator("#panel code").count() > 0
    assert errors == []


def test_cdn_build_integrity_and_csp(browser, tmp_path):
    """The default (CDN) page: ELK and Mermaid load with SRI under the CSP, and nothing violates the policy.
    Locally, set ELK_PATH and MERMAID_PATH to serve npm copies at the CDN URLs; CI uses the real CDN."""
    src = tmp_path / "m.yaml"
    src.write_text(EXAMPLE.read_text())
    out = tmp_path / "cdn"
    subprocess.run([sys.executable, str(SKILL / "scripts" / "render.py"), str(src), "--out", str(out)], check=True,
                   capture_output=True)
    page = browser.new_page(viewport={"width": 1400, "height": 850})
    problems = []
    page.on("console", lambda m: problems.append(m.text) if "Content Security Policy" in m.text or "integrity" in m.text else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    local = {"elkjs@0.12.2/lib/elk.bundled.js": os.environ.get("ELK_PATH"),
             "mermaid@11.17.2/dist/mermaid.min.js": os.environ.get("MERMAID_PATH")}
    if all(local.values()):
        for suffix, path in local.items():
            page.route(f"https://cdn.jsdelivr.net/npm/{suffix}", lambda route, request, p=path: route.fulfill(
                path=p, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/javascript"}))
    elif not os.environ.get("REQUIRE_ELK"):
        pytest.skip("needs the real CDN (CI) or ELK_PATH + MERMAID_PATH")
    page.goto((out / "architecture.html").as_uri())
    page.locator(".node").first.wait_for(timeout=20000)  # locator waits don't need eval, which the CSP forbids
    assert page.evaluate("typeof ELK") == "function"
    page.click('.tabs button[data-t="doc"]')
    page.locator("#doc pre.mermaid svg").first.wait_for(timeout=20000)
    assert problems == []


def test_hostile_level_prototype_ids_and_parent_cycles(browser, tmp_path):
    m = yaml.safe_load(EXAMPLE.read_text())
    m["meta"]["level"] = '<img src=x onerror="window.PWNED=1">'
    m["components"][0]["layer"] = "constructor"
    m["components"].append({"id": "__proto__", "name": "proto", "kind": "service", "layer": "backend", "zone": m["zones"][0]["id"]})
    m["components"] += [{"id": "cyc-a", "name": "A", "kind": "service", "layer": "backend", "parent": "cyc-b"},
                        {"id": "cyc-b", "name": "B", "kind": "service", "layer": "backend", "parent": "cyc-a"}]
    page, errors = open_page(browser, render(tmp_path, m))
    assert page.evaluate("window.PWNED") is None and not errors
    assert page.locator(".node").count() >= 5
    assert "<img" not in page.locator("header.top").inner_html()
    page.close()


def test_overview_has_no_null_text_and_flows_are_keyboard_reachable(browser, tmp_path):
    m = yaml.safe_load(EXAMPLE.read_text())
    m.pop("decisions", None)
    m.pop("quality_attributes", None)
    page, errors = open_page(browser, render(tmp_path, m))
    assert "null" not in page.locator("#panel").inner_text()
    edge = page.locator("g.edge[tabindex='0']").first
    edge.focus()
    page.keyboard.press("Enter")
    page.locator("#panel h2").first.wait_for()
    assert page.locator("#btnAnim").get_attribute("aria-pressed") in ("true", "false")
    assert page.locator(".tabs [role=tab][aria-selected=true]").count() == 1
    assert not errors
    page.close()


def test_mobile_viewport_starts_with_panel_closed(browser, tmp_path):
    page = browser.new_page(viewport={"width": 390, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(render(tmp_path, yaml.safe_load(EXAMPLE.read_text())).as_uri())
    page.locator(".node").first.wait_for(timeout=15000)
    assert "nopanel" in page.locator("#main").get_attribute("class")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1") and not errors
    page.close()


def test_large_map_turns_motion_off_and_empty_model_explains(browser, tmp_path):
    m = yaml.safe_load(EXAMPLE.read_text())
    z = m["zones"][0]["id"]
    m["components"] += [{"id": f"bulk-{i}", "name": f"Bulk {i}", "kind": "service", "layer": "backend", "zone": z} for i in range(100)]
    page, errors = open_page(browser, render(tmp_path, m))
    page.locator("#note.on").wait_for(timeout=15000)
    assert page.locator("#btnAnim").get_attribute("aria-pressed") == "false" and not errors
    page.close()
    empty = {"meta": {"name": "Empty", "mode": "greenfield", "level": "hla"}, "components": []}
    (tmp_path / "e").mkdir()
    page = browser.new_page()
    page.goto(render(tmp_path / "e", empty).as_uri())
    page.locator("#empty").wait_for(timeout=15000)
    assert "no components" in page.locator("#empty").inner_text()
    page.close()


@pytest.mark.skipif(not (os.environ.get("ELK_PATH") and os.environ.get("MERMAID_PATH")),
                    reason="needs local elkjs and mermaid builds (ELK_PATH, MERMAID_PATH)")
def test_fully_offline_page_makes_no_network_requests(browser, tmp_path):
    out = render(tmp_path, yaml.safe_load(EXAMPLE.read_text()), "--mermaid", os.environ["MERMAID_PATH"])
    import re as _re
    csp = _re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', out.read_text()).group(1)
    assert "jsdelivr" not in csp  # nothing remote is even allowed
    page = browser.new_page()
    requests = []
    page.on("request", lambda r: requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(out.as_uri())
    page.locator(".node").first.wait_for(timeout=15000)
    page.click(".tabs [data-t=doc]")
    page.locator("#doc pre.mermaid svg").first.wait_for(timeout=20000)
    assert requests == [] and not errors
    page.close()
