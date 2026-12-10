import copy
import logging
import random
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.observability.telemetry_tracer import NODE_READY_GAUGE

logger = logging.getLogger("k8s_controller")


class K8sNode:
    """Represents a Kubernetes Worker or Control-Plane Node."""

    def __init__(
        self,
        name: str,
        role: str = "worker",
        zone: str = "az-1",
        cpu_capacity: float = 4.0,
        memory_capacity_gb: float = 16.0,
    ):
        self.name = name
        self.role = role
        self.zone = zone
        self.status = "Ready"  # Ready | NotReady | Cordoned | SchedulingDisabled
        self.cordoned = False
        self.cpu_capacity_cores = cpu_capacity
        self.memory_capacity_gb = memory_capacity_gb
        self.cpu_usage_pct = 18.0
        self.memory_usage_pct = 28.0
        self.last_heartbeat = datetime.now(timezone.utc)

    def to_dict(self, pod_count: int = 0) -> Dict[str, Any]:
        return {
            "node_name": self.name,
            "role": self.role,
            "zone": self.zone,
            "status": self.status,
            "cordoned": self.cordoned,
            "cpu_capacity_cores": self.cpu_capacity_cores,
            "cpu_usage_pct": round(self.cpu_usage_pct, 1),
            "memory_capacity_gb": self.memory_capacity_gb,
            "memory_usage_pct": round(self.memory_usage_pct, 1),
            "pod_count": pod_count,
            "last_heartbeat": self.last_heartbeat.isoformat(),
        }


class K8sPod:
    def __init__(
        self,
        pod_name: str,
        service_name: str,
        node: str,
        status: str = "Running",
        restarts: int = 0,
    ):
        self.pod_name = pod_name
        self.service_name = service_name
        self.status = status  # Running, CrashLoopBackOff, OOMKilled, Terminating, Pending, Unknown
        self.restarts = restarts
        self.cpu_mcores = 45.0
        self.memory_mb = 120.0
        self.ip_address = f"10.244.{random.randint(1, 9)}.{random.randint(10, 250)}"
        self.node = node
        self.started_at = datetime.now(timezone.utc)
        self.logs: List[str] = [
            f"[{self.started_at.strftime('%H:%M:%S')}] INFO: Container initialized successfully on node {self.node}.",
            f"[{self.started_at.strftime('%H:%M:%S')}] INFO: Listening on HTTP port.",
        ]

    def add_log(self, message: str, level: str = "INFO") -> None:
        now_str = datetime.now(timezone.utc).strftime("%H:%M:%S")
        self.logs.append(f"[{now_str}] {level}: {message}")
        if len(self.logs) > 200:
            self.logs = self.logs[-200:]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pod_name": self.pod_name,
            "service_name": self.service_name,
            "status": self.status,
            "restarts": self.restarts,
            "cpu_mcores": round(self.cpu_mcores, 1),
            "memory_mb": round(self.memory_mb, 1),
            "ip_address": self.ip_address,
            "node": self.node,
            "age": "2h 45m",
        }


