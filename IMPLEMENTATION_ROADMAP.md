# HealOps 2.0 Implementation Roadmap

## Overview
Upgrade **HealOps 1.0** (`Babysree0805/self-healing-cloud`) into **HealOps 2.0: An Evidence-Grounded, Risk-Aware Autonomous Cloud Operations Platform**, preserving all existing ride-hailing microservices and working demo workflows while replacing stubbed/mocked SRE subsystems with industrial-grade implementations.

---

## Phase Breakdown & Deliverables

### Phase 1: Project Audit (Current Phase)
- Inspect full source tree, tests, manifests, security posture, and paper claims.
- Deliver `PROJECT_AUDIT.md`, `EXISTING_ARCHITECTURE.md`, `IMPLEMENTATION_ROADMAP.md`.

### Phase 2: LangGraph Stateful Orchestration & HITL
- Consolidate into the **6 canonical specialized agents** plus persistent **Incident State Manager**:
  1. `ObserverAgent` (Monitoring + Multivariate Anomaly Detection)
  2. `DiagnosticAgent` (Telemetry/Log/Trace Evidence Collection + Causal Graph RCA)
  3. `PlannerAgent` (Evidence-Grounded Recovery Proposal + Risk & Blast Radius)
  4. `ActionAgent` (Dry-Run + PolicyGuard Enforcement + Write-Ahead Intent + Idempotent Execution + Rollback)
  5. `ValidatorAgent` (Real Post-Recovery Probe & Convergence Verification)
  6. `EscalationAgent` (Context-Aware Escalation, Timeout Handling & Operator Paging)
- Compile and **actually execute** a real `langgraph.graph.StateGraph` with:
  - Conditional routing (`nominal -> END`, `low/auto -> execute`, `high/assisted -> human_approval`, `failed_validation -> rollback_or_retry`, `max_retries / policy_blocked -> escalate`).
  - Persistent SQLite/Memory checkpointer (`langgraph.checkpoint.sqlite` / `MemorySaver`) with thread-level incident resumption (`Command(resume=...)` or persistent graph checkpoint state) for Human-in-the-Loop approvals and crash recovery.
  - Strict Pydantic v2 structured schemas between agents (`EvidenceBundle`, `CausalDiagnosis`, `RecoveryProposal`, `PolicyDecision`, `ValidationReport`).

### Phase 3: Evidence-Grounded Causal Root-Cause Analysis
- Real **OpenTelemetry** tracing instrumentation (`opentelemetry` or W3C traceparent span collector + lightweight in-process OTLP span store when collector absent) tracking real HTTP call spans across the 8 microservices.
- Dynamic microservice dependency graph built from observed runtime traces + service topology (`networkx.DiGraph`).
- Temporal correlation across **metrics** (EWMA + rolling z-score + multivariate Mahalanobis/composite score), **logs** (structured container/Loki-compatible log parser), and **distributed traces** (span error/latency propagation).
- Backwards causal BFS traversal distinguishing **originating root-cause service** from **cascading downstream symptoms** and **healthy upstream bystanders**, producing ranked candidates, supporting evidence, and confidence scores.

### Phase 4: Risk-Aware Autonomous Recovery & PolicyGuard
- Implement a declarative **Rego-compatible PolicyGuard engine** (`policies/healops.rego` + Python policy evaluator validating OPA/Rego ruleset deterministically in-process and optionally via `opa` binary if present).
- Enforce:
  - **Three execution modes:** `OBSERVE`, `ASSISTED`, `AUTONOMOUS` (persisted via cluster settings API).
  - **Dry-run simulation** before mutation.
  - **Risk level** (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) & **blast-radius estimation** (downstream dependents + replica impact).
  - **Approval workflow** (`/api/v1/recovery/{id}/approve`, `/reject`) halting execution until human sign-off in `ASSISTED` mode or for high-risk actions.
  - **Automatic rollback** when post-recovery validation fails (e.g., reverting scaling or rolling back deployment revision).
  - **Idempotent operations**, action timeouts, write-ahead intent logs, and **immutable hash-chained AuditLog** table.

### Phase 5: Historical Incident Memory
- New `IncidentMemory` + `AuditLog` + `RecoveryProposal` + `NodeState` tables in SQLAlchemy (compatible with SQLite locally & PostgreSQL + `pgvector` in production).
- Store full telemetry snapshots, RCA findings, actions, outcomes, failed attempts, and human operator decisions.
- Implement **TF-IDF / dense cosine embedding similarity search** (using `scikit-learn` / `numpy` locally, and SQL `pgvector` cosine distance when Postgres+pgvector is enabled) to retrieve similar historical incidents and boost/inform planner recommendations (without bypassing PolicyGuard).

