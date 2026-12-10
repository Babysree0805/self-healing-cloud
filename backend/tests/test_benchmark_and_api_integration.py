from fastapi.testclient import TestClient

from app.main import app
from app.rca.causal_engine import causal_rca_engine
from app.observability.telemetry_tracer import trace_collector

client = TestClient(app)


def test_health_and_readiness_endpoints():
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"


def test_governance_rca_memory_and_ai_metrics_apis(sre_auth_headers, viewer_auth_headers):
    proposals = client.get("/api/v1/recovery/proposals")
    assert proposals.status_code == 200
    assert isinstance(proposals.json(), list)

    topology = client.get("/api/v1/rca/topology")
    assert topology.status_code == 200
    topo_data = topology.json()
    assert "nodes" in topo_data and "edges" in topo_data
    assert len(topo_data["nodes"]) >= 6

    traces = client.get("/api/v1/rca/traces?limit=20")
    assert traces.status_code == 200
    assert isinstance(traces.json(), list)

    ai_metrics = client.get("/api/v1/ai-metrics/")
    assert ai_metrics.status_code == 200
    ai_data = ai_metrics.json()
    assert "total_invocations" in ai_data
    assert "total_tokens" in ai_data
    assert "total_cost_usd" in ai_data

    memories = client.get("/api/v1/memory/")
    assert memories.status_code == 200
    assert isinstance(memories.json(), list)

    # Audit verify requires authenticated operator/viewer session
    unauth_audit = client.get("/api/v1/audit/verify")
    assert unauth_audit.status_code == 401

    audit_res = client.get("/api/v1/audit/verify", headers=viewer_auth_headers)
    assert audit_res.status_code == 200
    assert audit_res.json()["valid"] is True

    # Execution mode update forbidden for viewer, allowed for SRE
    forbidden_mode = client.put(
        "/api/v1/recovery/mode",
        json={"mode": "OBSERVE"},
        headers=viewer_auth_headers,
    )
    assert forbidden_mode.status_code == 403

    sre_mode = client.put(
        "/api/v1/recovery/mode",
        json={"mode": "ASSISTED"},
        headers=sre_auth_headers,
    )
    assert sre_mode.status_code == 200
    assert sre_mode.json()["execution_mode"] == "ASSISTED"


def test_cascading_rca_distinguishes_origin_from_propagated_downstream():
    trace_id = "trace-cascading-integration"
    trace_collector.clear()
    trace_collector.emit_request_chain(
        trace_id=trace_id,
        path_services=["api-gateway", "ride-service", "driver-service"],
        failing_service="driver-service",
        failure_code=503,
        failure_reason="CrashLoopBackOff simulated on driver-service",
    )

    snapshots = {
        "api-gateway": {"cpu_usage": 45.0, "memory_usage": 42.0, "latency_ms": 1150.0, "error_rate": 22.0, "pod_status": "Running", "worker_node": "kind-worker-1"},
        "ride-service": {"cpu_usage": 52.0, "memory_usage": 48.0, "latency_ms": 1400.0, "error_rate": 35.0, "pod_status": "Running", "worker_node": "kind-worker-1"},
        "driver-service": {"cpu_usage": 25.0, "memory_usage": 38.0, "latency_ms": 2300.0, "error_rate": 100.0, "pod_status": "CrashLoopBackOff", "worker_node": "kind-worker-2"},
        "notification-service": {"cpu_usage": 14.0, "memory_usage": 26.0, "latency_ms": 16.0, "error_rate": 0.0, "pod_status": "Running", "worker_node": "kind-worker-3"},
    }
    diag = causal_rca_engine.diagnose(
        alert_service="ride-service",
        telemetry=snapshots["ride-service"],
        service_snapshots=snapshots,
        trace_id=trace_id,
    )
    assert diag["root_cause_service"] == "driver-service"
    assert diag["confidence"] > 0.5
    assert "ride-service" in diag["affected_services"]
    assert "notification-service" in diag["healthy_bystanders"]


def test_benchmark_harness_functions():
    import random
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    from benchmarks.run_benchmark import SCENARIOS, _eval_precision_recall_f1, _seed_snapshots, _simulate_baseline_arm

    assert len(SCENARIOS) == 8
    rng = random.Random(123)
    snaps = _seed_snapshots(SCENARIOS[0], rng)
    res = _simulate_baseline_arm("Native Kubernetes", SCENARIOS[0], snaps, rng)
    assert res["recovery_success"] if "recovery_success" in res else "mttr_seconds" in res
    prec, rec, f1 = _eval_precision_recall_f1({"driver-service"}, {"driver-service"})
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0
