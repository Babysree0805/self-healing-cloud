import asyncio
import json
import logging
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt

from app.agents.action_agent import run_action_agent
from app.agents.diagnostic_agent import run_diagnostic_agent
from app.agents.escalation_agent import run_escalation_agent, run_rollback_step
from app.agents.knowledge_base import run_knowledge_base_agent
from app.agents.observer_agent import collect_cluster_snapshots, run_observer_agent
from app.agents.planner_agent import run_planner_agent
from app.agents.state import HealOpsState, SREState
from app.agents.validation_agent import run_validation_agent
from app.chaos.chaos_engine import chaos_engine
from app.core.config import settings
from app.core.database import SessionLocal
from app.governance.policy_guard import get_execution_mode, record_audit_event
from app.k8s_runtime.k8s_controller import k8s_controller
from app.models.governance import NodeStateRecord, RecoveryProposalRecord, WorkflowCheckpointRecord
from app.models.incident import Incident
from app.models.service import Service
from app.observability.telemetry_tracer import trace_collector
from app.services.gateway import ACTIVE_INCIDENTS_GAUGE, CLUSTER_CPU_GAUGE, CLUSTER_MEMORY_GAUGE

logger = logging.getLogger("sre_workflow")

live_event_subscribers: List[asyncio.Queue] = []
active_healing_services: Set[str] = set()
recent_agent_events: List[dict] = []

# Persistent LangGraph checkpointer (backed by MemorySaver + SQLite WorkflowCheckpointRecord)
graph_checkpointer = MemorySaver()


def record_recent_event(event_dict: dict) -> None:
    recent_agent_events.append(event_dict)
    if len(recent_agent_events) > 100:
        recent_agent_events.pop(0)


