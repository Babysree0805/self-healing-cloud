import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, DateTime, Text, Integer
from app.core.database import Base


class Incident(Base):
    __tablename__ = "incidents"

    incident_id = Column(String, primary_key=True, default=lambda: f"INC-{uuid.uuid4().hex[:6].upper()}")
    service_name = Column(String, index=True, nullable=False)
    error_type = Column(String, nullable=False)
    severity = Column(String, default="HIGH")  # LOW, MEDIUM, HIGH, CRITICAL
    detected_by = Column(String, default="ObserverAgent")
    root_cause = Column(Text, nullable=True)
    root_cause_service = Column(String, nullable=True)
    confidence_score = Column(Float, default=0.0)
    recovery_action = Column(Text, nullable=True)
    status = Column(
        String, default="DETECTED"
    )  # DETECTED, ANALYZING, AWAITING_APPROVAL, RECOVERING, VALIDATING, RESOLVED, ROLLED_BACK, ESCALATED, FAILED
    execution_mode = Column(String, default="AUTONOMOUS")  # OBSERVE, ASSISTED, AUTONOMOUS
    risk_level = Column(String, default="LOW")  # LOW, MEDIUM, HIGH, CRITICAL
    blast_radius = Column(Integer, default=1)
    approval_status = Column(String, default="AUTO_APPROVED")  # AUTO_APPROVED, PENDING, APPROVED, REJECTED, NOT_REQUIRED
    approved_by = Column(String, nullable=True)
    rollback_status = Column(String, default="NONE")  # NONE, TRIGGERED, COMPLETED, FAILED
    escalated_reason = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)
    trace_id = Column(String, nullable=True)
    evidence_json = Column(Text, nullable=True)
    affected_services_json = Column(Text, nullable=True)
    mttr_seconds = Column(Float, default=0.0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))
