from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_roles
from app.k8s_runtime.k8s_controller import k8s_controller

router = APIRouter(prefix="/k8s", tags=["Kubernetes Multi-Node Runtime"])


@router.get("/pods")
def get_pods():
    """List all running pods across multi-node cluster."""
    pods = k8s_controller.get_all_pods()
    return {
        "namespace": k8s_controller.namespace,
        "cluster": "healops-kind-multinode",
        "total_pods": len(pods),
        "pods": pods,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/nodes")
def get_nodes():
    """List all Kubernetes worker nodes and resource pressure metrics."""
    nodes = k8s_controller.get_all_nodes()
    return {
        "cluster": "healops-kind-multinode",
        "total_nodes": len(nodes),
        "ready_nodes": sum(1 for n in nodes if n["status"] == "Ready"),
        "nodes": nodes,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/nodes/{node_name}/fail")
def fail_node(
    node_name: str,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    res = k8s_controller.simulate_node_failure(node_name)
    if res.get("status") == "ERROR":
        raise HTTPException(status_code=404, detail=res.get("message"))
    return res


@router.post("/nodes/{node_name}/restore")
def restore_node(
    node_name: str,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    res = k8s_controller.restore_node(node_name)
    if res.get("status") == "ERROR":
        raise HTTPException(status_code=404, detail=res.get("message"))
    return res


@router.post("/nodes/{node_name}/drain")
def drain_node(
    node_name: str,
    current_user: dict = Depends(require_roles(["admin", "sre_engineer"])),
):
    res = k8s_controller.drain_node_and_reschedule(node_name)
    if res.get("status") == "ERROR":
        raise HTTPException(status_code=404, detail=res.get("message"))
    return res


@router.get("/pods/{service_name}")
def get_pod(service_name: str):
    pod = k8s_controller.get_pod_for_service(service_name)
    if not pod:
        return {"error": f"No pod found for service: {service_name}"}
    return pod.to_dict()


@router.get("/pods/{service_name}/logs")
def get_pod_logs(service_name: str):
    logs = k8s_controller.get_logs(service_name)
    pod = k8s_controller.get_pod_for_service(service_name)
    pod_name = pod.pod_name if pod else f"{service_name}-pod-unknown"
    return {
        "pod": pod_name,
        "service": service_name,
        "namespace": k8s_controller.namespace,
        "logs": logs,
    }


@router.get("/deployments")
def get_deployments():
    deployments = list(k8s_controller.deployments.values())
    return {
        "namespace": k8s_controller.namespace,
        "total_deployments": len(deployments),
        "deployments": deployments,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/cluster/health")
def get_cluster_health():
    pods = k8s_controller.get_all_pods()
    nodes = k8s_controller.get_all_nodes()
    running = [p for p in pods if p["status"] == "Running"]
    crashed = [p for p in pods if p["status"] == "CrashLoopBackOff"]
    oom = [p for p in pods if p["status"] == "OOMKilled"]
    ready_nodes = [n for n in nodes if n["status"] == "Ready"]

    return {
        "cluster": "healops-kind-multinode",
        "provider": "Kind Multi-Node / Kubernetes API",
        "namespace": k8s_controller.namespace,
        "node_count": len(nodes),
        "ready_node_count": len(ready_nodes),
        "nodes": nodes,
        "pod_summary": {
            "total": len(pods),
            "running": len(running),
            "crash_loop": len(crashed),
            "oom_killed": len(oom),
        },
        "overall_status": "HEALTHY" if len(crashed) == 0 and len(oom) == 0 and len(ready_nodes) == len(nodes) else "DEGRADED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
