import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.workflow import resume_incident_workflow
from app.core.database import get_db
from app.core.security import get_current_user_payload, require_roles
from app.governance.policy_guard import (
    get_execution_mode,
    set_execution_mode,
    verify_audit_chain,
)
from app.memory.incident_memory import incident_memory_service
from app.models.governance import AuditLogRecord, LLMInvocationRecord, RecoveryProposalRecord
from app.observability.telemetry_tracer import trace_collector
from app.rca.causal_engine import causal_rca_engine
from app.schemas.schemas import (
    ApprovalDecisionRequest,
    CausalDiagnoseRequest,
    ExecutionModeRequest,
    MemorySearchRequest,
)

router = APIRouter(tags=["HealOps 2.0 Governance, RCA, Memory & Audit"])


# --- Execution Mode & Risk-Aware Recovery Proposals ---
@router.get("/recovery/mode")
def read_execution_mode(db: Session = Depends(get_db)):
    return {"execution_mode": get_execution_mode(db)}


@router.put("/recovery/mode")
def update_execution_mode(
    req: ExecutionModeRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    try:
        new_mode = set_execution_mode(req.mode, actor=current_user.get("username", "operator"), db=db)
        return {"execution_mode": new_mode, "updated_by": current_user.get("username")}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/recovery/proposals")
def list_recovery_proposals(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(RecoveryProposalRecord).order_by(RecoveryProposalRecord.created_at.desc()).limit(limit).all()
    result = []
    for r in rows:
        result.append({
            "proposal_id": r.proposal_id,
            "incident_id": r.incident_id,
            "service_name": r.service_name,
            "identified_problem": r.identified_problem,
            "supporting_evidence": json.loads(r.supporting_evidence_json or "[]"),
            "proposed_action": r.proposed_action,
            "k8s_command": r.k8s_command,
            "target_resource": r.target_resource,
            "expected_impact": r.expected_impact,
            "risk_level": r.risk_level,
            "blast_radius": r.blast_radius,
            "affected_dependents": json.loads(r.affected_dependents_json or "[]"),
            "expected_outcome": r.expected_outcome,
            "rollback_strategy": r.rollback_strategy,
            "confidence_score": r.confidence_score,
            "policy_status": r.policy_status,
            "policy_reasons": json.loads(r.policy_reasons_json or "[]"),
            "dry_run_passed": r.dry_run_passed,
            "dry_run_output": r.dry_run_output,
            "execution_mode": r.execution_mode,
            "approval_status": r.approval_status,
            "approved_by": r.approved_by,
            "approved_at": r.approved_at.isoformat() if r.approved_at else None,
            "execution_status": r.execution_status,
            "rollback_executed": r.rollback_executed,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return result


@router.post("/recovery/{incident_id}/approve")
async def approve_recovery(
    incident_id: str,
    req: Optional[ApprovalDecisionRequest] = None,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    actor = current_user.get("username", "operator")
    reason = req.reason if req else ""
    try:
        final_state = await resume_incident_workflow(
            incident_id=incident_id,
            approved=True,
            actor=actor,
            reason=reason or "Approved via SRE control plane",
        )
        return {
            "status": final_state.get("status"),
            "incident_id": incident_id,
            "approved_by": actor,
            "execution_result": final_state.get("execution_result"),
            "validation": final_state.get("validation"),
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/recovery/{incident_id}/reject")
async def reject_recovery(
    incident_id: str,
    req: Optional[ApprovalDecisionRequest] = None,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    actor = current_user.get("username", "operator")
    reason = req.reason if req else "Rejected by SRE operator"
    try:
        final_state = await resume_incident_workflow(
            incident_id=incident_id,
            approved=False,
            actor=actor,
            reason=reason,
        )
        return {
            "status": final_state.get("status"),
            "incident_id": incident_id,
            "rejected_by": actor,
            "escalation": final_state.get("escalation"),
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- Causal Root Cause Explorer & OpenTelemetry Traces ---
@router.get("/rca/topology")
def get_dependency_topology():
    graph = causal_rca_engine.build_dependency_graph()
    nodes = [
        {"id": n, **graph.nodes[n]}
        for n in graph.nodes
    ]
    edges = [
        {"source": u, "target": v, **d}
        for u, v, d in graph.edges(data=True)
    ]
    return {"nodes": nodes, "edges": edges}


@router.get("/rca/traces")
def get_distributed_traces(service_name: Optional[str] = None, trace_id: Optional[str] = None, limit: int = 80):
    return trace_collector.get_recent_spans(service_name=service_name, trace_id=trace_id, limit=limit)


@router.post("/rca/diagnose")
def run_manual_causal_diagnosis(req: CausalDiagnoseRequest):
    return causal_rca_engine.diagnose(
        alert_service=req.service_name,
        telemetry=req.telemetry,
        service_snapshots=req.service_snapshots,
        trace_id=req.trace_id,
    )


# --- Historical Incident Memory ---
@router.get("/memory/")
def list_incident_memories(limit: int = 50, db: Session = Depends(get_db)):
    return incident_memory_service.list_memories(limit=limit, db=db)


@router.post("/memory/search")
def search_similar_memories(req: MemorySearchRequest, db: Session = Depends(get_db)):
    return incident_memory_service.retrieve_similar_incidents(
        service_name=req.service_name,
        error_signature=req.error_signature,
        root_cause=req.root_cause or "",
        telemetry=req.telemetry,
        top_k=req.top_k,
        db=db,
    )


# --- AI Performance & Cost ---
@router.get("/ai-metrics/")
def get_ai_performance_metrics(db: Session = Depends(get_db)):
    rows = db.query(LLMInvocationRecord).order_by(LLMInvocationRecord.timestamp.desc()).limit(500).all()
    if not rows:
        return {
            "total_invocations": 0,
            "total_tokens": 0,
            "total_cost_usd": 0.0,
            "avg_latency_ms": 0.0,
            "success_rate": 100.0,
            "by_agent": [],
            "recent": [],
        }

    total_tokens = sum(r.total_tokens for r in rows)
    total_cost = round(sum(r.estimated_cost_usd for r in rows), 6)
    avg_lat = round(sum(r.latency_ms for r in rows) / len(rows), 2)
    success_rate = round((sum(1 for r in rows if r.success) / len(rows)) * 100.0, 2)

    by_agent_map = {}
    for r in rows:
        item = by_agent_map.setdefault(
            r.agent_name,
            {"agent_name": r.agent_name, "invocations": 0, "tokens": 0, "cost_usd": 0.0, "_lat_sum": 0.0, "successes": 0},
        )
        item["invocations"] += 1
        item["tokens"] += r.total_tokens
        item["cost_usd"] += r.estimated_cost_usd
        item["_lat_sum"] += r.latency_ms
        if r.success:
            item["successes"] += 1

    by_agent = [
        {
            "agent_name": v["agent_name"],
            "invocations": v["invocations"],
            "tokens": v["tokens"],
            "cost_usd": round(v["cost_usd"], 6),
            "avg_latency_ms": round(v["_lat_sum"] / v["invocations"], 2),
            "success_rate": round((v["successes"] / v["invocations"]) * 100.0, 1),
        }
        for v in by_agent_map.values()
    ]

    return {
        "total_invocations": len(rows),
        "total_tokens": total_tokens,
        "total_cost_usd": total_cost,
        "avg_latency_ms": avg_lat,
        "success_rate": success_rate,
        "by_agent": by_agent,
        "recent": [
            {
                "invocation_id": r.invocation_id,
                "incident_id": r.incident_id,
                "agent_name": r.agent_name,
                "model_name": r.model_name,
                "provider": r.provider,
                "total_tokens": r.total_tokens,
                "latency_ms": r.latency_ms,
                "estimated_cost_usd": r.estimated_cost_usd,
                "success": r.success,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
            }
            for r in rows[:30]
        ],
    }


# --- Immutable Audit & Security ---
@router.get("/audit/")
def get_audit_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user_payload),
):
    rows = db.query(AuditLogRecord).order_by(AuditLogRecord.timestamp.desc()).limit(limit).all()
    return [
        {
            "audit_id": r.audit_id,
            "incident_id": r.incident_id,
            "actor": r.actor,
            "actor_role": r.actor_role,
            "event_type": r.event_type,
            "target_resource": r.target_resource,
            "action": r.action,
            "decision": r.decision,
            "details": json.loads(r.details_json or "{}"),
            "previous_hash": r.previous_hash,
            "record_hash": r.record_hash,
            "timestamp": r.timestamp.isoformat() if r.timestamp else None,
        }
        for r in rows
    ]


@router.get("/audit/verify")
def verify_immutable_audit_chain(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user_payload),
):
    return verify_audit_chain(db)
