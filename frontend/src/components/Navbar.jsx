import React, { useState, useEffect } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { useAuth } from '../context/AuthContext';
import { AlertTriangle, Cpu, ShieldCheck, User, Clock, Server, LogOut } from 'lucide-react';

export const Navbar = () => {
  const { overview, activeIncidents, isConnected, executionMode } = useTelemetry();
  const { user, logout } = useAuth();
  const [timeStr, setTimeStr] = useState('');

  useEffect(() => {
    const updateTime = () => {
      setTimeStr(new Date().toUTCString().slice(17, 25) + ' UTC');
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  const healthVal = overview ? overview.overall_health : '--';
  const nodesReady = overview ? `${overview.nodes_ready}/${overview.nodes_total}` : '--';

  return (
    <header className="h-16 border-b border-dark-border bg-dark-bg/95 backdrop-blur-md px-6 flex items-center justify-between sticky top-0 z-40">
      <div className="flex items-center gap-3">
        <div className="w-9 h-9 rounded-lg bg-gradient-to-tr from-emerald-600 to-teal-500 flex items-center justify-center shadow-lg shadow-emerald-500/20">
          <ShieldCheck className="w-5 h-5 text-white" />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <span className="font-bold text-base tracking-tight text-white">HEALOPS 2.0</span>
            <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800/60">
              {executionMode}
            </span>
          </div>
          <p className="text-[11px] text-slate-400 font-mono">
            Evidence-Grounded Autonomous Cloud Control Plane
          </p>
        </div>
      </div>

      <div className="hidden xl:flex items-center gap-4 text-xs font-mono">
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-dark-card border border-dark-border">
          <div className={`w-2 h-2 rounded-full ${overview?.overall_health > 80 ? 'bg-emerald-400' : 'bg-amber-400 animate-ping'}`} />
          <span className="text-slate-400">Health:</span>
          <span className="font-bold text-emerald-400">{healthVal}%</span>
        </div>

        <div className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-dark-card border border-dark-border">
          <Server className="w-3.5 h-3.5 text-cyan-400" />
          <span className="text-slate-400">Nodes:</span>
          <span className="font-bold text-slate-200">{nodesReady} Ready</span>
        </div>

        <div className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-dark-card border border-dark-border">
          <AlertTriangle className={`w-3.5 h-3.5 ${activeIncidents.length > 0 ? 'text-rose-400' : 'text-slate-500'}`} />
          <span className="text-slate-400">Open Incidents:</span>
          <span className={`font-bold ${activeIncidents.length > 0 ? 'text-rose-400' : 'text-slate-300'}`}>
            {activeIncidents.length}
          </span>
        </div>

        <div className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-dark-card border border-dark-border">
          <Cpu className="w-3.5 h-3.5 text-blue-400" />
          <span className="text-slate-400">CPU:</span>
          <span className="font-bold text-slate-200">{overview ? `${overview.avg_cpu_usage}%` : '--'}</span>
        </div>

        <div className="flex items-center gap-1.5 text-slate-400">
          <Clock className="w-3.5 h-3.5 text-slate-500" />
          <span>{timeStr}</span>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-mono ${isConnected ? 'bg-emerald-950/60 border-emerald-800/50 text-emerald-400' : 'bg-rose-950/60 border-rose-800/50 text-rose-400'}`}>
          <span className={`w-1.5 h-1.5 rounded-full ${isConnected ? 'bg-emerald-400 animate-pulse' : 'bg-rose-400'}`} />
          <span>{isConnected ? 'SSE STREAM LIVE' : 'OFFLINE'}</span>
        </div>

        {user && (
          <div className="flex items-center gap-2 pl-3 border-l border-dark-border">
            <div className="text-right hidden sm:block">
              <div className="text-xs font-semibold text-slate-200">{user.username}</div>
              <div className="text-[10px] font-mono text-emerald-400 uppercase">{user.role}</div>
            </div>
            <button
              onClick={logout}
              title="Sign Out"
              className="w-8 h-8 rounded-lg bg-dark-card border border-dark-border hover:border-rose-500/50 flex items-center justify-center text-slate-300 hover:text-rose-400 transition-colors"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
