import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Server,
  AlertOctagon,
  Bot,
  GitBranch,
  ShieldAlert,
  History,
  Coins,
  FileCheck2,
  Zap,
  BookOpen,
} from 'lucide-react';
import { useTelemetry } from '../context/TelemetryContext';

export const Sidebar = () => {
  const { activeIncidents, activeFaults, proposals } = useTelemetry();
  const pendingApprovals = proposals.filter((p) => p.approval_status === 'PENDING').length;

  const navItems = [
    { to: '/', label: 'Overview Dashboard', icon: LayoutDashboard },
    { to: '/microservices', label: 'Cluster & Nodes', icon: Server },
    {
      to: '/incidents',
      label: 'Incident Management',
      icon: AlertOctagon,
      badge: activeIncidents.length > 0 ? activeIncidents.length : null,
      badgeColor: 'bg-rose-500 text-white',
    },
    { to: '/agents', label: 'Agent Activity', icon: Bot },
    { to: '/rca', label: 'Root Cause Explorer', icon: GitBranch },
    {
      to: '/recovery',
      label: 'Recovery Management',
      icon: ShieldAlert,
      badge: pendingApprovals > 0 ? pendingApprovals : null,
      badgeColor: 'bg-amber-500 text-black',
    },
    { to: '/history', label: 'Historical Incidents', icon: History },
    { to: '/ai-metrics', label: 'AI Performance & Cost', icon: Coins },
    { to: '/audit', label: 'Audit & Security', icon: FileCheck2 },
    {
      to: '/chaos',
      label: 'Chaos Simulation Lab',
      icon: Zap,
      badge: activeFaults.length > 0 ? 'ACTIVE' : null,
      badgeColor: 'bg-amber-500 text-black',
    },
    { to: '/knowledge-base', label: 'Playbook Registry', icon: BookOpen },
  ];

  return (
    <aside className="w-64 border-r border-dark-border bg-dark-card/60 backdrop-blur-md flex flex-col justify-between p-4 min-h-[calc(100vh-4rem)] shrink-0">
      <div className="space-y-4">
        <div className="text-[10px] font-bold font-mono tracking-wider uppercase text-slate-400 px-3">
          HealOps 2.0 Control Plane
        </div>
        <nav className="space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-all ${
                    isActive
                      ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 shadow-sm'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-dark-hover'
                  }`
                }
              >
                <div className="flex items-center gap-2.5">
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </div>
                {item.badge && (
                  <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded font-bold ${item.badgeColor}`}>
                    {item.badge}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="p-3 rounded-lg bg-dark-bg border border-dark-border text-[11px] font-mono space-y-1.5">
        <div className="text-slate-400 uppercase text-[10px]">Target Microservices</div>
        <div className="text-slate-200 font-semibold">Ride-Hailing Cloud (8 Pods)</div>
        <div className="text-[10px] text-slate-500">Multi-Node Kind / K8s Runtime</div>
      </div>
    </aside>
  );
};
