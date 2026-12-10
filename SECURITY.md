# Security Policy & Architecture

## 1. Security Model Overview

HealOps 2.0 enforces defense-in-depth across agent orchestration, Kubernetes remediation, API authorization, and cryptographic auditability:

| Layer | Mechanism | File / Enforcement |
|---|---|---|
| API Authentication | JWT Bearer (`HS256`) with strict expiry and zero implicit auto-provisioning | `backend/app/core/security.py`, `backend/app/services/auth_service.py` |
| Role-Based Access Control (RBAC) | Three roles: `admin`, `sre_engineer`, `viewer_ops` enforced via `require_roles(...)` | `backend/app/core/security.py`, `backend/app/api/v1/governance.py` |
| Rego PolicyGuard | Deterministic OPA Rego evaluation blocking protected namespaces, unsafe verbs (`delete_namespace`, `exec_shell`), replica ceilings (`> 8`), and unapproved high-risk changes | `policies/healops.rego`, `backend/app/governance/policy_guard.py` |
| Execution Mode Gating | `OBSERVE` (read-only), `ASSISTED` (HITL required), `AUTONOMOUS` (low-risk allowlisted actions only) | `backend/app/agents/workflow.py`, `backend/app/governance/policy_guard.py` |
| Dry-Run Verification | Server/manifest dry-run validation before cluster mutation | `backend/app/k8s_runtime/k8s_controller.py`, `backend/app/agents/action_agent.py` |
| Immutable Audit Trail | SHA-256 hash-chained audit records linking `previous_hash` -> `record_hash` | `backend/app/models/governance.py`, `/api/v1/audit/verify` |
| Kubernetes Pod Hardening | Non-root user (`runAsUser: 1000`, `runAsNonRoot: true`), dropped Linux capabilities, least-privilege namespace Role | `k8s/05-agent-system.yaml`, `helm/healops/templates/control-plane-rbac.yaml` |

## 2. Guardrails Against Unrestricted Agent Actions

- LLM/agent outputs **cannot** directly invoke `subprocess`, arbitrary shell commands, or raw Kubernetes API deletions.
- Every proposed action must pass `PolicyGuard.evaluate(...)` against `policies/healops.rego` rules:
  - Protected namespaces (`kube-system`, `kube-public`, `kube-node-lease`, `istio-system`) are unconditionally denied.
  - High-risk operations (`risk_level in {"HIGH", "CRITICAL"}` or `blast_radius >= 6` or `DRAIN_NODE` / `ROLLBACK_DEPLOYMENT`) require explicit operator approval (`NEEDS_APPROVAL`) through a checkpointed LangGraph interrupt (`HumanApprovalGate`).
  - Historical incident memory (`IncidentMemoryService`) explicitly marks every match `can_auto_authorize: False` to prevent past recoveries from bypassing current policy checks.

## 3. Secrets & Configuration Hygiene

- Never commit `.env` files, private keys, or database snapshots (`.db`, `.sqlite3`).
- Copy `.env.example` to `.env` for local development and supply strong secrets (`SECRET_KEY`) in production; `Settings` raises a startup `RuntimeError` if `APP_ENV=production` is paired with a default or missing `SECRET_KEY`.
- Kubernetes manifests (`k8s/01-configmap-secrets.yaml`) contain placeholder templates only — provision real cluster secrets externally via SealedSecrets, External Secrets Operator, or cloud KMS.

## 4. Reporting Vulnerabilities

If you discover a security issue in HealOps 2.0:

1. **Do not open a public GitHub issue** with exploit details.
2. Contact the maintainer via GitHub security advisories or private repository communication with steps to reproduce, affected endpoints/files, and potential impact.
3. Rotate any exposed credentials immediately and verify the audit log chain (`GET /api/v1/audit/verify`).
