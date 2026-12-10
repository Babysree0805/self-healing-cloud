import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.agents.workflow import autonomous_monitoring_loop
from app.api.stream import router as stream_router
from app.api.v1.agents import router as agents_router
from app.api.v1.chaos import router as chaos_router
from app.api.v1.governance import router as governance_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.k8s import router as k8s_router
from app.api.v1.knowledge_base import router as kb_router
from app.api.v1.services import router as services_router
from app.api.v1.telemetry import router as telemetry_router
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.logging_config import configure_structured_logging, trace_id_ctx
from app.core.security import get_password_hash
from app.k8s_runtime.k8s_controller import k8s_controller
from app.memory.incident_memory import incident_memory_service
from app.models.agent_log import AgentLog
from app.models.governance import IncidentMemoryRecord, NodeStateRecord, SystemSetting
from app.models.incident import Incident
from app.models.knowledge_base import KnowledgeBase
from app.models.service import Service
from app.models.user import User
from app.observability.telemetry_tracer import trace_collector
from app.services.auth_service import router as auth_router
from app.services.driver_service import router as driver_router
from app.services.gateway import REQUEST_COUNT, REQUEST_LATENCY, router as gateway_router
from app.services.location_service import router as location_router
from app.services.notification_service import router as notification_router
from app.services.pricing_service import router as pricing_router
from app.services.ride_service import router as ride_router
from app.services.trip_service import router as trip_router

configure_structured_logging(logging.INFO)
logger = logging.getLogger("main")


def _ensure_sqlite_columns() -> None:
    """Safely adds HealOps 2.0 columns if an older SQLite database file is present."""
    if "sqlite" not in settings.DATABASE_URL:
        return
    expected_incident_cols = {
        "root_cause_service": "TEXT",
        "confidence_score": "FLOAT DEFAULT 0.0",
        "execution_mode": "TEXT DEFAULT 'AUTONOMOUS'",
        "risk_level": "TEXT DEFAULT 'LOW'",
        "blast_radius": "INTEGER DEFAULT 1",
        "approval_status": "TEXT DEFAULT 'AUTO_APPROVED'",
        "approved_by": "TEXT",
        "rollback_status": "TEXT DEFAULT 'NONE'",
        "escalated_reason": "TEXT",
        "retry_count": "INTEGER DEFAULT 0",
        "trace_id": "TEXT",
        "evidence_json": "TEXT",
        "affected_services_json": "TEXT",
    }
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA table_info(incidents)")).fetchall()
        existing = {row[1] for row in rows}
        for col, col_type in expected_incident_cols.items():
            if col not in existing:
                conn.execute(text(f"ALTER TABLE incidents ADD COLUMN {col} {col_type}"))
        conn.commit()


