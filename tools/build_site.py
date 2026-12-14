#!/usr/bin/env python3
"""Build the GitHub Pages demo site: render each example into site/<name>/ plus a landing page.

Usage:  python tools/build_site.py [--out site]
"""
import argparse
import html
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "archway" / "skills" / "archway" / "scripts"

DEMOS = [
    ("support-copilot", "Support Copilot: agentic support platform (v0.3 → v0.4 delta)",
     "examples/support-copilot/model.yaml", "examples/support-copilot/baseline-v0.3.yaml"),
    ("spring-petclinic", "Spring PetClinic Microservices: as-is map discovered from GitHub",
     "examples/spring-petclinic-microservices/model.yaml", None),
    ("fastapi-template", "Full Stack FastAPI Template: as-is map discovered from GitHub",
     "examples/full-stack-fastapi-template/model.yaml", None),
    ("starter", "Starter template: web app, API, database", "templates/model.starter.yaml", None),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "site"))
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    cards = []
    for slug, title, model, base in DEMOS:
        cmd = [sys.executable, str(SCRIPTS / "render.py"), str(ROOT / model), "--out", str(out / slug), "--title", title]
        if base:
            cmd += ["--baseline", str(ROOT / base)]
        subprocess.run(cmd, check=True)
        cards.append(f'<a class="card" href="{slug}/architecture.html"><b>{html.escape(title)}</b>'
                     f'<span>Open the live map →</span></a>')
    (out / "index.html").write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ArchWay demos</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:60px auto;padding:0 20px;color:#1b1f24}}
h1{{letter-spacing:-.02em}}.card{{display:block;border:1px solid #d8dde3;border-radius:12px;padding:16px 18px;margin:12px 0;
text-decoration:none;color:inherit}}.card:hover{{border-color:#2563eb}}.card span{{display:block;color:#2563eb;font-size:14px}}
@media (prefers-color-scheme:dark){{body{{background:#0b0e13;color:#e6e9ee}}.card{{border-color:#2b333e}}}}</style></head><body>
<h1>ArchWay</h1><p>Live architecture maps compiled from a single YAML model. Play a journey, turn on
failure simulation, drill from HLA to LLD, and switch overlays.</p>{''.join(cards)}
<p><a href="https://github.com/srivcode/archway">Source on GitHub</a></p></body></html>""", encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"Site built in {out}")


if __name__ == "__main__":
    main()
