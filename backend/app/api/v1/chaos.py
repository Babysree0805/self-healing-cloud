import asyncio
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.agents.observer_agent import collect_cluster_snapshots
from app.agents.workflow import execute_self_healing_pipeline
from app.chaos.chaos_engine import chaos_engine
from app.core.database import SessionLocal
from app.core.security import require_roles
from app.k8s_runtime.k8s_controller import k8s_controller
from app.models.service import Service
from app.observability.telemetry_tracer import trace_collector
from app.schemas.schemas import ChaosInjectRequest, ChaosInjectResponse

router = APIRouter(prefix="/chaos", tags=["Chaos & Failure Simulation"])


@router.post("/inject", response_model=ChaosInjectResponse)
async def inject_chaos_fault(
    req: ChaosInjectRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    valid_types = [
        "CPU_SPIKE",
        "MEMORY_LEAK",
        "SERVICE_CRASH",
        "TRAFFIC_OVERLOAD",
        "DB_BOTTLENECK",
        "NETWORK_PARTITION",
        "NODE_FAILURE",
    ]
    if req.failure_type not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid failure type '{req.failure_type}'. Must be one of: {valid_types}",
        )

    trace_id = uuid.uuid4().hex
    if req.failure_type == "NODE_FAILURE":
        pod = k8s_controller.get_pod_for_service(req.service_name)
        node_name = pod.node if pod else "kind-worker-2"
        k8s_controller.simulate_node_failure(node_name)
        msg_extra = f"Node '{node_name}' marked NotReady."
    else:
        chaos_engine.inject_failure(
            service_name=req.service_name,
            failure_type=req.failure_type,
            intensity=req.intensity or 1.0,
            duration=req.duration_seconds or 60,
        )
        msg_extra = ""

    # Emit distributed trace chain illustrating error propagation from root service upstream
    path = ["api-gateway", "ride-service", "trip-service", req.service_name] if req.service_name in {"pricing-service", "location-service", "notification-service"} else ["api-gateway", req.service_name]
    # Deduplicate while preserving order
    seen = set()
    clean_path = [p for p in path if not (p in seen or seen.add(p))]
    trace_collector.emit_request_chain(
        trace_id=trace_id,
        path_services=clean_path,
        failing_service=req.service_name,
        failure_code=503 if req.failure_type in {"SERVICE_CRASH", "NODE_FAILURE"} else (429 if req.failure_type == "TRAFFIC_OVERLOAD" else 500),
        failure_reason=f"{req.failure_type} injected on {req.service_name}",
    )

    telemetry = {
        "cpu_usage": 98.0 if req.failure_type == "CPU_SPIKE" else 30.0,
        "memory_usage": 95.0 if req.failure_type == "MEMORY_LEAK" else 35.0,
        "latency_ms": 2200.0 if req.failure_type == "DB_BOTTLENECK" else (1450.0 if req.failure_type in {"TRAFFIC_OVERLOAD", "NETWORK_PARTITION"} else 45.0),
        "error_rate": 100.0 if req.failure_type in {"SERVICE_CRASH", "NODE_FAILURE"} else (45.0 if req.failure_type == "NETWORK_PARTITION" else 12.5),
        "pod_status": "Unknown" if req.failure_type == "NODE_FAILURE" else ("CrashLoopBackOff" if req.failure_type == "SERVICE_CRASH" else "Running"),
    }

    try:
        db = SessionLocal()
        srv = db.query(Service).filter(Service.service_name == req.service_name).first()
        if srv:
            srv.status = "CRITICAL" if req.failure_type in {"SERVICE_CRASH", "NETWORK_PARTITION", "NODE_FAILURE"} else "DEGRADED"
            srv.health = 0.0 if req.failure_type in {"SERVICE_CRASH", "NODE_FAILURE"} else 35.0
            srv.cpu_usage = telemetry["cpu_usage"]
            srv.memory_usage = telemetry["memory_usage"]
            srv.latency_ms = telemetry["latency_ms"]
            srv.error_rate = telemetry["error_rate"]
            db.commit()
        db.close()
    except Exception:
        pass

    snapshots = collect_cluster_snapshots(req.service_name, telemetry)
    asyncio.create_task(
        execute_self_healing_pipeline(
            req.service_name,
            telemetry,
            simulate_validation_failure=bool(req.simulate_validation_failure),
            cluster_snapshots=snapshots,
            trace_id=trace_id,
        )
    )

    return ChaosInjectResponse(
        status="INJECTED",
        service_name=req.service_name,
        failure_type=req.failure_type,
        message=f"Fault '{req.failure_type}' injected into '{req.service_name}'. {msg_extra} LangGraph workflow initiated (trace={trace_id[:12]}).",
        timestamp=datetime.now(timezone.utc),
    )


@router.post("/clear/{service_name}")
def clear_service_chaos(
    service_name: str,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    return chaos_engine.clear_fault(service_name)


@router.post("/reset-all")
def reset_all_chaos(
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    for node_name in list(k8s_controller.nodes.keys()):
        k8s_controller.restore_node(node_name)
    return chaos_engine.reset_all()


@router.get("/active-faults", response_model=List[dict])
def get_active_chaos_faults():
    return chaos_engine.get_all_faults()
