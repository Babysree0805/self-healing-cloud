import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.agents.state import HealOpsState, record_agent_telemetry
from app.core.database import SessionLocal
from app.governance.policy_guard import get_execution_mode, policy_guard, record_audit_event
from app.k8s_runtime.k8s_controller import k8s_controller
from app.models.governance import RecoveryProposalRecord
from app.rca.causal_engine import causal_rca_engine

logger = logging.getLogger("agents.planner")


def _build_strategy(
    target_service: str,
    signature: str,
    failed_attempts: List[Dict[str, Any]],
    worker_node: str,
) -> Dict[str, Any]:
    """Selects primary or fallback remediation strategy based on causal signature and prior failed retries."""
    prior_actions = {att.get("action_type") for att in failed_attempts}
    dep_name = target_service.replace("-service", "-deployment")
    if target_service == "api-gateway":
        dep_name = "gateway-deployment"

    if signature == "NODE_FAILURE":
        return {
            "action_type": "DRAIN_NODE",
            "target_resource": f"node/{worker_node}",
            "target_replicas": 1,
            "k8s_command": f"kubectl cordon {worker_node} && kubectl drain {worker_node} --ignore-daemonsets --delete-emptydir-data",
            "expected_impact": f"Reschedules all pods hosted on NotReady node '{worker_node}' onto healthy worker nodes.",
            "expected_outcome": "All displaced microservice pods enter Running state on healthy nodes with 0% downtime.",
            "rollback_strategy": f"Uncordon node '{worker_node}' via `kubectl uncordon {worker_node}` once kubelet heartbeat returns.",
            "rationale": f"Host worker node '{worker_node}' failed; draining shifts workloads off the faulty node.",
        }

    if signature == "UNBOUNDED_HEAP_MEMORY_LEAK":
        # On retry after RESTART_POD failure, escalate to deployment rollback
        if "RESTART_POD" in prior_actions or "ROLLBACK_DEPLOYMENT" not in prior_actions:
            if "RESTART_POD" in prior_actions:
                return {
                    "action_type": "ROLLBACK_DEPLOYMENT",
                    "target_resource": f"deployment/{dep_name}",
                    "target_replicas": 1,
                    "k8s_command": f"kubectl rollout undo deployment/{dep_name} -n ride-hailing-system",
                    "expected_impact": f"Reverts '{dep_name}' to heap-safe revision v1.1.9-stable after pod restart did not clear leak.",
                    "expected_outcome": "Memory stabilizes below 35% without monotonic growth.",
                    "rollback_strategy": f"Restore previous rollout revision via `kubectl rollout undo deployment/{dep_name}`.",
                    "rationale": "Previous restart failed to contain heap regression; rolling back to last known-good image.",
                }
        return {
            "action_type": "RESTART_POD",
            "target_resource": f"pod/{target_service}",
            "target_replicas": 1,
            "k8s_command": f"kubectl delete pod -l app={target_service} -n ride-hailing-system",
            "expected_impact": f"Gracefully recycles '{target_service}' container to reclaim leaked heap memory.",
            "expected_outcome": "Heap utilization drops below 35% and transaction endpoints recover within 10s.",
            "rollback_strategy": f"If memory leak recurs post-restart, automatically trigger `kubectl rollout undo deployment/{dep_name}`.",
            "rationale": "Graceful pod recycle flushes leaked in-memory objects while keeping replica readiness.",
        }

    if signature == "CONTAINER_CRASH_LOOP":
        return {
            "action_type": "RESTART_POD",
            "target_resource": f"pod/{target_service}",
            "target_replicas": 1,
            "k8s_command": f"kubectl delete pod -l app={target_service} -n ride-hailing-system --grace-period=0 --force",
            "expected_impact": f"Terminates crashed pod for '{target_service}' so ReplicaSet spins up a clean container.",
            "expected_outcome": "Pod transitions from CrashLoopBackOff to Running (1/1 Ready).",
            "rollback_strategy": f"Rollback '{dep_name}' if newly scheduled container repeats CrashLoopBackOff.",
            "rationale": "Force pod replacement eliminates CrashLoopBackOff exponential backoff wait.",
        }

    if signature in {"TRAFFIC_SURGE_CAPACITY_BREACH", "CPU_CORE_SATURATION"}:
        replicas = 4 if "SCALE_REPLICAS" in prior_actions else 3
        return {
            "action_type": "SCALE_REPLICAS",
            "target_resource": f"deployment/{dep_name}",
            "target_replicas": replicas,
            "k8s_command": f"kubectl scale deployment/{dep_name} --replicas={replicas} -n ride-hailing-system",
            "expected_impact": f"Scales '{dep_name}' horizontally to {replicas} replicas across worker nodes.",
            "expected_outcome": "Per-pod CPU drops below 40% and 429/504 ingress errors reach 0%.",
            "rollback_strategy": f"Scale deployment back to 1 replica (`kubectl scale deployment/{dep_name} --replicas=1`) if scaling worsens latency.",
            "rationale": "Horizontal scaling distributes compute and connection queues without dropping active requests.",
        }

    if signature == "DATABASE_LOCK_CONTENTION":
        return {
            "action_type": "RESET_DB_POOL",
            "target_resource": f"deployment/{dep_name}",
            "target_replicas": 1,
            "k8s_command": f"kubectl rollout restart deployment/{dep_name} -n ride-hailing-system",
            "expected_impact": f"Terminates orphaned idle SQL transactions and recycles PgBouncer pool for '{target_service}'.",
            "expected_outcome": "DB connections normalize below 20/100 and P99 auth/trip latency drops below 50ms.",
            "rollback_strategy": "Escalate to DBA / human operator if lock contention persists across pool reset.",
            "rationale": "Recycling worker connections clears deadlocked relational sessions immediately.",
        }

    if signature == "NETWORK_IO_BOTTLENECK":
        return {
            "action_type": "FLUSH_NETWORK_POLICY",
            "target_resource": f"service/{target_service}",
            "target_replicas": 1,
            "k8s_command": f"kubectl rollout restart daemonset/envoy-proxy-network -n ride-hailing-system",
            "expected_impact": f"Flushes stale Envoy sidecar routes and restores clean packet delivery to '{target_service}'.",
            "expected_outcome": "Packet loss drops from 45% to <0.1% and 504 timeouts cease.",
            "rollback_strategy": "Restore snapshot route table and isolate affected worker node via cordon.",
            "rationale": "Resetting mesh proxy sidecar clears stale iptables/overlay routing entries.",
        }

    return {
        "action_type": "RESTART_POD",
        "target_resource": f"pod/{target_service}",
        "target_replicas": 1,
        "k8s_command": f"kubectl delete pod -l app={target_service} -n ride-hailing-system",
        "expected_impact": f"Recycles degraded '{target_service}' pod.",
        "expected_outcome": "Service returns to HEALTHY baseline.",
        "rollback_strategy": f"Rollback '{dep_name}' if validation check fails.",
        "rationale": "Targeted pod recycle clears transient runtime degradation.",
    }


