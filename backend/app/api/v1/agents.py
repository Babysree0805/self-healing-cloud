import json
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.agents.workflow import execute_self_healing_pipeline, recent_agent_events
from app.core.database import get_db
from app.core.security import require_roles
from app.models.agent_log import AgentLog
from app.models.governance import WorkflowCheckpointRecord
from app.schemas.schemas import AgentLogResponse

router = APIRouter(prefix="/agents", tags=["Agent Activity & LangGraph Engine"])


@router.get("/logs", response_model=List[AgentLogResponse])
def get_agent_logs(limit: int = 50, db: Session = Depends(get_db)):
    return db.query(AgentLog).order_by(AgentLog.timestamp.desc()).limit(limit).all()


@router.get("/live-stream")
def get_live_agent_stream():
    """Returns the latest in-memory agent reasoning stream."""
    return recent_agent_events[-30:]


@router.get("/checkpoints")
def list_workflow_checkpoints(limit: int = 30, db: Session = Depends(get_db)):
    rows = db.query(WorkflowCheckpointRecord).order_by(WorkflowCheckpointRecord.updated_at.desc()).limit(limit).all()
    return [
        {
            "incident_id": r.incident_id,
            "current_node": r.current_node,
            "workflow_status": r.workflow_status,
            "retry_count": r.retry_count,
            "state": json.loads(r.state_json or "{}"),
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]


@router.post("/trigger-heal/{service_name}")
async def trigger_manual_self_heal(
    service_name: str,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    telemetry = {
        "cpu_usage": 92.0,
        "memory_usage": 88.0,
        "latency_ms": 1200.0,
        "error_rate": 8.0,
        "pod_status": "Running",
    }
    background_tasks.add_task(execute_self_healing_pipeline, service_name, telemetry)
    return {"status": "TRIGGERED", "message": f"LangGraph self-healing workflow initiated for {service_name}"}
