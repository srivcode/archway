# Cloud layer

## Contents
1. Landing zone and account structure
2. Network
3. Compute selection
4. Data and messaging services
5. Resilience tiers
6. Identity and secrets
7. Infrastructure as code
8. Observability
9. Cost (FinOps)
10. Provider mapping
11. LLD checklist

Frame the design with the provider's Well-Architected pillars: operational
excellence, security, reliability, performance efficiency, cost optimisation,
and sustainability.

## 1. Landing zone and account structure

- Use separate accounts, subscriptions or projects **per environment** (at least prod vs non-prod), plus shared ones for security/logging, networking, and CI/CD tooling.
- Apply organisation-level guardrails (SCPs or Azure Policy/org policies): deny disabling audit logs, restrict regions (data residency), require encryption, and block public buckets.
- Centralise audit logs (CloudTrail / Activity Log / Cloud Audit Logs) into an immutable log account with retention matching compliance.
- Use SSO for humans with short-lived role sessions. Avoid IAM users and long-lived keys.

## 2. Network

- Use private subnets for compute and data. Public subnets hold only load balancers and NAT.
- Ingress: CDN → WAF → load balancer or API gateway. Use TLS 1.2+ (prefer 1.3) and HSTS.
- Egress: control it through NAT plus an egress firewall or allowlist proxy, especially for agents that browse or call third parties.
- Use private endpoints (PrivateLink / Private Endpoint / PSC) to managed services, so data-zone traffic never touches the internet.
- Service-to-service: use mTLS through a mesh or via platform features, and authenticate even inside the VPC (zero trust).
- Segment with security groups per component, so a database accepts only its owning service.
- Plan IP space for growth and peering, and avoid overlapping CIDRs across environments.

## 3. Compute selection

| Option | Choose when | Watch out for |
|---|---|---|
| Serverless functions | Spiky, event-driven, short tasks; small team | Cold starts, time limits, per-invocation cost at high steady load, local testing |
| Serverless containers (Fargate, Cloud Run, Container Apps) | Default for most web services and agent runtimes | Less control over nodes, sidecar limits |
| Kubernetes (EKS/AKS/GKE) | Many services, platform team exists, need for mesh/custom scheduling | Operational load. Rarely right for a team under ~15 engineers without a platform team |
| VMs | Legacy, licensing, special hardware | Patching, scaling, golden images |
| GPU (managed endpoints or nodes) | Self-hosted models or embeddings at volume | Cost when idle, quota lead times |

## 4. Data and messaging services

| Need | Default choice | Alternatives |
|---|---|---|
| Transactional data | Managed PostgreSQL (Multi-AZ) | MySQL, SQL Server; DynamoDB/Cosmos for key-value at extreme scale |
| Cache | Managed Redis/Valkey | In-process cache for small read-mostly data |
| Files/blobs | Object storage with versioning, lifecycle and blocked public access | — |
| Search | OpenSearch/Elasticsearch | Postgres full-text for small corpora |
| Vectors | pgvector (small/medium) | OpenSearch k-NN, dedicated vector DB at large scale or for special features |
| Work queue | SQS / Service Bus / Pub/Sub, each with a DLQ | — |
| Event routing (fan-out, many consumers) | EventBridge / Event Grid / Pub/Sub | — |
| Event streaming (replay, ordering, high throughput) | Kafka (MSK/Confluent) / Event Hubs / Kinesis | — |
| Analytics | Lakehouse on object storage + query engine | Warehouse (Redshift, BigQuery, Snowflake) |

## 5. Resilience tiers

| Tier | RTO / RPO | Pattern |
|---|---|---|
| T3 (internal tools) | 24 h / 24 h | Single AZ OK, backups + restore runbook |
| T2 (business) | 4 h / 1 h | Multi-AZ, backups to another region, IaC re-deploy |
| T1 (critical) | 1 h / 5 min | Multi-AZ, warm standby in a second region, replicated data |
| T0 (mission critical) | Minutes / ~0 | Active-active multi-region. Expensive; demands careful data design (conflict resolution) |

