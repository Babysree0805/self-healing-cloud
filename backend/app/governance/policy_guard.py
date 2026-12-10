import hashlib
import json
import logging
import os
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import networkx as nx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.governance import AuditLogRecord, SystemSetting
from app.observability.telemetry_tracer import POLICY_DECISIONS_COUNTER

logger = logging.getLogger("governance.policy_guard")

PROTECTED_NAMESPACES = {"kube-system", "kube-public", "kube-node-lease", "monitoring"}
FORBIDDEN_ACTIONS = {"DELETE_NAMESPACE", "DELETE_DEPLOYMENT", "PURGE_PVC", "EXEC_ARBITRARY_SHELL"}
AUTONOMOUS_ALLOWLIST = {"RESTART_POD", "SCALE_REPLICAS", "FLUSH_NETWORK_POLICY", "RESET_DB_POOL"}
CRITICAL_TIER_SERVICES = {"auth-service", "api-gateway", "trip-service"}


def get_execution_mode(db: Optional[Session] = None) -> str:
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
    try:
        row = db.query(SystemSetting).filter(SystemSetting.key == "execution_mode").first()
        if row and row.value in {"OBSERVE", "ASSISTED", "AUTONOMOUS"}:
            return row.value
    except Exception:
        pass
    finally:
        if close_db:
            db.close()
    mode = settings.EXECUTION_MODE.upper()
    return mode if mode in {"OBSERVE", "ASSISTED", "AUTONOMOUS"} else "AUTONOMOUS"


def set_execution_mode(mode: str, actor: str, db: Optional[Session] = None) -> str:
    mode_u = mode.upper()
    if mode_u not in {"OBSERVE", "ASSISTED", "AUTONOMOUS"}:
        raise ValueError(f"Invalid execution mode '{mode}'. Must be OBSERVE, ASSISTED, or AUTONOMOUS.")
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
    try:
        row = db.query(SystemSetting).filter(SystemSetting.key == "execution_mode").first()
        if row:
            row.value = mode_u
            row.updated_by = actor
            row.updated_at = datetime.now(timezone.utc)
        else:
            db.add(SystemSetting(key="execution_mode", value=mode_u, updated_by=actor))
        db.commit()
    finally:
        if close_db:
            db.close()

    record_audit_event(
        incident_id=None,
        actor=actor,
        actor_role="operator",
        event_type="MODE_CHANGE",
        target_resource="cluster/execution_mode",
        action=f"SET_MODE_{mode_u}",
        decision="ALLOWED",
        details={"new_mode": mode_u},
    )
    return mode_u


