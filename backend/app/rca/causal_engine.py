import logging
import math
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import requests

from app.core.config import settings
from app.k8s_runtime.k8s_controller import k8s_controller
from app.observability.telemetry_tracer import trace_collector
from app.rca.anomaly_detector import anomaly_detector

logger = logging.getLogger("rca.causal_engine")

# Canonical microservice call-graph edges (caller -> callee)
BASE_TOPOLOGY_EDGES: List[Tuple[str, str]] = [
    ("api-gateway", "auth-service"),
    ("api-gateway", "ride-service"),
    ("api-gateway", "driver-service"),
    ("ride-service", "trip-service"),
    ("driver-service", "trip-service"),
    ("trip-service", "pricing-service"),
    ("trip-service", "location-service"),
    ("trip-service", "notification-service"),
]

LOG_SIGNATURE_PATTERNS = [
    ("NODE_FAILURE", re.compile(r"(NotReady|kubelet heartbeat lost|node.*unreachable)", re.I)),
    ("CONTAINER_CRASH_LOOP", re.compile(r"(CrashLoopBackOff|SIGSEGV|exited with code 137|FATAL)", re.I)),
    ("UNBOUNDED_HEAP_MEMORY_LEAK", re.compile(r"(Memory leak|OOMKill|heap allocations|OutOfMemory)", re.I)),
    ("DATABASE_LOCK_CONTENTION", re.compile(r"(PostgreSQL.*exhausted|Lock timeout|deadlock|max_connections)", re.I)),
    ("TRAFFIC_SURGE_CAPACITY_BREACH", re.compile(r"(rate limit|429|concurrent connections queued|queue overflow)", re.I)),
    ("CPU_CORE_SATURATION", re.compile(r"(CPU thread contention|saturated worker pool|CFS.*throttl)", re.I)),
    ("NETWORK_IO_BOTTLENECK", re.compile(r"(504 Gateway Timeout|Packet drop|Network partition|connection refused)", re.I)),
]


