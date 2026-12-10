import React, { useEffect, useState } from 'react';
import { auditApi } from '../services/api';
import { FileCheck2, ShieldCheck, RefreshCw } from 'lucide-react';

export const AuditSecurityPage = () => {
  const [logs, setLogs] = useState([]);
  const [chainStatus, setChainStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadAudit = async () => {
    setLoading(true);
    setError('');
    try {
      const [rows, verify] = await Promise.all([auditApi.getLogs(100), auditApi.verifyChain()]);
      setLogs(Array.isArray(rows) ? rows : []);
      setChainStatus(verify);
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAudit();
  }, []);

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <FileCheck2 className="w-5 h-5 text-emerald-400" />
            <span>Immutable Audit Trail & RBAC Security Ledger</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            SHA-256 hash-chained records of operator logins, PolicyGuard checks, dry-runs, approvals, and rollbacks
          </p>
        </div>

        <div className="flex items-center gap-2">
          {chainStatus && (
            <span className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold flex items-center gap-1.5 border ${
              chainStatus.valid
                ? 'bg-emerald-950 text-emerald-400 border-emerald-700'
                : 'bg-rose-950 text-rose-400 border-rose-700'
            }`}>
              <ShieldCheck className="w-4 h-4" />
              {chainStatus.valid ? `HASH CHAIN VERIFIED (${chainStatus.checked_records} records)` : 'CHAIN TAMPERED'}
            </span>
          )}
          <button
            onClick={loadAudit}
            className="px-3 py-1.5 rounded-lg bg-dark-card border border-dark-border text-xs font-mono text-slate-300 flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Verify
          </button>
        </div>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-800 text-xs font-mono text-rose-300">{error}</div>}

      {loading ? (
        <div className="p-10 text-center font-mono text-xs text-slate-400">Loading audit trail...</div>
      ) : logs.length === 0 ? (
        <div className="glass-panel p-10 text-center rounded-xl border border-dark-border font-mono text-xs text-slate-400">
          No audit records logged yet.
        </div>
      ) : (
        <div className="glass-panel rounded-xl border border-dark-border overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead>
              <tr className="border-b border-dark-border text-slate-400 text-[10px] uppercase bg-dark-bg/50">
                <th className="p-3">Time</th>
                <th className="p-3">Event Type</th>
                <th className="p-3">Actor / Role</th>
                <th className="p-3">Target</th>
                <th className="p-3">Action</th>
                <th className="p-3">Decision</th>
                <th className="p-3">SHA-256 Hash</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-dark-border">
              {logs.map((r) => (
                <tr key={r.audit_id} className="hover:bg-dark-hover/40">
                  <td className="p-3 text-slate-400">{r.timestamp ? new Date(r.timestamp).toLocaleTimeString() : ''}</td>
                  <td className="p-3 font-bold text-slate-200">{r.event_type}</td>
                  <td className="p-3 text-emerald-400">{r.actor} <span className="text-slate-500">({r.actor_role})</span></td>
                  <td className="p-3 text-slate-300">{r.target_resource || '-'}</td>
                  <td className="p-3 text-slate-200">{r.action}</td>
                  <td className="p-3">
                    <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                      ['ALLOWED', 'SUCCESS'].includes(r.decision)
                        ? 'bg-emerald-950 text-emerald-400'
                        : ['DENIED', 'FAILED', 'ESCALATED'].includes(r.decision)
                        ? 'bg-rose-950 text-rose-400'
                        : 'bg-amber-950 text-amber-300'
                    }`}>
                      {r.decision}
                    </span>
                  </td>
                  <td className="p-3 text-slate-500 text-[10px]">{r.record_hash.slice(0, 16)}...</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
