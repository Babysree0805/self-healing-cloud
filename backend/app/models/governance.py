import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, Integer, DateTime, Text, Boolean
from app.core.database import Base


class RecoveryProposalRecord(Base):
    __tablename__ = "recovery_proposals"

    proposal_id = Column(String, primary_key=True, default=lambda: f"PROP-{uuid.uuid4().hex[:8].upper()}")
    incident_id = Column(String, index=True, nullable=False)
    service_name = Column(String, index=True, nullable=False)
    identified_problem = Column(Text, nullable=False)
    supporting_evidence_json = Column(Text, nullable=False)
    proposed_action = Column(String, nullable=False)
    k8s_command = Column(Text, nullable=False)
    target_resource = Column(String, nullable=False)
    expected_impact = Column(Text, nullable=False)
    risk_level = Column(String, default="LOW")  # LOW, MEDIUM, HIGH, CRITICAL
    blast_radius = Column(Integer, default=1)
    affected_dependents_json = Column(Text, default="[]")
    expected_outcome = Column(Text, nullable=False)
    rollback_strategy = Column(Text, nullable=False)
    confidence_score = Column(Float, default=0.9)
    policy_status = Column(String, default="ALLOWED")  # ALLOWED, NEEDS_APPROVAL, BLOCKED
    policy_reasons_json = Column(Text, default="[]")
    dry_run_passed = Column(Boolean, default=True)
    dry_run_output = Column(Text, nullable=True)
    execution_mode = Column(String, default="AUTONOMOUS")
    approval_status = Column(String, default="PENDING")  # AUTO_APPROVED, PENDING, APPROVED, REJECTED, OBSERVE_ONLY, BLOCKED
    approved_by = Column(String, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    execution_status = Column(String, default="PENDING")  # PENDING, EXECUTED, VALIDATED, ROLLED_BACK, FAILED, ESCALATED
    rollback_executed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class AuditLogRecord(Base):
    __tablename__ = "audit_logs"

    audit_id = Column(String, primary_key=True, default=lambda: f"AUD-{uuid.uuid4().hex[:8].upper()}")
    incident_id = Column(String, index=True, nullable=True)
    actor = Column(String, nullable=False)  # username or agent name
    actor_role = Column(String, default="system")
    event_type = Column(String, index=True, nullable=False)  # POLICY_CHECK, DRY_RUN, WRITE_AHEAD_INTENT, APPROVAL, EXECUTION, ROLLBACK, ESCALATION, MODE_CHANGE, AUTH
    target_resource = Column(String, nullable=True)
    action = Column(String, nullable=False)
    decision = Column(String, nullable=False)  # ALLOWED, DENIED, PENDING, SUCCESS, FAILED
    details_json = Column(Text, default="{}")
    previous_hash = Column(String, nullable=False)
    record_hash = Column(String, nullable=False, index=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class IncidentMemoryRecord(Base):
    __tablename__ = "incident_memories"

    memory_id = Column(String, primary_key=True, default=lambda: f"MEM-{uuid.uuid4().hex[:8].upper()}")
    incident_id = Column(String, index=True, nullable=False)
    service_name = Column(String, index=True, nullable=False)
    error_signature = Column(String, index=True, nullable=False)
    root_cause = Column(Text, nullable=False)
    telemetry_snapshot_json = Column(Text, nullable=False)
    evidence_summary = Column(Text, nullable=False)
    remediation_action = Column(String, nullable=False)
    outcome = Column(String, nullable=False)  # RESOLVED, ROLLED_BACK, FAILED, ESCALATED
    mttr_seconds = Column(Float, default=0.0)
    operator_decision = Column(String, default="AUTO")
    failed_attempts_json = Column(Text, default="[]")
    embedding_vector_json = Column(Text, default="[]")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class LLMInvocationRecord(Base):
    __tablename__ = "llm_invocations"

    invocation_id = Column(String, primary_key=True, default=lambda: f"LLM-{uuid.uuid4().hex[:8].upper()}")
    incident_id = Column(String, index=True, nullable=True)
    agent_name = Column(String, index=True, nullable=False)
    model_name = Column(String, nullable=False)
    provider = Column(String, default="deterministic")
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    latency_ms = Column(Float, default=0.0)
    estimated_cost_usd = Column(Float, default=0.0)
    success = Column(Boolean, default=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class NodeStateRecord(Base):
    __tablename__ = "node_states"

    node_name = Column(String, primary_key=True)
    role = Column(String, default="worker")  # control-plane, worker
    status = Column(String, default="Ready")  # Ready, NotReady, Cordoned
    cpu_capacity_cores = Column(Float, default=4.0)
    cpu_usage_pct = Column(Float, default=18.0)
    memory_capacity_gb = Column(Float, default=16.0)
    memory_usage_pct = Column(Float, default=28.0)
    pod_count = Column(Integer, default=0)
    zone = Column(String, default="az-1")
    last_heartbeat = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class WorkflowCheckpointRecord(Base):
    __tablename__ = "workflow_checkpoints"

    incident_id = Column(String, primary_key=True)
    current_node = Column(String, nullable=False)
    workflow_status = Column(String, nullable=False)
    retry_count = Column(Integer, default=0)
    state_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_by = Column(String, default="system")
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
