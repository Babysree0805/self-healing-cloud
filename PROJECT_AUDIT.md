# HealOps 1.0 -> 2.0 Complete Project Audit

**Audit Date:** 2026-12-10  
**Repository:** `Babysree0805/self-healing-cloud` (`d:\Downloads\cloud_f\self-healing-cloud`)  
**Audited Commit Baseline:** `9acae98` (on branch `main`)

---

## 1. Executive Summary

The repository currently hosts an academic multi-agent cloud recovery prototype (**Rydex / HealOps 1.0**), accompanied by an IEEE research manuscript (`D5_CC/HealOps_D5_LaTeX/.../report_D5_IEEE.tex`) and evaluation scripts (`generate_experimental_results.py`).

A source-level inspection reveals a **significant gap between the architecture described in the paper/documentation and what is actually implemented in the codebase**. While the FastAPI microservices, SQLite/SQLAlchemy persistence, SSE streaming, chaos fault injection, and dual React UIs work well for controlled demos, core autonomous SRE reliability guarantees—real LangGraph stateful orchestration with checkpointing, causal root-cause scoring, OpenTelemetry tracing, PolicyGuard authorization with dry-run & rollback, incident memory retrieval, RBAC enforcement, and multi-node Kubernetes/Helm support—are either absent or stubbed.

---

## 2. Paper Claims vs. Actual Source Code Verification

| Feature / Claim (Paper & Docs) | Actual Source Code Reality (`backend/app`, `k8s`, `frontend`) | Status |
| :--- | :--- | :--- |
| **Six Specialized Agents** (`Observer`, `Diagnostic`, `Planner`, `Action`, `Validator`, `Escalation`) | Backend has 7 functions (`monitoring_agent.py`, `anomaly_agent.py`, `rca_agent.py`, `planner_agent.py`, `execution_agent.py`, `validation_agent.py`, `knowledge_base.py`). **`EscalationAgent` does not exist.** | Partial |
| **LangGraph / LangChain ReAct Orchestration** | `workflow.py` compiles a `StateGraph(SREState)` (`sre_agent_graph`), **but `execute_self_healing_pipeline()` bypasses `sre_agent_graph` completely** and calls the 7 functions sequentially with hardcoded `asyncio.sleep(step_delay)`. No LangChain ReAct loop, no checkpointing, no conditional retry/rollback loops, no HITL interrupt. | Stubbed / Bypassed |
| **Prometheus + Loki + Grafana Observability** | `gateway.py` exposes `/api/v1/metrics` via `prometheus_client` (Counters/Histograms/Gauges exist, though several gauges are never updated by the monitoring loop). **Loki is not integrated anywhere.** Container logs are in-memory Python lists inside `K8sPod`. `k8s/07-prometheus-grafana.yaml` deploys Prometheus only (no Grafana, no Loki). | Partial |
| **Causal BFS Call-Graph RCA** | `rca_agent.py` uses static `if/elif` checks on anomaly strings (`CPU_SPIKE`, `MEMORY_LEAK`, etc.). It reads `logs = k8s_controller.get_logs(...)` and **never inspects `logs`**. No dependency graph, no BFS traversal, no causal scoring (`s(v)`), no OpenTelemetry traces, no distinction between root cause vs downstream symptom. | Missing |
| **Kubernetes Python Client** | `kubernetes` is **not** in `backend/requirements.txt`. `K8sClusterController` (`app/k8s_runtime/k8s_controller.py`) is an in-memory Python singleton mocking pods/deployments. No real cluster calls (`client.AppsV1Api`, `CoreV1Api`). | Simulated Only |
| **Rego-Based PolicyGuard** | **Completely absent.** No `.rego` policies, no OPA evaluation, no risk scoring, no dry-run, no blast-radius estimation, no human approval gate (`requires_approval` hardcoded `False`), no rollback on validation failure. | Missing |
| **Write-Ahead Intent Logging & Audit Trail** | Only `AgentLog` table records step strings. No write-ahead intent log, no immutable audit ledger for approvals/policy decisions/operator actions. | Missing |
| **Validation Convergence** | `validation_agent.py` hardcodes `recovered_cpu = 18.5`, `recovered_memory = 28.0`, `recovered_latency = 42.0`, `recovered_error_rate = 0.0` without querying actual post-action metrics. | Mocked |
| **Historical Incident Memory** | `KnowledgeBase` SQLAlchemy model stores 4 seeded rows and increments `times_applied` using an arbitrary formula. No telemetry snapshots, no failed remediation records, no operator decisions, no vector/semantic similarity search. | Basic / Incomplete |
| **Multi-Node Kubernetes & Helm** | `k8s/` has 9 static YAML files (`00-` through `08-`). Pods in `K8sClusterController` pick `random.randint(1, 3)` for node name, but there is no node monitoring, no node failure injection/detection, no pod-to-node topology, no `kubectl`/`kind` multi-node setup, and **no Helm charts**. | Missing |
| **Authentication & RBAC** | `core/security.py:get_current_user_payload()` **returns `{"sub": "sre_engineer", "role": "sre_engineer"}` when no Bearer token is provided**, bypassing auth! `auth_service.py` auto-creates any unknown user on `/login`. Most `/api/v1/chaos/*`, `/agents/*`, `/k8s/*` endpoints have zero auth checks. | Critical Security Flaw |
| **Secrets & Configuration** | Hardcoded `SECRET_KEY` in `config.py` and `docker-compose.yml`, hardcoded `CloudAdminPassword2026!` in `docker-compose.yml` & `k8s/01-configmap-secrets.yaml`. No `.env.example`. `allow_origins=["*"]` with `allow_credentials=True`. | Security Flaw |

