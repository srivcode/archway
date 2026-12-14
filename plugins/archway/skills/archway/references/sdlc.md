# SDLC principles and delivery

## Contents
1. Lifecycle with gates
2. Engineering practices
3. CI/CD pipeline template
4. Test strategy
5. Environments and release
6. Operability
7. Delivery plan
8. Measuring the system (DORA and SLOs)
9. Living architecture (architecture as code)

## 1. Lifecycle with gates

| Phase | Output | Gate (exit criteria) |
|---|---|---|
| Discover | Problem, goals, QAs, constraints, risks | Top 3 QAs measurable and agreed |
| Design: HLA | Model at HLA, ADRs, boundary threat model | `validate_model --level hla` passes; architecture review sign-off |
| Design: LLD | Model at LLD, contracts, sequences, controls | `validate_model --level lld` passes; security review of controls |
| Build | Code, IaC, tests, docs | Definition of Done (below); pipeline green |
| Verify | Test, eval and security results | QA targets met in staging; no open critical or high findings |
| Release | Progressive rollout | SLOs healthy through each canary step |
| Operate | Dashboards, alerts, runbooks, on-call | Runbook for every page-level alert; DR drill done for T0–T1 |
| Improve | Postmortems, ADR updates, tech-debt backlog | Action items tracked with owners |

**Definition of Ready**: acceptance criteria, contract changes identified, threat impact noted, test approach known.
**Definition of Done**: code reviewed, tests at every relevant level, contracts published, observability added, docs/ADR updated, security checks green, feature-flagged if risky, deployed to staging.

## 2. Engineering practices

- **Trunk-based development**: short-lived branches (< 2 days), small PRs (< 400 changed lines), feature flags to merge incomplete work safely.
- **Code review**: at least one reviewer, with CODEOWNERS for security-sensitive and contract files. Reviewers check behaviour, tests and risk, not only style.
- **Conventional commits** and semantic versioning for libraries and contracts. Changelogs generated from commits.
- **Docs as code**: the architecture model, ADRs, runbooks and API specs live in the repo and change in the same PR as the code.
- **Prompts as code** (agentic systems): prompts versioned, reviewed and evaluated in CI like any other code.
- **Tech-debt register** with explicit interest (what it costs) and a budget (for example, 15–20% of capacity).

## 3. CI/CD pipeline template

Stages, ordered so the fastest feedback comes first:

```
PR pipeline (every push, < 10 min target)
  1. build + lint + format check
  2. unit tests + coverage report
  3. SAST · secret scan · SCA (dependencies) · IaC scan
  4. contract tests (consumer/provider or schema compatibility)
  5. agent evals: smoke set (agentic services only)
  6. preview environment (optional)

Main pipeline (on merge)
  7. build image → SBOM → container scan → sign + provenance
  8. integration tests (Testcontainers) · full eval + red-team suites
  9. deploy to staging (IaC apply via OIDC, no static keys)
 10. DAST · e2e · accessibility · performance smoke
 11. prod deploy: manual approval or automatic with protected environment
 12. canary → progressive rollout → automatic rollback on SLO burn or eval regression

Scheduled
  - nightly load tests, dependency update PRs, IaC drift detection, DR restore test (monthly/quarterly)
```

GitHub Actions specifics: pin third-party actions by commit SHA, set
`permissions:` to least privilege per job, use OIDC (`id-token: write`) for
cloud credentials, use reusable workflows as the paved-path pipeline, and use
environment protection rules for prod.

## 4. Test strategy

Map tests to QAs and threats in the model (`tests` with `verifies`).

| Level | Purpose | Typical tools |
|---|---|---|
| Unit | Domain logic, edge cases | JUnit 5 + AssertJ, pytest, Vitest |
| Slice/component | One adapter with its framework | Spring test slices, FastAPI TestClient |
| Integration | Real dependencies in containers | Testcontainers |
| Contract | Provider/consumer compatibility | Pact, OpenAPI diff (oasdiff), schema registry compatibility |
| End-to-end | Critical user journeys only (few) | Playwright |
| Performance | QA latency and throughput targets | k6, Gatling |
| Resilience | Failure behaviour | Toxiproxy, chaos experiments |
| Security | Authz rules, scans, pentest | Authz unit tests, ZAP, Burp |
| Accessibility | WCAG targets | axe, manual screen reader |
| Agent evals | Task success, groundedness, safety | Golden and red-team sets with graders; thresholds gate deploys |

Shape: many fast unit tests, a solid integration and contract layer, a thin e2e
layer. Every bug fix adds a test at the lowest level that would have caught it.

## 5. Environments and release

- **Environments**: dev (shared or ephemeral per PR), staging (prod-like config with synthetic or masked data), prod. Promote the same signed artefact; never rebuild per environment.
- **Config** per environment from a config service or parameter store. Same image, different config.
- **Database migrations**: backward-compatible (expand → migrate → contract) so you can roll back code without rolling back data.
- **Release strategies**: rolling (default), blue/green (fast switch-back), canary (risky changes), feature flags (decouple deploy from release), dark launches (shadow traffic).
- **Rollback**: automatic on SLO burn rate or error spike, with a documented manual path.

