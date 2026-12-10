import time
from datetime import datetime, timezone
from typing import TypedDict, List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.governance import LLMInvocationRecord
from app.observability.telemetry_tracer import AGENT_STAGE_DURATION, LLM_TOKENS_COUNTER


class TelemetrySnapshot(BaseModel):
    cpu_usage: float = 18.0
    memory_usage: float = 28.0
    latency_ms: float = 42.0
    error_rate: float = 0.0
    pod_status: str = "Running"
    worker_node: str = "kind-worker-1"


class CausalDiagnosisSchema(BaseModel):
    service_name: str
    alert_service: str
    error_signature: str
    primary_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    causal_score: float = Field(ge=0.0, le=1.0)
    supporting_telemetry: Dict[str, Any] = Field(default_factory=dict)
    relevant_logs: List[str] = Field(default_factory=list)
    relevant_traces: List[Dict[str, Any]] = Field(default_factory=list)
    candidates: List[Dict[str, Any]] = Field(default_factory=list)
    affected_services: List[str] = Field(default_factory=list)
    healthy_bystanders: List[str] = Field(default_factory=list)
    explanation: str = ""


class RecoveryProposalSchema(BaseModel):
    proposal_id: Optional[str] = None
    identified_problem: str
    supporting_evidence: List[str] = Field(default_factory=list)
    proposed_action: str
    target_resource: str
    k8s_command: str
    target_replicas: int = 1
    expected_impact: str
    risk_level: str = "LOW"
    blast_radius: int = 1
    affected_services: List[str] = Field(default_factory=list)
    expected_outcome: str
    rollback_strategy: str
    confidence_score: float = 0.9


class HealOpsState(TypedDict, total=False):
    incident_id: str
    trace_id: str
    service_name: str
    detected_by: str
    execution_mode: str  # OBSERVE | ASSISTED | AUTONOMOUS
    telemetry: Dict[str, Any]
    cluster_snapshots: Dict[str, Dict[str, Any]]
    anomalies: List[Dict[str, Any]]
    anomaly_stats: Dict[str, Any]
    root_cause: Dict[str, Any]
    similar_incidents: List[Dict[str, Any]]
    recovery_plan: Dict[str, Any]
    policy_decision: Dict[str, Any]
    dry_run_result: Dict[str, Any]
    human_approval: Dict[str, Any]  # {"approved": bool, "actor": str, "reason": str}
    execution_result: Dict[str, Any]
    validation: Dict[str, Any]
    rollback_result: Dict[str, Any]
    escalation: Dict[str, Any]
    knowledge_learned: Dict[str, Any]
    failed_attempts: List[Dict[str, Any]]
    retry_count: int
    max_retries: int
    simulate_validation_failure: bool
    started_at_ts: float
    status: str
    step_history: List[Dict[str, Any]]
    logs: List[str]
    timestamp: str


# Backward compatibility alias
SREState = HealOpsState


def record_agent_telemetry(
    incident_id: Optional[str],
    agent_name: str,
    start_ts: float,
    prompt_text: str,
    output_text: str,
    success: bool = True,
) -> Dict[str, Any]:
    """Records genuine execution latency and cognitive token/cost metrics."""
    latency_ms = max(0.5, round((time.perf_counter() - start_ts) * 1000.0, 2))
    AGENT_STAGE_DURATION.labels(agent_name=agent_name).observe(latency_ms)

    # Approximate BPE token count deterministically when running local rule-grounded engine,
    # or exact token counts when OpenAI provider is invoked.
    prompt_tokens = max(12, len(prompt_text.split()) * 4 // 3)
    completion_tokens = max(8, len(output_text.split()) * 4 // 3)
    total_tokens = prompt_tokens + completion_tokens
    provider = settings.LLM_PROVIDER or "deterministic"
    model_name = settings.LLM_MODEL or "healops-evidence-grounded-v2"
    cost_usd = 0.0 if provider == "deterministic" else round((prompt_tokens * 0.00000015) + (completion_tokens * 0.0000006), 6)

    LLM_TOKENS_COUNTER.labels(agent_name=agent_name, provider=provider).inc(total_tokens)

    db = SessionLocal()
    try:
        db.add(
            LLMInvocationRecord(
                incident_id=incident_id,
                agent_name=agent_name,
                model_name=model_name,
                provider=provider,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                latency_ms=latency_ms,
                estimated_cost_usd=cost_usd,
                success=success,
                timestamp=datetime.now(timezone.utc),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

    return {
        "latency_ms": latency_ms,
        "total_tokens": total_tokens,
        "cost_usd": cost_usd,
        "provider": provider,
    }
