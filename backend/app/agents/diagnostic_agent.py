import logging
import time
from datetime import datetime, timezone

from app.agents.state import HealOpsState, record_agent_telemetry
from app.memory.incident_memory import incident_memory_service
from app.rca.causal_engine import causal_rca_engine

logger = logging.getLogger("agents.diagnostic")


def run_diagnostic_agent(state: HealOpsState) -> HealOpsState:
    """
    DiagnosticAgent (Canonical Agent 2 of 6):
    Performs multi-signal evidence collection (Prometheus metrics, container/Loki logs,
    OpenTelemetry trace spans, node state) + causal dependency graph traversal +
    historical incident similarity lookup.
    """
    t0 = time.perf_counter()
    service_name = state.get("service_name", "unknown-service")
    telemetry = state.get("telemetry", {})
    cluster_snapshots = state.get("cluster_snapshots", {})
    trace_id = state.get("trace_id")
    incident_id = state.get("incident_id")

    diagnosis = causal_rca_engine.diagnose(
        alert_service=service_name,
        telemetry=telemetry,
        service_snapshots=cluster_snapshots,
        trace_id=trace_id,
    )

    root_svc = diagnosis["service_name"]
    sig = diagnosis["error_signature"]
    primary_cause = diagnosis["primary_cause"]

    similar_incidents = incident_memory_service.retrieve_similar_incidents(
        service_name=root_svc,
        error_signature=sig,
        root_cause=primary_cause,
        telemetry=telemetry,
        top_k=3,
    )

    reasoning = (
        f"{diagnosis['explanation']} "
        f"Retrieved {len(similar_incidents)} similar historical incident(s) from IncidentMemory."
    )

    metrics = record_agent_telemetry(
        incident_id=incident_id,
        agent_name="DiagnosticAgent",
        start_ts=t0,
        prompt_text=f"{service_name} {telemetry} logs={len(diagnosis.get('relevant_logs', []))}",
        output_text=reasoning,
    )

    step_record = {
        "agent_name": "DiagnosticAgent",
        "action": "CAUSAL_ROOT_CAUSE_ANALYSIS",
        "reasoning": reasoning,
        "result": f"Root Cause: {root_svc} [{sig}] (conf={diagnosis['confidence']:.2f})",
        "latency_ms": metrics["latency_ms"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    history = list(state.get("step_history", []))
    history.append(step_record)

    state["root_cause"] = diagnosis
    state["similar_incidents"] = similar_incidents
    state["step_history"] = history
    state["status"] = "RCA_COMPLETED"
    logger.info(f"[DiagnosticAgent] {service_name} -> root={root_svc} sig={sig}")
    return state