def record_audit_event(
    incident_id: Optional[str],
    actor: str,
    actor_role: str,
    event_type: str,
    target_resource: Optional[str],
    action: str,
    decision: str,
    details: Optional[Dict[str, Any]] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """Appends a SHA-256 hash-chained immutable audit entry."""
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
    try:
        last = db.query(AuditLogRecord).order_by(AuditLogRecord.timestamp.desc()).first()
        prev_hash = last.record_hash if last else "GENESIS_0000000000000000"
        ts = datetime.now(timezone.utc)
        details_str = json.dumps(details or {}, sort_keys=True, default=str)
        canonical = f"{prev_hash}|{ts.isoformat()}|{incident_id}|{actor}|{event_type}|{target_resource}|{action}|{decision}|{details_str}"
        rec_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        entry = AuditLogRecord(
            incident_id=incident_id,
            actor=actor,
            actor_role=actor_role,
            event_type=event_type,
            target_resource=target_resource,
            action=action,
            decision=decision,
            details_json=details_str,
            previous_hash=prev_hash,
            record_hash=rec_hash,
            timestamp=ts,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return {
            "audit_id": entry.audit_id,
            "record_hash": entry.record_hash,
            "previous_hash": entry.previous_hash,
            "timestamp": ts.isoformat(),
        }
    except Exception as exc:
        logger.error(f"Failed writing audit log: {exc}")
        db.rollback()
        return {}
    finally:
        if close_db:
            db.close()


def verify_audit_chain(db: Optional[Session] = None) -> Dict[str, Any]:
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
    try:
        rows = db.query(AuditLogRecord).order_by(AuditLogRecord.timestamp.asc()).all()
        if not rows:
            return {"valid": True, "checked_records": 0}
        expected_prev = "GENESIS_0000000000000000"
        for idx, row in enumerate(rows):
            if idx == 0 and row.previous_hash != expected_prev:
                return {"valid": False, "checked_records": idx + 1, "broken_audit_id": row.audit_id}
            if idx > 0 and row.previous_hash != rows[idx - 1].record_hash:
                return {"valid": False, "checked_records": idx + 1, "broken_audit_id": row.audit_id}
        return {"valid": True, "checked_records": len(rows)}
    finally:
        if close_db:
            db.close()


class PolicyGuard:
    """
    Rego-backed risk assessment and execution authorization gate.
    Evaluates blast radius, risk classification, namespace safety, action allowlists,
    and operational mode (OBSERVE / ASSISTED / AUTONOMOUS).
    """

    def __init__(self, rego_path: Optional[str] = None):
        self.rego_path = rego_path or settings.POLICY_REGO_PATH
        self._opa_bin = shutil.which("opa")

    def estimate_blast_radius(
        self,
        service_name: str,
        action_type: str,
        dependency_graph: Optional[nx.DiGraph] = None,
    ) -> Dict[str, Any]:
        affected: List[str] = [service_name]
        if dependency_graph and service_name in dependency_graph:
            callers = list(nx.ancestors(dependency_graph, service_name))
            for c in callers:
                if c not in affected:
                    affected.append(c)
        elif service_name == "trip-service":
            affected.extend(["ride-service", "driver-service", "api-gateway"])
        elif service_name in {"pricing-service", "location-service", "notification-service"}:
            affected.extend(["trip-service", "ride-service", "api-gateway"])
        elif service_name in {"auth-service", "ride-service", "driver-service"}:
            affected.append("api-gateway")

        if action_type == "DRAIN_NODE":
            radius = max(len(affected), 3)
        else:
            radius = len(affected)

        return {
            "blast_radius": radius,
            "affected_services": affected,
        }

    def assess_risk(
        self,
        service_name: str,
        action_type: str,
        blast_radius: int,
        is_node_action: bool = False,
    ) -> str:
        if action_type in FORBIDDEN_ACTIONS:
            return "CRITICAL"
        if is_node_action or action_type == "DRAIN_NODE":
            return "HIGH"
        if service_name == "api-gateway" and action_type == "RESTART_POD":
            return "HIGH"
        if blast_radius >= 6:
            return "HIGH"
        if action_type == "ROLLBACK_DEPLOYMENT" and service_name in CRITICAL_TIER_SERVICES:
            return "MEDIUM"
        if action_type in {"SCALE_REPLICAS", "FLUSH_NETWORK_POLICY", "RESET_DB_POOL"}:
            return "LOW"
        return "LOW" if blast_radius <= 3 else "MEDIUM"

    def _evaluate_with_opa_cli(self, policy_input: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self._opa_bin or not os.path.exists(self.rego_path):
            return None
        try:
            proc = subprocess.run(
                [self._opa_bin, "eval", "-d", self.rego_path, "-I", "-f", "json", "data.healops.policy"],
                input=json.dumps(policy_input),
                text=True,
                capture_output=True,
                timeout=2.0,
            )
            if proc.returncode == 0:
                parsed = json.loads(proc.stdout)
                val = parsed["result"][0]["expressions"][0]["value"]
                return val
        except Exception as exc:
            logger.debug(f"OPA CLI eval skipped: {exc}")
        return None

    def evaluate(
        self,
        service_name: str,
        action_type: str,
        namespace: str = "ride-hailing-system",
        target_replicas: int = 1,
        execution_mode: Optional[str] = None,
        dependency_graph: Optional[nx.DiGraph] = None,
        human_approved: bool = False,
    ) -> Dict[str, Any]:
        mode = (execution_mode or get_execution_mode()).upper()
        blast = self.estimate_blast_radius(service_name, action_type, dependency_graph)
        risk_level = self.assess_risk(
            service_name=service_name,
            action_type=action_type,
            blast_radius=blast["blast_radius"],
            is_node_action=(action_type == "DRAIN_NODE"),
        )

        policy_input = {
            "service_name": service_name,
            "action_type": action_type,
            "namespace": namespace,
            "target_replicas": target_replicas,
            "execution_mode": mode,
            "risk_level": risk_level,
            "blast_radius": blast["blast_radius"],
        }

        opa_result = self._evaluate_with_opa_cli(policy_input)
        if opa_result is not None:
            decision = opa_result.get("decision", "BLOCKED")
            reasons = list(opa_result.get("deny_reasons", [])) + list(opa_result.get("approval_reasons", []))
            engine = "opa_rego_cli"
        else:
            # Deterministic in-process evaluator mirroring policies/healops.rego exactly
            deny_reasons: List[str] = []
            approval_reasons: List[str] = []

            if namespace in PROTECTED_NAMESPACES:
                deny_reasons.append(f"Namespace '{namespace}' is protected against automated remediation")
            if action_type in FORBIDDEN_ACTIONS:
                deny_reasons.append(f"Action '{action_type}' is strictly forbidden by HealOps safety policy")
            if action_type == "SCALE_REPLICAS" and target_replicas > 8:
                deny_reasons.append(f"Replica count {target_replicas} exceeds maximum policy ceiling of 8")
            if action_type == "SCALE_REPLICAS" and target_replicas < 1:
                deny_reasons.append("Replica count cannot be scaled below 1")

            if mode == "ASSISTED":
                approval_reasons.append("Assisted mode requires explicit human operator approval prior to execution")
            if risk_level in {"HIGH", "CRITICAL"}:
                approval_reasons.append(f"Risk level '{risk_level}' exceeds autonomous threshold; human approval required")
            if action_type in {"DRAIN_NODE", "ROLLBACK_DEPLOYMENT"} and mode != "AUTONOMOUS":
                approval_reasons.append(f"Action '{action_type}' requires human sign-off")
            if blast["blast_radius"] >= 6:
                approval_reasons.append(f"Estimated blast radius ({blast['blast_radius']} services) requires human operator confirmation")

            if deny_reasons:
                decision = "BLOCKED"
                reasons = deny_reasons
            elif mode == "OBSERVE":
                decision = "OBSERVE_ONLY"
                reasons = ["Observe mode active: diagnosis and recommendation logged without infrastructure mutation"]
            elif approval_reasons and not human_approved:
                decision = "NEEDS_APPROVAL"
                reasons = approval_reasons
            elif mode == "AUTONOMOUS" and (action_type in AUTONOMOUS_ALLOWLIST or (action_type == "ROLLBACK_DEPLOYMENT" and risk_level in {"LOW", "MEDIUM"})):
                decision = "ALLOWED"
                reasons = [f"Action '{action_type}' satisfies autonomous allowlist and safety constraints (risk={risk_level})"]
            elif human_approved and not deny_reasons:
                decision = "ALLOWED"
                reasons = ["Explicitly approved by authorized human SRE operator"]
            else:
                decision = "NEEDS_APPROVAL"
                reasons = ["Action outside autonomous allowlist; human authorization required"]
            engine = "healops_rego_evaluator"

        if human_approved and decision == "NEEDS_APPROVAL":
            decision = "ALLOWED"
            reasons.append("Human operator approval verified")

        POLICY_DECISIONS_COUNTER.labels(decision=decision, execution_mode=mode).inc()

        return {
            "decision": decision,  # ALLOWED | NEEDS_APPROVAL | OBSERVE_ONLY | BLOCKED
            "allowed": decision == "ALLOWED",
            "execution_mode": mode,
            "risk_level": risk_level,
            "blast_radius": blast["blast_radius"],
            "affected_services": blast["affected_services"],
            "reasons": reasons,
            "policy_engine": engine,
            "rego_package": "healops.policy",
        }


policy_guard = PolicyGuard()
