import pytest
from fastapi.testclient import TestClient

from app.agents.workflow import (
    execute_self_healing_pipeline,
    resume_incident_workflow,
)
from app.chaos.chaos_engine import chaos_engine
from app.core.database import SessionLocal
from app.k8s_runtime.k8s_controller import k8s_controller
from app.main import app
from app.models.incident import Incident

client = TestClient(app)


@pytest.mark.asyncio
async def test_langgraph_observe_mode_does_not_mutate_cluster():
    chaos_engine.reset_all()
    chaos_engine.inject_failure("pricing-service", "CPU_SPIKE", 1.0, 60)

    state = await execute_self_healing_pipeline(
        service_name="pricing-service",
        telemetry={"cpu_usage": 96.0, "memory_usage": 30.0, "latency_ms": 620.0, "error_rate": 0.0, "pod_status": "Running"},
        incident_id="INC-OBSERVE-01",
        execution_mode="OBSERVE",
    )

    assert state["status"] == "ESCALATED"
    assert (state.get("policy_decision") or {}).get("decision") == "OBSERVE_ONLY"
    # Chaos fault must NOT have been cleared in Observe mode
    assert chaos_engine.get_fault_for_service("pricing-service") is not None
    chaos_engine.reset_all()


@pytest.mark.asyncio
async def test_langgraph_hitl_assisted_approve_and_reject(sre_auth_headers):
    chaos_engine.reset_all()
    chaos_engine.inject_failure("ride-service", "TRAFFIC_OVERLOAD", 1.0, 60)

    # 1. Trigger ASSISTED mode -> workflow interrupts at HumanApprovalGate
    paused_state = await execute_self_healing_pipeline(
        service_name="ride-service",
        telemetry={"cpu_usage": 89.0, "memory_usage": 35.0, "latency_ms": 1450.0, "error_rate": 14.0, "pod_status": "Running"},
        incident_id="INC-HITL-APPROVE",
        execution_mode="ASSISTED",
    )
    assert paused_state["status"] == "AWAITING_APPROVAL"
    assert chaos_engine.get_fault_for_service("ride-service") is not None

    # 2. Approve via REST endpoint -> resumes checkpointed LangGraph and heals
    res = client.post(
        "/api/v1/recovery/INC-HITL-APPROVE/approve",
        json={"reason": "Approved horizontal scale during surge"},
        headers=sre_auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["status"] in ["RESOLVED", "COMPLETED"]
    assert chaos_engine.get_fault_for_service("ride-service") is None

    # 3. Rejection flow -> escalates safely without executing action
    chaos_engine.inject_failure("driver-service", "SERVICE_CRASH", 1.0, 60)
    await execute_self_healing_pipeline(
        service_name="driver-service",
        telemetry={"cpu_usage": 25.0, "memory_usage": 30.0, "latency_ms": 50.0, "error_rate": 100.0, "pod_status": "CrashLoopBackOff"},
        incident_id="INC-HITL-REJECT",
        execution_mode="ASSISTED",
    )
    rej = client.post(
        "/api/v1/recovery/INC-HITL-REJECT/reject",
        json={"reason": "Holding restart for core dump inspection"},
        headers=sre_auth_headers,
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "ESCALATED"
    assert chaos_engine.get_fault_for_service("driver-service") is not None
    chaos_engine.reset_all()
    k8s_controller.restart_pod("driver-service")


@pytest.mark.asyncio
async def test_failed_validation_triggers_rollback_and_escalation_not_silent_close():
    chaos_engine.reset_all()
    k8s_controller.restart_pod("driver-service")
    chaos_engine.inject_failure("trip-service", "MEMORY_LEAK", 1.0, 60)

    # Simulate persistent post-remediation validation failure
    final_state = await execute_self_healing_pipeline(
        service_name="trip-service",
        telemetry={"cpu_usage": 35.0, "memory_usage": 95.0, "latency_ms": 200.0, "error_rate": 2.0, "pod_status": "Running"},
        incident_id="INC-ROLLBACK-01",
        execution_mode="AUTONOMOUS",
        max_retries=1,
        simulate_validation_failure=True,
    )

    # Must retry, rollback, and escalate — NEVER silently mark RESOLVED
    assert final_state["status"] == "ESCALATED"
    assert int(final_state.get("retry_count", 0)) >= 1
    assert len(final_state.get("failed_attempts", [])) >= 1
    assert (final_state.get("rollback_result") or {}).get("status") == "ROLLED_BACK"

    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.incident_id == "INC-ROLLBACK-01").first()
        assert inc is not None
        assert inc.status == "ESCALATED"
        assert inc.rollback_status == "COMPLETED"
    finally:
        db.close()

    chaos_engine.reset_all()
