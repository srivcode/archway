# Discovery report: spring-petclinic-microservices

Source: https://github.com/spring-petclinic/spring-petclinic-microservices @ `13ada3ceb08d`
Scanned 248 files in 0.1s. Nothing in the repository was executed.

## Summary

- **13 components** (6 service, 3 observability, 1 agent, 1 gateway, 1 datastore, 1 llm), plus 18 LLD components inside them
- **32 flows**: 21 high confidence (explicit config/code), 4 medium, 7 low (inferred)
- Gate check (LLD): 24 errors, 32 warnings. In an as-is map these are the review checklist, not failures of the scan.

## Components

| Id | Kind | Tech | Zone | Evidence |
|---|---|---|---|---|
| config-server | service | Java, Spring Cloud Config Server, Spring Boot (image springcommunity/spring-petclinic-config-server) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-config-server/pom.xml |
| discovery-server | service | Java, Eureka Server, Spring Boot (image springcommunity/spring-petclinic-discovery-server) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-discovery-server/pom.xml |
| customers-service | service | Java, Spring Boot (image springcommunity/spring-petclinic-customers-service) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-customers-service/pom.xml |
| visits-service | service | Java, Spring Boot (image springcommunity/spring-petclinic-visits-service) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-visits-service/pom.xml |
| vets-service | service | Java, Spring Boot (image springcommunity/spring-petclinic-vets-service) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-vets-service/pom.xml |
| genai-service | agent | Java, Spring Boot; agents: Spring AI (image springcommunity/spring-petclinic-genai-service) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-genai-service/pom.xml |
| api-gateway | gateway | Java, Spring Cloud Gateway, Spring Boot (image springcommunity/spring-petclinic-api-gateway) | edge | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-api-gateway/pom.xml |
| admin-server | service | Java, Spring Boot Admin, Spring Boot (image springcommunity/spring-petclinic-admin-server) | app | docker-compose.buildpacks.yml, docker-compose.yml, spring-petclinic-admin-server/pom.xml |
| tracing-server | observability | Observability (openzipkin/zipkin:3.6.1) | app | docker-compose.yml |
| grafana-server | observability | Observability (built from docker/grafana/) | app | docker-compose.yml |
| prometheus-server | observability | Observability (built from docker/prometheus/) | app | docker-compose.yml |
| mysql | datastore | MySQL | data | spring-petclinic-customers-service/pom.xml |
| llm-openai | llm | OpenAI API | external | spring-petclinic-genai-service/pom.xml, spring-petclinic-genai-service/src/main/java/org/springframework/samples/petclinic/genai/AIDataProvider.java, spring-petclinic-genai-service/src/main/java/org/springframework/samples/petclinic/genai/PetclinicTools.java |

## Verify before relying on this map

- [ ] `mysql`: MySQL is used by `customers-service` but no deployment of it was found. Where does it run?
- [ ] CI has no SAST (codeql/semgrep), dependency scanning, secret scanning, container scanning that this scan could see.
- [ ] `F-003` customers-service → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-005` visits-service → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-007` vets-service → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-010` genai-service → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-016` api-gateway → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-018` admin-server → discovery-server: inferred (compose depends_on). Confirm it exists.
- [ ] `F-024` user → api-gateway: inferred (entry point (inferred)). Confirm it exists.
- [ ] `genai-service` is agentic (agent): add LLM/agent threats (prompt injection, excessive agency, data disclosure) and confirm tool permissions.
- [ ] `llm-openai` is agentic (llm): add LLM/agent threats (prompt injection, excessive agency, data disclosure) and confirm tool permissions.
- [ ] 11 flows cross a trust boundary with unknown or missing auth/encryption: `F-011`, `F-012`, `F-013`, `F-014`, `F-015`, `F-016`, `F-019`, `F-020`, `F-021`, `F-022`, `F-024`. Dev configs often differ from production.
- [ ] Zones (edge / app / data / external) are inferred from component kinds. Check them against the real network.

## CI / SDLC

- Workflows: .github/workflows/check-pr-template.yml, .github/workflows/docker-publish.yml, .github/workflows/helm-kind-test.yml, .github/workflows/helm-lint-test.yml, .github/workflows/maven-build.yml
- Security tooling seen: none found

## Next steps

1. Work through the checklist above; fix the model where the scan guessed wrong.
2. Add threats for agentic components and boundary-crossing flows, then ADRs for decisions you can confirm.
3. `validate_model.py model.yaml --repo <repo>` in CI keeps this map honest as the code changes.
