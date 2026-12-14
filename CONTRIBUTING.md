# Contributing to ArchWay

Thanks for helping make architecture work less painful.

## Ways to help
- **Report a bad design call.** If ArchWay produced an architecture a senior engineer would push back on, open an issue with the prompt, the model and what was wrong. These reports improve the playbooks most.
- **Improve a layer playbook** in `plugins/archway/skills/archway/references/`. Keep guidance specific (named mechanisms, numbers, trade-offs), and say *why*.
- **Add a validator rule.** Rules belong in `scripts/validate_model.py`, need a test in `tests/`, and must be documented in `references/model-schema.md`.
- **Improve the live map** in `assets/viewer.js` / `viewer.css`. The viewer has no build step and no framework. Keep it that way.
- **Add an example** under `examples/<name>/`. It must pass `validate_model.py --level lld`.

## Workflow
```bash
pip install -r requirements-dev.txt
pytest -q
claude plugin validate .            # if you have Claude Code installed
python tools/build_site.py && open site/index.html
```

1. Fork, create a branch, keep PRs focused (under ~400 changed lines when possible).
2. Add or update tests and docs in the same PR.
3. CI must be green. It runs the tests on Python 3.10, 3.12 and 3.13, validates the shipped models, builds the skill and builds the demo site.

## Style
- Python: standard library plus PyYAML only, readable over clever.
- Skill text: imperative, explain the reasoning, avoid all-caps rules.
- Never add network calls to the validator or renderer. The generated page may load ELK and Mermaid from jsDelivr (pinned with SRI and allowed by exact URL in the page's CSP); `--elk` plus `--mermaid` make it fully offline.

By contributing you agree that your contributions are licensed under the MIT License.