async def broadcast_agent_event(event_type: str, data: dict) -> None:
    payload = {
        "event_type": event_type,
        "data": data,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    dead_queues = []
    for q in list(live_event_subscribers):
        try:
            q.put_nowait(payload)
        except Exception:
            dead_queues.append(q)
    for dq in dead_queues:
        if dq in live_event_subscribers:
            live_event_subscribers.remove(dq)


def _persist_checkpoint(incident_id: str, node_name: str, state: Dict[str, Any]) -> None:
    db = SessionLocal()
    try:
        rec = db.query(WorkflowCheckpointRecord).filter(WorkflowCheckpointRecord.incident_id == incident_id).first()
        serialized = json.dumps(state, default=str)
        if rec:
            rec.current_node = node_name
            rec.workflow_status = state.get("status", "UNKNOWN")
            rec.retry_count = int(state.get("retry_count", 0))
            rec.state_json = serialized
            rec.updated_at = datetime.now(timezone.utc)
        else:
            db.add(
                WorkflowCheckpointRecord(
                    incident_id=incident_id,
                    current_node=node_name,
                    workflow_status=state.get("status", "UNKNOWN"),
                    retry_count=int(state.get("retry_count", 0)),
                    state_json=serialized,
                )
            )
        db.commit()
    except Exception as exc:
        logger.debug(f"Checkpoint persist skipped for {incident_id}: {exc}")
        db.rollback()
    finally:
        db.close()


# --- LangGraph Nodes ---
def _node_observer(state: HealOpsState) -> HealOpsState:
    return run_observer_agent(state)


def _node_diagnostic(state: HealOpsState) -> HealOpsState:
    incident_id = state.get("incident_id")
    service_name = state.get("service_name", "unknown-service")
    anomalies = state.get("anomalies", [])
    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        err_type = anomalies[0]["type"] if anomalies else "DEGRADATION"
        if not inc:
            db.add(
                Incident(
                    incident_id=incident_id,
                    service_name=service_name,
                    error_type=err_type,
                    severity="CRITICAL" if err_type in {"SERVICE_CRASH", "NODE_FAILURE"} else "HIGH",
                    detected_by="ObserverAgent",
                    status="ANALYZING",
                    execution_mode=state.get("execution_mode", get_execution_mode()),
                    trace_id=state.get("trace_id"),
                )
            )
        else:
            inc.status = "ANALYZING"
        db.commit()
    except Exception as exc:
        logger.error(f"DB error in diagnostic node: {exc}")
        db.rollback()
    finally:
        db.close()

    return run_diagnostic_agent(state)


def _node_planner(state: HealOpsState) -> HealOpsState:
    updated = run_planner_agent(state)
    incident_id = updated.get("incident_id")
    root_cause = updated.get("root_cause", {})
    plan = updated.get("recovery_plan", {})
    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        if inc:
            inc.root_cause = root_cause.get("primary_cause")
            inc.root_cause_service = root_cause.get("service_name")
            inc.confidence_score = float(root_cause.get("confidence", 0.9))
            inc.recovery_action = plan.get("action_type")
            inc.risk_level = plan.get("risk_level", "LOW")
            inc.blast_radius = int(plan.get("blast_radius", 1))
            inc.execution_mode = plan.get("execution_mode", "AUTONOMOUS")
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()
    return updated


def _node_human_approval(state: HealOpsState) -> HealOpsState:
    incident_id = state.get("incident_id", "INC-GEN")
    plan = state.get("recovery_plan", {})
    proposal_id = plan.get("proposal_id")

    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        if inc:
            inc.status = "AWAITING_APPROVAL"
            inc.approval_status = "PENDING"
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

    # LangGraph Human-in-the-Loop interrupt! Suspends graph execution until resumed via Command(resume=...)
    decision_payload = interrupt({
        "incident_id": incident_id,
        "proposal_id": proposal_id,
        "service_name": plan.get("service_name"),
        "proposed_action": plan.get("action_type"),
        "k8s_command": plan.get("k8s_command"),
        "risk_level": plan.get("risk_level"),
        "blast_radius": plan.get("blast_radius"),
        "message": "Awaiting authorized SRE operator approval",
    })

    approved = bool((decision_payload or {}).get("approved", False))
    actor = (decision_payload or {}).get("actor", "operator")
    reason = (decision_payload or {}).get("reason", "")

    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        if inc:
            inc.approval_status = "APPROVED" if approved else "REJECTED"
            inc.approved_by = actor
            inc.status = "RECOVERING" if approved else "ESCALATED"
        if proposal_id:
            prop = db.query(RecoveryProposalRecord).filter(RecoveryProposalRecord.proposal_id == proposal_id).first()
            if prop:
                prop.approval_status = "APPROVED" if approved else "REJECTED"
                prop.approved_by = actor
                prop.approved_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

    record_audit_event(
        incident_id=incident_id,
        actor=actor,
        actor_role="operator",
        event_type="APPROVAL",
        target_resource=plan.get("target_resource"),
        action=plan.get("action_type", "UNKNOWN"),
        decision="ALLOWED" if approved else "DENIED",
        details={"reason": reason},
    )

    step_record = {
        "agent_name": "HumanApprovalGate",
        "action": "OPERATOR_APPROVED" if approved else "OPERATOR_REJECTED",
        "reasoning": f"Operator '{actor}' {'approved' if approved else 'rejected'} {plan.get('action_type')}. {reason}".strip(),
        "result": "Approved -> Executing ActionAgent" if approved else "Rejected -> Escalating",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    history = list(state.get("step_history", []))
    history.append(step_record)

    state["human_approval"] = {"approved": approved, "actor": actor, "reason": reason}
    state["step_history"] = history
    state["status"] = "APPROVED" if approved else "REJECTED"
    return state


def _node_action(state: HealOpsState) -> HealOpsState:
    return run_action_agent(state)


def _node_validator(state: HealOpsState) -> HealOpsState:
    return run_validation_agent(state)


def _node_rollback_retry(state: HealOpsState) -> HealOpsState:
    return run_rollback_step(state)


def _node_escalation(state: HealOpsState) -> HealOpsState:
    return run_escalation_agent(state)


def _node_closure(state: HealOpsState) -> HealOpsState:
    return run_knowledge_base_agent(state)


# --- Conditional Routing Functions ---
def _route_after_observer(state: HealOpsState) -> str:
    return "diagnostic" if state.get("status") == "ANOMALY_CONFIRMED" else END


def _route_after_planner(state: HealOpsState) -> str:
    decision = (state.get("policy_decision") or {}).get("decision", "BLOCKED")
    if decision in {"BLOCKED", "OBSERVE_ONLY"}:
        return "escalation"
    if decision == "NEEDS_APPROVAL" and not (state.get("human_approval") or {}).get("approved"):
        return "human_approval"
    return "action"


def _route_after_approval(state: HealOpsState) -> str:
    return "action" if (state.get("human_approval") or {}).get("approved") else "escalation"


def _route_after_action(state: HealOpsState) -> str:
    if state.get("status") in {"POLICY_BLOCKED", "EXECUTION_FAILED"}:
        return "escalation"
    return "validator"


def _route_after_validator(state: HealOpsState) -> str:
    if state.get("status") == "RESOLVED":
        return "closure"
    return "rollback_retry"


def _route_after_rollback(state: HealOpsState) -> str:
    if int(state.get("retry_count", 0)) <= int(state.get("max_retries", settings.MAX_RETRY_COUNT)):
        return "planner"
    return "escalation"


def build_sre_graph(checkpointer=None):
    """Builds and compiles the stateful LangGraph HealOps 2.0 multi-agent workflow."""
    workflow = StateGraph(HealOpsState)

    workflow.add_node("observer", _node_observer)
    workflow.add_node("diagnostic", _node_diagnostic)
    workflow.add_node("planner", _node_planner)
    workflow.add_node("human_approval", _node_human_approval)
    workflow.add_node("action", _node_action)
    workflow.add_node("validator", _node_validator)
    workflow.add_node("rollback_retry", _node_rollback_retry)
    workflow.add_node("escalation", _node_escalation)
    workflow.add_node("closure", _node_closure)

    workflow.set_entry_point("observer")
    workflow.add_conditional_edges("observer", _route_after_observer, {"diagnostic": "diagnostic", END: END})
    workflow.add_edge("diagnostic", "planner")
    workflow.add_conditional_edges(
        "planner",
        _route_after_planner,
        {"human_approval": "human_approval", "action": "action", "escalation": "escalation"},
    )
    workflow.add_conditional_edges(
        "human_approval",
        _route_after_approval,
        {"action": "action", "escalation": "escalation"},
    )
    workflow.add_conditional_edges(
        "action",
        _route_after_action,
        {"validator": "validator", "escalation": "escalation"},
    )
    workflow.add_conditional_edges(
        "validator",
        _route_after_validator,
        {"closure": "closure", "rollback_retry": "rollback_retry"},
    )
    workflow.add_conditional_edges(
        "rollback_retry",
        _route_after_rollback,
        {"planner": "planner", "escalation": "escalation"},
    )
    workflow.add_edge("closure", END)
    workflow.add_edge("escalation", END)

    return workflow.compile(checkpointer=checkpointer or graph_checkpointer)


# Global compiled LangGraph workflow with persistent checkpointing
sre_agent_graph = build_sre_graph()


async def _run_graph_stream(graph_input: Any, incident_id: str) -> HealOpsState:
    config = {"configurable": {"thread_id": incident_id}}
    latest_state: Dict[str, Any] = {}
    interrupted = False

    async for chunk in sre_agent_graph.astream(graph_input, config=config, stream_mode="updates"):
        for node_name, node_output in chunk.items():
            if node_name == "__interrupt__":
                interrupted = True
                await broadcast_agent_event(
                    "APPROVAL_REQUIRED",
                    {"incident_id": incident_id, "interrupt": str(node_output)},
                )
                continue
            if isinstance(node_output, dict):
                latest_state.update(node_output)
                _persist_checkpoint(incident_id, node_name, latest_state)
                history = node_output.get("step_history") or []
                if history:
                    last_step = history[-1]
                    record_recent_event(last_step)
                    await broadcast_agent_event("AGENT_STEP", last_step)

    snap = sre_agent_graph.get_state(config)
    final_state = dict(snap.values) if snap and snap.values else latest_state
    if interrupted:
        final_state["status"] = "AWAITING_APPROVAL"
        _persist_checkpoint(incident_id, "human_approval", final_state)

    if final_state.get("status") in {"RESOLVED", "COMPLETED"}:
        plan = final_state.get("recovery_plan") or {}
        root = final_state.get("root_cause") or {}
        await broadcast_agent_event(
            "INCIDENT_RESOLVED",
            {
                "incident_id": incident_id,
                "service_name": root.get("service_name") or final_state.get("service_name"),
                "remediation_action": plan.get("action_type"),
                "mttr_seconds": (final_state.get("knowledge_learned") or {}).get("mttr_seconds"),
                "status": "HEALTHY",
            },
        )
    elif final_state.get("status") == "ESCALATED":
        await broadcast_agent_event(
            "INCIDENT_ESCALATED",
            {
                "incident_id": incident_id,
                "escalation": final_state.get("escalation"),
            },
        )
    return final_state


async def execute_self_healing_pipeline(
    service_name: str,
    telemetry: dict,
    incident_id: Optional[str] = None,
    execution_mode: Optional[str] = None,
    max_retries: Optional[int] = None,
    simulate_validation_failure: bool = False,
    cluster_snapshots: Optional[Dict[str, Dict[str, Any]]] = None,
    trace_id: Optional[str] = None,
) -> HealOpsState:
    """Executes the compiled LangGraph HealOps 2.0 state machine for an incident."""
    if service_name in active_healing_services:
        logger.info(f"Self-healing already active for {service_name}, skipping duplicate trigger.")
        return {"status": "ALREADY_HEALING", "service_name": service_name}

    active_healing_services.add(service_name)
    try:
        if not incident_id:
            incident_id = f"INC-{uuid.uuid4().hex[:6].upper()}"
        if not trace_id:
            trace_id = uuid.uuid4().hex

        snapshots = cluster_snapshots or collect_cluster_snapshots(service_name, telemetry)
        mode = (execution_mode or get_execution_mode()).upper()

        initial_state: HealOpsState = {
            "incident_id": incident_id,
            "trace_id": trace_id,
            "service_name": service_name,
            "execution_mode": mode,
            "telemetry": telemetry,
            "cluster_snapshots": snapshots,
            "anomalies": [],
            "root_cause": {},
            "similar_incidents": [],
            "recovery_plan": {},
            "policy_decision": {},
            "execution_result": {},
            "validation": {},
            "failed_attempts": [],
            "retry_count": 0,
            "max_retries": settings.MAX_RETRY_COUNT if max_retries is None else max_retries,
            "simulate_validation_failure": simulate_validation_failure,
            "started_at_ts": time.perf_counter(),
            "status": "INITIALIZED",
            "step_history": [],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        logger.info(f"[LangGraph] Executing HealOps 2.0 graph for {service_name} (incident={incident_id}, mode={mode})")
        return await _run_graph_stream(initial_state, incident_id)
    finally:
        active_healing_services.discard(service_name)


async def resume_incident_workflow(
    incident_id: str,
    approved: bool,
    actor: str,
    reason: str = "",
) -> HealOpsState:
    """Resumes a checkpointed LangGraph incident waiting at HumanApprovalGate."""
    config = {"configurable": {"thread_id": incident_id}}
    snap = sre_agent_graph.get_state(config)
    if not snap or not snap.values:
        raise ValueError(f"No active LangGraph checkpoint found for incident '{incident_id}'")

    # Allow validation failure flag to be toggled off upon manual resume if needed
    return await _run_graph_stream(
        Command(resume={"approved": approved, "actor": actor, "reason": reason}),
        incident_id,
    )


async def autonomous_monitoring_loop() -> None:
    """
    Continuous background daemon polling service telemetry, distributed spans, and multi-node health,
    updating Prometheus gauges and dispatching the LangGraph workflow on fault detection.
    """
    logger.info("Starting HealOps 2.0 Autonomous Monitoring Daemon...")
    while True:
        try:
            db = SessionLocal()
            services = db.query(Service).all()
            nodes = k8s_controller.get_all_nodes()

            # Sync multi-node state table
            for nd in nodes:
                rec = db.query(NodeStateRecord).filter(NodeStateRecord.node_name == nd["node_name"]).first()
                if rec:
                    rec.status = nd["status"]
                    rec.cpu_usage_pct = nd["cpu_usage_pct"]
                    rec.memory_usage_pct = nd["memory_usage_pct"]
                    rec.pod_count = nd["pod_count"]
                    rec.last_heartbeat = datetime.now(timezone.utc)
                else:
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

            for srv in services:
                if srv.service_name in active_healing_services:
                    continue

                # Skip re-triggering if incident already awaiting human approval or escalated
                open_inc = (
                    db.query(Incident)
                    .filter(
                        Incident.service_name == srv.service_name,
                        Incident.status.in_(["AWAITING_APPROVAL", "ESCALATED"]),
                    )
                    .first()
                )
                if open_inc:
                    continue

                pod = k8s_controller.get_pod_for_service(srv.service_name)
                fault = chaos_engine.get_fault_for_service(srv.service_name)
                node_failed = pod and k8s_controller.nodes.get(pod.node) and k8s_controller.nodes[pod.node].status != "Ready"

                if fault or node_failed:
                    if node_failed and not fault:
                        srv.status = "CRITICAL"
                        srv.health = 0.0
                        srv.error_rate = 100.0
                    elif fault:
                        f_type = fault["failure_type"]
                        if f_type == "CPU_SPIKE":
                            srv.cpu_usage = min(99.0, max(srv.cpu_usage, 94.0))
                            srv.latency_ms = 450.0
                            srv.health = 40.0
                            srv.status = "DEGRADED"
                        elif f_type == "MEMORY_LEAK":
                            srv.memory_usage = min(96.0, max(srv.memory_usage, 92.0))
                            srv.health = 35.0
                            srv.status = "DEGRADED"
                        elif f_type == "SERVICE_CRASH":
                            srv.status = "CRITICAL"
                            srv.health = 0.0
                            srv.error_rate = 100.0
                        elif f_type == "TRAFFIC_OVERLOAD":
                            srv.cpu_usage = 88.0
                            srv.latency_ms = 1450.0
                            srv.error_rate = 12.5
                            srv.health = 45.0
                            srv.status = "DEGRADED"
                        elif f_type == "DB_BOTTLENECK":
                            srv.latency_ms = 2200.0
                            srv.health = 30.0
                            srv.status = "DEGRADED"
                        elif f_type == "NETWORK_PARTITION":
                            srv.error_rate = 45.0
                            srv.latency_ms = 5000.0
                            srv.health = 20.0
                            srv.status = "CRITICAL"

                    telemetry = {
                        "cpu_usage": srv.cpu_usage,
                        "memory_usage": srv.memory_usage,
                        "latency_ms": srv.latency_ms,
                        "error_rate": srv.error_rate,
                        "pod_status": pod.status if pod else "Unknown",
                        "worker_node": pod.node if pod else "kind-worker-1",
                    }
                    db.commit()
                    asyncio.create_task(execute_self_healing_pipeline(srv.service_name, telemetry))
                else:
                    srv.cpu_usage = max(5.0, min(35.0, srv.cpu_usage + random.uniform(-2.0, 2.0)))
                    srv.memory_usage = max(15.0, min(40.0, srv.memory_usage + random.uniform(-1.0, 1.0)))
                    srv.latency_ms = max(20.0, min(80.0, srv.latency_ms + random.uniform(-3.0, 3.0)))
                    srv.error_rate = 0.0
                    srv.status = "HEALTHY"
                    srv.health = 100.0
                    srv.request_count += random.randint(15, 60)

                db.commit()

            # Update Prometheus cluster gauges
            if services:
                CLUSTER_CPU_GAUGE.set(round(sum(s.cpu_usage for s in services) / len(services), 2))
                CLUSTER_MEMORY_GAUGE.set(round(sum(s.memory_usage for s in services) / len(services), 2))
            active_inc_count = db.query(Incident).filter(Incident.status.notin_(["RESOLVED"])).count()
            ACTIVE_INCIDENTS_GAUGE.set(active_inc_count)

            db.close()
        except Exception as exc:
            logger.error(f"Error in autonomous monitoring loop: {exc}")

        await asyncio.sleep(settings.MONITORING_POLL_INTERVAL_SECONDS)
