import logging
import time
from datetime import datetime, timezone
from typing import Optional

import requests

from app.agents.state import HealOpsState, record_agent_telemetry
from app.core.config import settings
from app.core.database import SessionLocal
from app.governance.policy_guard import record_audit_event
from app.k8s_runtime.k8s_controller import k8s_controller
from app.memory.incident_memory import incident_memory_service
from app.models.governance import RecoveryProposalRecord
from app.models.incident import Incident

logger = logging.getLogger("agents.escalation")


def run_rollback_step(state: HealOpsState) -> HealOpsState:
    """Executes automatic rollback when post-recovery validation fails."""
    incident_id = state.get("incident_id", "INC-GEN")
    plan = state.get("recovery_plan", {})
    target_service = plan.get("service_name") or state.get("service_name", "unknown-service")
    proposal_id = plan.get("proposal_id")

    rb_res = k8s_controller.rollback_from_snapshot(target_service)

    failed_attempts = list(state.get("failed_attempts", []))
    failed_attempts.append({
        "action_type": plan.get("action_type"),
        "k8s_command": plan.get("k8s_command"),
        "validation_failure": (state.get("validation") or {}).get("failure_reason"),
        "rollback": rb_res,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    if proposal_id:
        db = SessionLocal()
        try:
            prop = db.query(RecoveryProposalRecord).filter(RecoveryProposalRecord.proposal_id == proposal_id).first()
            if prop:
                prop.execution_status = "ROLLED_BACK"
                prop.rollback_executed = True
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

    record_audit_event(
        incident_id=incident_id,
        actor="ActionAgent",
        actor_role="agent",
        event_type="ROLLBACK",
        target_resource=plan.get("target_resource", target_service),
        action="ROLLBACK_FROM_SNAPSHOT",
        decision="SUCCESS",
        details=rb_res,
    )

    step_record = {
        "agent_name": "ActionAgent",
        "action": "AUTO_ROLLBACK",
        "reasoning": f"Post-recovery validation failed for {plan.get('action_type')}. Automatically rolled back '{target_service}' using pre-mutation snapshot.",
        "result": f"Rolled back -> Retry {state.get('retry_count', 0) + 1}/{state.get('max_retries', 2)}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["rollback_result"] = rb_res
    state["failed_attempts"] = failed_attempts
    state["retry_count"] = int(state.get("retry_count", 0)) + 1
    state["step_history"] = history
    state["status"] = "ROLLED_BACK"
    return state


def run_escalation_agent(state: HealOpsState, reason_override: Optional[str] = None) -> HealOpsState:
    """
    EscalationAgent (Canonical Agent 6 of 6):
    Invoked when retries are exhausted, PolicyGuard blocks execution, human approval is denied/unavailable,
    or Observe Mode requires operator attention. Keeps incident open (ESCALATED) and dispatches alert.
    """
    t0 = time.perf_counter()
    incident_id = state.get("incident_id", "INC-GEN")
    root_cause = state.get("root_cause", {})
    target_service = root_cause.get("service_name") or state.get("service_name", "unknown-service")
    plan = state.get("recovery_plan", {})
    policy = state.get("policy_decision", {})
    human_approval = state.get("human_approval") or {}
    failed_attempts = state.get("failed_attempts", [])

    if reason_override:
        reason = reason_override
    elif policy.get("decision") == "BLOCKED":
        reason = f"PolicyGuard blocked remediation: {'; '.join(policy.get('reasons', []))}"
    elif human_approval.get("approved") is False and "reason" in human_approval:
        reason = f"Human operator ({human_approval.get('actor', 'operator')}) rejected remediation: {human_approval.get('reason')}"
    elif state.get("status") == "OBSERVE_ONLY" or policy.get("decision") == "OBSERVE_ONLY":
        reason = "Observe Mode enabled: diagnostic report and recommended action delivered to SRE operators without automated mutation."
    else:
        reason = (
            f"Autonomous recovery exhausted {state.get('retry_count', 0)} retry attempt(s) "
            f"or encountered unverified validation state on '{target_service}'."
        )

    alert_payload = {
        "incident_id": incident_id,
        "service_name": target_service,
        "error_signature": root_cause.get("error_signature", "UNKNOWN"),
        "root_cause": root_cause.get("primary_cause", "See diagnostic telemetry"),
        "proposed_action": plan.get("k8s_command"),
        "risk_level": plan.get("risk_level", "HIGH"),
        "escalation_reason": reason,
        "failed_attempts": len(failed_attempts),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    webhook_dispatched = False
    if settings.SLACK_WEBHOOK_URL:
        try:
            requests.post(settings.SLACK_WEBHOOK_URL, json={"text": f"[HealOps Escalation] {alert_payload}"}, timeout=2.0)
            webhook_dispatched = True
        except Exception:
            pass

    # Persist ESCALATED state — NEVER silently mark failed/blocked incident as RESOLVED
    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
        if inc:
            inc.status = "ESCALATED"
            inc.escalated_reason = reason
            inc.root_cause = root_cause.get("primary_cause")
            inc.root_cause_service = target_service
            inc.retry_count = int(state.get("retry_count", 0))
            inc.rollback_status = "COMPLETED" if state.get("rollback_result") else inc.rollback_status
            db.commit()
    except Exception as exc:
        logger.error(f"Error updating escalated incident {incident_id}: {exc}")
        db.rollback()
    finally:
        db.close()

    # Store escalation memory for future learning (including failed attempts)
    incident_memory_service.store_incident_memory(
        incident_id=incident_id,
        service_name=target_service,
        error_signature=root_cause.get("error_signature", "UNKNOWN"),
        root_cause=root_cause.get("primary_cause", reason),
        telemetry=state.get("telemetry", {}),
        evidence_summary=root_cause.get("explanation", reason),
        remediation_action=plan.get("action_type", "NONE"),
        outcome="ESCALATED",
        mttr_seconds=round(time.perf_counter() - state.get("started_at_ts", time.perf_counter()), 2),
        operator_decision=human_approval.get("actor", "POLICY_OR_RETRY_ESCALATION"),
        failed_attempts=failed_attempts,
    )

    record_audit_event(
        incident_id=incident_id,
        actor="EscalationAgent",
        actor_role="agent",
        event_type="ESCALATION",
        target_resource=target_service,
        action="ESCALATE_TO_OPERATOR",
        decision="ESCALATED",
        details=alert_payload,
    )

    reasoning = f"EscalationAgent paged human SRE operators for '{incident_id}' ({target_service}): {reason}"
    metrics = record_agent_telemetry(
        incident_id=incident_id,
        agent_name="EscalationAgent",
        start_ts=t0,
        prompt_text=str(alert_payload),
        output_text=reasoning,
    )

    step_record = {
        "agent_name": "EscalationAgent",
        "action": "ESCALATE_INCIDENT",
        "reasoning": reasoning,
        "result": f"Escalated to Human Operator (webhook={'sent' if webhook_dispatched else 'logged'})",
        "latency_ms": metrics["latency_ms"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["escalation"] = {**alert_payload, "webhook_dispatched": webhook_dispatched}
    state["step_history"] = history
    state["status"] = "ESCALATED"
    logger.warning(f"[EscalationAgent] {incident_id}: {reason}")
    return state
