# Contributing to HealOps 2.0

Thank you for helping improve **HealOps 2.0 — Evidence-Grounded Autonomous Cloud Operations Platform**.

## Development Setup

### Prerequisites
- Python 3.12+
- Node.js 20+ and npm 10+
- Optional: Docker & Docker Compose, Kind (`v0.22+`), Helm (`v3+`), `kubectl`

### 1. Backend Setup
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy ..\.env.example .env   # or cp ../.env.example .env on Unix
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Control Plane
```bash
cd frontend
npm install
npm run dev
```

### 3. Running Tests & Benchmarks
```bash
# Backend unit, workflow, policy, and API integration tests
cd backend
python -m pytest -v

# Frontend production build check
cd ../frontend
npm run build

# Reproducible evaluation benchmark
cd ..
python benchmarks/run_benchmark.py --trials 10 --seed 42
```

## Contribution Guidelines

1. **Preserve Policy & RBAC Boundaries**: Any new Kubernetes remediation verb must be registered in `policies/healops.rego`, `PolicyGuard`, and `K8sClusterController` with explicit risk/blast-radius classification and rollback support.
2. **Evidence-Grounded Diagnostics**: Diagnostic changes must cite telemetry anomalies, OTel spans, dependency topology paths, or parsed log lines rather than ungrounded heuristics.
3. **Database Schema Changes**: Add an Alembic revision under `backend/alembic/versions/` whenever modifying SQLAlchemy models.
4. **Tests First**: Include pytest coverage for failure paths, policy blocks, retries, or rollbacks alongside feature changes.
5. **No Secrets or Fabricated Results**: Never commit `.env` files, credentials, or synthetic benchmark figures.

## Attribution

HealOps 2.0 builds upon the foundational research paper *"HealOps: Agentic Fault Diagnosis and Autonomous Recovery for Kubernetes-Based Cloud Infrastructure"* by **Baby Sree Gangarapu**, **Hindupur Raghavender Vardhan**, **Yeddula Likitha Reddy**, and **Chintakunta Sai Jagruth** (Amrita School of Artificial Intelligence, Coimbatore, India). Please preserve author attribution in derivative documentation.
