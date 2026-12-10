import React from 'react';
import { X, AlertTriangle, Terminal, Shield, GitBranch, RotateCcw, Activity } from 'lucide-react';
import { HealthBadge } from './HealthBadge';

function safeParseJson(value, fallback) {
  if (!value) return fallback;
  if (typeof value !== 'string') return value;
  try {
    return JSON.parse(value);
  } catch {
    return fallback;
  }
}

export const IncidentModal = ({ incident, onClose }) => {
  if (!incident) return null;

  const evidence = safeParseJson(incident.evidence_json, []);
  const affectedServices = safeParseJson(incident.affected_services_json, []);
  const confidencePct =
    incident.confidence_score != null
      ? `${(Number(incident.confidence_score) * 100).toFixed(1)}%`
      : 'N/A';

  return (
    <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
      <div className="bg-dark-card border border-dark-border rounded-2xl max-w-3xl w-full max-h-[88vh] overflow-y-auto shadow-2xl p-6 space-y-5 text-slate-200">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-dark-border">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400">
              <AlertTriangle className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h3 className="text-base font-bold text-white font-mono">{incident.incident_id}</h3>
                <HealthBadge status={incident.status} />
                {incident.execution_mode && (
                  <span className="px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                    {incident.execution_mode}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 font-mono mt-0.5">
                Symptom Service: <span className="text-blue-400 font-semibold">{incident.service_name}</span> | Error:{' '}
                <span className="text-amber-400 font-semibold">{incident.error_type}</span>
                {incident.trace_id ? ` | Trace: ${incident.trace_id}` : ''}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-dark-hover transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Summary Metrics */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
          <div className="p-3 rounded-xl bg-dark-bg border border-dark-border">
            <span className="text-[10px] text-slate-400 uppercase font-semibold">Origin Root Cause</span>
            <div className="font-bold text-white mt-1">
              {incident.root_cause_service || incident.service_name}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-dark-bg border border-dark-border">
            <span className="text-[10px] text-slate-400 uppercase font-semibold">RCA Confidence</span>
            <div className="font-bold text-emerald-400 mt-1">{confidencePct}</div>
          </div>
          <div className="p-3 rounded-xl bg-dark-bg border border-dark-border">
            <span className="text-[10px] text-slate-400 uppercase font-semibold">Risk / Blast Radius</span>
            <div className="font-bold text-amber-400 mt-1">
              {incident.risk_level || 'N/A'} {incident.blast_radius != null ? `(${incident.blast_radius}/10)` : ''}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-dark-bg border border-dark-border">
            <span className="text-[10px] text-slate-400 uppercase font-semibold">MTTR (Recovery)</span>
            <div className="font-bold text-emerald-400 mt-1">
              {incident.mttr_seconds != null ? `${Number(incident.mttr_seconds).toFixed(2)}s` : 'Pending'}
            </div>
          </div>
        </div>

        {/* Causal RCA Details */}
        <div className="space-y-4 text-xs">
          <div className="p-4 rounded-xl bg-dark-bg border border-dark-border space-y-2">
            <div className="text-slate-400 uppercase tracking-wider font-bold text-[10px] flex items-center gap-1.5 font-mono">
              <Shield className="w-3.5 h-3.5 text-blue-400" />
              Causal Root Cause Analysis (DiagnosticAgent)
            </div>
            <p className="text-slate-200 leading-relaxed">
              {incident.root_cause || 'Diagnostic analysis in progress or awaiting telemetry correlation.'}
            </p>
            {Array.isArray(affectedServices) && affectedServices.length > 0 && (
              <div className="pt-2 flex items-center gap-1.5 flex-wrap">
                <GitBranch className="w-3.5 h-3.5 text-slate-400" />
                <span className="text-[11px] font-semibold text-slate-400 font-mono">Propagated Services:</span>
                {affectedServices.map((svc, idx) => (
                  <span
                    key={`${svc}-${idx}`}
                    className="px-2 py-0.5 rounded bg-dark-card border border-dark-border text-slate-300 font-mono text-[11px]"
                  >
                    {svc}
                  </span>
                ))}
              </div>
            )}
          </div>

          {Array.isArray(evidence) && evidence.length > 0 && (
            <div className="p-4 rounded-xl bg-dark-bg border border-dark-border space-y-2">
              <div className="text-slate-400 uppercase tracking-wider font-bold text-[10px] flex items-center gap-1.5 font-mono">
                <Activity className="w-3.5 h-3.5 text-emerald-400" />
                Supporting Telemetry & Log Evidence
              </div>
              <ul className="space-y-1.5 font-mono text-[11px] text-slate-300 list-disc pl-4">
                {evidence.slice(0, 6).map((item, idx) => (
                  <li key={idx}>
                    {typeof item === 'string' ? item : JSON.stringify(item)}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="p-4 rounded-xl bg-dark-bg border border-dark-border space-y-2">
            <div className="text-slate-400 uppercase tracking-wider font-bold text-[10px] flex items-center gap-1.5 font-mono">
              <Terminal className="w-3.5 h-3.5 text-emerald-400" />
              Recovery & Governance Status
            </div>
            <div className="p-2.5 rounded-lg bg-black/50 border border-emerald-900/50 text-emerald-300 font-mono">
              {incident.recovery_action || 'Awaiting recovery proposal or policy evaluation.'}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1 text-[11px] font-mono text-slate-400">
              <div>Approval: <span className="font-semibold text-slate-200">{incident.approval_status || 'N/A'}</span></div>
              <div>Approved By: <span className="font-semibold text-slate-200">{incident.approved_by || 'System'}</span></div>
              <div>Retries: <span className="font-semibold text-slate-200">{incident.retry_count ?? 0}</span></div>
            </div>
            {incident.rollback_status && (
              <div className="flex items-center gap-1.5 text-amber-400 font-mono text-[11px]">
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Rollback Status: {incident.rollback_status}</span>
              </div>
            )}
            {incident.escalated_reason && (
              <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 font-mono text-[11px]">
                Escalation Reason: {incident.escalated_reason}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end pt-3 border-t border-dark-border">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg bg-dark-hover hover:bg-slate-700 text-xs font-semibold text-slate-200 transition-colors"
          >
            Close Incident View
          </button>
        </div>
      </div>
    </div>
  );
};
