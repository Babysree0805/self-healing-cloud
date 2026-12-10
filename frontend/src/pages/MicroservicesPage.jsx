import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { k8sApi } from '../services/api';
import { HealthBadge } from '../components/HealthBadge';
import { LogsModal } from '../components/LogsModal';
import { Server, Cpu, HardDrive, RefreshCw, Terminal, AlertTriangle, RotateCcw } from 'lucide-react';

export const MicroservicesPage = () => {
  const { services, nodes, pods, refreshData } = useTelemetry();
  const [selectedServiceLogs, setSelectedServiceLogs] = useState(null);
  const [nodeActionMsg, setNodeActionMsg] = useState('');

  const handleNodeAction = async (nodeName, action) => {
    try {
      setNodeActionMsg('');
      if (action === 'fail') await k8sApi.failNode(nodeName);
      else if (action === 'drain') await k8sApi.drainNode(nodeName);
      else await k8sApi.restoreNode(nodeName);
      setNodeActionMsg(`Node '${nodeName}' ${action} executed.`);
      refreshData();
    } catch (e) {
      setNodeActionMsg(e.response?.data?.detail || e.message);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <Server className="w-5 h-5 text-emerald-400" />
            <span>Multi-Node Cluster & Microservices</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Worker node health, pod placement across AZs, and container log inspection
          </p>
        </div>
        <button
          onClick={refreshData}
          className="px-3 py-1.5 rounded-lg bg-dark-card border border-dark-border text-xs font-mono text-slate-300 flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {nodeActionMsg && (
        <div className="p-3 rounded-lg bg-emerald-950/60 border border-emerald-700 text-xs font-mono text-emerald-300">
          {nodeActionMsg}
        </div>
      )}

      {/* Multi-Node Panel */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {nodes.map((node) => {
          const nodePods = pods.filter((p) => p.node === node.node_name);
          return (
            <div key={node.node_name} className="glass-panel p-4 rounded-xl border border-dark-border space-y-3 font-mono text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-bold text-white text-sm">{node.node_name}</div>
                  <div className="text-[10px] text-slate-400">Zone: {node.zone} &bull; {node.cpu_capacity_cores} vCPU / {node.memory_capacity_gb}Gi</div>
                </div>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${node.status === 'Ready' ? 'bg-emerald-950 text-emerald-400 border border-emerald-800' : 'bg-rose-950 text-rose-400 border border-rose-800'}`}>
                  {node.status}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 text-[11px]">
                <div className="p-2 rounded bg-dark-bg border border-dark-border">
                  <div className="text-slate-500 flex items-center gap-1"><Cpu className="w-3 h-3" /> CPU</div>
                  <div className="text-slate-200 font-bold mt-0.5">{node.cpu_usage_pct}%</div>
                </div>
                <div className="p-2 rounded bg-dark-bg border border-dark-border">
                  <div className="text-slate-500 flex items-center gap-1"><HardDrive className="w-3 h-3" /> Mem</div>
                  <div className="text-slate-200 font-bold mt-0.5">{node.memory_usage_pct}%</div>
                </div>
              </div>

              <div className="text-[10px] text-slate-400">
                Pods ({nodePods.length}): {nodePods.map((p) => p.service_name).join(', ') || 'None'}
              </div>

              <div className="flex gap-2 pt-1">
                {node.status === 'Ready' ? (
                  <>
                    <button
                      onClick={() => handleNodeAction(node.node_name, 'fail')}
                      className="flex-1 py-1.5 rounded bg-rose-950/60 hover:bg-rose-900/60 border border-rose-800 text-rose-300 text-[10px] font-semibold flex items-center justify-center gap-1"
                    >
                      <AlertTriangle className="w-3 h-3" /> Fail Node
                    </button>
                    <button
                      onClick={() => handleNodeAction(node.node_name, 'drain')}
                      className="flex-1 py-1.5 rounded bg-amber-950/60 hover:bg-amber-900/60 border border-amber-800 text-amber-300 text-[10px] font-semibold"
                    >
                      Drain Pods
                    </button>
                  </>
                ) : (
                  <button
                    onClick={() => handleNodeAction(node.node_name, 'restore')}
                    className="w-full py-1.5 rounded bg-emerald-950/60 hover:bg-emerald-900/60 border border-emerald-800 text-emerald-300 text-[10px] font-semibold flex items-center justify-center gap-1"
                  >
                    <RotateCcw className="w-3 h-3" /> Restore Node
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Microservices Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {services.map((srv) => (
          <div key={srv.service_name} className="glass-panel p-4 rounded-xl border border-dark-border space-y-3 font-mono text-xs">
            <div className="flex items-start justify-between">
              <div>
                <div className="font-bold text-white text-sm">{srv.service_name}</div>
                <div className="text-[10px] text-slate-400">:{srv.port} &bull; Replicas: {srv.active_replicas}</div>
              </div>
              <HealthBadge status={srv.status} size="small" />
            </div>

            <div className="grid grid-cols-2 gap-2 text-[11px]">
              <div className="p-2 rounded bg-dark-bg border border-dark-border">
                <div className="text-slate-500">CPU / Mem</div>
                <div className="text-slate-200 font-bold">{srv.cpu_usage.toFixed(1)}% / {srv.memory_usage.toFixed(1)}%</div>
              </div>
              <div className="p-2 rounded bg-dark-bg border border-dark-border">
                <div className="text-slate-500">Latency / Err</div>
                <div className="text-slate-200 font-bold">{srv.latency_ms.toFixed(0)}ms / {srv.error_rate.toFixed(1)}%</div>
              </div>
            </div>

            <button
              onClick={() => setSelectedServiceLogs(srv.service_name)}
              className="w-full py-1.5 rounded bg-dark-bg hover:bg-dark-hover border border-dark-border text-slate-300 text-[11px] flex items-center justify-center gap-1.5"
            >
              <Terminal className="w-3.5 h-3.5 text-emerald-400" />
              <span>Inspect Container Logs</span>
            </button>
          </div>
        ))}
      </div>

      {selectedServiceLogs && (
        <LogsModal serviceName={selectedServiceLogs} onClose={() => setSelectedServiceLogs(null)} />
      )}
    </div>
  );
};
