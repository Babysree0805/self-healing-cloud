# HealOps 2.0 System Architecture

**HealOps 2.0** upgrades the original academic prototype into an evidence-grounded, risk-aware autonomous cloud operations platform. It decouples target business workloads (`Rydex` ride-hailing microservices) from a stateful **LangGraph** SRE control plane governed by OPA Rego policies, causal OpenTelemetry diagnostics, and multi-node Kubernetes execution.

---

## 1. High-Level Control Plane & Workload Topology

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
        TRP --> PG[("PostgreSQL 15")]
    end

    subgraph Telemetry["Observability Pipeline"]
        PROM["Prometheus Metrics (/metrics)"]
        OTEL["DistributedTraceCollector / OTel"]
        LOKI["Pod Logs / Loki"]
    end

    subgraph ControlPlane["HealOps 2.0 Control Plane (FastAPI + LangGraph)"]
        LG["Stateful LangGraph Workflow (6 Agents + Checkpoints)"]
        RCA["CausalRCAEngine + Multivariate Z-Score"]
        MEM["IncidentMemoryService (48-dim Cosine Similarity)"]
        POL["PolicyGuard (OPA Rego Engine + Audit Hash Chain)"]
        K8S["Multi-Node K8sClusterController (Dry-Run + Rollback)"]
    end

    subgraph UI["React Enterprise SRE Control Plane"]
        DASH["8 Operational Modules + Live SSE"]
    end

    Cluster --> Telemetry
    Telemetry --> LG
    LG <--> RCA
    LG <--> MEM
    LG <--> POL
    POL -->|Authorized Action| K8S
    K8S -->|Patch / Restart / Scale / Drain| Cluster
    ControlPlane <-->|REST + SSE| UI
```

---

## 2. Stateful LangGraph Agent Orchestration

Replaced sequential scripts with a compiled `StateGraph(HealOpsState)` checkpointed in memory (`MemorySaver`) and persisted in SQLite/PostgreSQL (`workflow_checkpoints`).

```mermaid
flowchart TD
    OBS["1. ObserverAgent\nRolling EWMA/Z-score + Node Health"] -->|"ANOMALY_CONFIRMED"| DIA["2. DiagnosticAgent\nCausal Graph + OTel Spans + Logs + Memory"]
    OBS -->|"Nominal"| ENDN(["END"])
    DIA --> PLN["3. PlannerAgent\nRemediation Plan + Risk + Rego PolicyGuard"]
    PLN -->|"OBSERVE_ONLY or BLOCKED"| ESC["6. EscalationAgent\nOperator Paging + Audit"]
    PLN -->|"NEEDS_APPROVAL"| HITL{"HumanApprovalGate\nLangGraph interrupt()"}
    PLN -->|"ALLOW_AUTONOMOUS"| ACT["4. ActionAgent\nPre-Action Snapshot + Dry-Run + Execute"]
    HITL -->|"Approved: Command(resume)"| ACT
    HITL -->|"Rejected"| ESC
    ACT -->|"EXECUTION_FAILED / BLOCKED"| ESC
    ACT -->|"EXECUTED"| VAL["5. ValidatorAgent\nPost-Action Health & SLA Verification"]
    VAL -->|"RESOLVED"| CLS["Incident Closure\nStore IncidentMemory + Audit Hash"]
    VAL -->|"Validation Failed"| RBK["Auto Rollback & Retry Loop"]
    RBK -->|"retry_count <= max_retries"| PLN
    RBK -->|"Retries Exhausted"| ESC
```

### Canonical Agent Responsibilities
1. **ObserverAgent (`observer_agent.py`)**: Scans service snapshots and worker node heartbeats (`kind-worker-1..3`), computes rolling multivariate Z-scores and heap memory slopes (`anomaly_detector.py`), and filters healthy baselines.
2. **DiagnosticAgent (`diagnostic_agent.py`)**: Invokes `CausalRCAEngine` (`causal_engine.py`) across NetworkX service call graphs, OpenTelemetry-style spans (`DistributedTraceCollector`), parsed pod error signatures, and node readiness states, then queries `IncidentMemoryService` for top-k prior incidents.
3. **PlannerAgent (`planner_agent.py`)**: Synthesizes a structured recovery proposal (`identified_problem`, `proposed_action`, `target_resource`, `risk_level`, `blast_radius`, `rollback_strategy`), runs `K8sClusterController` dry-run checks, and evaluates `policies/healops.rego` rules via `PolicyGuard`.
4. **HumanApprovalGate (`workflow.py`)**: Suspends execution safely via LangGraph `interrupt()` when `EXECUTION_MODE=ASSISTED`, when `risk_level` is `HIGH`/`CRITICAL`, or when `blast_radius >= 6` (such as node drain or DB reset), resuming only on authenticated operator approval.
5. **ActionAgent (`action_agent.py`)**: Captures a pre-change deployment snapshot, re-verifies PolicyGuard authorization, and executes bounded idempotent actions (`RESTART_POD`, `SCALE_REPLICAS`, `RESET_DB_POOL`, `ROLLBACK_DEPLOYMENT`, `DRAIN_NODE`).
6. **ValidatorAgent (`validation_agent.py`) & EscalationAgent (`escalation_agent.py`)**: Confirms recovery SLA health; upon failure, triggers automatic deployment rollback (`rollback_from_snapshot`) and bounded retries before escalating to on-call engineers.

---

## 3. Causal Root-Cause Scoring

Rather than relying on ungrounded LLM guesses, `CausalRCAEngine` combines four deterministic signals for each candidate service $s$:
- **Direct Multivariate Anomaly Score** (`z_score`, CPU/memory/latency/error deviations, and container states such as `CrashLoopBackOff`).
- **OTel Trace Origin Weighting**: Rewards services marked with root span errors (`origin_fault=True`) while penalizing callers whose spans failed exclusively from downstream propagation (`propagated=True`).
- **Topology Propagation Filtering**: Identifies downstream anomalous callees so symptoms on `api-gateway` or `ride-service` attribute responsibility to the failing upstream dependency (`driver-service`, `auth-service`, etc.).
- **Node & Log Evidence**: Boosts causal score when `pod.node` is `NotReady` or pod stdout contains explicit error signatures (`OOMKilled`, `SIGSEGV`, `max_connections=100`, `Packet drop`).

---

## 4. Governance, Auditability & Data Schema

- **Policy Engine**: `policies/healops.rego` loaded by `PolicyGuard` enforces namespace allowlists, forbidden actions (`delete_namespace`, `exec_shell`, `drain_control_plane`), replica ceilings (`<= 8`), and mode/risk authorization gates.
- **Cryptographic Audit Chain**: Every mode change, policy verdict, HITL approval, execution, and rollback appends an `AuditLogRecord` storing `SHA-256(previous_hash | incident_id | actor | event_type | action | decision | details)`, verifiable via `GET /api/v1/audit/verify`.
- **Migrations & Tables**: Managed via Alembic (`backend/alembic/versions/001_healops_v2_schema.py`) covering `services`, `incidents`, `agent_logs`, `knowledge_base`, `users`, `recovery_proposals`, `audit_logs`, `incident_memories`, `llm_invocations`, `node_states`, `workflow_checkpoints`, and `system_settings`.
