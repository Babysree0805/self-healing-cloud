import time
import uuid
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

from prometheus_client import Counter, Gauge, Histogram

logger = logging.getLogger("observability.otel")

# Prometheus Metrics for HealOps 2.0
OTEL_SPAN_DURATION = Histogram(
    "healops_span_duration_ms",
    "Distributed trace span duration in milliseconds",
    ["service_name", "operation", "status"],
)
AGENT_STAGE_DURATION = Histogram(
    "healops_agent_execution_ms",
    "Execution duration per HealOps agent stage in milliseconds",
    ["agent_name"],
)
POLICY_DECISIONS_COUNTER = Counter(
    "healops_policy_decisions_total",
    "Total PolicyGuard decisions by outcome",
    ["decision", "execution_mode"],
)
LLM_TOKENS_COUNTER = Counter(
    "healops_llm_tokens_total",
    "Total cognitive tokens consumed",
    ["agent_name", "provider"],
)
NODE_READY_GAUGE = Gauge(
    "healops_cluster_nodes_ready",
    "Number of Ready Kubernetes worker nodes",
)


class SpanRecord:
    """W3C OpenTelemetry-compatible span representation."""

    def __init__(
        self,
        trace_id: str,
        span_id: str,
        parent_span_id: Optional[str],
        service_name: str,
        target_service: Optional[str],
        operation: str,
        start_time: float,
        end_time: float,
        status_code: int = 200,
        error: Optional[str] = None,
        attributes: Optional[Dict[str, Any]] = None,
    ):
        self.trace_id = trace_id
        self.span_id = span_id
        self.parent_span_id = parent_span_id
        self.service_name = service_name
        self.target_service = target_service
        self.operation = operation
        self.start_time = start_time
        self.end_time = end_time
        self.duration_ms = round((end_time - start_time) * 1000.0, 2)
        self.status_code = status_code
        self.error = error
        self.attributes = attributes or {}
        self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "service_name": self.service_name,
            "target_service": self.target_service,
            "operation": self.operation,
            "duration_ms": self.duration_ms,
            "status_code": self.status_code,
            "error": self.error,
            "attributes": self.attributes,
            "timestamp": self.timestamp,
        }


class DistributedTraceCollector:
    """
    Collects, correlates, and queries OpenTelemetry-style spans across all microservices
    and LangGraph agent transitions. Builds live call edges for causal RCA.
    """

    def __init__(self, max_spans: int = 2000):
        self._spans: Deque[SpanRecord] = deque(maxlen=max_spans)

    def record_span(
        self,
        service_name: str,
        operation: str,
        duration_ms: float = 15.0,
        status_code: int = 200,
        error: Optional[str] = None,
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        target_service: Optional[str] = None,
        attributes: Optional[Dict[str, Any]] = None,
    ) -> SpanRecord:
        now = time.time()
        start = now - (max(duration_ms, 0.1) / 1000.0)
        span = SpanRecord(
            trace_id=trace_id or uuid.uuid4().hex,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=parent_span_id,
            service_name=service_name,
            target_service=target_service,
            operation=operation,
            start_time=start,
            end_time=now,
            status_code=status_code,
            error=error,
            attributes=attributes,
        )
        self._spans.append(span)
        OTEL_SPAN_DURATION.labels(
            service_name=service_name,
            operation=operation,
            status="ERROR" if status_code >= 500 or error else "OK",
        ).observe(span.duration_ms)
        return span

    def emit_request_chain(
        self,
        trace_id: str,
        path_services: List[str],
        failing_service: Optional[str] = None,
        failure_code: int = 500,
        failure_reason: Optional[str] = None,
        base_latency_ms: float = 25.0,
    ) -> List[Dict[str, Any]]:
        """
        Records a correlated multi-hop distributed trace chain across microservices,
        propagating failure status upstream when a downstream dependency fails.
        """
        recorded: List[Dict[str, Any]] = []
        parent_id: Optional[str] = None
        failed_downstream = False

        # Walk backwards from leaf or sequentially; calculate status propagation accurately
        failing_idx = path_services.index(failing_service) if failing_service in path_services else -1

        for idx, svc in enumerate(path_services):
            next_svc = path_services[idx + 1] if idx + 1 < len(path_services) else None
            is_origin = idx == failing_idx
            is_upstream_caller = failing_idx != -1 and idx < failing_idx

            if is_origin:
                status = failure_code
                err = failure_reason or f"Origin fault in {svc}"
                dur = max(base_latency_ms * 12, 850.0)
            elif is_upstream_caller:
                # Upstream caller propagates downstream error with slightly lower or equal timeout
                status = 502 if failure_code >= 500 else failure_code
                err = f"Upstream dependency {failing_service} failed ({failure_code})"
                dur = max(base_latency_ms * 13, 900.0)
                failed_downstream = True
            else:
                status = 200
                err = None
                dur = base_latency_ms + (idx * 5.0)

            span = self.record_span(
                service_name=svc,
                target_service=next_svc,
                operation=f"HTTP CALL {svc}" + (f" -> {next_svc}" if next_svc else ""),
                duration_ms=dur,
                status_code=status,
                error=err,
                trace_id=trace_id,
                parent_span_id=parent_id,
                attributes={
                    "propagated": is_upstream_caller and failed_downstream,
                    "origin_fault": is_origin,
                },
            )
            parent_id = span.span_id
            recorded.append(span.to_dict())

        return recorded

    def get_recent_spans(
        self,
        service_name: Optional[str] = None,
        trace_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        spans = list(self._spans)
        if trace_id:
            spans = [s for s in spans if s.trace_id == trace_id]
        if service_name:
            spans = [s for s in spans if s.service_name == service_name or s.target_service == service_name]
        return [s.to_dict() for s in spans[-limit:]]

    def get_observed_edges(self) -> List[Dict[str, Any]]:
        """Derives runtime microservice edges with call counts and error rates from collected spans."""
        edge_stats: Dict[tuple, Dict[str, Any]] = {}
        for sp in self._spans:
            if not sp.target_service:
                continue
            key = (sp.service_name, sp.target_service)
            if key not in edge_stats:
                edge_stats[key] = {
                    "source": sp.service_name,
                    "target": sp.target_service,
                    "call_count": 0,
                    "error_count": 0,
                    "avg_latency_ms": 0.0,
                    "_lat_sum": 0.0,
                }
            st = edge_stats[key]
            st["call_count"] += 1
            st["_lat_sum"] += sp.duration_ms
            if sp.status_code >= 500 or sp.error:
                st["error_count"] += 1

        results = []
        for st in edge_stats.values():
            calls = st["call_count"]
            results.append({
                "source": st["source"],
                "target": st["target"],
                "call_count": calls,
                "error_count": st["error_count"],
                "error_rate": round((st["error_count"] / calls) * 100.0, 2) if calls else 0.0,
                "avg_latency_ms": round(st["_lat_sum"] / calls, 2) if calls else 0.0,
            })
        return results

    def clear(self) -> None:
        self._spans.clear()


trace_collector = DistributedTraceCollector()
