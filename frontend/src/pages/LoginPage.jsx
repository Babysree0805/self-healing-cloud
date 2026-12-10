import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Shield, Lock, User, ShieldCheck, ArrowRight, Eye } from 'lucide-react';

export const LoginPage = () => {
  const [username, setUsername] = useState('sre_lead');
  const [password, setPassword] = useState('password123');
  const [error, setError] = useState('');
  const { login, loading } = useAuth();
  const navigate = useNavigate();

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    const res = await login(username, password);
    if (res.success) {
      navigate('/');
    } else {
      setError(res.error || 'Invalid credentials');
    }
  };

  const handleQuickRole = async (u) => {
    setUsername(u);
    setPassword('password123');
    setError('');
    const res = await login(u, 'password123');
    if (res.success) navigate('/');
    else setError(res.error || 'Login failed');
  };

  return (
    <div className="min-h-screen bg-[#0B0F19] flex items-center justify-center p-4 relative overflow-hidden">
      <div className="max-w-md w-full glass-panel border border-dark-border rounded-2xl p-8 shadow-2xl relative z-10 space-y-6">
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-xl bg-gradient-to-tr from-emerald-600 to-teal-500 mx-auto flex items-center justify-center shadow-lg">
            <ShieldCheck className="w-6 h-6 text-white" />
          </div>
          <h2 className="text-xl font-bold text-white tracking-tight">HealOps 2.0 Control Plane</h2>
          <p className="text-xs text-slate-400 font-mono">
            Evidence-Grounded Autonomous Cloud Operations
          </p>
        </div>

        <div className="space-y-1.5">
          <div className="text-[10px] font-mono text-slate-400 uppercase text-center font-bold tracking-wider">
            Quick RBAC Role Sign-In (Real JWT Auth)
          </div>
          <div className="grid grid-cols-3 gap-2">
            <button
              type="button"
              onClick={() => handleQuickRole('admin')}
              className="p-2.5 rounded-xl border border-dark-border bg-dark-bg hover:border-emerald-500/50 text-center transition-all"
            >
              <Shield className="w-4 h-4 mx-auto mb-1 text-emerald-400" />
              <div className="font-semibold text-xs text-slate-200">admin</div>
              <div className="text-[9px] font-mono text-slate-500">Full Control</div>
            </button>
            <button
              type="button"
              onClick={() => handleQuickRole('sre_lead')}
              className="p-2.5 rounded-xl border border-dark-border bg-dark-bg hover:border-blue-500/50 text-center transition-all"
            >
              <User className="w-4 h-4 mx-auto mb-1 text-blue-400" />
              <div className="font-semibold text-xs text-slate-200">sre_lead</div>
              <div className="text-[9px] font-mono text-slate-500">Approve & Ops</div>
            </button>
            <button
              type="button"
              onClick={() => handleQuickRole('viewer_ops')}
              className="p-2.5 rounded-xl border border-dark-border bg-dark-bg hover:border-slate-500/50 text-center transition-all"
            >
              <Eye className="w-4 h-4 mx-auto mb-1 text-slate-400" />
              <div className="font-semibold text-xs text-slate-200">viewer_ops</div>
              <div className="text-[9px] font-mono text-slate-500">Read-Only</div>
            </button>
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-800 text-rose-300 text-xs font-mono">
            {error}
          </div>
        )}

        <form onSubmit={handleLogin} className="space-y-4 text-xs font-mono">
          <div>
            <label className="block text-slate-400 mb-1.5 uppercase text-[10px] tracking-wider">Username</label>
            <div className="relative">
              <User className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full bg-dark-bg border border-dark-border rounded-lg pl-9 pr-3 py-2 text-slate-200 focus:outline-none focus:border-emerald-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-slate-400 mb-1.5 uppercase text-[10px] tracking-wider">Password</label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full bg-dark-bg border border-dark-border rounded-lg pl-9 pr-3 py-2 text-slate-200 focus:outline-none focus:border-emerald-500"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 px-4 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center justify-center gap-2 transition-all"
          >
            <span>{loading ? 'Authenticating...' : 'Sign In with JWT'}</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>
      </div>
    </div>
  );
};