### Phase 6: Multi-Node Kubernetes & Helm Support
- Extend `K8sClusterController` to support **dual-mode runtime**:
  - **Real Kubernetes API mode** (`kubernetes` client when in-cluster/kubeconfig available) + **Multi-Node Topology Engine** tracking 3+ worker nodes (`kind-worker`, `kind-worker2`, `kind-worker3` / `k8s-worker-node-1..3`), pod-to-node scheduling, node CPU/memory pressure, node failure (`NotReady` / `Cordoned`), cross-node dependency edges, and node draining/rescheduling validation.
- Create:
  - `k8s/kind-multi-node.yaml` (3-node Kind config: 1 control-plane + 3 workers).
  - Complete **Helm chart** under `helm/healops/` (`Chart.yaml`, `values.yaml`, `templates/*` including Least-Privilege `Role`/`ClusterRole` RBAC, `NetworkPolicy`, `StatefulSet`, `HPA`, `Prometheus` + `Loki` + `Grafana` + `OpenTelemetry Collector` configs).

### Phase 7: Industrial-Grade React Control Plane (`frontend/`)
- Upgrade `frontend/` into the **HealOps 2.0 SRE Control Plane** using real backend APIs + SSE live updates (zero fabricated dashboard data; proper loading, empty, and error states) with all 8 required sections:
  1. Overview Dashboard (Cluster health, Node health, Active incidents, Recovery rate, MTTR, Resource charts)
  2. Incident Management (History, severity, status, RCA, telemetry/log/trace evidence)
  3. Agent Activity (6-agent LangGraph state tracker, stage, decisions, latency, retry/escalation status)
  4. Root Cause Explorer (Interactive dependency topology graph, root vs downstream impact, trace waterfall, ranked candidates)
  5. Recovery Management (Proposed action, risk & blast radius, dry-run output, Approve/Reject HITL buttons, execution & rollback status, Execution Mode switcher)
  6. Historical Incidents (Semantic similarity matches, prior actions & outcomes)
  7. AI Performance & Cost (Token usage, decision latency, cost per incident, diagnosis accuracy, agent execution metrics)
  8. Audit & Security (Operator actions, PolicyGuard decisions, approval ledger, hash-verified audit trail)

### Phase 8: Reproducible Evaluation & Benchmarking
- Build `benchmarks/run_benchmark.py` executing repeatable multi-trial controlled fault experiments across all 4 arms:
  1. Native Kubernetes probe recovery
  2. Heuristic threshold script
  3. Original HealOps 1.0 pipeline
  4. HealOps 2.0 LangGraph + Causal RCA + PolicyGuard
- Cover all 8 fault scenarios (pod crash, memory leak, network partition, DB deadlock, CPU spike, cascading failure, simultaneous faults, node failure).
- Compute real measured MTTR (median, p95, p99), RCA Precision/Recall/F1, incorrect remediation rate, policy violation rate, human escalation rate, token/cost telemetry, and export reproducible CSVs, JSON summaries, and Matplotlib PNG comparison charts under `benchmarks/results/`.

### Phase 9: Production-Grade Software Engineering
- Strict JWT authentication + RBAC (`admin`, `sre_engineer`, `viewer`) on sensitive endpoints (with clean test/demo auth flow).
- Environment-based secrets, `.env.example`, structured JSON logging with trace IDs, `/healthz` and `/readyz` probes, Alembic database migrations, updated `docker-compose.yml` (Backend, Postgres, Prometheus, Loki, Grafana, OTel Collector, Frontend), GitHub Actions CI/CD (`.github/workflows/ci.yml`), and security scanning checks.

### Phase 10: Testing & Validation
- Fix existing failing tests and expand `backend/tests/` to cover every subsystem (LangGraph checkpoints/retries, HITL approval, PolicyGuard blocks, causal RCA, rollback, incident memory, multi-node K8s, RBAC, API integration, benchmark smoke run).
- Build `frontend/` and `velocity-app/` and verify live FastAPI APIs end-to-end.

### Phase 11 & 12: Documentation & GitHub Push
- Comprehensive `README.md` (with Mermaid diagrams & real benchmark metrics), `ARCHITECTURE.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, preserving full attribution to all 4 original authors of the HealOps IEEE paper while separating HealOps 2.0 contributions.
- Clean `.gitignore`, secret scan, commit and push on branch `healops-2.0` to `https://github.com/Babysree0805/self-healing-cloud.git`.
