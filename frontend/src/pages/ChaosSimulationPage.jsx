import React, { useState } from 'react';
import { useTelemetry } from '../context/TelemetryContext';
import { chaosApi } from '../services/api';
import { Zap, Cpu, Database, Flame, TrendingUp, WifiOff, ServerCrash, RotateCcw } from 'lucide-react';

export const ChaosSimulationPage = () => {
  const { services, activeFaults, refreshData } = useTelemetry();
  const [selectedService, setSelectedService] = useState('trip-service');
  const [simulateValFail, setSimulateValFail] = useState(false);
  const [injectingType, setInjectingType] = useState(null);
  const [notification, setNotification] = useState(null);

  const chaosActions = [
    { id: 'CPU_SPIKE', title: 'CPU Core Saturation', desc: 'Saturates compute threads past 95% CFS quota.', icon: Cpu },
    { id: 'MEMORY_LEAK', title: 'Heap Memory Leak', desc: 'Unbounded heap allocation approaching OOMKill.', icon: Flame },
    { id: 'SERVICE_CRASH', title: 'Container CrashLoopBackOff', desc: 'Injects fatal SIGSEGV container termination.', icon: Zap },
    { id: 'TRAFFIC_OVERLOAD', title: 'Ingress Traffic Overload', desc: '500+ RPS surge overflowing request queue (429).', icon: TrendingUp },
    { id: 'DB_BOTTLENECK', title: 'PostgreSQL Deadlock', desc: 'Connection pool exhaustion (100/100) causing 500s.', icon: Database },
    { id: 'NETWORK_PARTITION', title: 'Network Partition', desc: '45% packet drop & 504 Gateway Timeouts.', icon: WifiOff },
    { id: 'NODE_FAILURE', title: 'Worker Node Failure', desc: 'Marks host worker node NotReady across multi-node cluster.', icon: ServerCrash },
  ];

  const handleInject = async (type) => {
    setInjectingType(type);
    try {
      const targetService = type === 'DB_BOTTLENECK' ? 'auth-service' : selectedService;
      const res = await chaosApi.injectFault(targetService, type, 1.0, 60, simulateValFail);
      setNotification({ type: 'SUCCESS', message: res.message });
      refreshData();
    } catch (e) {
      setNotification({
        type: 'ERROR',
        message: e.response?.data?.detail || `Failed to inject fault: ${e.message}`,
      });
    } finally {
      setInjectingType(null);
    }
  };

  const handleResetAll = async () => {
    try {
      await chaosApi.resetAll();
      setNotification({ type: 'SUCCESS', message: 'All active faults cleared and nodes restored.' });
      refreshData();
    } catch (e) {
      setNotification({ type: 'ERROR', message: e.response?.data?.detail || e.message });
    }
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
            <Zap className="w-5 h-5 text-amber-400" />
            <span>Controlled Chaos Simulation Lab</span>
          </h1>
          <p className="text-xs text-slate-400 font-mono mt-0.5">
            Inject microservice or node faults to test LangGraph orchestration, Causal RCA, PolicyGuard, and Rollback
          </p>
        </div>

        <button
          onClick={handleResetAll}
          className="px-3 py-1.5 rounded-lg bg-dark-card border border-dark-border hover:border-emerald-500 text-xs font-mono text-slate-200 flex items-center gap-1.5"
        >
          <RotateCcw className="w-3.5 h-3.5" /> Reset All Faults
        </button>
      </div>

      {notification && (
        <div className={`p-3 rounded-lg border text-xs font-mono ${
          notification.type === 'SUCCESS'
            ? 'bg-emerald-950/60 border-emerald-700 text-emerald-300'
            : 'bg-rose-950/60 border-rose-700 text-rose-300'
        }`}>
          {notification.message}
        </div>
      )}

      <div className="glass-panel p-4 rounded-xl border border-dark-border flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
        <div className="flex items-center gap-3">
          <span className="text-slate-400">Target Microservice:</span>
          <select
            value={selectedService}
            onChange={(e) => setSelectedService(e.target.value)}
            className="bg-dark-bg border border-dark-border rounded-lg px-3 py-1.5 text-slate-200"
          >
            {(services.length > 0 ? services : [{ service_name: 'trip-service' }, { service_name: 'ride-service' }, { service_name: 'driver-service' }, { service_name: 'auth-service' }, { service_name: 'pricing-service' }, { service_name: 'location-service' }]).map((s) => (
              <option key={s.service_name} value={s.service_name}>{s.service_name}</option>
            ))}
          </select>
        </div>

        <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={simulateValFail}
            onChange={(e) => setSimulateValFail(e.target.checked)}
            className="rounded border-dark-border"
          />
          <span>Simulate Validation Failure (Tests Automatic Rollback & Escalation)</span>
        </label>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {chaosActions.map((act) => {
          const Icon = act.icon;
          const isActive = activeFaults.some((f) => f.failure_type === act.id);
          return (
            <div key={act.id} className={`glass-panel p-4 rounded-xl border space-y-3 ${isActive ? 'border-amber-500' : 'border-dark-border'}`}>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Icon className="w-4 h-4 text-emerald-400" />
                  <h3 className="font-bold text-sm text-white">{act.title}</h3>
                </div>
                {isActive && <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500 text-black font-bold">ACTIVE</span>}
              </div>
              <p className="text-xs text-slate-400 font-mono">{act.desc}</p>
              <button
                onClick={() => handleInject(act.id)}
                disabled={injectingType === act.id}
                className="w-full py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-mono font-semibold transition-colors"
              >
                {injectingType === act.id ? 'Injecting...' : `Inject ${act.id}`}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
