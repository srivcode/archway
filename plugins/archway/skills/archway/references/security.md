# Security by design

Read this for every design. Security is part of the model (zones, flows,
threats, controls, tests), never a closing paragraph.

## Contents
1. Principles
2. Threat modelling method
3. Baseline controls (the secure defaults)
4. Standards to map against
5. Supply chain
6. Data protection and privacy
7. Security in the SDLC (see also sdlc.md)
8. Security sign-off checklist

## 1. Principles

- **Zero trust**: authenticate and authorise every call, including inside the network. Network location is never proof of identity.
- **Least privilege**: per workload, per tool, per human role, time-bound where possible.
- **Defence in depth**: assume any one control fails, and ask what stops the attack next.
- **Secure defaults**: the paved path is secure out of the box, and deviations need an ADR.
- **Minimise attack surface**: fewer public endpoints, fewer dependencies, fewer privileges, less data kept.
- **Fail closed**: on authz errors or policy-engine outages, deny.
- **Assume breach**: limit blast radius (segmentation, per-tenant keys), detect quickly (audit, alerts), recover (backups, runbooks).

## 2. Threat modelling method

Do this at both gates:

1. **Model**: trust zones, components and flows already exist in the model, so the data-flow diagram is the container view.
2. **Identify threats per zone-crossing flow and per sensitive component**:
   - STRIDE: **S**poofing (identity), **T**ampering (integrity), **R**epudiation (audit), **I**nformation disclosure (confidentiality), **D**enial of service (availability), **E**levation of privilege (authorisation)
   - LLM01–LLM10 and AGENT-* for every agent, llm, tool and mcp-server (catalogue in `layer-agent.md`)
   - Business-logic abuse: refunds, coupons, quotas, enumeration
3. **Rate** likelihood and impact (low, medium, high).
4. **Mitigate** with concrete controls (a named mechanism, not "use security best practices").
5. **Residual risk**: anything left high needs an owner and either a plan or an explicit acceptance.
6. **Verify**: link threats to tests (SAST rule, DAST scan, red-team eval, pentest item, unit test of an authz rule).

For high-value systems, add attack trees for the top 2–3 goals an attacker
would pursue (steal data, move money, take over admin), and check MITRE ATT&CK
(infrastructure) and MITRE ATLAS (AI systems) for techniques you missed.

## 3. Baseline controls

| Area | Default |
|---|---|
| User authentication | OIDC with a managed IdP. Authorization Code + PKCE. MFA (phishing-resistant for staff and admins). No custom password stores |
| Service authentication | Workload identity + mTLS, or signed short-lived tokens (OAuth2 client credentials, token exchange to propagate user context) |
| Authorisation | Central policy where useful (OPA/Cedar/Spring Security), object-level checks in the service, deny by default, tested |
| Sessions | httpOnly + Secure + SameSite cookies via BFF, short access tokens (≤ 15 min), rotating refresh tokens, server-side revocation |
| Secrets | Secret manager with runtime injection and rotation. Never in git, images, logs or prompts. Secret scanning in CI and pre-commit |
| Encryption in transit | TLS 1.2+ (1.3 preferred) everywhere, HSTS, mTLS internal |
| Encryption at rest | KMS-managed keys, CMK for confidential and restricted data, key rotation, separate keys per tenant for high-isolation needs |
| Input handling | Schema validation at the edge, parameterised queries, output encoding, file upload scanning and type checks, size limits |
| API protection | WAF, rate limits, bot management, request size limits, CORS allowlist (never `*` with credentials) |
| Logging and audit | Structured, no secrets or PII, security events (auth, authz failures, admin actions, approvals) in a tamper-evident store with alerting |
| Infrastructure | Private networking, no public data stores, hardened minimal images (distroless), non-root containers, read-only filesystems, patched base images |
| Admin access | SSO + MFA, just-in-time elevation, session recording for prod access, break-glass procedure |
| Dependencies | Pinned versions with lockfiles, automated update PRs (Renovate/Dependabot), SCA gating on critical and high CVEs |

## 4. Standards to map against

Use the latest edition of each and cite the version in the document:
- **OWASP ASVS 5.0**: choose a level (L1 baseline, L2 for most business apps, L3 for high-value or regulated) and use it as the control checklist for LLD
- **OWASP Top 10** (web) and **OWASP API Security Top 10** (BOLA, broken authentication, BOPLA, unrestricted resource consumption, BFLA, …)
- **OWASP Top 10 for LLM Applications** and OWASP agentic AI threat guidance
- **NIST SSDF (SP 800-218)** for secure development practices, plus NIST AI RMF for AI risk governance
- **CIS Benchmarks** for cloud accounts, Kubernetes and OS images
- Regulatory as applicable: GDPR, NIS2 and DORA (EU), the EU AI Act for AI systems (classify the risk level), PCI DSS, HIPAA, SOC 2, ISO 27001

## 5. Supply chain

- **SLSA**: aim for Build L2–L3 (hosted, isolated builds with signed provenance).
- **SBOM** (CycloneDX or SPDX) generated per build and stored with the artefact.
- **Signing**: sign images and artefacts (Sigstore cosign), and verify signatures at deploy (admission policy).
- **Hardened CI**: pinned action SHAs, least-privilege `GITHUB_TOKEN` permissions, OIDC to the cloud, no secrets for PRs from forks, protected branches and environments with required reviewers.
- **AI supply chain**: pinned model versions, vetted MCP servers and tool descriptions, and recorded provenance for datasets and embeddings.

## 6. Data protection and privacy

- **Classify** every store and flow (public, internal, confidential, restricted) and keep restricted data in the fewest places.
- **Privacy by design** (GDPR art. 25): data minimisation, purpose limitation, retention periods per data type, pseudonymisation where analysis doesn't need identity.
- **Data subject rights**: design export and deletion paths, including backups (expiry), logs, search indexes, vector stores and LLM memory.
- **Residency**: pin regions (and LLM provider regions) and document sub-processors.
- **A DPIA** for high-risk processing (large-scale personal data, profiling, AI decisions affecting people).

## 7. Security in the SDLC

| Stage | Control |
|---|---|
| Design | Threat model, security requirements (ASVS level), ADRs for deviations |
| Commit | Pre-commit secret scan, signed commits for protected repos |
| PR | SAST (Semgrep/CodeQL), SCA, IaC scan, secret scan, CODEOWNERS review for security-sensitive paths |
| Build | SBOM, container scan (Trivy/Grype), signing, provenance |
| Test | DAST (ZAP) against staging, authz test suites, agent red-team evals |
| Deploy | Signature verification, policy-as-code admission, separation of duties for prod approval |
| Run | WAF, runtime detection, vulnerability management SLAs (critical within 7 days, high within 30), pentest at least yearly and before major launches, a bug bounty when mature |

## 8. Security sign-off checklist

- [ ] Trust zones and every zone-crossing flow have authn, authz and encryption (validator passes)
- [ ] Every agentic component has LLM/AGENT threats with controls
- [ ] No irreversible action without human approval or deterministic policy
- [ ] Secrets in a secret manager, rotation defined, nothing long-lived in CI
- [ ] Data classification, retention and deletion paths defined, including vector stores and logs
- [ ] Audit events defined for security-relevant actions
- [ ] Supply chain: SBOM, signing, scanning gates in the pipeline
- [ ] Residual high risks have owners and dates
- [ ] Incident response: who is paged, where the runbooks are, how to revoke credentials and disable agents (kill switch)
