import math
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional


class RollingMetricWindow:
    """EWMA + rolling 30-point statistical window for multivariate anomaly detection."""

    def __init__(self, maxlen: int = 30, alpha: float = 0.25):
        self.maxlen = maxlen
        self.alpha = alpha
        # Seed baseline nominal telemetry so z-scores are immediately well-calibrated
        self.cpu: Deque[float] = deque([18.0 + (i % 3) for i in range(15)], maxlen=maxlen)
        self.memory: Deque[float] = deque([27.0 + (i % 3) for i in range(15)], maxlen=maxlen)
        self.latency: Deque[float] = deque([40.0 + (i % 5) * 2.0 for i in range(15)], maxlen=maxlen)
        self.error_rate: Deque[float] = deque([0.05 * (i % 2) for i in range(15)], maxlen=maxlen)
        self.first_anomaly_ts: Optional[float] = None
        self.ewma_cpu: float = 19.0
        self.ewma_mem: float = 28.0
        self.ewma_lat: float = 44.0
        self.ewma_err: float = 0.02

    @staticmethod
    def _mean_std(values: Deque[float], min_std: float) -> tuple[float, float]:
        n = len(values)
        if n == 0:
            return 0.0, min_std
        mean = sum(values) / n
        var = sum((x - mean) ** 2 for x in values) / max(1, n)
        std = max(math.sqrt(var), min_std)
        return mean, std

    def evaluate_and_record(
        self,
        cpu: float,
        memory: float,
        latency: float,
        error_rate: float,
        pod_status: str = "Running",
        z_threshold: float = 3.0,
        record: bool = True,
    ) -> Dict[str, Any]:
        mean_cpu, std_cpu = self._mean_std(self.cpu, min_std=3.0)
        mean_mem, std_mem = self._mean_std(self.memory, min_std=3.0)
        mean_lat, std_lat = self._mean_std(self.latency, min_std=15.0)
        mean_err, std_err = self._mean_std(self.error_rate, min_std=0.5)

        z_cpu = max(0.0, (cpu - mean_cpu) / std_cpu)
        z_mem = max(0.0, (memory - mean_mem) / std_mem)
        z_lat = max(0.0, (latency - mean_lat) / std_lat)
        z_err = max(0.0, (error_rate - mean_err) / std_err)

        # Compute monotonic memory growth slope over recent samples + new point
        recent_mem = list(self.memory)[-5:] + [memory]
        mem_slope = (recent_mem[-1] - recent_mem[0]) / max(1, len(recent_mem) - 1)

        # Multivariate composite anomaly score
        multivariate_score = math.sqrt(z_cpu ** 2 + z_mem ** 2 + z_lat ** 2 + z_err ** 2)
        max_z = max(z_cpu, z_mem, z_lat, z_err)

        pod_failed = pod_status in {"CrashLoopBackOff", "OOMKilled", "Error", "Unknown"}
        is_anomalous = (
            max_z >= z_threshold
            or cpu >= 80.0
            or memory >= 80.0
            or latency >= 500.0
            or error_rate >= 5.0
            or pod_failed
        )

        now = time.time()
        if is_anomalous:
            if self.first_anomaly_ts is None:
                self.first_anomaly_ts = now
        else:
            self.first_anomaly_ts = None

        # Only append baseline nominal samples into rolling baseline to avoid poisoning mean/std
        if record and not is_anomalous:
            self.cpu.append(cpu)
            self.memory.append(memory)
            self.latency.append(latency)
            self.error_rate.append(error_rate)
            self.ewma_cpu = self.alpha * cpu + (1 - self.alpha) * self.ewma_cpu
            self.ewma_mem = self.alpha * memory + (1 - self.alpha) * self.ewma_mem
            self.ewma_lat = self.alpha * latency + (1 - self.alpha) * self.ewma_lat
            self.ewma_err = self.alpha * error_rate + (1 - self.alpha) * self.ewma_err

        return {
            "is_anomalous": is_anomalous,
            "max_z_score": round(max_z, 2),
            "multivariate_score": round(multivariate_score, 2),
            "z_scores": {
                "cpu": round(z_cpu, 2),
                "memory": round(z_mem, 2),
                "latency": round(z_lat, 2),
                "error_rate": round(z_err, 2),
            },
            "baselines": {
                "cpu": round(mean_cpu, 2),
                "memory": round(mean_mem, 2),
                "latency": round(mean_lat, 2),
                "error_rate": round(mean_err, 2),
            },
            "memory_slope_per_tick": round(mem_slope, 2),
            "pod_failed": pod_failed,
            "first_anomaly_ts": self.first_anomaly_ts,
        }


