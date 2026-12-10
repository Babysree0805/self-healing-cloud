from fastapi.testclient import TestClient

from app.governance.policy_guard import policy_guard, verify_audit_chain
from app.k8s_runtime.k8s_controller import k8s_controller
from app.main import app

client = TestClient(app)


def test_policy_guard_blocks_forbidden_and_protected_namespaces():
    # Protected namespace blocked
    d1 = policy_guard.evaluate(
        service_name="coredns",
        action_type="RESTART_POD",
        namespace="kube-system",
        execution_mode="AUTONOMOUS",
    )
    assert d1["decision"] == "BLOCKED"
    assert d1["allowed"] is False

    # Destructive action blocked
    d2 = policy_guard.evaluate(
        service_name="trip-service",
        action_type="DELETE_DEPLOYMENT",
        namespace="ride-hailing-system",
        execution_mode="AUTONOMOUS",
    )
    assert d2["decision"] == "BLOCKED"
    assert d2["allowed"] is False

    # Excessive replica count blocked
    d3 = policy_guard.evaluate(
        service_name="ride-service",
        action_type="SCALE_REPLICAS",
        target_replicas=20,
        execution_mode="AUTONOMOUS",
    )
    assert d3["decision"] == "BLOCKED"
    assert d3["allowed"] is False


def test_policy_guard_requires_approval_for_high_risk_and_assisted():
    d_assisted = policy_guard.evaluate(
        service_name="pricing-service",
        action_type="SCALE_REPLICAS",
        target_replicas=3,
        execution_mode="ASSISTED",
    )
    assert d_assisted["decision"] == "NEEDS_APPROVAL"
    assert d_assisted["allowed"] is False

    d_node = policy_guard.evaluate(
        service_name="kind-worker-2",
        action_type="DRAIN_NODE",
        execution_mode="AUTONOMOUS",
    )
    assert d_node["risk_level"] == "HIGH"
    assert d_node["decision"] == "NEEDS_APPROVAL"


def test_rbac_blocks_unauthenticated_and_viewer_mutations(viewer_auth_headers, sre_auth_headers):
    # Unauthenticated chaos injection must fail with 401
    r_unauth = client.post(
        "/api/v1/chaos/inject",
        json={"service_name": "pricing-service", "failure_type": "CPU_SPIKE"},
    )
    assert r_unauth.status_code == 401

    # Viewer role attempting mutation must fail with 403
    r_viewer = client.post(
        "/api/v1/chaos/inject",
        json={"service_name": "pricing-service", "failure_type": "CPU_SPIKE"},
        headers=viewer_auth_headers,
    )
    assert r_viewer.status_code == 403

    r_mode_viewer = client.put(
        "/api/v1/recovery/mode",
        json={"mode": "OBSERVE"},
        headers=viewer_auth_headers,
    )
    assert r_mode_viewer.status_code == 403

    # Viewer CAN read audit logs (read-only)
    r_audit = client.get("/api/v1/audit/", headers=viewer_auth_headers)
    assert r_audit.status_code == 200

    # SRE Engineer CAN update execution mode and verify hash chain
    r_mode_sre = client.put(
        "/api/v1/recovery/mode",
        json={"mode": "AUTONOMOUS"},
        headers=sre_auth_headers,
    )
    assert r_mode_sre.status_code == 200
    assert r_mode_sre.json()["execution_mode"] == "AUTONOMOUS"

    chain_res = client.get("/api/v1/audit/verify", headers=sre_auth_headers)
    assert chain_res.status_code == 200
    assert chain_res.json()["valid"] is True


def test_bad_password_rejected_with_401():
    res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong_password"})
    assert res.status_code == 401
