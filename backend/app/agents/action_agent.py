import concurrent.futures
import logging
import time
from datetime import datetime, timezone

from app.agents.state import HealOpsState, record_agent_telemetry
from app.chaos.chaos_engine import chaos_engine
from app.core.config import settings
from app.core.database import SessionLocal
from app.governance.policy_guard import policy_guard, record_audit_event
from app.k8s_runtime.k8s_controller import k8s_controller
from app.models.governance import RecoveryProposalRecord

logger = logging.getLogger("agents.action")


def _execute_k8s_with_timeout(fn, *args, timeout_sec: float, **kwargs):
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(fn, *args, **kwargs)
        return future.result(timeout=timeout_sec)


def run_action_agent(state: HealOpsState) -> HealOpsState:
    """
    ActionAgent (Canonical Agent 4 of 6):
    Enforces PolicyGuard, verifies dry-run readiness, writes immutable write-ahead intent,
    captures rollback snapshot, and executes idempotent Kubernetes remediation with timeout guards.
    """
    t0 = time.perf_counter()
    incident_id = state.get("incident_id", "INC-GEN")
    plan = state.get("recovery_plan", {})
    target_service = plan.get("service_name") or state.get("service_name", "unknown-service")
    action_type = plan.get("action_type", "RESTART_POD")
    target_resource = plan.get("target_resource", f"pod/{target_service}")
    k8s_command = plan.get("k8s_command", f"kubectl delete pod -l app={target_service}")
    proposal_id = plan.get("proposal_id")
    human_approval = state.get("human_approval") or {}
    exec_mode = plan.get("execution_mode") or state.get("execution_mode", "AUTONOMOUS")

    # 1. Re-verify PolicyGuard gate immediately prior to execution (defense in depth)
    policy_check = policy_guard.evaluate(
        service_name=target_service,
        action_type=action_type,
        namespace=k8s_controller.namespace,
        target_replicas=int(plan.get("target_replicas", 1)),
        execution_mode=exec_mode,
        human_approved=bool(human_approval.get("approved")),
    )

    if not policy_check["allowed"]:
        reason = f"ActionAgent halted execution: PolicyGuard returned {policy_check['decision']} ({'; '.join(policy_check['reasons'])})"
        state["execution_result"] = {
            "status": "BLOCKED",
            "action_executed": action_type,
            "message": reason,
        }
        state["status"] = "POLICY_BLOCKED"
        record_audit_event(
            incident_id=incident_id,
            actor="ActionAgent",
            actor_role="agent",
            event_type="EXECUTION",
            target_resource=target_resource,
            action=action_type,
            decision="DENIED",
            details={"reasons": policy_check["reasons"]},
        )
        return state

    # 2. Enforce pre-flight Dry-Run gate
    dry_run = k8s_controller.dry_run(
        action_type,
        target_service,
        params={"target_replicas": plan.get("target_replicas", 1), "node_name": plan.get("worker_node")},
    )
    if not dry_run.get("passed"):
        reason = f"Dry-run failed prior to execution: {dry_run.get('output')}"
        state["execution_result"] = {"status": "FAILED", "action_executed": action_type, "message": reason}
        state["status"] = "EXECUTION_FAILED"
        record_audit_event(
            incident_id=incident_id,
            actor="ActionAgent",
            actor_role="agent",
            event_type="DRY_RUN",
            target_resource=target_resource,
            action=action_type,
            decision="FAILED",
            details=dry_run,
        )
        return state

    # 3. Capture rollback snapshot + write-ahead intent log
    k8s_controller.create_snapshot(target_service)
    record_audit_event(
        incident_id=incident_id,
        actor=human_approval.get("actor") or "ActionAgent",
        actor_role="operator" if human_approval.get("approved") else "agent",
        event_type="WRITE_AHEAD_INTENT",
        target_resource=target_resource,
        action=action_type,
        decision="ALLOWED",
        details={"command": k8s_command, "dry_run": dry_run["output"]},
    )

    # 4. Execute bounded-timeout idempotent Kubernetes operation
    execution_result: Dict = {}
    simulate_val_fail = bool(state.get("simulate_validation_failure", False))
    try:
        timeout = float(settings.ACTION_TIMEOUT_SECONDS)
        if action_type == "DRAIN_NODE":
            node_name = plan.get("worker_node") or target_service
            res = _execute_k8s_with_timeout(k8s_controller.drain_node_and_reschedule, node_name, timeout_sec=timeout)
            if not simulate_val_fail:
                for moved in res.get("rescheduled", []):
                    chaos_engine.clear_fault(moved["service"])
                chaos_engine.clear_fault(target_service)
            execution_result = {
                "status": "SUCCESS",
                "action_executed": "DRAIN_NODE",
                "k8s_command": res.get("command", k8s_command),
                "rescheduled": res.get("rescheduled", []),
                "message": f"Cordoned/drained node {node_name} and rescheduled workloads to healthy nodes.",
            }
        elif action_type == "SCALE_REPLICAS":
            replicas = int(plan.get("target_replicas", 3))
            res = _execute_k8s_with_timeout(k8s_controller.scale_deployment, target_service, replicas, timeout_sec=timeout)
            if not simulate_val_fail:
                chaos_engine.clear_fault(target_service)
            execution_result = {
                "status": "SUCCESS",
                "action_executed": "SCALE_REPLICAS",
                "k8s_command": res.get("command", k8s_command),
                "replicas": replicas,
                "message": f"Deployment for {target_service} scaled to {replicas} replicas.",
            }
        elif action_type == "ROLLBACK_DEPLOYMENT":
            res = _execute_k8s_with_timeout(k8s_controller.rollback_deployment, target_service, timeout_sec=timeout)
            if not simulate_val_fail:
                chaos_engine.clear_fault(target_service)
            execution_result = {
                "status": "SUCCESS",
                "action_executed": "ROLLBACK_DEPLOYMENT",
                "k8s_command": res.get("command", k8s_command),
                "version": res.get("version"),
                "message": f"Deployment for {target_service} rolled back to {res.get('version', 'v1.1.9-stable')}.",
            }
        else:
            # RESTART_POD / RESET_DB_POOL / FLUSH_NETWORK_POLICY
            res = _execute_k8s_with_timeout(k8s_controller.restart_pod, target_service, timeout_sec=timeout)
            if not simulate_val_fail:
                chaos_engine.clear_fault(target_service)
            execution_result = {
                "status": "SUCCESS",
                "action_executed": action_type,
                "k8s_command": res.get("command", k8s_command),
                "new_pod": res.get("new_pod"),
                "old_pod": res.get("old_pod"),
                "node": res.get("node"),
                "message": f"Executed {action_type} on {target_service} cleanly.",
            }
    except Exception as exc:
        execution_result = {
            "status": "FAILED",
            "action_executed": action_type,
            "k8s_command": k8s_command,
            "message": f"Execution failed or timed out: {exc}",
        }
        state["execution_result"] = execution_result
        state["status"] = "EXECUTION_FAILED"
        record_audit_event(
            incident_id=incident_id,
            actor="ActionAgent",
            actor_role="agent",
            event_type="EXECUTION",
            target_resource=target_resource,
            action=action_type,
            decision="FAILED",
            details=execution_result,
        )
        return state

    if proposal_id:
        db = SessionLocal()
        try:
            prop = db.query(RecoveryProposalRecord).filter(RecoveryProposalRecord.proposal_id == proposal_id).first()
            if prop:
                prop.execution_status = "EXECUTED"
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

    record_audit_event(
        incident_id=incident_id,
        actor=human_approval.get("actor") or "ActionAgent",
        actor_role="operator" if human_approval.get("approved") else "agent",
        event_type="EXECUTION",
        target_resource=target_resource,
        action=action_type,
        decision="SUCCESS",
        details=execution_result,
    )

    reasoning = (
        f"ActionAgent passed dry-run validation ('{dry_run['output']}'), logged write-ahead intent, "
        f"and executed '{execution_result.get('k8s_command')}'."
    )
    metrics = record_agent_telemetry(
        incident_id=incident_id,
        agent_name="ActionAgent",
        start_ts=t0,
        prompt_text=k8s_command,
        output_text=reasoning,
    )

    step_record = {
        "agent_name": "ActionAgent",
        "action": "EXECUTE_K8S_ACTION",
        "reasoning": reasoning,
        "result": f"Executed {action_type} -> {execution_result.get('status')}",
        "latency_ms": metrics["latency_ms"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["execution_result"] = execution_result
    state["step_history"] = history
    state["status"] = "EXECUTED"
    logger.info(f"[ActionAgent] {target_service}: {execution_result.get('message')}")
    return state
