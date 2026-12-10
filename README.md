# HealOps 2.0 — Evidence-Grounded, Risk-Aware Autonomous Cloud Operations Platform

[![CI](https://github.com/Babysree0805/self-healing-cloud/actions/workflows/ci.yml/badge.svg?branch=healops-2.0)](https://github.com/Babysree0805/self-healing-cloud/actions/workflows/ci.yml)

> **HealOps 2.0** upgrades the foundational multi-agent cloud self-healing prototype into a stateful **LangGraph** autonomous SRE control plane featuring causal **OpenTelemetry + NetworkX** root-cause analysis, **OPA Rego PolicyGuard** governance, Human-in-the-Loop (HITL) approval checkpoints, automated rollback verification, historical incident memory, multi-node Kubernetes runtime support, and reproducible experimental benchmarks.

---

## 1. Project Introduction

Modern distributed microservices suffer from cascading failures, noisy multi-signal alerts, and brittle scripted remediation that often restarts symptoms while missing root causes or violating safety boundaries. **HealOps 2.0** turns alert storms into structured, evidence-grounded diagnostics and policy-checked Kubernetes recovery across the 8-service **Rydex** ride-hailing workload (`api-gateway`, `auth-service`, `ride-service`, `driver-service`, `trip-service`, `pricing-service`, `location-service`, `notification-service`).

---

## 2. Problem Statement

Conventional Kubernetes self-healing (`livenessProbe` / `readinessProbe` / HPA) and naive LLM-agent prototypes suffer from four operational gaps:
1. **Symptom-Level Restart Loops**: Native probes cannot distinguish an upstream dependency failure (`driver-service` crash or `auth-service` PostgreSQL lock) from downstream propagated `503`/`504` timeouts (`ride-service`, `api-gateway`).
2. **Unbounded Stateless Agents**: Linear ReAct scripts lack persistent checkpoints, bounded retries, post-action SLA convergence checks, or automatic rollback when remediation fails.
3. **Unsafe Infrastructure Mutation**: Letting agents mutate Kubernetes deployments directly without OPA Rego rules, dry-runs, blast-radius scoring, or human approval violates production change safety.
4. **No Empirical Grounding or Memory**: Repeated incidents re-derive playbooks from scratch and offer no cryptographic audit trail of agent or operator decisions.

---

## 3. Key Capabilities

- **Stateful LangGraph Six-Agent Orchestration**: Compiled `StateGraph` (`ObserverAgent`, `DiagnosticAgent`, `PlannerAgent`, `ActionAgent`, `ValidatorAgent`, `EscalationAgent`) with persistent checkpointing, retry-with-rollback loops, and Human-in-the-Loop (`interrupt()` / `Command(resume=...)`) approval gates.
- **Causal Root-Cause Analysis**: Combines NetworkX service dependency topology, distributed span correlation (`DistributedTraceCollector`), pod/Loki log signature extraction, and multivariate EWMA + Z-score anomaly detection (`MultivariateAnomalyDetector`).
- **Risk-Aware Governance (`PolicyGuard` + OPA Rego)**: Enforces `policies/healops.rego` rules across three execution modes (`OBSERVE`, `ASSISTED`, `AUTONOMOUS`), server dry-runs, replica ceilings, protected namespace blocks, and SHA-256 hash-chained immutable audit logs (`/api/v1/audit/verify`).
- **Historical Incident Memory**: Indexes resolved and failed incidents using 48-dimensional hybrid text + telemetry embeddings (`IncidentMemoryService`) for cosine-similarity case retrieval (explicitly locked with `can_auto_authorize: False`).
- **Multi-Node Kubernetes & Helm Support**: 3-zone cluster topology (`kind-worker-1..3`), live Kubernetes Python client hook (`K8S_SIMULATION_MODE=false`), pod-to-node tracking, node failure detection, node cordon/drain rescheduling, Kind config, and Helm charts.
- **Enterprise SRE Control Plane Dashboard**: React + Tailwind + Recharts control plane with real-time SSE telemetry across 8 core operational views (Overview, Incident Management, Agent Activity, Root Cause Explorer, Recovery Management, Historical Incidents, AI Performance & Cost, Audit & Security) plus Chaos Simulation Lab.

---

## 4. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Cluster["Kubernetes Multi-Node Cluster (kind-worker-1..3)"]
        GW["api-gateway :8000"] --> AUTH["auth-service :8001"]
        GW --> RIDE["ride-service :8002"]
        RIDE --> DRV["driver-service :8003"]
        RIDE --> PRC["pricing-service :8005"]
        RIDE --> LOC["location-service :8006"]
        RIDE --> TRP["trip-service :8004"]
        TRP --> NTF["notification-service :8007"]
        TRP --> PG[("PostgreSQL")]
    end

    subgraph Observability["Telemetry & Tracing"]
        PROM["Prometheus (/metrics)"]
        OTEL["DistributedTraceCollector / OTel"]
        LOGS["Pod Logs / Loki"]
    end

    subgraph HealOps["HealOps 2.0 Control Plane (FastAPI + LangGraph)"]
        WF["Compiled LangGraph StateGraph"]
        RCA["CausalRCAEngine + Z-Score"]
        MEM["IncidentMemoryService"]
        REG["PolicyGuard (OPA Rego + Audit Chain)"]
        K8S["K8sClusterController (Dry-Run + Rollback)"]
    end

    Cluster --> Observability
    Observability --> WF
    WF <--> RCA
    WF <--> MEM
    WF <--> REG
    REG -->|Allowed| K8S
    K8S -->|Patch / Scale / Restart / Drain| Cluster
```

Detailed architectural breakdown: [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 5. Agent Orchestration Diagram

```mermaid
flowchart TD
    OBS["1. ObserverAgent\nRolling EWMA/Z-score + Node Health"] -->|"ANOMALY_CONFIRMED"| DIA["2. DiagnosticAgent\nCausal RCA + OTel Spans + Memory"]
    OBS -->|"Nominal"| DONE(["END"])
    DIA --> PLN["3. PlannerAgent\nRecovery Proposal + Dry-Run + PolicyGuard"]
    PLN -->|"OBSERVE / BLOCKED"| ESC["6. EscalationAgent\nOperator Paging + Audit"]
    PLN -->|"NEEDS_APPROVAL"| HITL{"HumanApprovalGate\nLangGraph interrupt()"}
    PLN -->|"ALLOW_AUTONOMOUS"| ACT["4. ActionAgent\nSnapshot + Idempotent K8s Action"]
    HITL -->|"Approved"| ACT
    HITL -->|"Rejected"| ESC
    ACT -->|"Failed"| ESC
    ACT -->|"Success"| VAL["5. ValidatorAgent\nPost-Action Health & SLA Convergence"]
    VAL -->|"Healthy"| CLS["Incident Closure & Memory Update"]
    VAL -->|"Unhealthy"| RBK["Auto Rollback & Retry Loop"]
    RBK -->|"retry <= max"| PLN
    RBK -->|"Exhausted"| ESC
```

---

## 6. Root-Cause Analysis Workflow

1. **Multivariate Statistical Detection**: `ObserverAgent` evaluates CPU, memory, latency, error rate, and memory growth slope over rolling 30-sample baselines to compute per-metric Z-scores and composite severity.
2. **Dynamic Dependency Topology**: `CausalRCAEngine` merges static architectural call edges with live OTel edges (`trace_collector.get_observed_edges()`).
3. **Propagation Discounting**: Services with downstream anomalous dependencies and no intrinsic saturation are scored down (`origination_factor = 0.1–0.2`), while services showing `origin_fault` spans, host node failure (`NotReady`), or error logs (`OOMKilled`, `SIGSEGV`, `max_connections=100`, `Packet drop`) rank highest.
4. **Structured Diagnosis Output**: Every diagnosis includes the ranked root-cause service, causal confidence score, supporting telemetry Z-scores, matching logs, correlated spans, propagated affected services, and healthy bystanders.

---

## 7. Risk-Aware Remediation Workflow

Every remediation proposal generated by `PlannerAgent` includes `identified_problem`, `supporting_evidence`, `proposed_action`, `target_resource`, `risk_level`, `blast_radius`, `expected_outcome`, and `rollback_strategy`, and passes three safety gates:
1. **Dry-Run Verification**: Simulates or executes server-side Kubernetes `--dry-run` validation before state changes.
2. **OPA Rego PolicyGuard (`policies/healops.rego`)**:
   - Blocks protected namespaces (`kube-system`, `kube-public`, `kube-node-lease`, `istio-system`), forbidden verbs, and replica counts exceeding `8`.
   - Enforces mode gates: `OBSERVE` (blocks all mutations), `ASSISTED` (all mutations require HITL approval), `AUTONOMOUS` (only explicitly allowlisted `LOW`/`MEDIUM` actions execute without human gate; `HIGH`/`CRITICAL` or `blast_radius >= 6` still pause for HITL).
3. **Snapshot & Auto-Rollback**: `ActionAgent` saves a deployment snapshot beforehand; if `ValidatorAgent` detects failed SLA convergence, `ActionAgent` automatically rolls back prior to retrying or escalating.

---

## 8. Technology Stack

| Layer | Technologies |
|---|---|
| **Backend & Orchestration** | Python 3.12, FastAPI, Uvicorn, LangGraph (`MemorySaver` + SQLite checkpoint table), Pydantic v2 |
| **RCA & Analytics** | NetworkX, NumPy, SciPy, scikit-learn, Matplotlib |
| **Governance & Persistence** | OPA Rego (`policies/healops.rego`), SQLAlchemy, Alembic (`001_healops_v2_schema`), PostgreSQL / SQLite, SHA-256 hash chaining |
| **Observability** | OpenTelemetry Collector config, Prometheus (`prometheus_client`), Grafana, Loki, Structured JSON logs |
| **Kubernetes & Deployment** | Kubernetes Python Client, Multi-node Kind (`k8s/kind-multi-node.yaml`), Helm (`helm/healops`), Docker Compose, GitHub Actions |
| **Frontend Control Plane** | React 18, Vite, Tailwind CSS, Recharts, Lucide React, Server-Sent Events (SSE) |

---

## 9. Installation Instructions

```bash
git clone https://github.com/Babysree0805/self-healing-cloud.git
cd self-healing-cloud
git checkout healops-2.0
```

### Backend Dependencies
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

### Frontend Dependencies & Static Bundle
```bash
cd ../frontend
npm install
npm run build
```

---

## 10. Environment Configuration

Copy the placeholder template and review configuration values before running:

```bash
cp .env.example .env
```

Never hardcode or commit `.env`, API tokens, or credentials. See [.env.example](.env.example) and [SECURITY.md](SECURITY.md) for variable details (`SECRET_KEY`, `APP_ENV`, `EXECUTION_MODE`, `K8S_SIMULATION_MODE`, `POLICY_REGO_PATH`, `DATABASE_URL`, `LLM_PROVIDER`).

---

## 11. Local Deployment Instructions

1. **Apply database schema migrations & start FastAPI**:
   ```bash
   cd backend
   alembic upgrade head
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. **Start the SRE Dashboard (either prebuilt at `http://localhost:8000/sre/` or hot-reload dev server)**:
   ```bash
   cd frontend
   npm run dev
   ```
3. **Or run the full observability stack via Docker Compose** (Postgres, Control Plane, Frontend, OTel Collector, Prometheus, Loki, Grafana):
   ```bash
   docker compose up --build -d
   ```

Default local development demo accounts seeded on fresh startup (password `password123` unless overridden via `DEFAULT_DEMO_PASSWORD`): `admin` (`role=admin`), `sre_lead` (`role=sre_engineer`), `viewer_ops` (`role=viewer`).

---

## 12. Kubernetes Deployment Instructions

Create a 3-worker multi-zone cluster using Kind and install via Helm:

```bash
kind create cluster --name healops-multinode --config k8s/kind-multi-node.yaml
helm upgrade --install healops ./helm/healops \
  --namespace ride-hailing-system \
  --create-namespace \
  --set secrets.jwtSecretKey="CHANGE_ME_STRONG_SECRET" \
  --set secrets.postgresPassword="CHANGE_ME_DB_PASSWORD"
```

Full deployment steps (including raw manifests in `k8s/` and least-privilege ServiceAccount RBAC) are documented in [DEPLOYMENT.md](DEPLOYMENT.md) and API contracts in [API_DOCUMENTATION.md](API_DOCUMENTATION.md).

---

## 13. Demo Workflow & Control Plane Views

1. Log in to the SRE Control Plane (`/sre/` or Vite `http://localhost:5173`) as `sre_lead`.
2. Verify cluster nodes (`kind-worker-1..3`), pod placement, and cluster execution mode (`OBSERVE`, `ASSISTED`, `AUTONOMOUS`) in the **Overview** and **Microservices** views.
3. Inject a single-service, cascading, or worker-node failure from **Chaos Simulation** (`POST /api/v1/chaos/inject` or `/api/v1/k8s/nodes/kind-worker-2/fail`).
4. Watch real-time SSE agent progression in **Agent Activity**, inspect dependency fault propagation in **Root Cause Explorer**, review dry-run and blast radius assessments in **Recovery Management** (approving or rejecting HITL gates), inspect **AI Performance & Cost**, and cryptographically verify the chain in **Audit & Security**.

Generated benchmark charts:
- [`benchmarks/results/mttr_and_f1_comparison.png`](benchmarks/results/mttr_and_f1_comparison.png)
- [`benchmarks/results/latency_and_escalation.png`](benchmarks/results/latency_and_escalation.png)

---

## 14. Benchmark Methodology

`benchmarks/run_benchmark.py` executes **320 reproducible trials** (`10 trials x 8 fault scenarios x 4 operational arms`, `seed=42`):
- **8 Fault Scenarios**: `pod_crash`, `memory_leak`, `network_partition`, `db_deadlock`, `cpu_spike`, `cascading_failure`, `simultaneous_faults`, and `node_failure`.
- **4 Compared Arms**:
  1. `Native Kubernetes` (deterministic simulation of `livenessProbe` / eviction timing from `k8s/03-microservices.yaml`)
  2. `Heuristic Automation` (greedy highest-CPU/symptom pod restart without dependency analysis or PolicyGuard)
  3. `HealOps 1.0` (single-node threshold + unweighted BFS baseline without OTel trace isolation or HITL/rollback)
  4. `HealOps 2.0` (**live execution** of the compiled LangGraph workflow, `CausalRCAEngine`, OPA Rego `PolicyGuard`, and `K8sClusterController` with `K8S_SIMULATION_MODE=true`)

Run it yourself:
```bash
python benchmarks/run_benchmark.py --trials 10 --seed 42
```

---

## 15. Actual Experimental Results

Observed output from `python benchmarks/run_benchmark.py --trials 10 --seed 42` (full raw CSVs & breakdown in [`benchmarks/BENCHMARK_REPORT.md`](benchmarks/BENCHMARK_REPORT.md)):

| Operational Arm | Mean MTTR (s) | p95 MTTR (s) | Root-Cause F1 | Recovery Success | Incorrect Remediation | Policy Violations | Human Escalation | Avg Tokens | Wall Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native Kubernetes | 49.39 | 60.00 | 0.792 | 37.5% | 62.5% | 0.0% | 0.0% | 0.0 | 1.02 |
| Heuristic Automation | 19.90 | 35.00 | 0.792 | 42.5% | 57.5% | 25.0% | 0.0% | 0.0 | 3.53 |
| HealOps 1.0 | 11.46 | 26.10 | 0.867 | 73.8% | 26.2% | 25.0% | 12.5% | 438.9 | 22.18 |
| **HealOps 2.0** | **0.50** | **0.50** | **1.000** | **100.0%** | **0.0%** | **0.0%** | **12.5%** | **509.8** | **401.45** |

> **Scope & Timing Transparency**: HealOps 2.0's ~0.50s MTTR (`401.45ms` measured wall-clock orchestration latency clamped to `0.50s`) reflects live Python workflow execution against the deterministic in-memory `K8sClusterController` (`K8S_SIMULATION_MODE=true`) without live kubelet pod pulling/readiness delays (`~4–8s` in physical clusters). Native K8s and Heuristic arms simulate manifest probe/restart latencies. Live external LLM API spend was `$0.00` using local deterministic evidence scoring (token counts represent recorded prompt/completion estimates in `llm_invocations`).

![MTTR and F1 Comparison](benchmarks/results/mttr_and_f1_comparison.png)

---

## 16. Limitations

- **Live Container/Cluster Runtime**: Docker Engine, Kind, and Helm binaries were not running/available on the local Windows build host, so container builds, Docker Compose networking, and multi-node Kind scheduling were validated via schema checks and unit/integration tests rather than live multi-container execution.
- **Offline LLM Fallback**: When external `OPENAI_API_KEY` / `GOOGLE_API_KEY` credentials are unset, agents execute deterministic evidence-grounded reasoning templates rather than remote LLM calls.
- **In-Process Memory Vectors**: `IncidentMemoryService` computes dense 48-dimensional normalized embeddings persisted in SQLAlchemy (`incident_memories`); ultra-large incident corpora would benefit from a native `pgvector` HNSW index in PostgreSQL.

---

## 17. Future Enhancements

- Native `pgvector` HNSW SQL similarity queries for million-scale historical incident retrieval.
- Full Prometheus PromQL & Loki LogQL live HTTP adapter alongside OpenTelemetry Collector gRPC span ingestion.
- Automated multi-node chaos runner in ephemeral GitHub Actions Kind clusters during CI.

---

## 18. Research References

- Gangarapu, B. S., Vardhan, H. R., Reddy, Y. L., & Jagruth, C. S. — *"HealOps: Agentic Fault Diagnosis and Autonomous Recovery for Kubernetes-Based Cloud Infrastructure"*, Department of Computer Science and Engineering (AI), Amrita School of Artificial Intelligence, Coimbatore, India.

---

## 19. Contributors & Attribution

### Original HealOps Research Authors (Collaborative Academic Foundation)
- **Baby Sree Gangarapu**
- **Hindupur Raghavender Vardhan**
- **Yeddula Likitha Reddy**
- **Chintakunta Sai Jagruth**

### HealOps 2.0 Architecture & Engineering Upgrade (`healops-2.0`)
- Stateful LangGraph orchestration (`ObserverAgent`, `DiagnosticAgent`, `PlannerAgent`, `ActionAgent`, `ValidatorAgent`, `EscalationAgent`) with persistent checkpoints, HITL approval interrupts, and auto-rollback/retry loops.
- Evidence-grounded `CausalRCAEngine`, OpenTelemetry span collector, and multivariate EWMA/Z-score detector.
- OPA Rego `PolicyGuard`, RBAC & strict JWT security hardening, SHA-256 hash-chained audit logging, and `IncidentMemoryService`.
- Multi-node Kubernetes controller, Kind & Helm charts, Docker Compose observability stack, upgraded 8-section React SRE Control Plane, Alembic migrations, CI pipeline, 33-test pytest verification suite, and reproducible 320-trial benchmarking framework.