class K8sClusterController:
    """
    Multi-Node Kubernetes Controller supporting:
    - Real Kubernetes Python Client when K8S_SIMULATION_MODE=false and cluster is reachable.
    - Deterministic Multi-Node simulation (3 worker nodes across availability zones) with
      pod-to-node mapping, node failure handling, dry-run validation, snapshots, and rollback.
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(K8sClusterController, cls).__new__(cls)
            cls._instance._init_cluster()
        return cls._instance

    def _init_cluster(self) -> None:
        self.namespace = settings.K8S_NAMESPACE
        self.nodes: Dict[str, K8sNode] = {
            "kind-worker-1": K8sNode("kind-worker-1", role="worker", zone="az-1"),
            "kind-worker-2": K8sNode("kind-worker-2", role="worker", zone="az-2"),
            "kind-worker-3": K8sNode("kind-worker-3", role="worker", zone="az-3"),
        }
        self.pods: Dict[str, K8sPod] = {}
        self.deployments: Dict[str, dict] = {}
        self._snapshots: Dict[str, Dict[str, Any]] = {}
        self._real_k8s_client = None

        if not settings.K8S_SIMULATION_MODE:
            self._try_init_real_k8s_client()

        services = [
            ("auth-service", "auth-deployment", 8001, "kind-worker-3"),
            ("ride-service", "ride-deployment", 8002, "kind-worker-1"),
            ("driver-service", "driver-deployment", 8003, "kind-worker-2"),
            ("trip-service", "trip-deployment", 8004, "kind-worker-1"),
            ("pricing-service", "pricing-deployment", 8005, "kind-worker-3"),
            ("location-service", "location-deployment", 8006, "kind-worker-2"),
            ("notification-service", "notification-deployment", 8007, "kind-worker-3"),
            ("api-gateway", "gateway-deployment", 8000, "kind-worker-1"),
        ]

        for s_name, dep_name, port, default_node in services:
            self.deployments[s_name] = {
                "deployment_name": dep_name,
                "service_name": s_name,
                "replicas": 1,
                "target_replicas": 1,
                "version": "v1.2.0",
                "revision": 1,
                "port": port,
            }
            pod_name = f"{s_name}-pod-7d4f9b-{random.randint(100, 999)}"
            self.pods[s_name] = K8sPod(pod_name, s_name, node=default_node)

        self._update_node_gauges()

    def _try_init_real_k8s_client(self) -> None:
        try:
            from kubernetes import client, config

            try:
                config.load_incluster_config()
            except Exception:
                config.load_kube_config()
            self._real_k8s_client = {
                "core": client.CoreV1Api(),
                "apps": client.AppsV1Api(),
            }
            logger.info("Connected to live Kubernetes API cluster.")
        except Exception as exc:
            logger.warning(f"Live Kubernetes API unavailable ({exc}); falling back to multi-node simulator.")
            self._real_k8s_client = None

    def _update_node_gauges(self) -> None:
        ready_count = sum(1 for n in self.nodes.values() if n.status == "Ready")
        NODE_READY_GAUGE.set(ready_count)

    def _pick_healthy_node(self, exclude_node: Optional[str] = None) -> str:
        candidates = [
            n for n in self.nodes.values() if n.status == "Ready" and not n.cordoned and n.name != exclude_node
        ]
        if not candidates:
            candidates = [n for n in self.nodes.values() if n.status == "Ready" and not n.cordoned]
        if not candidates:
            return next(iter(self.nodes.keys()))
        # Pick node with lowest current pod count for balanced multi-node scheduling
        counts = {n.name: sum(1 for p in self.pods.values() if p.node == n.name) for n in candidates}
        return min(candidates, key=lambda n: counts[n.name]).name

    # --- Inspection Methods ---
    def get_all_nodes(self) -> List[Dict[str, Any]]:
        result = []
        for node in self.nodes.values():
            pod_count = sum(1 for p in self.pods.values() if p.node == node.name)
            # Aggregate node CPU/memory based on scheduled pods
            node_pods = [p for p in self.pods.values() if p.node == node.name]
            if node.status == "Ready":
                total_cpu = sum(p.cpu_mcores for p in node_pods)
                total_mem = sum(p.memory_mb for p in node_pods)
                node.cpu_usage_pct = min(98.0, max(8.0, (total_cpu / (node.cpu_capacity_cores * 1000.0)) * 100.0 + 12.0))
                node.memory_usage_pct = min(98.0, max(12.0, (total_mem / (node.memory_capacity_gb * 1024.0)) * 100.0 + 18.0))
            result.append(node.to_dict(pod_count=pod_count))
        return result

    def get_all_pods(self) -> List[Dict[str, Any]]:
        if self._real_k8s_client:
            try:
                pod_list = self._real_k8s_client["core"].list_namespaced_pod(self.namespace)
                return [
                    {
                        "pod_name": p.metadata.name,
                        "service_name": p.metadata.labels.get("app", "unknown"),
                        "status": p.status.phase,
                        "restarts": sum(cs.restart_count for cs in (p.status.container_statuses or [])),
                        "cpu_mcores": 50.0,
                        "memory_mb": 128.0,
                        "ip_address": p.status.pod_ip or "pending",
                        "node": p.spec.node_name or "unscheduled",
                        "age": "live",
                    }
                    for p in pod_list.items
                ]
            except Exception as exc:
                logger.warning(f"Failed reading live pods: {exc}")
        return [pod.to_dict() for pod in self.pods.values()]

    def get_pod_for_service(self, service_name: str) -> Optional[K8sPod]:
        return self.pods.get(service_name)

    def get_pods_on_node(self, node_name: str) -> List[K8sPod]:
        return [p for p in self.pods.values() if p.node == node_name]

    def get_logs(self, service_name: str) -> List[str]:
        pod = self.pods.get(service_name)
        if pod:
            return list(pod.logs)
        return [f"No active logs for {service_name}"]

    # --- Dry-Run & Snapshots ---
    def dry_run(self, action_type: str, service_name: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Simulates Kubernetes API --dry-run=server validation prior to mutation."""
        params = params or {}
        if action_type == "DRAIN_NODE":
            node_name = params.get("node_name") or service_name
            if node_name not in self.nodes:
                return {"passed": False, "output": f"dry-run failed: node '{node_name}' not found"}
            healthy_targets = [n for n in self.nodes.values() if n.name != node_name and n.status == "Ready" and not n.cordoned]
            if not healthy_targets:
                return {"passed": False, "output": f"dry-run failed: no healthy worker nodes available to reschedule pods from {node_name}"}
            return {
                "passed": True,
                "output": f"kubectl drain {node_name} --dry-run=server -> validated (target nodes: {[n.name for n in healthy_targets]})",
            }

        if service_name not in self.deployments and service_name not in self.pods:
            return {"passed": False, "output": f"dry-run failed: resource '{service_name}' not found in namespace '{self.namespace}'"}

        if action_type == "SCALE_REPLICAS":
            replicas = int(params.get("target_replicas", 3))
            if replicas < 1 or replicas > 8:
                return {"passed": False, "output": f"dry-run failed: target_replicas={replicas} outside safe bounds [1..8]"}
            return {
                "passed": True,
                "output": f"kubectl scale deployment/{service_name} --replicas={replicas} --dry-run=server -> validated",
            }

        return {
            "passed": True,
            "output": f"kubectl {action_type.lower()} {service_name} -n {self.namespace} --dry-run=server -> validated",
        }

    def create_snapshot(self, service_name: str) -> Dict[str, Any]:
        dep = copy.deepcopy(self.deployments.get(service_name, {}))
        pod = self.pods.get(service_name)
        snap = {
            "deployment": dep,
            "pod_status": pod.status if pod else None,
            "pod_node": pod.node if pod else None,
            "pod_restarts": pod.restarts if pod else 0,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }
        self._snapshots[service_name] = snap
        return snap

    def rollback_from_snapshot(self, service_name: str) -> Dict[str, Any]:
        snap = self._snapshots.get(service_name)
        if not snap:
            return self.rollback_deployment(service_name)

        dep = snap.get("deployment")
        if dep and service_name in self.deployments:
            self.deployments[service_name] = copy.deepcopy(dep)
        pod = self.pods.get(service_name)
        if pod:
            pod.add_log("Rollback snapshot restored after post-action validation failure.", "WARN")
        return {
            "status": "ROLLED_BACK",
            "service_name": service_name,
            "restored_replicas": dep.get("replicas", 1) if dep else 1,
            "restored_version": dep.get("version", "v1.2.0") if dep else "v1.2.0",
            "command": f"kubectl rollout undo deployment/{service_name.replace('-service', '-deployment')} -n {self.namespace}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # --- Node Fault & Multi-Node Operations ---
    def simulate_node_failure(self, node_name: str) -> Dict[str, Any]:
        if node_name not in self.nodes:
            return {"status": "ERROR", "message": f"Node {node_name} not found"}
        node = self.nodes[node_name]
        node.status = "NotReady"
        node.cpu_usage_pct = 0.0
        affected_services: List[str] = []
        for pod in self.pods.values():
            if pod.node == node_name:
                pod.status = "Unknown"
                pod.add_log(f"FATAL: Node {node_name} became NotReady (kubelet heartbeat lost).", "FATAL")
                affected_services.append(pod.service_name)
        self._update_node_gauges()
        logger.warning(f"[K8s Multi-Node] Node {node_name} marked NotReady. Affected services: {affected_services}")
        return {
            "status": "NODE_FAILED",
            "node_name": node_name,
            "affected_services": affected_services,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def restore_node(self, node_name: str) -> Dict[str, Any]:
        if node_name not in self.nodes:
            return {"status": "ERROR", "message": f"Node {node_name} not found"}
        node = self.nodes[node_name]
        node.status = "Ready"
        node.cordoned = False
        node.last_heartbeat = datetime.now(timezone.utc)
        self._update_node_gauges()
        return {"status": "NODE_READY", "node_name": node_name}

    def drain_node_and_reschedule(self, node_name: str) -> Dict[str, Any]:
        if node_name not in self.nodes:
            return {"status": "ERROR", "message": f"Node {node_name} not found"}
        node = self.nodes[node_name]
        node.cordoned = True
        moved: List[Dict[str, str]] = []
        for svc, pod in list(self.pods.items()):
            if pod.node == node_name:
                target_node = self._pick_healthy_node(exclude_node=node_name)
                new_pod_name = f"{svc}-pod-9a2d-{random.randint(100, 999)}"
                new_pod = K8sPod(new_pod_name, svc, node=target_node, status="Running", restarts=pod.restarts + 1)
                new_pod.add_log(f"Rescheduled from cordoned/failed node {node_name} onto healthy node {target_node}.")
                self.pods[svc] = new_pod
                moved.append({"service": svc, "from_node": node_name, "to_node": target_node, "new_pod": new_pod_name})
        self._update_node_gauges()
        return {
            "status": "SUCCESS",
            "command": f"kubectl cordon {node_name} && kubectl drain {node_name} --ignore-daemonsets --delete-emptydir-data",
            "rescheduled": moved,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # --- Pod / Deployment Mutations (Idempotent) ---
    def restart_pod(self, service_name: str) -> Dict[str, Any]:
        if service_name not in self.pods:
            return {"status": "ERROR", "message": f"Service {service_name} not found"}

        old_pod = self.pods[service_name]
        old_pod.status = "Terminating"
        old_pod.add_log("SIGTERM received from Kubernetes API. Graceful shutdown initiating.", "WARN")

        # Ensure pod is scheduled on a Ready node
        target_node = old_pod.node
        if target_node not in self.nodes or self.nodes[target_node].status != "Ready" or self.nodes[target_node].cordoned:
            target_node = self._pick_healthy_node(exclude_node=target_node)

        new_pod_name = f"{service_name}-pod-8e5a1c-{random.randint(100, 999)}"
        new_pod = K8sPod(
            pod_name=new_pod_name,
            service_name=service_name,
            node=target_node,
            status="Running",
            restarts=old_pod.restarts + 1,
        )
        new_pod.add_log(f"Pod {new_pod_name} scheduled on {new_pod.node} in namespace {self.namespace}.")
        new_pod.add_log(f"Container image pulled: registry.internal/ride-hailing/{service_name}:latest")
        new_pod.add_log("Readiness and Liveness probes: OK (200 SUCCESS).")

        self.pods[service_name] = new_pod
        logger.info(f"[K8s] Restarted pod for {service_name} -> {new_pod_name} on {target_node}")

        return {
            "status": "SUCCESS",
            "command": f"kubectl delete pod {old_pod.pod_name} -n {self.namespace}",
            "old_pod": old_pod.pod_name,
            "new_pod": new_pod_name,
            "node": target_node,
            "restarts": new_pod.restarts,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def scale_deployment(self, service_name: str, target_replicas: int) -> Dict[str, Any]:
        if service_name not in self.deployments:
            return {"status": "ERROR", "message": f"Deployment for {service_name} not found"}

        dep = self.deployments[service_name]
        # Idempotent check
        if dep["replicas"] == target_replicas and dep["target_replicas"] == target_replicas:
            return {
                "status": "SUCCESS",
                "idempotent_noop": True,
                "command": f"kubectl scale deployment {dep['deployment_name']} --replicas={target_replicas} -n {self.namespace}",
                "service_name": service_name,
                "replicas": target_replicas,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        dep["target_replicas"] = target_replicas
        dep["replicas"] = target_replicas
        pod = self.pods.get(service_name)
        if pod:
            pod.cpu_mcores = max(35.0, pod.cpu_mcores / max(1, target_replicas))
            pod.add_log(f"Deployment scaled to {target_replicas} replicas by Horizontal Pod Autoscaler / HealOps ActionAgent.")

        dep_name = dep["deployment_name"]
        logger.info(f"[K8s] Scaled {dep_name} to {target_replicas} replicas.")
        return {
            "status": "SUCCESS",
            "command": f"kubectl scale deployment {dep_name} --replicas={target_replicas} -n {self.namespace}",
            "service_name": service_name,
            "replicas": target_replicas,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def rollback_deployment(self, service_name: str) -> Dict[str, Any]:
        if service_name not in self.deployments:
            return {"status": "ERROR", "message": f"Deployment for {service_name} not found"}

        dep = self.deployments[service_name]
        dep["version"] = "v1.1.9-stable"
        dep["revision"] = max(1, dep["revision"] - 1)
        res = self.restart_pod(service_name)
        pod = self.pods.get(service_name)
        if pod:
            pod.add_log(f"Rollback complete to stable revision {dep['revision']} ({dep['version']}).", "INFO")

        dep_name = dep["deployment_name"]
        return {
            "status": "SUCCESS",
            "command": f"kubectl rollout undo deployment {dep_name} -n {self.namespace}",
            "version": dep["version"],
            "revision": dep["revision"],
            "new_pod": res.get("new_pod"),
            "node": res.get("node"),
        }


k8s_controller = K8sClusterController()
