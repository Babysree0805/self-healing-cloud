import React, { useEffect, useState } from 'react';
import { aiMetricsApi } from '../services/api';
import { Coins, Cpu, Clock, CheckCircle2 } from 'lucide-react';

export const AiPerformancePage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = async () => {
      try {
        const res = await aiMetricsApi.getSummary();
        setData(res);
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    };
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  if (loading) {
    return <div className="p-10 text-center font-mono text-xs text-slate-400">Loading AI telemetry metrics...</div>;
  }

  return (
    <div className="space-y-6 pb-12">
      <div>
        <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
          <Coins className="w-5 h-5 text-emerald-400" />
          <span>AI Performance, Latency & Cost Analytics</span>
        </h1>
        <p className="text-xs text-slate-400 font-mono mt-0.5">
          Measured cognitive token usage, per-agent execution latency, diagnosis success rates, and cost tracking
        </p>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-800 text-xs font-mono text-rose-300">{error}</div>}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
        <div className="glass-panel p-4 rounded-xl border border-dark-border">
          <div className="text-[11px] text-slate-400 flex items-center gap-1.5"><Cpu className="w-3.5 h-3.5 text-emerald-400" /> Total Invocations</div>
          <div className="text-2xl font-bold text-white mt-1">{data?.total_invocations ?? 0}</div>
        </div>
        <div className="glass-panel p-4 rounded-xl border border-dark-border">
          <div className="text-[11px] text-slate-400 flex items-center gap-1.5"><Coins className="w-3.5 h-3.5 text-amber-400" /> Token Consumption</div>
          <div className="text-2xl font-bold text-amber-300 mt-1">{(data?.total_tokens ?? 0).toLocaleString()}</div>
          <div className="text-[10px] text-slate-500">Cost: ${Number(data?.total_cost_usd ?? 0).toFixed(4)}</div>
        </div>
        <div className="glass-panel p-4 rounded-xl border border-dark-border">
          <div className="text-[11px] text-slate-400 flex items-center gap-1.5"><Clock className="w-3.5 h-3.5 text-blue-400" /> Avg Agent Latency</div>
          <div className="text-2xl font-bold text-blue-400 mt-1">{data?.avg_latency_ms ?? 0}ms</div>
        </div>
        <div className="glass-panel p-4 rounded-xl border border-dark-border">
          <div className="text-[11px] text-slate-400 flex items-center gap-1.5"><CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Execution Success Rate</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1">{data?.success_rate ?? 100}%</div>
        </div>
      </div>

      <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-3 font-mono text-xs">
        <h3 className="text-sm font-bold text-white font-sans">Per-Agent Breakdown</h3>
        {(data?.by_agent || []).length === 0 ? (
          <div className="text-slate-500 py-6 text-center">No agent executions recorded yet.</div>
        ) : (
          <table className="w-full text-left">
            <thead>
              <tr className="border-b border-dark-border text-slate-400 text-[10px] uppercase">
                <th className="p-2">Agent</th>
                <th className="p-2">Runs</th>
                <th className="p-2">Tokens</th>
                <th className="p-2">Avg Latency</th>
                <th className="p-2">Cost (USD)</th>
                <th className="p-2 text-right">Success</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-dark-border">
              {data.by_agent.map((ag) => (
                <tr key={ag.agent_name} className="hover:bg-dark-hover/40">
                  <td className="p-2 font-bold text-emerald-400">{ag.agent_name}</td>
                  <td className="p-2 text-slate-200">{ag.invocations}</td>
                  <td className="p-2 text-slate-300">{ag.tokens}</td>
                  <td className="p-2 text-slate-300">{ag.avg_latency_ms}ms</td>
                  <td className="p-2 text-slate-300">${ag.cost_usd.toFixed(5)}</td>
                  <td className="p-2 text-right text-emerald-400 font-bold">{ag.success_rate}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
