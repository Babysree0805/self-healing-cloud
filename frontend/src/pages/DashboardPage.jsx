import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { MetricCard } from '../components/MetricCard';
import { HealthBadge } from '../components/HealthBadge';
import { AgentFlowVisualizer } from '../components/AgentFlowVisualizer';
import { IncidentModal } from '../components/IncidentModal';
import {
  Activity,
  Server,
  AlertTriangle,
  Cpu,
  Clock,
  ShieldCheck,
  RefreshCw,
  ArrowUpRight,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';

export const DashboardPage = () => {
  const {
    overview,
    pods,
    nodes,
    activeIncidents,
    incidentStats,
    agentEvents,
    telemetryHistory,
    loading,
    error,
    refreshData,
  } = useTelemetry();
  const [selectedIncident, setSelectedIncident] = useState(null);

  if (loading && !overview) {
    return (
      <div className="p-12 text-center font-mono text-xs text-slate-400">
        Loading live HealOps 2.0 cluster telemetry...
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <span>Cluster Operations Overview</span>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800">
              MODE: {overview?.execution_mode || 'AUTONOMOUS'}
            </span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Live backend telemetry, multi-node cluster health, MTTR, and LangGraph state machine
          </p>
        </div>

        <button
          onClick={refreshData}
          className="px-3 py-1.5 rounded-lg bg-dark-card border border-dark-border hover:border-slate-600 text-xs font-mono text-slate-300 flex items-center gap-1.5 transition-colors self-start"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/50 border border-rose-800 text-rose-300 text-xs font-mono">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        <MetricCard
          title="Cluster Health"
          value={`${overview?.overall_health ?? 0}%`}
          icon={Activity}
          subtitle={`${overview?.healthy_services ?? 0}/${overview?.total_services ?? 0} Healthy`}
          color={(overview?.overall_health ?? 0) > 85 ? 'emerald' : 'amber'}
        />
        <MetricCard
          title="Node Health"
          value={`${overview?.nodes_ready ?? 0}/${overview?.nodes_total ?? 0}`}
          icon={Server}
          subtitle="Worker Nodes Ready"
          color={(overview?.nodes_ready ?? 0) === (overview?.nodes_total ?? 0) ? 'emerald' : 'rose'}
        />
        <MetricCard
          title="Active Incidents"
          value={activeIncidents.length}
          icon={AlertTriangle}
          subtitle={`${overview?.pending_approvals ?? 0} Awaiting Approval`}
          color={activeIncidents.length > 0 ? 'rose' : 'blue'}
        />
        <MetricCard
          title="Recovery Rate"
          value={`${incidentStats?.autonomous_resolution_rate ?? 100}%`}
          icon={ShieldCheck}
          subtitle={`${incidentStats?.resolved_incidents ?? 0}/${incidentStats?.total_incidents ?? 0} Resolved`}
          color="emerald"
        />
        <MetricCard
          title="Mean MTTR"
          value={`${incidentStats?.avg_mttr_seconds ?? 0}s`}
          icon={Clock}
          subtitle="Measured Recovery Time"
          color="blue"
        />
        <MetricCard
          title="Resource Load"
          value={`${overview?.avg_cpu_usage ?? 0}%`}
          icon={Cpu}
          subtitle={`Mem: ${overview?.avg_memory_usage ?? 0}%`}
          color={(overview?.avg_cpu_usage ?? 0) > 75 ? 'rose' : 'purple'}
        />
      </div>

      <AgentFlowVisualizer recentEvents={agentEvents} />

      {activeIncidents.length > 0 && (
        <div className="glass-panel p-4 rounded-xl border border-rose-900/50 bg-rose-950/20 space-y-3">
          <div className="flex items-center justify-between text-xs font-mono">
            <span className="text-rose-400 font-bold flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-400" />
              ACTIVE INCIDENTS ({activeIncidents.length})
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {activeIncidents.map((inc) => (
              <div
                key={inc.incident_id}
                onClick={() => setSelectedIncident(inc)}
                className="p-3 rounded-lg bg-dark-bg/90 border border-rose-800/40 hover:border-rose-500 cursor-pointer transition-all flex items-center justify-between"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-white">{inc.incident_id}</span>
                    <HealthBadge status={inc.status} size="small" />
                  </div>
                  <div className="text-[11px] text-slate-300 font-mono mt-1">
                    {inc.service_name} &bull; <span className="text-amber-400">{inc.error_type}</span> &bull; Risk: {inc.risk_level}
                  </div>
                </div>
                <span className="text-[10px] font-mono text-emerald-400 flex items-center gap-1">
                  Inspect <ArrowUpRight className="w-3 h-3" />
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold font-mono uppercase tracking-wider text-slate-300">
              Live Cluster CPU & Memory Utilization (%)
            </h3>
            <span className="text-[10px] font-mono text-slate-500">Rolling Samples: {telemetryHistory.length}</span>
          </div>
          <div className="h-56 w-full">
            {telemetryHistory.length === 0 ? (
              <div className="h-full flex items-center justify-center text-xs font-mono text-slate-500">
                Collecting initial telemetry points...
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={telemetryHistory}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1F2937" />
                  <XAxis dataKey="time" stroke="#6B7280" fontSize={10} />
                  <YAxis stroke="#6B7280" fontSize={10} domain={[0, 100]} />
                  <Tooltip contentStyle={{ backgroundColor: '#111827', border: '1px solid #1F2937', fontSize: '11px' }} />
                  <Area type="monotone" dataKey="cpu" stroke="#10B981" fill="#10B981" fillOpacity={0.2} strokeWidth={2} />
                  <Area type="monotone" dataKey="memory" stroke="#3B82F6" fill="#3B82F6" fillOpacity={0.15} strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold font-mono uppercase tracking-wider text-slate-300">
              Multi-Node Worker Status
            </h3>
            <span className="text-[11px] font-mono text-emerald-400">{nodes.length} Worker Nodes</span>
          </div>
          <div className="space-y-2.5">
            {nodes.length === 0 ? (
              <div className="py-12 text-center text-xs font-mono text-slate-500">No worker nodes discovered.</div>
            ) : (
              nodes.map((n) => (
                <div key={n.node_name} className="p-3 rounded-lg bg-dark-bg border border-dark-border flex items-center justify-between font-mono text-xs">
                  <div>
                    <div className="font-bold text-slate-200">{n.node_name} <span className="text-[10px] text-slate-500">({n.zone})</span></div>
                    <div className="text-[11px] text-slate-400">
                      Pods: {n.pod_count} &bull; CPU: {n.cpu_usage_pct}% &bull; Mem: {n.memory_usage_pct}%
                    </div>
                  </div>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${n.status === 'Ready' ? 'bg-emerald-950 text-emerald-400 border border-emerald-800' : 'bg-rose-950 text-rose-400 border border-rose-800'}`}>
                    {n.status}{n.cordoned ? ' (Cordoned)' : ''}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <Server className="w-4 h-4 text-emerald-400" />
            <span>Kubernetes Pod Placement & Health</span>
          </h3>
          <span className="text-xs font-mono text-slate-400">Total: {pods.length} Pods</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead>
              <tr className="border-b border-dark-border text-slate-400 text-[10px] uppercase">
                <th className="pb-2">Pod Name</th>
                <th className="pb-2">Service</th>
                <th className="pb-2">Status</th>
                <th className="pb-2">Worker Node</th>
                <th className="pb-2">CPU / Mem</th>
                <th className="pb-2 text-right">Restarts</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-dark-border">
              {pods.map((pod) => (
                <tr key={pod.pod_name} className="hover:bg-dark-hover/40">
                  <td className="py-2 font-bold text-slate-200">{pod.pod_name}</td>
                  <td className="py-2 text-emerald-400">{pod.service_name}</td>
                  <td className="py-2"><HealthBadge status={pod.status} size="small" /></td>
                  <td className="py-2 text-slate-400">{pod.node}</td>
                  <td className="py-2 text-slate-300">{pod.cpu_mcores}m / {pod.memory_mb}Mi</td>
                  <td className="py-2 text-right font-bold text-slate-200">{pod.restarts}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selectedIncident && (
        <IncidentModal incident={selectedIncident} onClose={() => setSelectedIncident(null)} />
      )}
    </div>
  );
};