class CausalRCAEngine:
    """
    Evidence-grounded causal Root-Cause Analysis engine combining:
    1. Dynamic service dependency graph construction (topology + OTel runtime spans)
    2. Multivariate anomaly Z-scores and temporal onset precedence
    3. Structured container/Loki log correlation
    4. Multi-node pod placement & node health correlation
    5. Backwards/forwards causal scoring separating true root cause from propagated symptoms
    """

    def build_dependency_graph(
        self,
        service_snapshots: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> nx.DiGraph:
        g = nx.DiGraph()
        service_snapshots = service_snapshots or {}

        for src, dst in BASE_TOPOLOGY_EDGES:
            g.add_edge(src, dst, source="static_topology", call_count=100, error_rate=0.0, avg_latency_ms=25.0)

        # Overlay live observed OpenTelemetry edges
        for edge in trace_collector.get_observed_edges():
            src, dst = edge["source"], edge["target"]
            g.add_edge(
                src,
                dst,
                source="otel_runtime",
                call_count=edge["call_count"],
                error_rate=edge["error_rate"],
                avg_latency_ms=edge["avg_latency_ms"],
            )

        # Attach node attributes from snapshots + K8s pods
        for node_name in list(g.nodes):
            pod = k8s_controller.get_pod_for_service(node_name)
            snap = service_snapshots.get(node_name, {})
            g.nodes[node_name].update({
                "service_name": node_name,
                "cpu_usage": snap.get("cpu_usage", (pod.cpu_mcores / 10.0) if pod else 18.0),
                "memory_usage": snap.get("memory_usage", (pod.memory_mb / 10.0) if pod else 28.0),
                "latency_ms": snap.get("latency_ms", 42.0),
                "error_rate": snap.get("error_rate", 0.0),
                "pod_status": snap.get("pod_status", pod.status if pod else "Running"),
                "worker_node": pod.node if pod else "kind-worker-1",
            })

        return g

    def collect_logs(self, service_name: str) -> List[str]:
        """Queries Loki HTTP API if configured, otherwise gathers live pod stdout/stderr logs."""
        if settings.LOKI_URL:
            try:
                resp = requests.get(
                    f"{settings.LOKI_URL.rstrip('/')}/loki/api/v1/query_range",
                    params={"query": f'{{app="{service_name}"}}', "limit": 25},
                    timeout=1.5,
                )
                if resp.status_code == 200:
                    streams = resp.json().get("data", {}).get("result", [])
                    lines = [v[1] for stream in streams for v in stream.get("values", [])]
                    if lines:
                        return lines[-25:]
            except Exception as exc:
                logger.debug(f"Loki query fallback for {service_name}: {exc}")
        return k8s_controller.get_logs(service_name)

    def _extract_log_evidence(self, logs: List[str]) -> Tuple[List[str], Optional[str]]:
        relevant: List[str] = []
        matched_sig: Optional[str] = None
        for line in logs:
            for sig, pattern in LOG_SIGNATURE_PATTERNS:
                if pattern.search(line):
                    relevant.append(line)
                    if matched_sig is None:
                        matched_sig = sig
                    break
        return relevant[-10:], matched_sig

    def _classify_signature(
        self,
        anomalies: List[Dict[str, Any]],
        log_sig: Optional[str],
        service_name: str,
        telemetry: Dict[str, Any],
    ) -> Tuple[str, str]:
        types = {a["type"] for a in anomalies}
        pod_status = telemetry.get("pod_status", "Running")

        if "NODE_FAILURE" in types or log_sig == "NODE_FAILURE" or pod_status == "Unknown":
            return (
                "NODE_FAILURE",
                f"Worker node hosting '{service_name}' entered NotReady state; pods unreachable and require rescheduling.",
            )
        if "SERVICE_CRASH" in types or log_sig == "CONTAINER_CRASH_LOOP" or pod_status in {"CrashLoopBackOff", "OOMKilled"}:
            return (
                "CONTAINER_CRASH_LOOP",
                f"Container in '{service_name}' terminated abnormally ({pod_status} / exit code 137) failing readiness probes.",
            )
        if "MEMORY_LEAK" in types or log_sig == "UNBOUNDED_HEAP_MEMORY_LEAK":
            return (
                "UNBOUNDED_HEAP_MEMORY_LEAK",
                f"Monotonic heap memory growth in '{service_name}' ({telemetry.get('memory_usage', 0):.1f}%) without GC reclamation.",
            )
        if log_sig == "DATABASE_LOCK_CONTENTION" or (
            "HIGH_LATENCY" in types
            and float(telemetry.get("cpu_usage", 0)) < 75.0
            and service_name in {"auth-service", "trip-service", "ride-service"}
        ):
            return (
                "DATABASE_LOCK_CONTENTION",
                f"PostgreSQL connection pool saturation / row lock contention affecting '{service_name}' (latency {telemetry.get('latency_ms', 0):.0f}ms while CPU moderate).",
            )
        if "TRAFFIC_OVERLOAD_OR_ERROR_SURGE" in types and float(telemetry.get("latency_ms", 0)) >= 1200 and float(telemetry.get("cpu_usage", 0)) < 60:
            return (
                "NETWORK_IO_BOTTLENECK",
                f"Packet loss / network partition causing 504 timeouts and dropped spans for '{service_name}'.",
            )
        if log_sig == "TRAFFIC_SURGE_CAPACITY_BREACH" or "TRAFFIC_OVERLOAD_OR_ERROR_SURGE" in types:
            return (
                "TRAFFIC_SURGE_CAPACITY_BREACH",
                f"Ingress traffic surge exceeded single-pod queue capacity in '{service_name}', causing 429/5xx drops.",
            )
        if "CPU_SPIKE" in types or log_sig == "CPU_CORE_SATURATION":
            return (
                "CPU_CORE_SATURATION",
                f"Worker thread CPU saturation ({telemetry.get('cpu_usage', 0):.1f}%) throttling compute execution in '{service_name}'.",
            )
        if log_sig == "NETWORK_IO_BOTTLENECK" or "HIGH_LATENCY" in types:
            return (
                "NETWORK_IO_BOTTLENECK",
                f"Network partition or upstream I/O congestion degrading latency for '{service_name}'.",
            )
        return (
            "GENERIC_DEGRADATION",
            f"Multi-metric SLA deviation observed on '{service_name}'.",
        )

    def diagnose(
        self,
        alert_service: str,
        telemetry: Dict[str, Any],
        service_snapshots: Optional[Dict[str, Dict[str, Any]]] = None,
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        snapshots = dict(service_snapshots or {})
        if alert_service not in snapshots:
            snapshots[alert_service] = telemetry

        graph = self.build_dependency_graph(snapshots)
        nodes_info = k8s_controller.get_all_nodes()
        failed_nodes = {n["node_name"] for n in nodes_info if n["status"] != "Ready"}

        # Check all services in cluster graph around alert_service
        if alert_service in graph:
            downstream = set(nx.descendants(graph, alert_service))
            upstream = set(nx.ancestors(graph, alert_service))
            candidate_pool = list({alert_service} | downstream | upstream)
        else:
            candidate_pool = list(snapshots.keys()) or [alert_service]

        spans = trace_collector.get_recent_spans(trace_id=trace_id, limit=80)
        now = time.time()
        candidates: List[Dict[str, Any]] = []
        healthy_bystanders: List[str] = []

        for svc in candidate_pool:
            snap = snapshots.get(svc) or dict(graph.nodes.get(svc, {}))
            if not snap:
                continue
            eval_res = anomaly_detector.analyze(svc, snap, record=False)
            anoms = eval_res["anomalies"]
            stats = eval_res["stats"]
            logs = self.collect_logs(svc)
            rel_logs, log_sig = self._extract_log_evidence(logs)

            pod = k8s_controller.get_pod_for_service(svc)
            on_failed_node = pod is not None and pod.node in failed_nodes

            # Trace evidence: count spans where this service was marked as origin_fault vs propagated
            svc_spans = [s for s in spans if s["service_name"] == svc]
            origin_span_hits = sum(1 for s in svc_spans if s.get("attributes", {}).get("origin_fault"))
            propagated_only = bool(svc_spans) and all(
                s.get("attributes", {}).get("propagated") for s in svc_spans if s["status_code"] >= 500
            )

            # Check if svc depends on another candidate that is anomalous (propagation filtering!)
            callees = list(graph.successors(svc)) if svc in graph else []
            anomalous_callees = [
                c for c in callees
                if (snapshots.get(c, {}).get("error_rate", 0) >= 5.0
                    or snapshots.get(c, {}).get("latency_ms", 0) >= 500.0
                    or snapshots.get(c, {}).get("cpu_usage", 0) >= 80.0
                    or snapshots.get(c, {}).get("memory_usage", 0) >= 80.0
                    or snapshots.get(c, {}).get("pod_status") in {"CrashLoopBackOff", "OOMKilled", "Unknown"})
            ]

            has_intrinsic_resource_fault = (
                float(snap.get("cpu_usage", 0)) >= 80.0
                or float(snap.get("memory_usage", 0)) >= 80.0
                or snap.get("pod_status") in {"CrashLoopBackOff", "OOMKilled", "Error", "Unknown"}
                or bool(rel_logs)
                or origin_span_hits > 0
                or on_failed_node
            )

            if not stats["is_anomalous"] and not rel_logs and not on_failed_node:
                healthy_bystanders.append(svc)
                continue

            # Compute normalized causal evidence score in [0, 1]
            norm_z = min(1.0, stats["max_z_score"] / 6.0)
            onset_dt = (now - stats["first_anomaly_ts"]) if stats["first_anomaly_ts"] else 0.0
            temporal_score = 1.0 - math.exp(-0.35 * max(0.0, onset_dt)) if onset_dt > 0 else 0.5
            evidence_score = min(1.0, (0.45 if rel_logs else 0.0) + (0.35 if origin_span_hits > 0 else 0.0) + (0.4 if on_failed_node else 0.2 if anoms else 0.0))

            # Causal origination penalty if svc is merely propagating an error from a failing callee
            if anomalous_callees and not has_intrinsic_resource_fault:
                origination_factor = 0.1
            elif anomalous_callees and propagated_only:
                origination_factor = 0.2
            elif not anomalous_callees or has_intrinsic_resource_fault:
                origination_factor = 1.0
            else:
                origination_factor = 0.65

            raw_score = (
                0.35 * norm_z
                + 0.15 * temporal_score
                + 0.30 * evidence_score
                + 0.20 * origination_factor
            )
            # Small tie-breaker favoring alert_service if intrinsic fault present
            if svc == alert_service and has_intrinsic_resource_fault:
                raw_score = min(1.0, raw_score + 0.05)

            sig, cause_desc = self._classify_signature(anoms, log_sig, svc, snap)
            candidates.append({
                "service_name": svc,
                "causal_score": round(raw_score, 3),
                "error_signature": sig,
                "primary_cause": cause_desc,
                "is_propagated_symptom": bool(anomalous_callees and not has_intrinsic_resource_fault),
                "anomalous_dependencies": anomalous_callees,
                "z_scores": stats["z_scores"],
                "max_z_score": stats["max_z_score"],
                "multivariate_score": stats["multivariate_score"],
                "relevant_logs": rel_logs,
                "worker_node": pod.node if pod else "unknown",
                "on_failed_node": on_failed_node,
                "telemetry": snap,
            })

        candidates.sort(key=lambda c: c["causal_score"], reverse=True)

        if not candidates:
            # Fallback single-service evaluation
            eval_res = anomaly_detector.analyze(alert_service, telemetry, record=False)
            logs = self.collect_logs(alert_service)
            rel_logs, log_sig = self._extract_log_evidence(logs)
            sig, cause_desc = self._classify_signature(eval_res["anomalies"], log_sig, alert_service, telemetry)
            top = {
                "service_name": alert_service,
                "causal_score": 0.78,
                "error_signature": sig,
                "primary_cause": cause_desc,
                "is_propagated_symptom": False,
                "anomalous_dependencies": [],
                "z_scores": eval_res["stats"]["z_scores"],
                "max_z_score": eval_res["stats"]["max_z_score"],
                "multivariate_score": eval_res["stats"]["multivariate_score"],
                "relevant_logs": rel_logs,
                "worker_node": (k8s_controller.get_pod_for_service(alert_service).node if k8s_controller.get_pod_for_service(alert_service) else "unknown"),
                "on_failed_node": False,
                "telemetry": telemetry,
            }
            candidates = [top]
        else:
            top = candidates[0]

        root_svc = top["service_name"]
        affected_services = [
            c["service_name"] for c in candidates[1:] if c["service_name"] != root_svc
        ]
        # Any upstream callers in graph that have edges toward root_svc are also impacted
        if root_svc in graph:
            for caller in nx.ancestors(graph, root_svc):
                if caller not in affected_services and caller != root_svc:
                    affected_services.append(caller)

        # Remove healthy bystanders that are actually upstream impacted if they had errors
        healthy_bystanders = [h for h in healthy_bystanders if h not in affected_services and h != root_svc]

        relevant_traces = [
            s for s in spans if s["service_name"] == root_svc or s.get("target_service") == root_svc
        ][-12:]

        explanation = (
            f"Causal graph analysis ranked '{root_svc}' highest (score={top['causal_score']:.3f}, "
            f"z_max=+{top['max_z_score']:.2f}σ). Evidence grounded in {len(top['relevant_logs'])} matching log event(s), "
            f"{len(relevant_traces)} correlated trace span(s), and topology isolation"
            + (f" on failed node '{top['worker_node']}'" if top.get("on_failed_node") else "")
            + (
                f". Propagated impact isolated on upstream/dependent service(s): {', '.join(affected_services)}."
                if affected_services
                else "."
            )
        )

        # Build serializable dependency graph payload for UI Root Cause Explorer
        graph_nodes = []
        for n in graph.nodes:
            attrs = graph.nodes[n]
            role = (
                "ROOT_CAUSE"
                if n == root_svc
                else ("AFFECTED_PROPAGATION" if n in affected_services else "HEALTHY")
            )
            graph_nodes.append({
                "id": n,
                "role": role,
                "worker_node": attrs.get("worker_node", "kind-worker-1"),
                "pod_status": attrs.get("pod_status", "Running"),
                "cpu_usage": round(float(attrs.get("cpu_usage", 18.0)), 1),
                "memory_usage": round(float(attrs.get("memory_usage", 28.0)), 1),
                "latency_ms": round(float(attrs.get("latency_ms", 42.0)), 1),
                "error_rate": round(float(attrs.get("error_rate", 0.0)), 1),
            })

        graph_edges = [
            {
                "source": u,
                "target": v,
                "source_type": d.get("source", "static_topology"),
                "call_count": d.get("call_count", 0),
                "error_rate": d.get("error_rate", 0.0),
                "avg_latency_ms": d.get("avg_latency_ms", 25.0),
            }
            for u, v, d in graph.edges(data=True)
        ]

        return {
            "service_name": root_svc,
            "root_cause_service": root_svc,
            "alert_service": alert_service,
            "error_signature": top["error_signature"],
            "primary_cause": top["primary_cause"],
            "confidence": min(0.99, max(0.55, round(top["causal_score"] + 0.15, 2))),
            "causal_score": top["causal_score"],
            "supporting_telemetry": {
                "z_scores": top["z_scores"],
                "max_z_score": top["max_z_score"],
                "multivariate_score": top["multivariate_score"],
                "metrics": top["telemetry"],
            },
            "relevant_logs": top["relevant_logs"],
            "relevant_traces": relevant_traces,
            "candidates": candidates,
            "affected_services": affected_services,
            "healthy_bystanders": healthy_bystanders,
            "failed_nodes": sorted(failed_nodes),
            "dependency_graph": {"nodes": graph_nodes, "edges": graph_edges},
            "explanation": explanation,
            "chain_of_thought": [
                f"1. Collected Prometheus telemetry, {len(top['relevant_logs'])} anomalous container/Loki logs, and {len(relevant_traces)} OTel trace spans.",
                f"2. Evaluated {len(candidate_pool)} services in dependency subgraph; separated intrinsic failures from propagated 5xx errors.",
                f"3. Ranked '{root_svc}' #1 (causal_score={top['causal_score']:.3f}) with signature {top['error_signature']}.",
            ],
        }


causal_rca_engine = CausalRCAEngine()
