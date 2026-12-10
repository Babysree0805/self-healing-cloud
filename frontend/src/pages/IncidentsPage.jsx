import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { HealthBadge } from '../components/HealthBadge';
import { IncidentModal } from '../components/IncidentModal';
import {
  AlertOctagon,
  Clock,
  Search,
  ShieldCheck,
  Zap,
  ArrowUpRight,
} from 'lucide-react';

export const IncidentsPage = () => {
  const { incidents, incidentStats, loading } = useTelemetry();
  const [filter, setFilter] = useState('ALL');
  const [search, setSearch] = useState('');
  const [selectedIncident, setSelectedIncident] = useState(null);

  const filteredIncidents = incidents.filter((inc) => {
    const matchesFilter =
      filter === 'ALL'
        ? true
        : filter === 'RESOLVED'
        ? inc.status === 'RESOLVED'
        : inc.status !== 'RESOLVED';
    const matchesSearch =
      inc.service_name.toLowerCase().includes(search.toLowerCase()) ||
      inc.incident_id.toLowerCase().includes(search.toLowerCase()) ||
      inc.error_type.toLowerCase().includes(search.toLowerCase());
    return matchesFilter && matchesSearch;
  });

  const resolvedCount = incidents.filter((i) => i.status === 'RESOLVED').length;
  const activeCount = incidents.length - resolvedCount;

  return (
    <div className="space-y-6 pb-12">
      <div>
        <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
          <AlertOctagon className="w-5 h-5 text-rose-400" />
          <span>Incident Management & Evidence Timeline</span>
        </h1>
        <p className="text-xs text-slate-400 font-mono mt-0.5">
          Real incident database records, root-cause confidence, blast radius, and measured MTTR
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="glass-panel p-4 rounded-xl border border-dark-border flex items-center gap-4">
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
            <ShieldCheck className="w-6 h-6" />
          </div>
          <div>
            <div className="text-xs font-mono text-slate-400">Resolution Success Rate</div>
            <div className="text-xl font-bold font-mono text-emerald-400">
              {incidentStats ? `${incidentStats.autonomous_resolution_rate}%` : '--'}
            </div>
            <div className="text-[10px] text-slate-500 font-mono">Computed from DB incidents</div>
          </div>
        </div>

        <div className="glass-panel p-4 rounded-xl border border-dark-border flex items-center gap-4">
          <div className="p-3 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400">
            <Clock className="w-6 h-6" />
          </div>
          <div>
            <div className="text-xs font-mono text-slate-400">Mean Time to Recovery (MTTR)</div>
            <div className="text-xl font-bold font-mono text-blue-400">
              {incidentStats ? `${incidentStats.avg_mttr_seconds}s` : '--'}
            </div>
            <div className="text-[10px] text-slate-500 font-mono">Resolved Incident Average</div>
          </div>
        </div>

        <div className="glass-panel p-4 rounded-xl border border-dark-border flex items-center gap-4">
          <div className="p-3 rounded-xl bg-purple-500/10 border border-purple-500/20 text-purple-400">
            <Zap className="w-6 h-6" />
          </div>
          <div>
            <div className="text-xs font-mono text-slate-400">Total Tracked Incidents</div>
            <div className="text-xl font-bold font-mono text-slate-200">
              {incidents.length} <span className="text-xs font-normal text-slate-400">({resolvedCount} Resolved)</span>
            </div>
            <div className="text-[10px] text-slate-500 font-mono">{activeCount} Open / Escalated</div>
          </div>
        </div>
      </div>

      <div className="flex flex-col sm:flex-row items-center justify-between gap-3 glass-panel p-3 rounded-xl border border-dark-border">
        <div className="relative flex-1 w-full sm:max-w-xs">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by ID, service, or fault..."
            className="w-full bg-dark-bg border border-dark-border rounded-lg pl-9 pr-3 py-1.5 text-xs font-mono text-slate-200 focus:outline-none focus:border-emerald-500"
          />
        </div>
        <div className="flex items-center gap-2 font-mono text-xs">
          {['ALL', 'OPEN', 'RESOLVED'].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 rounded-lg border transition-colors ${
                filter === f
                  ? 'bg-emerald-600 text-white border-emerald-500'
                  : 'bg-dark-bg text-slate-400 border-dark-border hover:text-white'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {loading && incidents.length === 0 ? (
        <div className="p-10 text-center font-mono text-xs text-slate-400">Loading incidents...</div>
      ) : filteredIncidents.length === 0 ? (
        <div className="glass-panel p-10 rounded-xl border border-dark-border text-center font-mono text-xs text-slate-400">
          No incidents recorded matching current filter. Trigger a fault from Chaos Simulation Lab to inspect real-time RCA & recovery.
        </div>
      ) : (
        <div className="glass-panel rounded-xl border border-dark-border overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead>
              <tr className="border-b border-dark-border text-slate-400 text-[10px] uppercase bg-dark-bg/50">
                <th className="p-3">Incident ID</th>
                <th className="p-3">Root / Alert Service</th>
                <th className="p-3">Error Type</th>
                <th className="p-3">Severity / Risk</th>
                <th className="p-3">Status</th>
                <th className="p-3">Action / Mode</th>
                <th className="p-3">MTTR</th>
                <th className="p-3 text-right">Evidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-dark-border">
              {filteredIncidents.map((inc) => (
                <tr key={inc.incident_id} className="hover:bg-dark-hover/40">
                  <td className="p-3 font-bold text-white">{inc.incident_id}</td>
                  <td className="p-3 text-emerald-400">
                    {inc.root_cause_service || inc.service_name}
                    {inc.root_cause_service && inc.root_cause_service !== inc.service_name && (
                      <span className="block text-[10px] text-slate-500">Alerted: {inc.service_name}</span>
                    )}
                  </td>
                  <td className="p-3 text-amber-300">{inc.error_type}</td>
                  <td className="p-3 text-slate-300">
                    {inc.severity} / <span className="text-slate-400">{inc.risk_level}</span>
                  </td>
                  <td className="p-3"><HealthBadge status={inc.status} size="small" /></td>
                  <td className="p-3 text-slate-300">
                    {inc.recovery_action || 'PENDING'} <span className="text-[10px] text-slate-500">({inc.execution_mode})</span>
                  </td>
                  <td className="p-3 text-slate-200">{inc.mttr_seconds ? `${inc.mttr_seconds}s` : '--'}</td>
                  <td className="p-3 text-right">
                    <button
                      onClick={() => setSelectedIncident(inc)}
                      className="text-emerald-400 hover:underline inline-flex items-center gap-1"
                    >
                      Inspect <ArrowUpRight className="w-3 h-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {selectedIncident && (
        <IncidentModal incident={selectedIncident} onClose={() => setSelectedIncident(null)} />
      )}
    </div>
  );
};
