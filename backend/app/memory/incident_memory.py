import json
import logging
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.governance import IncidentMemoryRecord

logger = logging.getLogger("memory.incident_memory")

EMBEDDING_DIM = 48  # 40 hashed text n-gram dims + 8 telemetry dims


def _compute_hybrid_embedding(
    service_name: str,
    error_signature: str,
    root_cause: str,
    telemetry: Optional[Dict[str, Any]] = None,
) -> List[float]:
    """
    Computes a normalized deterministic dense semantic + telemetry vector.
    Compatible with pgvector cosine similarity in PostgreSQL or in-memory cosine similarity in SQLite.
    """
    vec = [0.0] * EMBEDDING_DIM
    text = f"{service_name} {error_signature} {root_cause}".lower()
    tokens = re.findall(r"[a-z0-9_]+", text)
    for tok in tokens:
        idx = hash(tok) % 40
        vec[idx] += 1.0
    # Add character bigrams for fuzzy signature matching
    for i in range(max(0, len(error_signature) - 2)):
        gram = error_signature[i : i + 3].lower()
        idx = hash(gram) % 40
        vec[idx] += 0.5

    t = telemetry or {}
    vec[40] = min(1.0, float(t.get("cpu_usage", 0.0)) / 100.0)
    vec[41] = min(1.0, float(t.get("memory_usage", 0.0)) / 100.0)
    vec[42] = min(1.0, float(t.get("latency_ms", 0.0)) / 5000.0)
    vec[43] = min(1.0, float(t.get("error_rate", 0.0)) / 100.0)
    pod_status = str(t.get("pod_status", "Running"))
    vec[44] = 1.0 if pod_status in {"CrashLoopBackOff", "OOMKilled"} else 0.0
    vec[45] = 1.0 if pod_status == "Unknown" else 0.0
    vec[46] = 1.0 if "lock" in text or "database" in text else 0.0
    vec[47] = 1.0 if "leak" in text or "memory" in text else 0.0

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 5) for v in vec]
    return vec


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(0.0, min(1.0, round(dot, 4)))


class IncidentMemoryService:
    """
    Persistent historical incident memory & semantic similarity retriever.
    Retrieves prior diagnoses, successful/failed remediation outcomes, and human operator
    decisions to support planning — never authorizes dangerous operations directly.
    """

    def store_incident_memory(
        self,
        incident_id: str,
        service_name: str,
        error_signature: str,
        root_cause: str,
        telemetry: Dict[str, Any],
        evidence_summary: str,
        remediation_action: str,
        outcome: str,
        mttr_seconds: float,
        operator_decision: str = "AUTO",
        failed_attempts: Optional[List[Dict[str, Any]]] = None,
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        close_db = False
        if db is None:
            db = SessionLocal()
            close_db = True
        try:
            embedding = _compute_hybrid_embedding(service_name, error_signature, root_cause, telemetry)
            rec = IncidentMemoryRecord(
                incident_id=incident_id,
                service_name=service_name,
                error_signature=error_signature,
                root_cause=root_cause,
                telemetry_snapshot_json=json.dumps(telemetry, default=str),
                evidence_summary=evidence_summary,
                remediation_action=remediation_action,
                outcome=outcome,
                mttr_seconds=round(float(mttr_seconds), 2),
                operator_decision=operator_decision,
                failed_attempts_json=json.dumps(failed_attempts or [], default=str),
                embedding_vector_json=json.dumps(embedding),
                created_at=datetime.now(timezone.utc),
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            return {
                "memory_id": rec.memory_id,
                "incident_id": rec.incident_id,
                "outcome": rec.outcome,
            }
        except Exception as exc:
            logger.error(f"Error storing incident memory: {exc}")
            db.rollback()
            return {}
        finally:
            if close_db:
                db.close()

    def retrieve_similar_incidents(
        self,
        service_name: str,
        error_signature: str,
        root_cause: str = "",
        telemetry: Optional[Dict[str, Any]] = None,
        top_k: int = 3,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        close_db = False
        if db is None:
            db = SessionLocal()
            close_db = True
        try:
            query_vec = _compute_hybrid_embedding(service_name, error_signature, root_cause, telemetry)
            rows = db.query(IncidentMemoryRecord).all()
            scored: List[Dict[str, Any]] = []
            for r in rows:
                try:
                    vec = json.loads(r.embedding_vector_json or "[]")
                except Exception:
                    vec = []
                if not vec:
                    vec = _compute_hybrid_embedding(
                        r.service_name,
                        r.error_signature,
                        r.root_cause,
                        json.loads(r.telemetry_snapshot_json or "{}"),
                    )
                sim = _cosine_similarity(query_vec, vec)
                # Exact signature + service boost
                if r.error_signature == error_signature:
                    sim = min(1.0, sim + 0.15)
                if r.service_name == service_name:
                    sim = min(1.0, sim + 0.08)

                scored.append({
                    "memory_id": r.memory_id,
                    "incident_id": r.incident_id,
                    "service_name": r.service_name,
                    "error_signature": r.error_signature,
                    "root_cause": r.root_cause,
                    "evidence_summary": r.evidence_summary,
                    "remediation_action": r.remediation_action,
                    "outcome": r.outcome,
                    "mttr_seconds": r.mttr_seconds,
                    "operator_decision": r.operator_decision,
                    "failed_attempts": json.loads(r.failed_attempts_json or "[]"),
                    "similarity_score": round(sim, 3),
                    "can_auto_authorize": False,  # Safety invariant: memory never bypasses PolicyGuard
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                })
            scored.sort(key=lambda x: x["similarity_score"], reverse=True)
            return scored[:top_k]
        finally:
            if close_db:
                db.close()

    def list_memories(self, limit: int = 50, db: Optional[Session] = None) -> List[Dict[str, Any]]:
        close_db = False
        if db is None:
            db = SessionLocal()
            close_db = True
        try:
            rows = db.query(IncidentMemoryRecord).order_by(IncidentMemoryRecord.created_at.desc()).limit(limit).all()
            return [
                {
                    "memory_id": r.memory_id,
                    "incident_id": r.incident_id,
                    "service_name": r.service_name,
                    "error_signature": r.error_signature,
                    "root_cause": r.root_cause,
                    "evidence_summary": r.evidence_summary,
                    "remediation_action": r.remediation_action,
                    "outcome": r.outcome,
                    "mttr_seconds": r.mttr_seconds,
                    "operator_decision": r.operator_decision,
                    "telemetry_snapshot": json.loads(r.telemetry_snapshot_json or "{}"),
                    "failed_attempts": json.loads(r.failed_attempts_json or "[]"),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
        finally:
            if close_db:
                db.close()


incident_memory_service = IncidentMemoryService()
