import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import {
  telemetryApi,
  servicesApi,
  incidentsApi,
  agentsApi,
  chaosApi,
  k8sApi,
  recoveryApi,
} from '../services/api';

const TelemetryContext = createContext();

export const TelemetryProvider = ({ children }) => {
  const [overview, setOverview] = useState(null);
  const [services, setServices] = useState([]);
  const [pods, setPods] = useState([]);
  const [nodes, setNodes] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [activeIncidents, setActiveIncidents] = useState([]);
  const [incidentStats, setIncidentStats] = useState(null);
  const [agentEvents, setAgentEvents] = useState([]);
  const [checkpoints, setCheckpoints] = useState([]);
  const [activeFaults, setActiveFaults] = useState([]);
  const [proposals, setProposals] = useState([]);
  const [executionMode, setExecutionMode] = useState('AUTONOMOUS');
  const [telemetryHistory, setTelemetryHistory] = useState([]);
  const [isConnected, setIsConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchAllData = useCallback(async () => {
    try {
      const [
        ov,
        srvs,
        pdList,
        ndRes,
        incList,
        actIncList,
        incStats,
        agLogs,
        chkList,
        faults,
        propList,
      ] = await Promise.allSettled([
        telemetryApi.getOverview(),
        servicesApi.getAll(),
        telemetryApi.getPods(),
        k8sApi.getNodes(),
        incidentsApi.getAll(),
        incidentsApi.getActive(),
        incidentsApi.getStats(),
        agentsApi.getLiveStream(),
        agentsApi.getCheckpoints(),
        chaosApi.getActiveFaults(),
        recoveryApi.getProposals(),
      ]);

      if (ov.status === 'fulfilled' && ov.value) {
        setOverview(ov.value);
        if (ov.value.execution_mode) setExecutionMode(ov.value.execution_mode);
        const nowLabel = new Date().toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
        setTelemetryHistory((prev) => [
          ...prev.slice(-19),
          {
            time: nowLabel,
            cpu: ov.value.avg_cpu_usage,
            memory: ov.value.avg_memory_usage,
            reqs: ov.value.total_requests_per_sec,
            latency: ov.value.avg_latency_ms,
          },
        ]);
        setError(null);
      } else {
        setError('Unable to reach HealOps backend telemetry API');
      }

      if (srvs.status === 'fulfilled' && Array.isArray(srvs.value)) setServices(srvs.value);
      if (pdList.status === 'fulfilled' && Array.isArray(pdList.value)) setPods(pdList.value);
      if (ndRes.status === 'fulfilled' && Array.isArray(ndRes.value?.nodes)) setNodes(ndRes.value.nodes);
      if (incList.status === 'fulfilled' && Array.isArray(incList.value)) setIncidents(incList.value);
      if (actIncList.status === 'fulfilled' && Array.isArray(actIncList.value)) setActiveIncidents(actIncList.value);
      if (incStats.status === 'fulfilled' && incStats.value) setIncidentStats(incStats.value);
      if (chkList.status === 'fulfilled' && Array.isArray(chkList.value)) setCheckpoints(chkList.value);
      if (faults.status === 'fulfilled' && Array.isArray(faults.value)) setActiveFaults(faults.value);
      if (propList.status === 'fulfilled' && Array.isArray(propList.value)) setProposals(propList.value);

      if (agLogs.status === 'fulfilled' && Array.isArray(agLogs.value)) {
        setAgentEvents((prev) => {
          const combined = [...agLogs.value, ...prev];
          const unique = Array.from(
            new Map(
              combined.map((item) => [
                `${item.timestamp || ''}_${item.agent_name || ''}_${item.action || ''}`,
                item,
              ])
            ).values()
          );
          return unique.slice(0, 50);
        });
      }
      setIsConnected(true);
    } catch (err) {
      setError(err.message || 'Telemetry polling error');
      setIsConnected(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAllData();
    const interval = setInterval(fetchAllData, 3000);

    let eventSource = null;
    try {
      eventSource = new EventSource('/api/v1/stream/events');
      eventSource.onopen = () => setIsConnected(true);
      eventSource.onmessage = (event) => {
        try {
          if (!event.data) return;
          const parsed = JSON.parse(event.data);
          if (parsed.event_type === 'AGENT_STEP' && parsed.data) {
            setAgentEvents((prev) => [parsed.data, ...prev.slice(0, 49)]);
          } else if (
            ['INCIDENT_RESOLVED', 'INCIDENT_ESCALATED', 'APPROVAL_REQUIRED'].includes(parsed.event_type)
          ) {
            fetchAllData();
          }
        } catch (e) {
          // ignore keep-alive
        }
      };
    } catch (e) {
      // fallback polling
    }

    return () => {
      clearInterval(interval);
      if (eventSource) eventSource.close();
    };
  }, [fetchAllData]);

  return (
    <TelemetryContext.Provider
      value={{
        overview,
        services,
        pods,
        nodes,
        incidents,
        activeIncidents,
        incidentStats,
        agentEvents,
        checkpoints,
        activeFaults,
        proposals,
        executionMode,
        telemetryHistory,
        isConnected,
        loading,
        error,
        refreshData: fetchAllData,
      }}
    >
      {children}
    </TelemetryContext.Provider>
  );
};

export const useTelemetry = () => useContext(TelemetryContext);
