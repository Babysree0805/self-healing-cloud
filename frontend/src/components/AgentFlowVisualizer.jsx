import React from 'react';
import {
  Activity,
  Search,
  Cpu,
  Terminal,
  CheckCircle2,
  AlertOctagon,
} from 'lucide-react';

export const AgentFlowVisualizer = ({ recentEvents = [] }) => {
  const nodes = [
    {
      id: 'observer',
      name: 'ObserverAgent',
      icon: Activity,
      desc: 'EWMA Z-Score & Probes',
    },
    {
      id: 'diagnostic',
      name: 'DiagnosticAgent',
      icon: Search,
      desc: 'Causal Graph, Logs & OTel',
    },
    {
      id: 'planner',
      name: 'PlannerAgent',
      icon: Cpu,
      desc: 'Risk, Blast Radius & Policy',
    },
    {
      id: 'action',
      name: 'ActionAgent',
      icon: Terminal,
      desc: 'Dry-Run & Idempotent K8s',
    },
    {
      id: 'validator',
      name: 'ValidatorAgent',
      icon: CheckCircle2,
      desc: 'Convergence Verification',
    },
    {
      id: 'escalation',
      name: 'EscalationAgent',
      icon: AlertOctagon,
      desc: 'HITL, Rollback & Paging',
    },
  ];

  const currentActiveName = recentEvents.length > 0 ? recentEvents[0].agent_name : 'ObserverAgent';

  return (
    <div className="glass-panel p-5 rounded-xl border border-dark-border space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <span>LangGraph 6-Agent Checkpointed Workflow</span>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800">
              STATEFUL CHECKPOINTER
            </span>
          </h3>
          <p className="text-xs text-slate-400">
            Monitoring &rarr; Anomaly &rarr; Causal RCA &rarr; Policy & Approval &rarr; Execution &rarr; Validation / Rollback / Escalation
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono text-slate-400">
          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          <span>6 Specialized Agents</span>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-6 gap-2.5">
        {nodes.map((node) => {
          const Icon = node.icon;
          const isActive = currentActiveName === node.name;
          return (
            <div
              key={node.id}
              className={`p-3 rounded-lg border transition-all flex flex-col items-center text-center relative ${
                isActive
                  ? 'bg-emerald-500/15 border-emerald-500 ring-1 ring-emerald-500/50 shadow-lg'
                  : 'bg-dark-card/80 border-dark-border'
              }`}
            >
              {isActive && (
                <span className="absolute -top-2 px-1.5 py-0.5 rounded bg-emerald-500 text-[9px] font-mono font-bold text-black uppercase">
                  ACTIVE
                </span>
              )}
              <div
                className={`w-8 h-8 rounded-lg flex items-center justify-center mb-1.5 ${
                  isActive
                    ? 'bg-emerald-500 text-black'
                    : 'bg-dark-hover text-slate-400 border border-dark-border'
                }`}
              >
                <Icon className="w-4 h-4" />
              </div>
              <div className="text-[11px] font-semibold text-slate-200">{node.name}</div>
              <div className="text-[10px] text-slate-400 font-mono mt-0.5">{node.desc}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