## 6. Operability

- **SLOs** per user-facing journey (availability and latency), with error budgets and multi-window burn-rate alerts.
- **Alerts** page only on user impact. Everything else goes to tickets. Every page has a runbook link.
- **Runbooks**: symptoms → checks → mitigations → escalation. Tested in game days.
- **Incidents**: severity levels, an incident commander role, a status page, blameless postmortems within 5 working days.
- **Capacity**: known limits per component (max RPS, connection pools, quotas) and scaling triggers.
- **Agentic systems**: a kill switch per agent or tool, cost anomaly alerts, a weekly review of sampled traces, and model and prompt change logs.

## 7. Delivery plan

Phase by risk, not by layer:
1. **Walking skeleton**: the thinnest end-to-end slice through every layer, deployed to prod-like infrastructure with the pipeline, auth and observability. This proves the architecture early.
2. **Riskiest assumptions first**: spike the parts most likely to fail (LLM quality, a legacy integration, a performance target).
3. **MVP**: must-have requirements, with security baseline and SLOs in place.
4. **Hardening**: load, chaos, DR drill, pentest or red-team, cost tuning.
5. **Scale-out**: extract services or add regions only when the measured drivers appear.

For each phase give a goal, scope, exit criteria and a rough size (in sprints).

## 8. Measuring the system

- **DORA metrics**: deployment frequency, lead time for changes, change failure rate, time to restore service. Track them as indicators, never as targets for individuals.
- **SLO attainment** and error-budget policy (freeze features when the budget is exhausted).
- **Cost per unit** (per order, per conversation, per tenant).
- **For agents**: task success rate, escalation rate, cost per task, safety eval pass rate.

## 9. Living architecture (architecture as code)

The model lives in the repo (`docs/architecture/model.yaml`) and changes in the same
PR as the code it describes. CI keeps it honest and publishes the live map:

Copy the ArchWay scripts into the repo once (for example `tools/archway/`, from `plugins/archway/skills/archway/scripts/`
of a tagged ArchWay release) so CI runs a reviewed, pinned version.

```yaml
# .github/workflows/architecture.yml
name: architecture
on:
  pull_request: {paths: ["docs/architecture/**", "services/**", "infra/**"]}
  push: {branches: [main]}
permissions: {contents: read}
jobs:
  model:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@<pinned-sha>
        with: {fetch-depth: 0, persist-credentials: false}   # full history: the PR job reads the base branch's model
      - uses: actions/setup-python@<pinned-sha>
        with: {python-version: "3.12"}
      - run: pip install "pyyaml==6.0.2"                        # pinned (or a hash-locked requirements file)
      # designed systems (greenfield / delta / paved-path): the full gate must pass
      - name: Architecture gate
        if: hashFiles('docs/architecture/.as-is') == ''
        run: python tools/archway/validate_model.py docs/architecture/model.yaml --repo .
      # as-is maps: the gate's errors are the verification list, so CI checks only that evidence still exists
      - name: Evidence drift
        if: hashFiles('docs/architecture/.as-is') != ''
        run: python tools/archway/validate_model.py docs/architecture/model.yaml --repo . --drift-only
      - name: Render live map (delta against the base branch on PRs)
        env: {BASE_REF: "${{ github.base_ref }}", EVENT: "${{ github.event_name }}"}
        run: |
          BASE=""
          if [ "$EVENT" = "pull_request" ] && git cat-file -e "origin/$BASE_REF:docs/architecture/model.yaml" 2>/dev/null; then
            git show "origin/$BASE_REF:docs/architecture/model.yaml" > "$RUNNER_TEMP/base.yaml"
            BASE="--baseline $RUNNER_TEMP/base.yaml"
          fi
          python tools/archway/render.py docs/architecture/model.yaml --out site/ $BASE
      - uses: actions/upload-artifact@<pinned-sha>
        with: {name: architecture, path: site/, retention-days: 14}
```

The base model is read with `git cat-file -e` first, so a PR that adds the model for the first time renders without
a baseline instead of hiding a failure behind `|| true`. Branch names reach the shell through `env`, never through
`${{ }}` inside `run:`, which would let a crafted branch name inject commands.

Practices:
- **PR review with a delta map.** Reviewers open the artifact, switch to Delta, and see exactly which components and flows the PR adds, changes or removes.
- **Drift gate.** In `as-is` mode, every component cites evidence paths, and a renamed or deleted file fails the build until the model is updated (`--drift-only`). Mark such repos with an empty `docs/architecture/.as-is` file, as in the workflow above.
- **Public copies.** If the map is published beyond the owning team, publish a `render.py --public` build: it leaves out threats, findings, evidence links and auth/encryption details.
- **Ownership.** CODEOWNERS on `docs/architecture/` routes model changes to the architects or tech leads.
- **Publishing.** Deploy `site/` from `main` (GitHub Pages or an internal portal) so everyone sees the current architecture, and link it from the service catalog.
- **Editing sessions.** Run `serve.py` locally during design workshops: edit the YAML and the map updates on screen as you save.
