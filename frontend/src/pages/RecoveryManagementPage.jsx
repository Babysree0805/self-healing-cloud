import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { recoveryApi } from '../services/api';
import { ShieldAlert, CheckCircle2, XCircle, RefreshCw } from 'lucide-react';

export const RecoveryManagementPage = () => {
  const { proposals, executionMode, refreshData } = useTelemetry();
  const [actionNotice, setActionNotice] = useState('');
  const [errorNotice, setErrorNotice] = useState('');
  const [busyId, setBusyId] = useState(null);

  const handleModeChange = async (mode) => {
    setActionNotice('');
    setErrorNotice('');
    try {
      const res = await recoveryApi.setMode(mode);
      setActionNotice(`Cluster execution mode updated to ${res.execution_mode}.`);
      refreshData();
    } catch (e) {
      setErrorNotice(e.response?.data?.detail || e.message);
    }
  };

  const handleDecision = async (incidentId, approve) => {
    setBusyId(incidentId);
    setActionNotice('');
    setErrorNotice('');
    try {
      const res = approve
        ? await recoveryApi.approve(incidentId, 'Approved via Recovery Management Console')
        : await recoveryApi.reject(incidentId, 'Rejected by SRE operator');
      setActionNotice(`Incident ${incidentId} ${approve ? 'approved' : 'rejected'} -> status: ${res.status}`);
      refreshData();
    } catch (e) {
      setErrorNotice(e.response?.data?.detail || e.message);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <ShieldAlert className="w-5 h-5 text-amber-400" />
            <span>Risk-Aware Recovery & PolicyGuard Approvals</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Dry-run pre-checks, blast radius scoring, execution mode controls, HITL approval, and rollback tracking
          </p>
        </div>

        {/* Execution Mode Switcher */}
        <div className="flex items-center gap-1 p-1 rounded-xl bg-dark-card border border-dark-border font-mono text-xs">
          {['OBSERVE', 'ASSISTED', 'AUTONOMOUS'].map((mode) => (
            <button
              key={mode}
              onClick={() => handleModeChange(mode)}
              className={`px-3 py-1.5 rounded-lg transition-all font-semibold ${
                executionMode === mode
                  ? 'bg-emerald-600 text-white'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              {mode}
            </button>
          ))}
        </div>
      </div>

      {actionNotice && (
        <div className="p-3 rounded-lg bg-emerald-950/60 border border-emerald-700 text-emerald-300 text-xs font-mono">
          {actionNotice}
        </div>
      )}
      {errorNotice && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-700 text-rose-300 text-xs font-mono">
          {errorNotice}
        </div>
      )}

      {proposals.length === 0 ? (
        <div className="glass-panel p-10 rounded-xl border border-dark-border text-center font-mono text-xs text-slate-400">
          No recovery proposals generated yet. Switch to ASSISTED mode and inject a fault to inspect PolicyGuard evaluation & HITL approval workflow.
        </div>
      ) : (
        <div className="space-y-4">
          {proposals.map((prop) => (
            <div key={prop.proposal_id} className="glass-panel p-5 rounded-xl border border-dark-border space-y-4 font-mono text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-dark-border pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-white text-sm">{prop.proposal_id}</span>
                    <span className="text-slate-400">Incident: {prop.incident_id}</span>
                    <span className="px-2 py-0.5 rounded bg-dark-bg border border-dark-border text-emerald-400">
                      {prop.service_name}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">{prop.identified_problem}</div>
                </div>

                <div className="flex items-center gap-2">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                    prop.risk_level === 'HIGH' || prop.risk_level === 'CRITICAL'
                      ? 'bg-rose-950 text-rose-400 border border-rose-800'
                      : 'bg-amber-950 text-amber-300 border border-amber-800'
                  }`}>
                    RISK: {prop.risk_level} (Blast: {prop.blast_radius})
                  </span>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                    prop.approval_status === 'PENDING'
                      ? 'bg-amber-500 text-black'
                      : prop.approval_status === 'REJECTED' || prop.approval_status === 'BLOCKED'
                      ? 'bg-rose-950 text-rose-300 border border-rose-800'
                      : 'bg-emerald-950 text-emerald-400 border border-emerald-800'
                  }`}>
                    {prop.approval_status}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <div>
                    <span className="text-slate-500">Proposed Action:</span>{' '}
                    <span className="text-white font-bold">{prop.proposed_action}</span> on <span className="text-emerald-400">{prop.target_resource}</span>
                  </div>
                  <div className="p-2.5 rounded bg-dark-bg border border-dark-border text-emerald-300 text-[11px]">
                    {prop.k8s_command}
                  </div>
                  <div>
                    <span className="text-slate-500">Expected Impact:</span>{' '}
                    <span className="text-slate-300">{prop.expected_impact}</span>
                  </div>
                  <div>
                    <span className="text-slate-500">Rollback Strategy:</span>{' '}
                    <span className="text-slate-300">{prop.rollback_strategy}</span>
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="p-2.5 rounded bg-dark-bg border border-dark-border">
                    <div className="text-[10px] text-slate-400 uppercase mb-1">Dry-Run Validation</div>
                    <div className={prop.dry_run_passed ? 'text-emerald-400' : 'text-rose-400'}>
                      {prop.dry_run_passed ? 'PASSED' : 'FAILED'}: {prop.dry_run_output}
                    </div>
                  </div>
                  <div className="p-2.5 rounded bg-dark-bg border border-dark-border">
                    <div className="text-[10px] text-slate-400 uppercase mb-1">PolicyGuard Decision ({prop.policy_status})</div>
                    <div className="text-slate-300">{(prop.policy_reasons || []).join('; ')}</div>
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Execution: <strong className="text-slate-200">{prop.execution_status}</strong></span>
                    <span>Rollback Executed: <strong className={prop.rollback_executed ? 'text-amber-400' : 'text-slate-300'}>{prop.rollback_executed ? 'YES' : 'NO'}</strong></span>
                  </div>
                </div>
              </div>

              {prop.approval_status === 'PENDING' && (
                <div className="flex items-center justify-end gap-3 pt-2 border-t border-dark-border">
                  <button
                    disabled={busyId === prop.incident_id}
                    onClick={() => handleDecision(prop.incident_id, false)}
                    className="px-4 py-2 rounded-lg bg-rose-950 hover:bg-rose-900 text-rose-300 border border-rose-700 font-semibold flex items-center gap-1.5"
                  >
                    <XCircle className="w-4 h-4" />
                    <span>Reject & Escalate</span>
                  </button>
                  <button
                    disabled={busyId === prop.incident_id}
                    onClick={() => handleDecision(prop.incident_id, true)}
                    className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center gap-1.5"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Approve & Execute Recovery</span>
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
