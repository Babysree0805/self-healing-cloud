# Existing Architecture (HealOps 1.0 Baseline)

## 1. Repository Layout

```
self-healing-cloud/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, DB seeding, monitoring lifespan task
│   │   ├── core/                    # config.py, database.py (SQLAlchemy), security.py (JWT/bcrypt)
│   │   ├── models/                  # User, Service, Incident, KnowledgeBase, AgentLog
│   │   ├── schemas/                 # Pydantic v2 request/response models
│   │   ├── services/                # 8 FastAPI ride-hailing microservices + /metrics
│   │   ├── chaos/                   # ChaosEngine singleton (6 fault types, HTTP enforcement)
│   │   ├── k8s_runtime/             # In-memory K8sClusterController simulator
│   │   ├── agents/                  # LangGraph StateGraph (unused) + 7 sequential agent functions
│   │   └── api/                     # v1 REST routers + SSE /stream/events
│   ├── static/                      # Prebuilt bundles for /app and /sre
│   └── tests/                       # 18 pytest unit/integration tests
├── frontend/                        # Original SRE Dashboard (React 18 + Recharts + Vite)
├── velocity-app/                    # Rydex Ride-Hailing App + standalone Vercel Admin portal
├── k8s/                             # 9 static Kubernetes manifests (00-namespace .. 08-ingress)
├── docker-compose.yml               # Postgres, Backend, Frontend, Prometheus
└── prometheus.yml                   # 5s scrape config targeting backend:8000/api/v1/metrics
```

---

## 2. Current Control Flow & Agent Communication

```mermaid
flowchart LR
    M["autonomous_monitoring_loop (4s poll)"] -->|"fault detected"| P["execute_self_healing_pipeline"]
    P -->|"direct call + sleep"| A1["monitoring_agent"]
    A1 --> A2["anomaly_agent"]
    A2 --> A3["rca_agent"]
    A3 --> A4["planner_agent"]
    A4 --> A5["execution_agent"]
    A5 -->|"clears ChaosEngine + K8sController"| A6["validation_agent"]
    A6 --> A7["knowledge_base"]
    A1 -.->|"SSE broadcast"| UI["React SSE Client"]
```

### Key Characteristics of Current Implementation
1. **Communication:** Agents mutate a shared `SREState` `TypedDict` passed sequentially by Python function calls inside `execute_self_healing_pipeline()` (not via the compiled LangGraph `StateGraph`).
2. **Planning:** `planner_agent.py` maps 5 string error signatures (`UNBOUNDED_HEAP_MEMORY_LEAK`, `CONTAINER_CRASH_LOOP`, `TRAFFIC_SURGE_CAPACITY_BREACH`, `CPU_CORE_SATURATION`, `DATABASE_LOCK_CONTENTION`) via `if/elif` to `RESTART_POD` or `SCALE_REPLICAS`.
3. **Anomaly Detection:** `anomaly_agent.py` applies fixed static thresholds (`cpu >= 80`, `memory >= 80`, `latency >= 1000`, `error_rate >= 5`, `pod_status in CrashLoop/OOM/Error`).
4. **RCA:** `rca_agent.py` translates the detected anomaly types into fixed explanatory text and a static 3-line `chain_of_thought`.
5. **Remediation & Runtime:** `execution_agent.py` calls `k8s_controller` (`K8sClusterController` in-memory dict) and immediately calls `chaos_engine.clear_fault(service_name)`.
6. **Persistence:** SQLite (`sqlite:///./self_healing_cloud.db`) locally or PostgreSQL 15 via `docker-compose.yml`.

---

## 3. Microservice Dependency Graph (Baseline)

```mermaid
graph TD
    GW["api-gateway (:8000)"] --> AUTH["auth-service (:8001)"]
    GW --> RIDE["ride-service (:8002)"]
    GW --> DRV["driver-service (:8003)"]
    RIDE --> TRIP["trip-service (:8004)"]
    DRV --> TRIP
    TRIP --> PRICE["pricing-service (:8005)"]
    TRIP --> LOC["location-service (:8006)"]
    TRIP --> NOTIF["notification-service (:8007)"]
```
