import React, { useEffect, useState } from 'react';
import { memoryApi } from '../services/api';
import { History, Search } from 'lucide-react';

export const HistoricalIncidentsPage = () => {
  const [memories, setMemories] = useState([]);
  const [searchResults, setSearchResults] = useState(null);
  const [serviceName, setServiceName] = useState('trip-service');
  const [signature, setSignature] = useState('UNBOUNDED_HEAP_MEMORY_LEAK');
  const [queryText, setQueryText] = useState('heap memory cache leak OOM');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    memoryApi
      .getAll()
      .then((res) => setMemories(Array.isArray(res) ? res : []))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const handleSearch = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const res = await memoryApi.search({
        service_name: serviceName,
        error_signature: signature,
        root_cause: queryText,
        top_k: 5,
      });
      setSearchResults(Array.isArray(res) ? res : []);
    } catch (err) {
      setError(err.message);
    }
  };

  const rows = searchResults !== null ? searchResults : memories;

  return (
    <div className="space-y-6 pb-12">
      <div>
        <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2.5">
          <History className="w-5 h-5 text-emerald-400" />
          <span>Historical Incident Memory & Semantic Retrieval</span>
        </h1>
        <p className="text-xs text-slate-400 font-mono mt-0.5">
          Vector similarity retrieval over resolved, rolled-back, failed, and human-approved remediation records
        </p>
      </div>

      <form onSubmit={handleSearch} className="glass-panel p-4 rounded-xl border border-dark-border grid grid-cols-1 md:grid-cols-4 gap-3 font-mono text-xs">
        <input
          type="text"
          value={serviceName}
          onChange={(e) => setServiceName(e.target.value)}
          placeholder="Service name"
          className="bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-slate-200"
        />
        <input
          type="text"
          value={signature}
          onChange={(e) => setSignature(e.target.value)}
          placeholder="Error signature"
          className="bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-slate-200"
        />
        <input
          type="text"
          value={queryText}
          onChange={(e) => setQueryText(e.target.value)}
          placeholder="Root cause / symptom query..."
          className="bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-slate-200"
        />
        <div className="flex gap-2">
          <button
            type="submit"
            className="flex-1 py-2 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center justify-center gap-1.5"
          >
            <Search className="w-3.5 h-3.5" /> Similarity Search
          </button>
          {searchResults !== null && (
            <button
              type="button"
              onClick={() => setSearchResults(null)}
              className="px-3 py-2 rounded-lg bg-dark-bg border border-dark-border text-slate-300"
            >
              Reset
            </button>
          )}
        </div>
      </form>

      {error && <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-800 text-xs font-mono text-rose-300">{error}</div>}

      {loading ? (
        <div className="p-10 text-center font-mono text-xs text-slate-400">Loading historical incident memory...</div>
      ) : rows.length === 0 ? (
        <div className="glass-panel p-10 text-center rounded-xl border border-dark-border font-mono text-xs text-slate-400">
          No historical incident memories found.
        </div>
      ) : (
        <div className="space-y-3">
          {rows.map((m) => (
            <div key={m.memory_id} className="glass-panel p-4 rounded-xl border border-dark-border space-y-2 font-mono text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-white">{m.incident_id}</span>
                  <span className="text-emerald-400 font-semibold">{m.service_name}</span>
                  <span className="px-2 py-0.5 rounded bg-dark-bg border border-dark-border text-amber-300 text-[10px]">
                    {m.error_signature}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {m.similarity_score !== undefined && (
                    <span className="px-2 py-0.5 rounded bg-blue-950 text-blue-300 border border-blue-800 text-[10px]">
                      Similarity: {(m.similarity_score * 100).toFixed(1)}%
                    </span>
                  )}
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                    m.outcome === 'RESOLVED' ? 'bg-emerald-950 text-emerald-400 border border-emerald-800' : 'bg-rose-950 text-rose-400 border border-rose-800'
                  }`}>
                    {m.outcome} ({m.mttr_seconds}s)
                  </span>
                </div>
              </div>
              <div className="text-slate-300">{m.root_cause}</div>
              <div className="text-[11px] text-slate-400">
                Action: <strong className="text-slate-200">{m.remediation_action}</strong> &bull; Operator Decision: {m.operator_decision}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
