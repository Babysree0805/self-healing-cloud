# HealOps 2.0 Experimental Evaluation & Benchmark Report

- **Generated (UTC)**: `2026-12-10T16:19:07.502322+00:00`
- **Deterministic Seed**: `42`
- **Trials per (Arm x Scenario)**: `10` (320 total trials)
- **Execution Environment**: HealOps 2.0 executed live against the compiled LangGraph workflow, `CausalRCAEngine`, OPA Rego `PolicyGuard`, and multi-node `k8s_controller` in deterministic simulation mode (`K8S_SIMULATION_MODE=true`). Native Kubernetes probe timings, Heuristic Automation, and HealOps 1.0 baselines were simulated in the same harness for controlled comparison.

## 1. Aggregate Comparison Across Arms

| Operational Arm | Mean MTTR (s) | Median p50 (s) | p95 (s) | p99 (s) | Precision | Recall | F1-Score | Recovery Success | Incorrect Remediation | Policy Violations | Human Escalation | Avg Tokens | Avg Cost (USD) | Mean Wall Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native Kubernetes | 49.39 | 60.00 | 60.00 | 60.00 | 0.875 | 0.750 | 0.792 | 37.5% | 62.5% | 0.0% | 0.0% | 0.0 | $0.000000 | 1.02 |
| Heuristic Automation | 19.90 | 19.39 | 35.00 | 35.00 | 0.875 | 0.750 | 0.792 | 42.5% | 57.5% | 25.0% | 0.0% | 0.0 | $0.000000 | 3.53 |
| HealOps 1.0 | 11.46 | 8.26 | 26.10 | 27.98 | 0.931 | 0.863 | 0.867 | 73.8% | 26.2% | 25.0% | 12.5% | 438.9 | $0.000210 | 22.18 |
| HealOps 2.0 | 0.50 | 0.50 | 0.50 | 0.59 | 1.000 | 1.000 | 1.000 | 100.0% | 0.0% | 0.0% | 12.5% | 509.8 | $0.000000 | 401.45 |

## 2. HealOps 2.0 Per-Scenario Breakdown

| Fault Scenario | Mean MTTR (s) | Mean F1 | Recovery Success (%) | Escalation Rate (%) | Mean Wall Latency (ms) | Avg Tokens |
|---|---:|---:|---:|---:|---:|---:|
| `pod_crash` | 0.51 | 1.000 | 100.0% | 0.0% | 436.77 | 497.4 |
| `memory_leak` | 0.50 | 1.000 | 100.0% | 0.0% | 418.69 | 495.0 |
| `network_partition` | 0.50 | 1.000 | 100.0% | 0.0% | 379.38 | 513.0 |
| `db_deadlock` | 0.50 | 1.000 | 100.0% | 0.0% | 371.72 | 508.0 |
| `cpu_spike` | 0.50 | 1.000 | 100.0% | 0.0% | 399.15 | 512.0 |
| `cascading_failure` | 0.51 | 1.000 | 100.0% | 0.0% | 396.89 | 499.6 |
| `simultaneous_faults` | 0.50 | 1.000 | 100.0% | 0.0% | 369.13 | 512.0 |
| `node_failure` | 0.50 | 1.000 | 100.0% | 100.0% | 439.90 | 541.0 |

## 3. Visualizations

![MTTR and F1 Comparison](results/mttr_and_f1_comparison.png)

![Latency and Escalation Comparison](results/latency_and_escalation.png)

## 4. Reproducibility & Honest Scope Notes

- **Important Timing Note (`K8S_SIMULATION_MODE=true`)**: HealOps 2.0's recorded ~0.50s MTTR measures live LangGraph orchestration, CausalRCAEngine scoring, Rego PolicyGuard checks, and SQLite persistence overhead (~400ms wall latency) using an in-memory Kubernetes controller (`k8s_controller`) without waiting for kubelet pod scheduling or container image pulls. By contrast, Native Kubernetes, Heuristic Automation, and HealOps 1.0 baselines model probe/pod restart timings (`initialDelaySeconds` + `periodSeconds * failureThreshold` from `k8s/03-microservices.yaml`). In live clusters, add pod readiness wait (~4-8s) to HealOps 2.0 MTTR.
- Raw trial records are stored in `benchmarks/results/raw_trials.csv` and aggregates in `benchmarks/results/summary_metrics.csv`.
- Live LLM network calls were disabled (`heuristic/evidence-grounded local scoring mode`); token counts and USD cost reflect recorded agent prompt/completion character-estimated telemetry stored in `llm_invocations`.
- Multi-node Kind/Docker cluster container timings could not be collected on this Windows workstation because Docker Engine and Kind binaries are unavailable locally.