def seed_database():
    """Initializes schema and seeds baseline services, RBAC users, nodes, playbooks, and memory."""
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns()

    db = SessionLocal()
    try:
        # 1. Seed Users (including viewer role for RBAC verification)
        if db.query(User).count() == 0:
            default_pw = os.getenv("DEFAULT_DEMO_PASSWORD", "password123")
            users_to_seed = [
                User(
                    user_id=str(uuid.uuid4()),
                    username="admin",
                    email="admin@cloudplatform.internal",
                    password=get_password_hash(default_pw),
                    role="admin",
                ),
                User(
                    user_id=str(uuid.uuid4()),
                    username="sre_lead",
                    email="sre_lead@cloudplatform.internal",
                    password=get_password_hash(default_pw),
                    role="sre_engineer",
                ),
                User(
                    user_id=str(uuid.uuid4()),
                    username="cloud_engineer",
                    email="engineer@cloudplatform.internal",
                    password=get_password_hash(default_pw),
                    role="sre_engineer",
                ),
                User(
                    user_id=str(uuid.uuid4()),
                    username="viewer_ops",
                    email="viewer@cloudplatform.internal",
                    password=get_password_hash(default_pw),
                    role="viewer",
                ),
                User(
                    user_id=str(uuid.uuid4()),
                    username="priya_sharma",
                    email="priya@rydex.app",
                    password=get_password_hash(default_pw),
                    role="rider",
                ),
            ]
            db.add_all(users_to_seed)
            logger.info("Seeded RBAC users (admin, sre_lead, cloud_engineer, viewer_ops, priya_sharma).")

        # 2. Seed Microservices Workload
        if db.query(Service).count() == 0:
            services_data = [
                ("auth-service", "Authentication Service", 8001),
                ("ride-service", "Ride Matching Service", 8002),
                ("driver-service", "Driver Fleet Service", 8003),
                ("trip-service", "Trip Lifecycle Service", 8004),
                ("pricing-service", "Dynamic Pricing Service", 8005),
                ("location-service", "Location Telemetry Service", 8006),
                ("notification-service", "Notification Service", 8007),
                ("api-gateway", "API Ingress Gateway", 8000),
            ]
            for s_name, d_name, port in services_data:
                pod = k8s_controller.get_pod_for_service(s_name)
                db.add(
                    Service(
                        service_name=s_name,
                        display_name=d_name,
                        port=port,
                        status="HEALTHY",
                        health=100.0,
                        cpu_usage=18.0,
                        memory_usage=28.0,
                        latency_ms=42.0,
                        error_rate=0.0,
                        request_count=1240,
                        restart_count=0,
                        active_replicas=1,
                        target_replicas=1,
                        pod_name=pod.pod_name if pod else f"{s_name}-pod-7d4f9b",
                        version="v1.2.0",
                    )
                )

        # 3. Seed Multi-Node States
        if db.query(NodeStateRecord).count() == 0:
            for nd in k8s_controller.get_all_nodes():
                db.add(
                    NodeStateRecord(
                        node_name=nd["node_name"],
                        role=nd["role"],
                        status=nd["status"],
                        cpu_capacity_cores=nd["cpu_capacity_cores"],
                        cpu_usage_pct=nd["cpu_usage_pct"],
                        memory_capacity_gb=nd["memory_capacity_gb"],
                        memory_usage_pct=nd["memory_usage_pct"],
                        pod_count=nd["pod_count"],
                        zone=nd["zone"],
                    )
                )

        # 4. Seed Default Execution Mode Setting
        if not db.query(SystemSetting).filter(SystemSetting.key == "execution_mode").first():
            db.add(SystemSetting(key="execution_mode", value=settings.EXECUTION_MODE.upper(), updated_by="system"))

        # 5. Seed Knowledge Base Playbooks
        if db.query(KnowledgeBase).count() == 0:
            playbooks = [
                KnowledgeBase(
                    issue="Trip Service High Memory Leak",
                    service_name="trip-service",
                    error_signature="UNBOUNDED_HEAP_MEMORY_LEAK",
                    root_cause="Unbounded in-memory active trip object cache holding heap references.",
                    solution="Restart pod to reclaim heap; escalate to deployment rollback on recurrence.",
                    recovery_action="RESTART_POD",
                    success_rate=98.5,
                    times_applied=14,
                    last_applied_at=datetime.now(timezone.utc),
                ),
                KnowledgeBase(
                    issue="Ride Service Traffic / CPU Surge",
                    service_name="ride-service",
                    error_signature="TRAFFIC_SURGE_CAPACITY_BREACH",
                    root_cause="Rush-hour surge exceeded single-pod queue threshold.",
                    solution="Scale deployment horizontally to 3 replicas via HPA.",
                    recovery_action="SCALE_REPLICAS",
                    success_rate=100.0,
                    times_applied=9,
                    last_applied_at=datetime.now(timezone.utc),
                ),
                KnowledgeBase(
                    issue="Driver Service CrashLoopBackOff",
                    service_name="driver-service",
                    error_signature="CONTAINER_CRASH_LOOP",
                    root_cause="Unhandled SIGSEGV exception in telemetry worker thread.",
                    solution="Force pod delete to spawn clean ReplicaSet container.",
                    recovery_action="RESTART_POD",
                    success_rate=100.0,
                    times_applied=6,
                    last_applied_at=datetime.now(timezone.utc),
                ),
                KnowledgeBase(
                    issue="PostgreSQL Lock Contention",
                    service_name="auth-service",
                    error_signature="DATABASE_LOCK_CONTENTION",
                    root_cause="PostgreSQL connection pool exhausted by idle transactions.",
                    solution="Recycle DB pool & restart service pod cleanly.",
                    recovery_action="RESET_DB_POOL",
                    success_rate=96.0,
                    times_applied=11,
                    last_applied_at=datetime.now(timezone.utc),
                ),
            ]
            db.add_all(playbooks)

        # 6. Seed Baseline Historical Incident Memories
        if db.query(IncidentMemoryRecord).count() == 0:
            db.commit()
            incident_memory_service.store_incident_memory(
                incident_id="INC-HIST-001",
                service_name="trip-service",
                error_signature="UNBOUNDED_HEAP_MEMORY_LEAK",
                root_cause="In-memory ride cache retained stale objects past 92% memory ceiling.",
                telemetry={"cpu_usage": 26.0, "memory_usage": 94.0, "latency_ms": 140.0, "error_rate": 2.0, "pod_status": "Running"},
                evidence_summary="Monotonic memory slope +8%/tick correlated with OOM warnings.",
                remediation_action="ROLLBACK_DEPLOYMENT",
                outcome="RESOLVED",
                mttr_seconds=9.8,
                operator_decision="AUTO_POLICY_ALLOWED",
                db=db,
            )
            incident_memory_service.store_incident_memory(
                incident_id="INC-HIST-002",
                service_name="auth-service",
                error_signature="DATABASE_LOCK_CONTENTION",
                root_cause="Orphaned transactions exhausted PostgreSQL max_connections=100 pool.",
                telemetry={"cpu_usage": 22.0, "memory_usage": 34.0, "latency_ms": 2400.0, "error_rate": 100.0, "pod_status": "Running"},
                evidence_summary="Latency > 2200ms with nominal CPU and pool-exhausted SQL logs.",
                remediation_action="RESET_DB_POOL",
                outcome="RESOLVED",
                mttr_seconds=8.6,
                operator_decision="APPROVED_BY_sre_lead",
                db=db,
            )

        db.commit()
    except Exception as exc:
        logger.error(f"Error seeding database: {exc}")
        db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_database()
    monitor_task = asyncio.create_task(autonomous_monitoring_loop())
    yield
    monitor_task.cancel()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.PROJECT_VERSION,
    description="HealOps 2.0 — Evidence-Grounded, Risk-Aware Autonomous Cloud Operations Platform",
    lifespan=lifespan,
)