---

## 3. Existing Automated Test Baseline

Executed `python -m pytest -v` inside `backend/` prior to any modifications:
- **16 Passed, 2 Failed** (Total: 18 tests)
- **Failing Tests:**
  1. `tests/test_velocity_chaos.py::test_velocity_booking_real_db_chaos_failure`: Asserts `"Database lock" in res.json()["detail"]`, fails due to case sensitivity (`"Database Lock Contention"`).
  2. `tests/test_velocity_chaos.py::test_velocity_booking_recovery_after_healing`: Asserts `data["ride"]["captain"]["name"] is not None`, fails because `ride_service.py` initializes `"captain": None` until a driver accepts via `/rides/{ride_id}/accept`.
- **Missing Test Coverage:** Zero tests for LangGraph checkpointing/retry/escalation, PolicyGuard authorization blocking, dry-run validation, rollback on failed remediation, causal RCA accuracy, OpenTelemetry trace correlation, RBAC enforcement, or frontend build validation in CI.

---

## 4. Code Quality, Bugs & Duplication Identified

1. **Dual Frontend Codebases (`frontend/` vs `velocity-app/`):**
   - `frontend/` is the original SRE Control Plane (React + Vite + Recharts + Axios + SSE).
   - `velocity-app/` combines the Rydex target workload UI (`PassengerPortal`, `DriverPortal`) with a standalone `AdminSrePortal.jsx` containing hardcoded `FAULT_SPECS_EXPANDED`, `BASE_PODS`, and `localStorage` simulation so Vercel static hosting works without a backend.
   - **Upgrade Strategy:** Transform `frontend/` into the full industrial-grade **HealOps 2.0 Control Plane** backed 100% by real FastAPI APIs, SSE streams, and WebSockets/polling, while keeping `velocity-app/` intact as the functional Rydex target workload application.
2. **Global Exception & Error Leakage:** Minimal structured logging (`logging.basicConfig`), no correlation IDs or OpenTelemetry trace context propagation across agent runs or API routes.
3. **Database & Migrations:** `Base.metadata.create_all()` in `main.py` only; no Alembic migrations or structured schema versioning.
4. **Blocking Sleep Inside Async Loop:** `workflow.py` uses `asyncio.sleep(step_delay)` purely to pace UI animations rather than waiting on real verification probes, and `execute_self_healing_pipeline` does not use LangGraph's compiled graph or checkpointer.
5. **Prometheus Gauges Unused:** `CLUSTER_CPU_GAUGE`, `CLUSTER_MEMORY_GAUGE`, and `ACTIVE_INCIDENTS_GAUGE` are defined in `gateway.py` but never updated during the monitoring loop.

---

## 5. Security Audit Findings

- **CRITICAL:** `get_current_user_payload` silently authenticates anonymous callers as `sre_engineer`.
- **HIGH:** Mutation endpoints (`/api/v1/chaos/inject`, `/api/v1/agents/trigger-heal/*`, `/api/v1/chaos/reset-all`) are publicly accessible without JWT or role verification.
- **HIGH:** Hardcoded secrets committed in `config.py`, `docker-compose.yml`, and `k8s/01-configmap-secrets.yaml`.
- **MEDIUM:** `auth_service.py` auto-provisions arbitrary accounts on failed login when password verification fails!
- **MEDIUM:** Permissive CORS (`allow_origins=["*"]` + `allow_credentials=True`).

---

## 6. Working Components to Preserve

- All 8 Rydex simulated microservices (`auth`, `ride`, `driver`, `trip`, `pricing`, `location`, `notification`, `gateway`) and their API contracts.
- Existing `ChaosEngine` real HTTP fault enforcement (`429`, `500`, `503`, `504`).
- `velocity-app` passenger/driver/admin cloud demo flows.
- SSE `/api/v1/stream/events` live streaming architecture.
- Existing PostgreSQL / SQLite dual compatibility via `DATABASE_URL`.