def run_planner_agent(state: HealOpsState) -> HealOpsState:
    """
    PlannerAgent (Canonical Agent 3 of 6):
    Constructs an explicit, risk-aware RecoveryProposal grounded in RCA evidence and
    historical incident memory, evaluates it via Rego PolicyGuard, and runs dry-run checks.
    """
    t0 = time.perf_counter()
    incident_id = state.get("incident_id", "INC-GEN")
    root_cause = state.get("root_cause", {})
    target_service = root_cause.get("service_name") or state.get("service_name", "unknown-service")
    signature = root_cause.get("error_signature", "GENERIC_DEGRADATION")
    primary_cause = root_cause.get("primary_cause", "Service SLA degradation")
    similar_incidents = state.get("similar_incidents", [])
    failed_attempts = state.get("failed_attempts", [])
    exec_mode = state.get("execution_mode") or get_execution_mode()

    pod = k8s_controller.get_pod_for_service(target_service)
    worker_node = pod.node if pod else "kind-worker-1"

    strategy = _build_strategy(target_service, signature, failed_attempts, worker_node)
    dep_graph = causal_rca_engine.build_dependency_graph(state.get("cluster_snapshots"))

    policy_decision = policy_guard.evaluate(
        service_name=target_service,
        action_type=strategy["action_type"],
        namespace=k8s_controller.namespace,
        target_replicas=strategy["target_replicas"],
        execution_mode=exec_mode,
        dependency_graph=dep_graph,
        human_approved=bool((state.get("human_approval") or {}).get("approved")),
    )

    # Execute Kubernetes dry-run validation BEFORE committing plan
    dry_run_res = k8s_controller.dry_run(
        strategy["action_type"],
        target_service,
        params={"target_replicas": strategy["target_replicas"], "node_name": worker_node},
    )

    supporting_evidence = []
    if root_cause.get("relevant_logs"):
        supporting_evidence.extend(root_cause["relevant_logs"][:3])
    if root_cause.get("supporting_telemetry", {}).get("z_scores"):
        supporting_evidence.append(f"Telemetry Z-scores: {root_cause['supporting_telemetry']['z_scores']}")
    if similar_incidents:
        top_mem = similar_incidents[0]
        supporting_evidence.append(
            f"Historical match ({top_mem['similarity_score']:.2f}): {top_mem['incident_id']} -> {top_mem['remediation_action']} ({top_mem['outcome']})"
        )

    plan = {
        "action_type": strategy["action_type"],
        "service_name": target_service,
        "target_resource": strategy["target_resource"],
        "target_replicas": strategy["target_replicas"],
        "worker_node": worker_node,
        "k8s_command": strategy["k8s_command"],
        "identified_problem": primary_cause,
        "supporting_evidence": supporting_evidence,
        "expected_impact": strategy["expected_impact"],
        "risk_level": policy_decision["risk_level"],
        "blast_radius": policy_decision["blast_radius"],
        "affected_services": policy_decision["affected_services"],
        "expected_outcome": strategy["expected_outcome"],
        "rollback_strategy": strategy["rollback_strategy"],
        "rationale": strategy["rationale"],
        "confidence_score": root_cause.get("confidence", 0.9),
        "requires_approval": policy_decision["decision"] == "NEEDS_APPROVAL",
        "execution_mode": policy_decision["execution_mode"],
        "dry_run": dry_run_res,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    # Persist proposal & audit entries
    proposal_id = None
    db = SessionLocal()
    try:
        rec = RecoveryProposalRecord(
            incident_id=incident_id,
            service_name=target_service,
            identified_problem=primary_cause,
            supporting_evidence_json=json.dumps(supporting_evidence),
            proposed_action=strategy["action_type"],
            k8s_command=strategy["k8s_command"],
            target_resource=strategy["target_resource"],
            expected_impact=strategy["expected_impact"],
            risk_level=policy_decision["risk_level"],
            blast_radius=policy_decision["blast_radius"],
            affected_dependents_json=json.dumps(policy_decision["affected_services"]),
            expected_outcome=strategy["expected_outcome"],
            rollback_strategy=strategy["rollback_strategy"],
            confidence_score=plan["confidence_score"],
            policy_status=policy_decision["decision"],
            policy_reasons_json=json.dumps(policy_decision["reasons"]),
            dry_run_passed=dry_run_res["passed"],
            dry_run_output=dry_run_res["output"],
            execution_mode=policy_decision["execution_mode"],
            approval_status=(
                "PENDING"
                if policy_decision["decision"] == "NEEDS_APPROVAL"
                else ("AUTO_APPROVED" if policy_decision["decision"] == "ALLOWED" else policy_decision["decision"])
            ),
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        proposal_id = rec.proposal_id
    except Exception as exc:
        logger.error(f"Error saving RecoveryProposal: {exc}")
        db.rollback()
    finally:
        db.close()

    plan["proposal_id"] = proposal_id

    record_audit_event(
        incident_id=incident_id,
        actor="PlannerAgent",
        actor_role="agent",
        event_type="POLICY_CHECK",
        target_resource=strategy["target_resource"],
        action=strategy["action_type"],
        decision=policy_decision["decision"],
        details={
            "risk_level": policy_decision["risk_level"],
            "blast_radius": policy_decision["blast_radius"],
            "reasons": policy_decision["reasons"],
            "dry_run": dry_run_res,
        },
    )

    reasoning = (
        f"PlannerAgent proposed {strategy['action_type']} on {strategy['target_resource']} "
        f"(risk={policy_decision['risk_level']}, blast_radius={policy_decision['blast_radius']}, "
        f"mode={policy_decision['execution_mode']}, policy={policy_decision['decision']}, dry_run={'PASS' if dry_run_res['passed'] else 'FAIL'}). "
        f"Rationale: {strategy['rationale']}"
    )

    metrics = record_agent_telemetry(
        incident_id=incident_id,
        agent_name="PlannerAgent",
        start_ts=t0,
        prompt_text=f"{primary_cause} {similar_incidents}",
        output_text=reasoning,
    )

    step_record = {
        "agent_name": "PlannerAgent",
        "action": "CREATE_RECOVERY_PLAN",
        "reasoning": reasoning,
        "result": f"Plan: {strategy['action_type']} | Risk={policy_decision['risk_level']} | Policy={policy_decision['decision']}",
        "latency_ms": metrics["latency_ms"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["recovery_plan"] = plan
    state["policy_decision"] = policy_decision
    state["dry_run_result"] = dry_run_res
    state["step_history"] = history
    state["status"] = "PLAN_READY"
    logger.info(f"[PlannerAgent] {target_service}: action={strategy['action_type']} policy={policy_decision['decision']}")
    return state
