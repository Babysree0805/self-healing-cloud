# HealOps 2.0 Deployment Guide

HealOps 2.0 supports local Python execution, full observability container deployment via Docker Compose, and multi-node Kubernetes deployment via raw manifests or Helm.

## 1. Environment Configuration

Copy the template before starting any deployment mode:

```bash
cp .env.example .env
```

Key environment variables (see `.env.example` for full list):
- `APP_ENV`: `development` or `production` (`production` requires an explicit non-default `SECRET_KEY`).
- `DATABASE_URL`: PostgreSQL URL (`postgresql://...`) or SQLite URL (`sqlite:///./self_healing_cloud.db`).
- `EXECUTION_MODE`: `OBSERVE`, `ASSISTED` (default), or `AUTONOMOUS`.
- `K8S_SIMULATION_MODE`: `true` for standalone simulator mode; `false` inside a real Kubernetes cluster with ServiceAccount RBAC.
- `POLICY_REGO_PATH`: Path to `policies/healops.rego`.
- `LLM_PROVIDER` / `OPENAI_API_KEY` / `GOOGLE_API_KEY`: Optional external LLM provider settings (deterministic local evidence engine runs cleanly offline when unset).

## 2. Local Development Deployment (No Docker Required)

### Backend Control Plane
```bash
cd backend
python -m venv .venv
# Activate venv, then:
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Verify health:
- Swagger UI: `http://localhost:8000/docs`
- Liveness / Readiness: `http://localhost:8000/healthz`, `http://localhost:8000/readyz`
- Embedded SRE Dashboard (after building static bundle): `http://localhost:8000/sre/`
- Target Ride-Hailing UI: `http://localhost:8000/app/`

### Frontend Dev Server (Hot Reload)
```bash
cd frontend
npm install
npm run dev
```

## 3. Docker Compose Full Observability Stack

`docker-compose.yml` provisions PostgreSQL, FastAPI HealOps Control Plane, React/Vite or static UI, OpenTelemetry Collector, Prometheus, Loki, and Grafana:

```bash
cp .env.example .env
docker compose up --build -d
```

Check container status and endpoints:
- Control Plane API: `http://localhost:8000/docs`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (datasources provisioned from `observability/grafana-datasources.yaml`)
- Loki: `http://localhost:3100/ready`
- OTel Collector gRPC/HTTP: ports `4317` / `4318`

## 4. Multi-Node Kubernetes Deployment (Kind & Helm)

### Create 3-Worker Kind Cluster
`k8s/kind-multi-node.yaml` defines 1 control-plane node and 3 worker nodes labeled with `topology.kubernetes.io/zone=az-1..az-3`:

```bash
kind create cluster --name healops-multinode --config k8s/kind-multi-node.yaml
kubectl get nodes --show-labels
```

### Deploy Using Helm Chart (`helm/healops`)
1. Provide real secrets outside Git (do **not** commit credentials):
   ```bash
   helm upgrade --install healops ./helm/healops \
     --namespace ride-hailing-system \
     --create-namespace \
     --set secrets.jwtSecretKey="REPLACE_WITH_STRONG_SECRET" \
     --set secrets.postgresPassword="REPLACE_WITH_DB_PASSWORD" \
     --set controlPlane.executionMode="ASSISTED"
   ```
2. Verify pods, HPA, and least-privilege ServiceAccount RBAC:
   ```bash
   kubectl get pods,nodes,hpa,role,rolebinding -n ride-hailing-system
   ```

### Deploy Raw Manifests (`k8s/`)
```bash
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmap-secrets.yaml
kubectl apply -f k8s/02-postgres.yaml
kubectl apply -f k8s/03-microservices.yaml
kubectl apply -f k8s/04-api-gateway.yaml
kubectl apply -f k8s/05-agent-system.yaml
kubectl apply -f k8s/06-hpa.yaml
kubectl apply -f k8s/08-ingress.yaml
```

> **Note on Environment Verification**: On the development workstation used for this build, `docker`, `kind`, and `helm` runtime engines were not running/installed locally, so live multi-container Docker Compose and Kind cluster scheduling were validated via schema/YAML inspection and Python multi-node controller unit tests (`backend/tests/test_multinode_k8s.py`) rather than against a live Kind daemon.
