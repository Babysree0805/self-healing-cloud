from app.chaos.chaos_engine import chaos_engine
from app.memory.incident_memory import incident_memory_service
from app.observability.telemetry_tracer import trace_collector
from app.rca.causal_engine import causal_rca_engine


def test_causal_rca_distinguishes_origin_from_propagated_upstream():
    chaos_engine.reset_all()
    trace_collector.clear()

    # Inject a memory leak directly in downstream trip-service
    chaos_engine.inject_failure("trip-service", "MEMORY_LEAK", 1.0, 60)

    # Emit distributed trace showing api-gateway -> ride-service -> trip-service propagation
    trace_id = "trace-causal-propagation-001"
    trace_collector.emit_request_chain(
        trace_id=trace_id,
        path_services=["api-gateway", "ride-service", "trip-service"],
        failing_service="trip-service",
        failure_code=500,
        failure_reason="OOMKilled / heap leak in trip-service",
    )

    # Snapshot shows ride-service has latency/5xx symptom, while trip-service has 95% heap memory + log evidence
    snapshots = {
        "api-gateway": {"cpu_usage": 22.0, "memory_usage": 30.0, "latency_ms": 1350.0, "error_rate": 28.0, "pod_status": "Running"},
        "ride-service": {"cpu_usage": 24.0, "memory_usage": 29.0, "latency_ms": 1320.0, "error_rate": 32.0, "pod_status": "Running"},
        "trip-service": {"cpu_usage": 32.0, "memory_usage": 95.0, "latency_ms": 980.0, "error_rate": 45.0, "pod_status": "Running"},
        "pricing-service": {"cpu_usage": 18.0, "memory_usage": 25.0, "latency_ms": 38.0, "error_rate": 0.0, "pod_status": "Running"},
    }

    # Alert triggered on api-gateway (caller), RCA must pinpoint trip-service as root cause!
    diagnosis = causal_rca_engine.diagnose(
        alert_service="api-gateway",
        telemetry=snapshots["api-gateway"],
        service_snapshots=snapshots,
        trace_id=trace_id,
    )

    assert diagnosis["service_name"] == "trip-service"
    assert diagnosis["error_signature"] == "UNBOUNDED_HEAP_MEMORY_LEAK"
    assert "api-gateway" in diagnosis["affected_services"]
    assert "ride-service" in diagnosis["affected_services"]
    assert "pricing-service" in diagnosis["healthy_bystanders"]
    assert len(diagnosis["relevant_logs"]) > 0
    assert len(diagnosis["relevant_traces"]) > 0
    assert diagnosis["confidence"] >= 0.7

    chaos_engine.reset_all()


def test_incident_memory_semantic_retrieval():
    incident_memory_service.store_incident_memory(
        incident_id="INC-MEM-TEST-1",
        service_name="auth-service",
        error_signature="DATABASE_LOCK_CONTENTION",
        root_cause="PostgreSQL row lock contention exhausted 100 pool slots.",
        telemetry={"cpu_usage": 20.0, "memory_usage": 30.0, "latency_ms": 2300.0, "error_rate": 100.0, "pod_status": "Running"},
        evidence_summary="PgBouncer pool queue saturation",
        remediation_action="RESET_DB_POOL",
        outcome="RESOLVED",
        mttr_seconds=8.9,
        operator_decision="AUTO",
    )

    matches = incident_memory_service.retrieve_similar_incidents(
        service_name="auth-service",
        error_signature="DATABASE_LOCK_CONTENTION",
        root_cause="PostgreSQL pool exhausted",
        telemetry={"cpu_usage": 22.0, "memory_usage": 32.0, "latency_ms": 2100.0, "error_rate": 95.0, "pod_status": "Running"},
        top_k=3,
    )

    assert len(matches) >= 1
    assert matches[0]["error_signature"] == "DATABASE_LOCK_CONTENTION"
    assert matches[0]["similarity_score"] > 0.6
    # Safety invariant: memory recommendations never bypass PolicyGuard
    assert matches[0]["can_auto_authorize"] is False