Also design for: health checks and auto-replacement, autoscaling on the right
signal (CPU is often wrong for I/O-bound services), quotas and limits reviewed
before launch, backups that are **restore-tested**, and chaos or game days for T0–T1.

## 6. Identity and secrets

- Workloads use platform identities (IAM roles for tasks/pods, Managed Identity, Workload Identity Federation). Static keys only where unavoidable, and then rotated.
- Store secrets in a secret manager, injected at runtime and never baked into images or env files in git. Turn on rotation.
- Use KMS with customer-managed keys for confidential and restricted data, with key policies following least privilege.
- Use CI/CD OIDC federation to the cloud (no long-lived deploy keys).

## 7. Infrastructure as code

- Use Terraform/OpenTofu, CDK, Pulumi or Bicep, with one tool per organisation where possible.
- Keep reusable modules (the paved-path building blocks) versioned in their own repo.
- Use remote state with locking and encryption, and separate state per environment.
- Pipeline: fmt/lint → validate → policy checks (Checkov/tfsec/OPA) → plan with review → apply from CI only.
- Run drift detection on a schedule. Console changes in prod should be break-glass only and audited.

## 8. Observability

- Instrument with OpenTelemetry for traces, metrics and logs, and export to the platform backend.
- Use structured JSON logs with trace ids, without secrets or PII, and with retention by class.
- Track golden signals per service (latency, traffic, errors, saturation), with SLOs and burn-rate alerts.
- Write audit events for security-relevant actions to a separate immutable store.

## 9. Cost (FinOps)

- Make tagging mandatory (owner, env, cost-centre, service) and enforce it with policy.
- Estimate cost at launch and at 10x, and name the top 3 cost drivers (often compute, data transfer/egress, managed DB, LLM tokens, logs).
- Set budgets and anomaly alerts per account and service.
- Rightsizing and commitments (savings plans) come after a few weeks of real data, never before.

## 10. Provider mapping (quick reference)

| Capability | AWS | Azure | GCP |
|---|---|---|---|
| Serverless containers | ECS Fargate / App Runner | Container Apps | Cloud Run |
| Kubernetes | EKS | AKS | GKE |
| Functions | Lambda | Functions | Cloud Run functions |
| API gateway | API Gateway | API Management | API Gateway / Apigee |
| Managed Postgres | RDS / Aurora | Database for PostgreSQL | Cloud SQL / AlloyDB |
| Queue / events / stream | SQS / EventBridge / MSK, Kinesis | Service Bus / Event Grid / Event Hubs | Pub/Sub / Eventarc / Managed Kafka |
| Object storage | S3 | Blob Storage | Cloud Storage |
| Secrets / keys | Secrets Manager / KMS | Key Vault | Secret Manager / Cloud KMS |
| Identity for workloads | IAM roles | Managed Identity | Workload Identity |
| WAF / CDN | WAF / CloudFront | Front Door + WAF | Cloud Armor / Cloud CDN |
| LLM platform | Bedrock | Microsoft Foundry (formerly Microsoft Foundry) | Vertex AI |

## 11. LLD checklist (cloud)

- [ ] Account/subscription layout and guardrail policies
- [ ] VPC/VNet design: CIDRs, subnets, routing, endpoints, egress control
- [ ] Compute spec per service: CPU/memory, min/max instances, scaling signal
- [ ] Data services: engine version, size, HA mode, backup, encryption, maintenance window
- [ ] IAM: one role per workload, with policy statements listed
- [ ] Secrets: names, rotation, consumers
- [ ] DNS, certificates, WAF rules
- [ ] IaC module list and pipeline
- [ ] Observability: dashboards, SLOs, alerts, log retention
- [ ] DR: tier, runbook, last restore test date
- [ ] Cost estimate and budgets
