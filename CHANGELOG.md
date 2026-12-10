# Changelog

All notable changes to this project are documented in this file.

## [2.0.0] - HealOps 2.0 Upgrade (`healops-2.0` branch)

### Architecture & Agent Orchestration
- Migrated sequential agent orchestration to a compiled **LangGraph** stateful workflow (`backend/app/agents/workflow.py`) with `MemorySaver` and SQLite `WorkflowCheckpointRecord` persistence.
- Formalized the six canonical agents (`ObserverAgent`, `DiagnosticAgent`, `PlannerAgent`, `ActionAgent`, `ValidatorAgent`, `EscalationAgent`) with structured Pydantic handoffs (`backend/app/agents/state.py`).
- Added Human-in-the-Loop (`interrupt()` / `Command(resume=...)`) approval gating, automated rollback-and-retry loops (`max_retries`), and context-aware escalation.

### Evidence-Grounded Causal RCA & Observability
- Added **CausalRCAEngine** (`backend/app/rca/causal_engine.py`) combining NetworkX microservice topology graphs, OpenTelemetry-style spans (`DistributedTraceCollector`), log error parsing, and multivariate rolling Z-score + EWMA slope anomaly detection (`MultivariateAnomalyDetector`).
- Separated origin root-cause services from downstream propagated errors and healthy bystanders.
- Added OpenTelemetry HTTP middleware, Prometheus counters/histograms/gauges (`/metrics`), structured JSON logging (`logging_config.py`), and `/healthz` + `/readyz` endpoints.

### Risk-Aware Recovery & Governance
- Implemented OPA Rego policy rules (`policies/healops.rego`) enforced by `PolicyGuard` (`backend/app/governance/policy_guard.py`).
- Introduced three execution modes (`OBSERVE`, `ASSISTED`, `AUTONOMOUS`), mandatory dry-run execution checks, deployment state snapshots, automatic rollback on validation failure, and SHA-256 hash-chained `AuditLogRecord` integrity verification (`/api/v1/audit/verify`).

### Historical Incident Memory & Multi-Node Kubernetes
- Added `IncidentMemoryService` (`backend/app/memory/incident_memory.py`) with 48-dim hybrid text + telemetry cosine similarity retrieval (explicitly `can_auto_authorize: False`).
- Extended `K8sClusterController` to 3 worker zones (`kind-worker-1..3`) with live Kubernetes Python client hook, pod-to-node mapping, node failure detection, and drain/reschedule workflows.
- Added multi-node Kind configuration (`k8s/kind-multi-node.yaml`), hardened K8s manifests (`k8s/05-agent-system.yaml`), and a complete Helm chart (`helm/healops/`).

### SRE Control Plane Dashboard & Benchmarking
- Upgraded React control plane (`frontend/`) across Overview, Microservices, Incidents, Agent Activity, Root Cause Explorer, Recovery Management, Historical Incidents, AI Performance & Cost, Audit & Security, and Chaos Simulation.
- Built reproducible evaluation suite (`benchmarks/run_benchmark.py`) comparing Native Kubernetes, Heuristic Automation, HealOps 1.0, and HealOps 2.0 across 8 fault scenarios.
- Added Alembic migrations (`backend/alembic/`), `.env.example`, Docker Compose observability stack (Postgres, OTel Collector, Prometheus, Loki, Grafana), and GitHub Actions CI (`.github/workflows/ci.yml`).

### Security Hardening
- Enforced strict JWT authentication and role-based access control (`admin`, `sre_engineer`, `viewer_ops`), removed unsafe fallback secret defaults in production, and removed auto-user provisioning on failed login.

## [1.0.0] - Original HealOps Baseline (`main` branch)
- Initial multi-agent self-healing prototype with Rydex target ride-hailing microservices, FastAPI backend, basic BFS dependency diagnosis, chaos simulator, single-node K8s manifests, and React dashboard by Baby Sree Gangarapu, Hindupur Raghavender Vardhan, Yeddula Likitha Reddy, and Chintakunta Sai Jagruth.
