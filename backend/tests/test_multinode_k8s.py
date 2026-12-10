import pytest
from fastapi.testclient import TestClient

from app.agents.workflow import execute_self_healing_pipeline
from app.k8s_runtime.k8s_controller import k8s_controller
from app.main import app

client = TestClient(app)


def test_multinode_topology_and_drain(sre_auth_headers):
    nodes_res = client.get("/api/v1/k8s/nodes")
    assert nodes_res.status_code == 200
    data = nodes_res.json()
    assert data["total_nodes"] == 3
    assert data["ready_nodes"] == 3

    # Simulate failure of kind-worker-2
    fail_res = client.post("/api/v1/k8s/nodes/kind-worker-2/fail", headers=sre_auth_headers)
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "NODE_FAILED"
    affected = fail_res.json()["affected_services"]
    assert len(affected) > 0

    # Drain and reschedule workloads onto healthy nodes
    drain_res = client.post("/api/v1/k8s/nodes/kind-worker-2/drain", headers=sre_auth_headers)
    assert drain_res.status_code == 200
    rescheduled = drain_res.json()["rescheduled"]
    assert len(rescheduled) == len(affected)
    for item in rescheduled:
        assert item["to_node"] != "kind-worker-2"
        pod = k8s_controller.get_pod_for_service(item["service"])
        assert pod.status == "Running"
        assert pod.node in {"kind-worker-1", "kind-worker-3"}

    # Restore node cleanly
    rest_res = client.post("/api/v1/k8s/nodes/kind-worker-2/restore", headers=sre_auth_headers)
    assert rest_res.status_code == 200
    assert rest_res.json()["status"] == "NODE_READY"


@pytest.mark.asyncio
async def test_health_endpoints():
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").json()["status"] == "ready"
