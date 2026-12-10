import logging
import time
from datetime import datetime, timezone
from typing import Dict, Any

from app.agents.state import HealOpsState, record_agent_telemetry
from app.core.config import settings
from app.core.database import SessionLocal
from app.k8s_runtime.k8s_controller import k8s_controller
from app.models.service import Service
from app.rca.anomaly_detector import anomaly_detector

logger = logging.getLogger("agents.observer")


def collect_cluster_snapshots(override_service: str = None, override_telemetry: Dict[str, Any] = None) -> Dict[str, Dict[str, Any]]:
    snapshots: Dict[str, Dict[str, Any]] = {}
    db = SessionLocal()
    try:
        services = db.query(Service).all()
        for srv in services:
            pod = k8s_controller.get_pod_for_service(srv.service_name)
            snapshots[srv.service_name] = {
                "cpu_usage": float(srv.cpu_usage),
                "memory_usage": float(srv.memory_usage),
                "latency_ms": float(srv.latency_ms),
                "error_rate": float(srv.error_rate),
                "pod_status": pod.status if pod else "Running",
                "worker_node": pod.node if pod else "kind-worker-1",
            }
    except Exception:
        pass
    finally:
        db.close()

    if override_service and override_telemetry:
        pod = k8s_controller.get_pod_for_service(override_service)
        snap = dict(override_telemetry)
        snap.setdefault("pod_status", pod.status if pod else "Running")
        snap.setdefault("worker_node", pod.node if pod else "kind-worker-1")
        snapshots[override_service] = snap
    return snapshots


def run_observer_agent(state: HealOpsState) -> HealOpsState:
    """
    ObserverAgent (Canonical Agent 1 of 6):
    Collects live Prometheus/K8s telemetry across services and nodes, computes
    rolling EWMA/Z-score & multivariate anomaly scores, and filters transient blips.
    """
    t0 = time.perf_counter()
    service_name = state.get("service_name", "unknown-service")
    telemetry = dict(state.get("telemetry", {}))
    incident_id = state.get("incident_id")

    pod = k8s_controller.get_pod_for_service(service_name)
    if pod and "pod_status" not in telemetry:
        telemetry["pod_status"] = pod.status
    if pod and "worker_node" not in telemetry:
        telemetry["worker_node"] = pod.node

    cluster_snapshots = state.get("cluster_snapshots") or collect_cluster_snapshots(service_name, telemetry)
    analysis = anomaly_detector.analyze(service_name, telemetry, record=True)
    anomalies = analysis["anomalies"]
    stats = analysis["stats"]

    # Also detect if any worker node is NotReady affecting this service
    failed_nodes = [n["node_name"] for n in k8s_controller.get_all_nodes() if n["status"] != "Ready"]
    if pod and pod.node in failed_nodes and not any(a["type"] == "NODE_FAILURE" for a in anomalies):
        anomalies.append({
            "type": "NODE_FAILURE",
            "metric": "node_status",
            "value": f"{pod.node}:NotReady",
            "baseline": "Ready",
            "z_score": 5.5,
            "confidence": 0.99,
            "description": f"Host worker node {pod.node} is NotReady.",
        })

    is_anomalous = len(anomalies) > 0
    z_max = stats["max_z_score"]
    mv_score = stats["multivariate_score"]

    reasoning = (
        f"ObserverAgent scanned '{service_name}' (node={telemetry.get('worker_node', 'unknown')}) and {len(cluster_snapshots)} cluster services. "
        f"Max Z-score=+{z_max:.2f}σ (multivariate={mv_score:.2f}, threshold={settings.ZSCORE_ANOMALY_THRESHOLD}σ). "
        + (f"Confirmed {len(anomalies)} anomaly pattern(s): {', '.join(a['type'] for a in anomalies)}." if is_anomalous else "Telemetry within nominal baseline.")
    )

    metrics = record_agent_telemetry(
        incident_id=incident_id,
        agent_name="ObserverAgent",
        start_ts=t0,
        prompt_text=str(telemetry),
        output_text=reasoning,
    )

    step_record = {
        "agent_name": "ObserverAgent",
        "action": "CONFIRM_ANOMALIES" if is_anomalous else "NOMINAL_BASELINE",
        "reasoning": reasoning,
        "result": f"Confirmed {len(anomalies)} anomaly(s) (Z=+{z_max:.2f}σ)" if is_anomalous else "Nominal",
        "latency_ms": metrics["latency_ms"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["telemetry"] = telemetry
    state["cluster_snapshots"] = cluster_snapshots
    state["anomalies"] = anomalies
    state["anomaly_stats"] = stats
    state["step_history"] = history
    state["status"] = "ANOMALY_CONFIRMED" if is_anomalous else "HEALTHY"
    logger.info(f"[ObserverAgent] {service_name}: {step_record['result']}")
    return state
