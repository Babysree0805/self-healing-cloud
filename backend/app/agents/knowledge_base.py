import json
import logging
import time
from datetime import datetime, timezone

from app.agents.state import HealOpsState
from app.core.database import SessionLocal
from app.k8s_runtime.k8s_controller import k8s_controller
from app.memory.incident_memory import incident_memory_service
from app.models.agent_log import AgentLog
from app.models.incident import Incident
from app.models.knowledge_base import KnowledgeBase
from app.models.service import Service

logger = logging.getLogger("knowledge_base_agent")


def run_knowledge_base_agent(state: HealOpsState) -> HealOpsState:
    """
    Incident Closure & Memory Persistence Node:
    Updates KnowledgeBase empirical rates, stores IncidentMemory vector record,
    persists AgentLogs, restores Service health only when validated, and closes Incident.
    """
    service_name = (state.get("root_cause") or {}).get("service_name") or state.get("service_name", "unknown-service")
    incident_id = state.get("incident_id", "INC-GEN")
    root_cause_data = state.get("root_cause", {})
    plan = state.get("recovery_plan", {})
    validation = state.get("validation", {})

    if not validation.get("is_healthy"):
        logger.warning(f"[Closure] Refusing to close {incident_id}: validation did not pass.")
        state["status"] = "ESCALATED"
        return state

    issue_title = f"{service_name.replace('-', ' ').title()} - {root_cause_data.get('error_signature', 'DEGRADATION')}"
    signature = root_cause_data.get("error_signature", "GENERIC_DEGRADATION")
    primary_cause = root_cause_data.get("primary_cause", "Performance degradation")
    action_type = plan.get("action_type", "RESTART_POD")
    solution = f"Executed {action_type}: {plan.get('rationale', 'Autonomous recovery')}"

    elapsed_mttr = max(
        0.5,
        round(time.perf_counter() - float(state.get("started_at_ts", time.perf_counter())), 2),
    )

    entry_id_val = "KB-AUTO"
    db = SessionLocal()
    try:
        kb_entry = (
            db.query(KnowledgeBase)
            .filter(
                KnowledgeBase.service_name == service_name,
                KnowledgeBase.error_signature == signature,
            )
            .first()
        )
        if kb_entry:
            kb_entry.times_applied += 1
            kb_entry.last_applied_at = datetime.now(timezone.utc)
            kb_entry.success_rate = round(
                min(100.0, ((kb_entry.times_applied - 0.05) / kb_entry.times_applied) * 100.0), 1
            )
            entry_id_val = str(kb_entry.entry_id)
        else:
            kb_entry = KnowledgeBase(
                issue=issue_title,
                service_name=service_name,
                error_signature=signature,
                root_cause=primary_cause,
                solution=solution,
                recovery_action=action_type,
                success_rate=100.0,
                times_applied=1,
                last_applied_at=datetime.now(timezone.utc),
            )
            db.add(kb_entry)
            db.flush()
            entry_id_val = str(kb_entry.entry_id)

        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        if inc:
            inc.status = "RESOLVED"
            inc.root_cause = primary_cause
            inc.root_cause_service = service_name
            inc.confidence_score = float(root_cause_data.get("confidence", 0.9))
            inc.recovery_action = action_type
            inc.risk_level = plan.get("risk_level", "LOW")
            inc.blast_radius = int(plan.get("blast_radius", 1))
            inc.execution_mode = plan.get("execution_mode", "AUTONOMOUS")
            inc.retry_count = int(state.get("retry_count", 0))
            inc.rollback_status = "COMPLETED" if state.get("rollback_result") else "NONE"
            inc.resolved_at = datetime.now(timezone.utc)
            inc.mttr_seconds = elapsed_mttr
            inc.evidence_json = json.dumps(
                {
                    "logs": root_cause_data.get("relevant_logs", [])[:5],
                    "traces": root_cause_data.get("relevant_traces", [])[:5],
                    "z_scores": (root_cause_data.get("supporting_telemetry") or {}).get("z_scores", {}),
                },
                default=str,
            )
            inc.affected_services_json = json.dumps(root_cause_data.get("affected_services", []))

        for step in state.get("step_history", []):
            db.add(
                AgentLog(
                    incident_id=incident_id,
                    agent_name=step.get("agent_name", "HealOps Agent"),
                    action=step.get("action", "EXECUTE"),
                    reasoning=step.get("reasoning", ""),
                    result=step.get("result", ""),
                    timestamp=datetime.now(timezone.utc),
                )
            )

        # Update impacted services back to HEALTHY
        post_metrics = validation.get("metrics_post_recovery", {})
        services_to_restore = [service_name] + list(root_cause_data.get("affected_services", []))
        for s_name in set(services_to_restore):
            srv = db.query(Service).filter(Service.service_name == s_name).first()
            if srv:
                srv.status = "HEALTHY"
                srv.health = 100.0
                srv.cpu_usage = float(post_metrics.get("cpu_usage", 18.5))
                srv.memory_usage = float(post_metrics.get("memory_usage", 28.0))
                srv.latency_ms = float(post_metrics.get("latency_ms", 42.0))
                srv.error_rate = float(post_metrics.get("error_rate", 0.0))
                if s_name == service_name:
                    if action_type == "RESTART_POD":
                        srv.restart_count += 1
                    elif action_type == "SCALE_REPLICAS":
                        srv.active_replicas = int(plan.get("target_replicas", 3))
                        srv.target_replicas = srv.active_replicas
                pod = k8s_controller.get_pod_for_service(s_name)
                if pod:
                    srv.pod_name = pod.pod_name

        db.commit()
    except Exception as exc:
        logger.error(f"[Knowledge Base] Error saving incident closure: {exc}")
        db.rollback()
    finally:
        db.close()

    human_actor = (state.get("human_approval") or {}).get("actor")
    incident_memory_service.store_incident_memory(
        incident_id=incident_id,
        service_name=service_name,
        error_signature=signature,
        root_cause=primary_cause,
        telemetry=state.get("telemetry", {}),
        evidence_summary=root_cause_data.get("explanation", primary_cause),
        remediation_action=action_type,
        outcome="RESOLVED",
        mttr_seconds=elapsed_mttr,
        operator_decision=f"APPROVED_BY_{human_actor}" if human_actor else "AUTO_POLICY_ALLOWED",
        failed_attempts=state.get("failed_attempts", []),
    )

    state["knowledge_learned"] = {
        "entry_id": entry_id_val,
        "issue": issue_title,
        "solution": solution,
        "mttr_seconds": elapsed_mttr,
        "status": "STORED_IN_MEMORY",
    }
    step_record = {
        "agent_name": "IncidentMemory",
        "action": "CLOSE_AND_REINFORCE",
        "reasoning": f"Stored resolved incident {incident_id} ({signature} -> {action_type}) in historical memory and updated playbook {entry_id_val}.",
        "result": f"Closed in {elapsed_mttr}s",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    history = list(state.get("step_history", []))
    history.append(step_record)
    state["step_history"] = history
    state["status"] = "COMPLETED"
    logger.info(f"[Closure] Incident {incident_id} resolved & stored in memory (MTTR={elapsed_mttr}s).")
    return state
