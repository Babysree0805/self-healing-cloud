from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_chaos_injection_cpu(sre_auth_headers):
    response = client.post(
        "/api/v1/chaos/inject",
        json={
            "service_name": "trip-service",
            "failure_type": "CPU_SPIKE",
            "intensity": 1.5,
            "duration_seconds": 30,
        },
        headers=sre_auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "INJECTED"
    assert data["failure_type"] == "CPU_SPIKE"


def test_chaos_injection_memory(sre_auth_headers):
    response = client.post(
        "/api/v1/chaos/inject",
        json={
            "service_name": "driver-service",
            "failure_type": "MEMORY_LEAK",
            "intensity": 1.0,
            "duration_seconds": 30,
        },
        headers=sre_auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "INJECTED"


def test_chaos_clear(sre_auth_headers):
    client.post(
        "/api/v1/chaos/inject",
        json={"service_name": "trip-service", "failure_type": "CPU_SPIKE"},
        headers=sre_auth_headers,
    )
    response = client.post("/api/v1/chaos/clear/trip-service", headers=sre_auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["CLEARED", "NO_ACTIVE_FAULT"]


def test_chaos_reset_all(sre_auth_headers):
    response = client.post("/api/v1/chaos/reset-all", headers=sre_auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ALL_FAULTS_CLEARED"