class MultivariateAnomalyDetector:
    def __init__(self):
        self.windows: Dict[str, RollingMetricWindow] = defaultdict(RollingMetricWindow)

    def analyze(self, service_name: str, telemetry: Dict[str, Any], record: bool = True) -> Dict[str, Any]:
        cpu = float(telemetry.get("cpu_usage", 18.0))
        memory = float(telemetry.get("memory_usage", 28.0))
        latency = float(telemetry.get("latency_ms", 42.0))
        error_rate = float(telemetry.get("error_rate", 0.0))
        pod_status = str(telemetry.get("pod_status", "Running"))

        stats = self.windows[service_name].evaluate_and_record(
            cpu=cpu,
            memory=memory,
            latency=latency,
            error_rate=error_rate,
            pod_status=pod_status,
            record=record,
        )

        anomalies: List[Dict[str, Any]] = []
        if pod_status in {"CrashLoopBackOff", "OOMKilled", "Error"}:
            anomalies.append({
                "type": "SERVICE_CRASH",
                "metric": "pod_status",
                "value": pod_status,
                "baseline": "Running",
                "z_score": max(stats["max_z_score"], 5.0),
                "confidence": 0.99,
                "description": f"Pod entered {pod_status} container termination state.",
            })
        elif pod_status == "Unknown":
            anomalies.append({
                "type": "NODE_FAILURE",
                "metric": "pod_status",
                "value": pod_status,
                "baseline": "Running",
                "z_score": max(stats["max_z_score"], 5.0),
                "confidence": 0.98,
                "description": f"Pod unreachable ({pod_status}) due to worker node NotReady condition.",
            })

        if cpu >= 80.0 or stats["z_scores"]["cpu"] >= 3.0:
            anomalies.append({
                "type": "CPU_SPIKE",
                "metric": "cpu_usage",
                "value": cpu,
                "baseline": stats["baselines"]["cpu"],
                "z_score": stats["z_scores"]["cpu"],
                "confidence": min(0.99, round(0.82 + stats["z_scores"]["cpu"] * 0.02, 2)),
                "description": f"CPU utilization {cpu:.1f}% (z=+{stats['z_scores']['cpu']:.2f}σ vs baseline {stats['baselines']['cpu']:.1f}%).",
            })

        if memory >= 80.0 or stats["z_scores"]["memory"] >= 3.0:
            anomalies.append({
                "type": "MEMORY_LEAK",
                "metric": "memory_usage",
                "value": memory,
                "baseline": stats["baselines"]["memory"],
                "z_score": stats["z_scores"]["memory"],
                "confidence": min(0.99, round(0.84 + stats["z_scores"]["memory"] * 0.02, 2)),
                "description": f"Heap memory utilization {memory:.1f}% (z=+{stats['z_scores']['memory']:.2f}σ, slope=+{stats['memory_slope_per_tick']}%/tick).",
            })

        if latency >= 500.0 or stats["z_scores"]["latency"] >= 3.0:
            anomalies.append({
                "type": "HIGH_LATENCY",
                "metric": "latency_ms",
                "value": latency,
                "baseline": stats["baselines"]["latency"],
                "z_score": stats["z_scores"]["latency"],
                "confidence": min(0.98, round(0.80 + min(stats["z_scores"]["latency"], 10.0) * 0.015, 2)),
                "description": f"P99 latency degraded to {latency:.1f}ms (z=+{stats['z_scores']['latency']:.2f}σ vs baseline {stats['baselines']['latency']:.1f}ms).",
            })

        if error_rate >= 5.0 or stats["z_scores"]["error_rate"] >= 3.0:
            anomalies.append({
                "type": "TRAFFIC_OVERLOAD_OR_ERROR_SURGE",
                "metric": "error_rate",
                "value": error_rate,
                "baseline": stats["baselines"]["error_rate"],
                "z_score": stats["z_scores"]["error_rate"],
                "confidence": min(0.98, round(0.80 + min(stats["z_scores"]["error_rate"], 10.0) * 0.015, 2)),
                "description": f"HTTP error rate elevated to {error_rate:.1f}% (z=+{stats['z_scores']['error_rate']:.2f}σ).",
            })

        return {
            "anomalies": anomalies,
            "stats": stats,
        }


anomaly_detector = MultivariateAnomalyDetector()
