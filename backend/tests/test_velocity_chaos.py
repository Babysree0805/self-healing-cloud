from fastapi.testclient import TestClient
from app.main import app
from app.chaos.chaos_engine import chaos_engine

client = TestClient(app)


def test_velocity_booking_nominal_success():
    chaos_engine.reset_all()
    payload = {
        "rider_id": "test-rider",
        "pickup_location": {"address": "Indiranagar", "lat": 12.9784, "lng": 77.6408},
        "dropoff_location": {"address": "Koramangala", "lat": 12.9352, "lng": 77.6245},
        "ride_type": "BIKE",
    }
    res = client.post("/api/v1/rides/request", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "SUCCESS"
    assert "ride" in data
    assert data["ride"]["ride_type"] == "BIKE"
    assert "otp" in data["ride"]

    # Captain accepts ride cleanly
    ride_id = data["ride"]["ride_id"]
    accept_res = client.post(f"/api/v1/rides/{ride_id}/accept", json={"driver_id": "DRV-001"})
    assert accept_res.status_code == 200
    assert accept_res.json()["ride"]["captain"]["name"] is not None


def test_velocity_booking_real_db_chaos_failure():
    chaos_engine.inject_failure("ride-service", "DB_BOTTLENECK", 1.0, 60)

    payload = {
        "rider_id": "test-rider",
        "pickup_location": {"address": "Indiranagar", "lat": 12.9784, "lng": 77.6408},
        "dropoff_location": {"address": "Koramangala", "lat": 12.9352, "lng": 77.6245},
        "ride_type": "BIKE",
    }
    res = client.post("/api/v1/rides/request", json=payload)
    assert res.status_code == 500
    assert "database lock" in res.json()["detail"].lower()


def test_velocity_booking_pod_crash_failure():
    chaos_engine.inject_failure("ride-service", "SERVICE_CRASH", 1.0, 60)

    payload = {
        "rider_id": "test-rider",
        "pickup_location": {"address": "Indiranagar", "lat": 12.9784, "lng": 77.6408},
        "dropoff_location": {"address": "Koramangala", "lat": 12.9352, "lng": 77.6245},
        "ride_type": "AUTO",
    }
    res = client.post("/api/v1/rides/request", json=payload)
    assert res.status_code == 503
    assert "CrashLoopBackOff" in res.json()["detail"]


def test_velocity_booking_recovery_after_healing():
    chaos_engine.clear_fault("ride-service")
    chaos_engine.clear_fault("trip-service")

    payload = {
        "rider_id": "test-rider",
        "pickup_location": {"address": "Indiranagar", "lat": 12.9784, "lng": 77.6408},
        "dropoff_location": {"address": "Koramangala", "lat": 12.9352, "lng": 77.6245},
        "ride_type": "CAB_PREMIUM",
    }
    res = client.post("/api/v1/rides/request", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "SUCCESS"
    assert data["ride"]["ride_type"] == "CAB_PREMIUM"

    accept_res = client.post(f"/api/v1/rides/{data['ride']['ride_id']}/accept", json={})
    assert accept_res.status_code == 200
    assert accept_res.json()["ride"]["captain"]["name"] is not None
