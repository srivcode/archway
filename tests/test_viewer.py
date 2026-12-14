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
    page.wait_for_function("document.querySelectorAll('.node').length > 0", timeout=15000)
    return page, errors


def test_example_interactions(browser, tmp_path):
    page, errors = open_page(browser, render(tmp_path, yaml.safe_load(EXAMPLE.read_text())))
    if os.environ.get("REQUIRE_ELK"):  # CI: the CDN script must load and pass its integrity check
        assert page.evaluate("typeof ELK") == "function"
    assert page.locator(".node").count() >= 10 and page.locator(".edge").count() >= 10
    page.keyboard.press("f")
    page.click('.node[data-id="agent-runtime"] .xpand')
    page.wait_for_function("document.querySelector('.node[data-id=\"support-agent\"]')")
    page.click('.node[data-id="refund-propose-tool"]')
    assert "refund_propose" in page.inner_text("#panel")
    page.select_option("#scSel", "J-1")
    assert page.is_visible("#player")
    page.keyboard.press("Escape")
    page.click("#btnFail")
    page.click('.node[data-id="conv-db"]')
    page.wait_for_function("document.querySelectorAll('.node.degraded').length > 0")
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
    page.wait_for_function(f"document.querySelectorAll('.node').length !== {before}")
    assert page.locator('.node[data-id="model-gateway"]').count() == 0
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
