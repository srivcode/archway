# Discovery report: full-stack-fastapi-template

Source: https://github.com/fastapi/full-stack-fastapi-template @ `a79cf1cd4c4b`
Scanned 244 files in 0.1s. Nothing in the repository was executed.

## Summary

- **8 components** (2 ui, 2 service, 2 external, 1 gateway, 1 datastore), plus 11 LLD components inside them
- **23 flows**: 15 high confidence (explicit config/code), 4 medium, 4 low (inferred)
- Gate check (LLD): 15 errors, 22 warnings. In an as-is map these are the review checklist, not failures of the scan.

## Components

| Id | Kind | Tech | Zone | Evidence |
|---|---|---|---|---|
| proxy | gateway | Reverse proxy / gateway (traefik:v3.7) | edge | compose.deploy.yml, compose.override.yml, compose.yml |
| db | datastore | PostgreSQL (postgres:18) | data | compose.deploy.yml, compose.override.yml, compose.yml |
| adminer | ui | Admin UI (dev tool) (adminer) | app | compose.deploy.yml, compose.override.yml, compose.yml |
| backend | service | Python, FastAPI | app | backend/pyproject.toml, compose.deploy.yml, compose.override.yml |
| mailpit | external | Mail catcher (dev) (axllent/mailpit) | external | compose.override.yml |
| playwright | service | Test runner | app | compose.override.yml |
| frontend | ui | TypeScript, React | edge | frontend/package.json |
| saas-sentry | external | Sentry | external | backend/pyproject.toml |

## Verify before relying on this map

- [ ] CI has no SAST (codeql/semgrep), secret scanning, container scanning that this scan could see.
- [ ] `F-001` adminer → db: inferred (compose depends_on). Confirm it exists.
- [ ] `F-005` frontend → backend: inferred (configured endpoint http://localhost:8000; localhost:8000 maps to backend's published port). Confirm it exists.
- [ ] `F-006` frontend → mailpit: inferred (configured endpoint http://localhost:8025; localhost:8025 maps to mailpit's published port). Confirm it exists.
- [ ] `F-010` user → proxy: inferred (entry point (inferred)). Confirm it exists.
- [ ] 8 flows cross a trust boundary with unknown or missing auth/encryption: `F-001`, `F-002`, `F-004`, `F-005`, `F-006`, `F-008`, `F-009`, `F-010`. Dev configs often differ from production.
- [ ] Zones (edge / app / data / external) are inferred from component kinds. Check them against the real network.

## Libraries (not deployable, not drawn)

- `.` (repository tooling and workspace root)
- `packages/react-email` (emails)

## CI / SDLC

- Workflows: .github/workflows/add-to-project.yml, .github/workflows/bump-pre-commit-hooks.yml, .github/workflows/coverage-status.yml, .github/workflows/create-draft-release.yml, .github/workflows/deploy-docker-compose.yml, .github/workflows/deploy.yml
- Security tooling seen: dependency updates (Dependabot/Renovate)

## Next steps

1. Work through the checklist above; fix the model where the scan guessed wrong.
2. Add threats for agentic components and boundary-crossing flows, then ADRs for decisions you can confirm.
3. `validate_model.py model.yaml --repo <repo>` in CI keeps this map honest as the code changes.
