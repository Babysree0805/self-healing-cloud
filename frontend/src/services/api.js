import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_URL
  ? `${import.meta.env.VITE_API_URL.replace(/\/+$/, '')}/api/v1`
  : '/api/v1';

const apiClient = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('sre_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export const authApi = {
  login: async (username, password) => {
    const res = await apiClient.post('/auth/login', { username, password });
    return res.data;
  },
  getCurrentUser: async () => {
    const res = await apiClient.get('/auth/me');
    return res.data;
  },
};

export const telemetryApi = {
  getOverview: async () => (await apiClient.get('/telemetry/overview')).data,
  getPods: async () => (await apiClient.get('/telemetry/pods')).data,
};

export const k8sApi = {
  getNodes: async () => (await apiClient.get('/k8s/nodes')).data,
  getPods: async () => (await apiClient.get('/k8s/pods')).data,
  getClusterHealth: async () => (await apiClient.get('/k8s/cluster/health')).data,
  failNode: async (nodeName) => (await apiClient.post(`/k8s/nodes/${nodeName}/fail`)).data,
  restoreNode: async (nodeName) => (await apiClient.post(`/k8s/nodes/${nodeName}/restore`)).data,
  drainNode: async (nodeName) => (await apiClient.post(`/k8s/nodes/${nodeName}/drain`)).data,
};

export const servicesApi = {
  getAll: async () => (await apiClient.get('/services/')).data,
  getLogs: async (serviceName) => (await apiClient.get(`/services/${serviceName}/logs`)).data,
};

export const incidentsApi = {
  getAll: async () => (await apiClient.get('/incidents/')).data,
  getActive: async () => (await apiClient.get('/incidents/active')).data,
  getStats: async () => (await apiClient.get('/incidents/stats')).data,
  getById: async (id) => (await apiClient.get(`/incidents/${id}`)).data,
};

export const agentsApi = {
  getLogs: async () => (await apiClient.get('/agents/logs')).data,
  getLiveStream: async () => (await apiClient.get('/agents/live-stream')).data,
  getCheckpoints: async () => (await apiClient.get('/agents/checkpoints')).data,
  triggerManualHeal: async (serviceName) =>
    (await apiClient.post(`/agents/trigger-heal/${serviceName}`)).data,
};

export const chaosApi = {
  injectFault: async (
    serviceName,
    failureType,
    intensity = 1.0,
    durationSeconds = 60,
    simulateValidationFailure = false
  ) => {
    const res = await apiClient.post('/chaos/inject', {
      service_name: serviceName,
      failure_type: failureType,
      intensity,
      duration_seconds: durationSeconds,
      simulate_validation_failure: simulateValidationFailure,
    });
    return res.data;
  },
  clearFault: async (serviceName) => (await apiClient.post(`/chaos/clear/${serviceName}`)).data,
  resetAll: async () => (await apiClient.post('/chaos/reset-all')).data,
  getActiveFaults: async () => (await apiClient.get('/chaos/active-faults')).data,
};

export const recoveryApi = {
  getMode: async () => (await apiClient.get('/recovery/mode')).data,
  setMode: async (mode) => (await apiClient.put('/recovery/mode', { mode })).data,
  getProposals: async () => (await apiClient.get('/recovery/proposals')).data,
  approve: async (incidentId, reason = '') =>
    (await apiClient.post(`/recovery/${incidentId}/approve`, { reason })).data,
  reject: async (incidentId, reason = '') =>
    (await apiClient.post(`/recovery/${incidentId}/reject`, { reason })).data,
};

export const rcaApi = {
  getTopology: async () => (await apiClient.get('/rca/topology')).data,
  getTraces: async (serviceName = null, limit = 80) =>
    (await apiClient.get('/rca/traces', { params: { service_name: serviceName || undefined, limit } })).data,
  diagnose: async (payload) => (await apiClient.post('/rca/diagnose', payload)).data,
};

export const memoryApi = {
  getAll: async (limit = 50) => (await apiClient.get('/memory/', { params: { limit } })).data,
  search: async (payload) => (await apiClient.post('/memory/search', payload)).data,
};

export const aiMetricsApi = {
  getSummary: async () => (await apiClient.get('/ai-metrics/')).data,
};

export const auditApi = {
  getLogs: async (limit = 100) => (await apiClient.get('/audit/', { params: { limit } })).data,
  verifyChain: async () => (await apiClient.get('/audit/verify')).data,
};

export const knowledgeBaseApi = {
  getAll: async () => (await apiClient.get('/knowledge-base/')).data,
  getStats: async () => (await apiClient.get('/knowledge-base/stats')).data,
};

export default apiClient;
