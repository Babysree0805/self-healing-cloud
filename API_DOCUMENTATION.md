# HealOps 2.0 API Documentation

Interactive OpenAPI / Swagger UI is served live at `/docs` (ReDoc at `/redoc`).  
All control-plane routes are mounted under `/api/v1` unless noted otherwise.

## Authentication & RBAC

Protected mutation and audit endpoints require an `Authorization: Bearer <jwt>` header obtained from `/api/v1/auth/login`.

- **Roles**: `admin`, `sre_engineer`, `viewer`
- **Default dev seed accounts** (for local testing only — rotate passwords before cluster deployment):
  - `admin` (`role=admin`)
  - `sre_lead` (`role=sre_engineer`)
  - `viewer_ops` (`role=viewer`)

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | Public | Verify password hash and issue JWT Bearer token (`401` on invalid credentials) |
| `POST` | `/api/v1/auth/register` | Public | Register standard user account (defaults to safe lowest privilege) |
| `GET` | `/api/v1/auth/me` | Authenticated | Return decoded current operator identity & role |

## Platform Health & Observability

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/` | Public | Platform metadata and capability links |
| `GET` | `/healthz` | Public | Liveness probe (`{"status": "ok", "version": ...}`) |
| `GET` | `/readyz` | Public | Readiness probe verifying database connectivity and tracked node count |
| `GET` | `/api/v1/metrics` | Public | Prometheus scrape endpoint exposing request counters, latencies, and node gauges |
| `GET` | `/api/v1/stream/events` | Public | Server-Sent Events (SSE) live stream of telemetry snapshots, incidents, and agent states |

## Telemetry & Multi-Node Kubernetes Runtime

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/telemetry/overview` | Public | Cluster health score, active incidents, ready node counts, execution mode, pending HITL count |
| `GET` | `/api/v1/telemetry/pods` | Public | Current Kubernetes pod states |
| `GET` | `/api/v1/k8s/nodes` | Public | Worker node inventory (`kind-worker-1..3`), CPU/memory utilization, cordoned/NotReady states |
| `GET` | `/api/v1/k8s/pods` | Public | Multi-node pod-to-node placement and pod status list |
| `POST` | `/api/v1/k8s/nodes/{node_name}/fail` | `admin`, `sre_engineer` | Simulate node failure (`NotReady`) on a worker node |
| `POST` | `/api/v1/k8s/nodes/{node_name}/restore` | `admin`, `sre_engineer` | Restore worker node to `Ready` state |
| `POST` | `/api/v1/k8s/nodes/{node_name}/drain` | `admin`, `sre_engineer` | Cordon node and reschedule hosted pods onto healthy zones |

## Incident Management & Agent Orchestration

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/incidents/` | Public | Recent incidents with causal root-cause fields, confidence score, and MTTR |
| `GET` | `/api/v1/incidents/active` | Public | Open incidents (`status != RESOLVED`) |
| `GET` | `/api/v1/incidents/stats` | Public | Aggregate resolution rate, MTTR average, escalated and awaiting-approval counts |
| `GET` | `/api/v1/incidents/{incident_id}` | Public | Full incident details including serialized evidence and affected downstream services |
| `GET` | `/api/v1/agents/logs` | Public | Persisted execution logs across the six canonical agents |
| `GET` | `/api/v1/agents/live-stream` | Public | Latest in-memory LangGraph state transition events |
| `GET` | `/api/v1/agents/checkpoints` | Public | Persistent LangGraph workflow checkpoints (`WorkflowCheckpointRecord`) |
| `POST` | `/api/v1/agents/trigger-heal/{service_name}` | `admin`, `sre_engineer` | Manually dispatch a LangGraph incident workflow for a service |

## Causal Root-Cause Analysis & Distributed Traces

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/rca/topology` | Public | NetworkX service dependency graph merged with observed OTel edge error/latency stats |
| `GET` | `/api/v1/rca/traces` | Public | Recent collected request/agent spans (filterable by `service_name`, `trace_id`, `limit`) |
| `POST` | `/api/v1/rca/diagnose` | Public | Run evidence-grounded causal diagnosis over telemetry snapshots and trace spans |

## Risk-Aware Recovery, PolicyGuard & HITL Approvals

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/recovery/mode` | Public | Read active execution mode (`OBSERVE`, `ASSISTED`, `AUTONOMOUS`) |
| `PUT` | `/api/v1/recovery/mode` | `admin`, `sre_engineer` | Switch cluster execution mode and append cryptographic audit record |
| `GET` | `/api/v1/recovery/proposals` | Public | List recovery proposals with risk level, blast radius, dry-run output, and Rego decision |
| `POST` | `/api/v1/recovery/{incident_id}/approve` | `admin`, `sre_engineer` | Resume checkpointed LangGraph incident waiting at `HumanApprovalGate` with approval |
| `POST` | `/api/v1/recovery/{incident_id}/reject` | `admin`, `sre_engineer` | Reject proposed remediation and route incident to `EscalationAgent` |

## Historical Incident Memory, AI Cost & Audit

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/memory/` | Public | List historical incident records stored in `IncidentMemoryRecord` |
| `POST` | `/api/v1/memory/search` | Public | Retrieve top-$k$ similar past incidents via hybrid text + telemetry cosine similarity |
| `GET` | `/api/v1/ai-metrics/` | Public | Token usage, invocation latency, success rate, and estimated USD cost per agent |
| `GET` | `/api/v1/audit/` | Authenticated | Query immutable hash-chained audit logs |
| `GET` | `/api/v1/audit/verify` | Authenticated | Cryptographically verify `previous_hash` -> `record_hash` chain integrity |

## Chaos Simulation & Target Workloads

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `POST` | `/api/v1/chaos/inject` | `admin`, `sre_engineer` | Inject `CPU_SPIKE`, `MEMORY_LEAK`, `SERVICE_CRASH`, `TRAFFIC_OVERLOAD`, `DB_BOTTLENECK`, or `NETWORK_PARTITION` |
| `POST` | `/api/v1/chaos/clear/{service_name}` | `admin`, `sre_engineer` | Clear fault from a specific target service |
| `POST` | `/api/v1/chaos/reset-all` | `admin`, `sre_engineer` | Clear all active faults and reset pods to baseline |
| Target workload endpoints | `/api/v1/rides/*`, `/api/v1/driver/*`, `/api/v1/trips/*`, `/api/v1/pricing/*`, `/api/v1/location/*` | Various | Simulated Rydex ride-hailing microservices enforcing active fault behavior |
