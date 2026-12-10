import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { AgentFlowVisualizer } from '../components/AgentFlowVisualizer';
import {
  Bot,
  Activity,
  Search,
  Cpu,
  Terminal,
  CheckCircle2,
  AlertOctagon,
  Radio,
  Clock,
  ShieldCheck,
} from 'lucide-react';

export const AgentActivityPage = () => {
  const { agentEvents, checkpoints } = useTelemetry();
  const [selectedAgentFilter, setSelectedAgentFilter] = useState('ALL');

  const agentIcons = {
    ObserverAgent: Activity,
    DiagnosticAgent: Search,
    PlannerAgent: Cpu,
    ActionAgent: Terminal,
    ValidatorAgent: CheckCircle2,
    EscalationAgent: AlertOctagon,
    HumanApprovalGate: ShieldCheck,
  };

  const agentNames = [
    'ALL',
    'ObserverAgent',
    'DiagnosticAgent',
    'PlannerAgent',
    'ActionAgent',
    'ValidatorAgent',
    'EscalationAgent',
  ];

  const filteredEvents = agentEvents.filter((ev) =>
    selectedAgentFilter === 'ALL' ? true : ev.agent_name === selectedAgentFilter
  );

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <Bot className="w-5 h-5 text-emerald-400" />
            <span>Agent Activity & Workflow Checkpoints</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Six-agent LangGraph execution stream, decision latency, retry counts, and persisted checkpoints
          </p>
        </div>
      </div>

      <AgentFlowVisualizer recentEvents={agentEvents} />

      {/* Persisted LangGraph Workflow Checkpoints */}
      <div className="glass-panel p-4 rounded-xl border border-dark-border space-y-3">
        <div className="text-xs font-mono text-slate-300 font-bold uppercase tracking-wider">
          LangGraph Persistent Thread Checkpoints ({checkpoints.length})
        </div>
        {checkpoints.length === 0 ? (
          <div className="text-xs font-mono text-slate-500 py-4 text-center">
            No workflow checkpoints recorded yet.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono text-xs">
            {checkpoints.slice(0, 6).map((cp) => (
              <div key={cp.incident_id} className="p-3 rounded-lg bg-dark-bg border border-dark-border space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-white">{cp.incident_id}</span>
                  <span className="px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-400 text-[10px]">
                    {cp.workflow_status}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400">
                  Node: <span className="text-slate-200">{cp.current_node}</span> &bull; Retries: {cp.retry_count}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {agentNames.map((ag) => (
          <button
            key={ag}
            onClick={() => setSelectedAgentFilter(ag)}
            className={`px-3 py-1 rounded-lg text-xs font-mono transition-all ${
              selectedAgentFilter === ag
                ? 'bg-emerald-600 text-white font-semibold'
                : 'bg-dark-card border border-dark-border text-slate-400 hover:text-slate-200'
            }`}
          >
            {ag}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        <div className="text-xs font-mono text-slate-400 uppercase tracking-wider flex items-center gap-2">
          <Radio className="w-3.5 h-3.5 text-emerald-400" />
          <span>Real-Time Agent Decisions ({filteredEvents.length})</span>
        </div>

        {filteredEvents.length === 0 ? (
          <div className="glass-panel p-8 text-center rounded-xl border border-dark-border font-mono text-xs text-slate-400">
            No agent step events recorded for current filter. Trigger a fault in Chaos Simulation Lab to observe live transitions.
          </div>
        ) : (
          <div className="space-y-2.5">
            {filteredEvents.map((step, idx) => {
              const Icon = agentIcons[step.agent_name] || Bot;
              return (
                <div key={idx} className="glass-panel p-4 rounded-xl border border-dark-border space-y-2 font-mono text-xs">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Icon className="w-4 h-4 text-emerald-400" />
                      <span className="font-bold text-white">{step.agent_name}</span>
                      <span className="px-2 py-0.5 rounded bg-dark-bg border border-dark-border text-[10px] text-slate-300">
                        {step.action}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 text-[11px] text-slate-400">
                      {step.latency_ms && (
                        <span className="flex items-center gap-1 text-emerald-400">
                          <Clock className="w-3 h-3" /> {step.latency_ms}ms
                        </span>
                      )}
                      <span>{step.timestamp ? new Date(step.timestamp).toLocaleTimeString() : ''}</span>
                    </div>
                  </div>
                  <div className="text-slate-300 leading-relaxed">{step.reasoning}</div>
                  <div className="text-[11px] text-emerald-400 font-semibold">Outcome: {step.result}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