# Explicit CORS policy
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def otel_and_prometheus_middleware(request: Request, call_next):
    trace_id = request.headers.get("traceparent", uuid.uuid4().hex).replace("-", "")[:32]
    token = trace_id_ctx.set(trace_id)
    start = time.perf_counter()
    try:
        response = await call_next(request)
        duration_sec = time.perf_counter() - start
        path = request.url.path
        REQUEST_COUNT.labels(method=request.method, endpoint=path, status=str(response.status_code)).inc()
        REQUEST_LATENCY.labels(endpoint=path).observe(duration_sec)
        if path.startswith("/api/v1/") and not path.startswith("/api/v1/stream"):
            svc = "auth-service" if "/auth" in path else ("ride-service" if "/rides" in path else "api-gateway")
            trace_collector.record_span(
                service_name=svc,
                operation=f"{request.method} {path}",
                duration_ms=duration_sec * 1000.0,
                status_code=response.status_code,
                trace_id=trace_id,
            )
        response.headers["X-Trace-ID"] = trace_id
        return response
    finally:
        trace_id_ctx.reset(token)


# Mount Microservices & API Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(ride_router, prefix=settings.API_V1_STR)
app.include_router(driver_router, prefix=settings.API_V1_STR)
app.include_router(trip_router, prefix=settings.API_V1_STR)
app.include_router(pricing_router, prefix=settings.API_V1_STR)
app.include_router(location_router, prefix=settings.API_V1_STR)
app.include_router(notification_router, prefix=settings.API_V1_STR)
app.include_router(gateway_router, prefix=settings.API_V1_STR)

app.include_router(telemetry_router, prefix=settings.API_V1_STR)
app.include_router(services_router, prefix=settings.API_V1_STR)
app.include_router(incidents_router, prefix=settings.API_V1_STR)
app.include_router(agents_router, prefix=settings.API_V1_STR)
app.include_router(chaos_router, prefix=settings.API_V1_STR)
app.include_router(kb_router, prefix=settings.API_V1_STR)
app.include_router(k8s_router, prefix=settings.API_V1_STR)
app.include_router(governance_router, prefix=settings.API_V1_STR)
app.include_router(stream_router, prefix=settings.API_V1_STR)

# Static frontends
_rydex_static = os.path.join(os.path.dirname(__file__), "..", "static", "rydex-app")
_sre_static = os.path.join(os.path.dirname(__file__), "..", "static", "sre-dashboard")

if os.path.exists(_rydex_static):
    app.mount("/app", StaticFiles(directory=_rydex_static, html=True), name="rydex-app")

if os.path.exists(_sre_static):
    app.mount("/sre", StaticFiles(directory=_sre_static, html=True), name="sre-dashboard")


@app.get("/healthz")
def healthz():
    return {"status": "ok", "version": settings.PROJECT_VERSION}


@app.get("/readyz")
def readyz():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected", "nodes": len(k8s_controller.nodes)}
    finally:
        db.close()


@app.get("/")
def root():
    return {
        "platform": settings.PROJECT_NAME,
        "status": "ONLINE",
        "version": settings.PROJECT_VERSION,
        "docs_url": "/docs",
        "healthz": "/healthz",
        "readyz": "/readyz",
        "metrics_url": f"{settings.API_V1_STR}/metrics",
        "telemetry_overview": f"{settings.API_V1_STR}/telemetry/overview",
        "k8s_nodes": f"{settings.API_V1_STR}/k8s/nodes",
        "k8s_pods": f"{settings.API_V1_STR}/k8s/pods",
        "recovery_proposals": f"{settings.API_V1_STR}/recovery/proposals",
        "audit_trail": f"{settings.API_V1_STR}/audit/",
        "live_stream": f"{settings.API_V1_STR}/stream/events",
    }
