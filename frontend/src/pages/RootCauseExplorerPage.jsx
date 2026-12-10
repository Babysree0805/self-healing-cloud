import React, { useEffect, useState, useCallback } from 'react';
import { rcaApi } from '../services/api';
import { GitBranch, RefreshCw, Activity, Search, AlertTriangle } from 'lucide-react';

export const RootCauseExplorerPage = () => {
  const [topology, setTopology] = useState({ nodes: [], edges: [] });
  const [traces, setTraces] = useState([]);
  const [diagnosis, setDiagnosis] = useState(null);
  const [testService, setTestService] = useState('api-gateway');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadRcaData = useCallback(async () => {
    try {
      setError('');
      const [topo, spanList] = await Promise.all([
        rcaApi.getTopology(),
        rcaApi.getTraces(null, 50),
      ]);
      setTopology(topo || { nodes: [], edges: [] });
      setTraces(Array.isArray(spanList) ? spanList : []);
    } catch (e) {
      setError(e.message || 'Failed loading causal graph data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRcaData();
    const interval = setInterval(loadRcaData, 4000);
    return () => clearInterval(interval);
  }, [loadRcaData]);

  const handleRunDiagnosis = async () => {
    try {
      const res = await rcaApi.diagnose({
        service_name: testService,
        telemetry: { cpu_usage: 25, memory_usage: 30, latency_ms: 950, error_rate: 18, pod_status: 'Running' },
      });
      setDiagnosis(res);
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <GitBranch className="w-5 h-5 text-emerald-400" />
            <span>Root Cause Explorer & OpenTelemetry Traces</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Dynamic dependency graph, causal ranking, downstream impact isolation, and W3C distributed spans
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            value={testService}
            onChange={(e) => setTestService(e.target.value)}
            className="bg-dark-card border border-dark-border rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200"
          >
            {topology.nodes.map((n) => (
              <option key={n.id} value={n.id}>{n.id}</option>
            ))}
          </select>
          <button
            onClick={handleRunDiagnosis}
            className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-mono font-semibold flex items-center gap-1.5"
          >
            <Search className="w-3.5 h-3.5" />
            <span>Run Causal Analysis</span>
          </button>
          <button
            onClick={loadRcaData}
            className="p-1.5 rounded-lg bg-dark-card border border-dark-border text-slate-300"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-800 text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {/* Causal Diagnosis Result Card */}
      {diagnosis && (
        <div className="glass-panel p-5 rounded-xl border border-emerald-700/50 space-y-4 font-mono text-xs">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[10px] text-emerald-400 uppercase font-bold">Evidence-Grounded Causal Result</div>
              <div className="text-base font-bold text-white mt-0.5">
                Root Cause: <span className="text-emerald-400">{diagnosis.service_name}</span> ({diagnosis.error_signature})
              </div>
            </div>
            <div className="px-2.5 py-1 rounded bg-emerald-950 border border-emerald-700 text-emerald-300 font-bold">
              Confidence: {(diagnosis.confidence * 100).toFixed(0)}%
            </div>
          </div>

          <p className="text-slate-300">{diagnosis.explanation}</p>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="p-3 rounded-lg bg-dark-bg border border-dark-border">
              <div className="text-[10px] text-slate-400 uppercase mb-1">Ranked Candidates</div>
              {(diagnosis.candidates || []).map((c) => (
                <div key={c.service_name} className="flex justify-between py-0.5 text-[11px]">
                  <span className={c.service_name === diagnosis.service_name ? 'text-emerald-400 font-bold' : 'text-slate-300'}>
                    {c.service_name}
                  </span>
                  <span className="text-slate-400">score={c.causal_score}</span>
                </div>
              ))}
            </div>
            <div className="p-3 rounded-lg bg-dark-bg border border-dark-border">
              <div className="text-[10px] text-slate-400 uppercase mb-1">Affected Propagated Services</div>
              <div className="text-amber-300">
                {(diagnosis.affected_services || []).join(', ') || 'None'}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-dark-bg border border-dark-border">
              <div className="text-[10px] text-slate-400 uppercase mb-1">Healthy Bystanders</div>
              <div className="text-emerald-400">
                {(diagnosis.healthy_bystanders || []).join(', ') || 'None'}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Dynamic Service Dependency Topology */}
      <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-white">Live Service Dependency Topology ({topology.nodes.length} Nodes, {topology.edges.length} Call Edges)</h3>
        </div>

        {loading ? (
          <div className="text-xs font-mono text-slate-400 py-8 text-center">Loading dependency graph...</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 font-mono text-xs">
            <div className="space-y-2">
              <div className="text-[10px] text-slate-400 uppercase font-bold">Microservice Nodes & Worker Placement</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {topology.nodes.map((n) => (
                  <div key={n.id} className="p-3 rounded-lg bg-dark-bg border border-dark-border">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-white">{n.id}</span>
                      <span className={`text-[10px] px-1.5 py-0.5 rounded ${n.pod_status === 'Running' ? 'bg-emerald-950 text-emerald-400' : 'bg-rose-950 text-rose-400'}`}>
                        {n.pod_status || 'Running'}
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-400 mt-1">
                      Node: {n.worker_node} &bull; Lat: {Number(n.latency_ms || 0).toFixed(0)}ms
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-2">
              <div className="text-[10px] text-slate-400 uppercase font-bold">Directed Call Edges (Static + Live OTel)</div>
              <div className="space-y-1.5 max-h-72 overflow-y-auto">
                {topology.edges.map((e, i) => (
                  <div key={i} className="p-2.5 rounded-lg bg-dark-bg border border-dark-border flex items-center justify-between">
                    <div>
                      <span className="text-slate-200 font-semibold">{e.source}</span>
                      <span className="text-slate-500 mx-2">&rarr;</span>
                      <span className="text-emerald-400 font-semibold">{e.target}</span>
                    </div>
                    <div className="text-[10px] text-slate-400 flex items-center gap-2">
                      <span className="px-1.5 py-0.5 rounded bg-dark-card border border-dark-border">{e.source_type}</span>
                      <span>calls={e.call_count}</span>
                      <span className={e.error_rate > 0 ? 'text-rose-400 font-bold' : 'text-emerald-400'}>
                        err={e.error_rate}%
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Distributed OTel Trace Spans */}
      <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-3">
        <div className="text-sm font-bold text-white flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-400" />
          <span>Recent OpenTelemetry Trace Spans ({traces.length})</span>
        </div>
        {traces.length === 0 ? (
          <div className="text-xs font-mono text-slate-500 py-6 text-center">
            No trace spans captured yet. API calls and chaos simulations emit live OTel spans automatically.
          </div>
        ) : (
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-left font-mono text-xs">
              <thead>
                <tr className="border-b border-dark-border text-slate-400 text-[10px] uppercase">
                  <th className="p-2">Trace ID</th>
                  <th className="p-2">Service</th>
                  <th className="p-2">Operation</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Duration</th>
                  <th className="p-2">Propagation / Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-dark-border">
                {traces.slice().reverse().slice(0, 25).map((sp) => (
                  <tr key={sp.span_id} className="hover:bg-dark-hover/40">
                    <td className="p-2 text-slate-400">{sp.trace_id.slice(0, 12)}</td>
                    <td className="p-2 text-emerald-400 font-semibold">{sp.service_name}</td>
                    <td className="p-2 text-slate-200">{sp.operation}</td>
                    <td className="p-2">
                      <span className={`px-1.5 py-0.5 rounded text-[10px] ${sp.status_code >= 500 ? 'bg-rose-950 text-rose-400' : 'bg-emerald-950 text-emerald-400'}`}>
                        {sp.status_code}
                      </span>
                    </td>
                    <td className="p-2 text-slate-300">{sp.duration_ms}ms</td>
                    <td className="p-2 text-rose-300 text-[11px]">
                      {sp.error ? (
                        <span className="flex items-center gap-1"><AlertTriangle className="w-3 h-3" /> {sp.error}</span>
                      ) : (
                        <span className="text-slate-500">Nominal</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
