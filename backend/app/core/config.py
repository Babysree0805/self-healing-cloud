import os
import secrets
from typing import List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "HealOps 2.0 — Autonomous Cloud Operations Platform"
    PROJECT_VERSION: str = "2.0.0"
    API_V1_STR: str = "/api/v1"

    # Environment
    ENV: str = os.getenv("ENV", "development")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./self_healing_cloud.db")

    # Kubernetes / Container Runtime
    K8S_SIMULATION_MODE: bool = os.getenv("K8S_SIMULATION_MODE", "true").lower() == "true"
    K8S_NAMESPACE: str = os.getenv("K8S_NAMESPACE", "ride-hailing-system")
    K8S_MULTI_NODE_COUNT: int = int(os.getenv("K8S_MULTI_NODE_COUNT", "3"))

    # Execution & Governance Settings
    EXECUTION_MODE: str = os.getenv("EXECUTION_MODE", "AUTONOMOUS")  # OBSERVE | ASSISTED | AUTONOMOUS
    MAX_RETRY_COUNT: int = int(os.getenv("MAX_RETRY_COUNT", "2"))
    ACTION_TIMEOUT_SECONDS: float = float(os.getenv("ACTION_TIMEOUT_SECONDS", "15.0"))
    APPROVAL_TIMEOUT_SECONDS: int = int(os.getenv("APPROVAL_TIMEOUT_SECONDS", "300"))
    POLICY_REGO_PATH: str = os.getenv(
        "POLICY_REGO_PATH",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "policies", "healops.rego")),
    )

    # Observability
    OTEL_ENABLED: bool = os.getenv("OTEL_ENABLED", "true").lower() == "true"
    OTEL_SERVICE_NAME: str = os.getenv("OTEL_SERVICE_NAME", "healops-control-plane")
    OTEL_EXPORTER_OTLP_ENDPOINT: Optional[str] = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    LOKI_URL: Optional[str] = os.getenv("LOKI_URL")

    # Optional LLM / Cognitive Engine
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "deterministic")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "healops-evidence-grounded-v2")
    OPENAI_API_KEY: Optional[str] = os.getenv("OPENAI_API_KEY")

    # Escalation Webhooks
    SLACK_WEBHOOK_URL: Optional[str] = os.getenv("SLACK_WEBHOOK_URL")
    PAGERDUTY_ROUTING_KEY: Optional[str] = os.getenv("PAGERDUTY_ROUTING_KEY")

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
    ]

    # Thresholds for Autonomous SRE Agent
    CPU_THRESHOLD_CRITICAL: float = 85.0
    CPU_THRESHOLD_WARNING: float = 70.0
    MEMORY_THRESHOLD_CRITICAL: float = 85.0
    MEMORY_THRESHOLD_WARNING: float = 70.0
    LATENCY_THRESHOLD_CRITICAL: float = 1200.0
    LATENCY_THRESHOLD_WARNING: float = 500.0
    ERROR_RATE_THRESHOLD_CRITICAL: float = 5.0
    ZSCORE_ANOMALY_THRESHOLD: float = 3.0
    ZSCORE_CONVERGENCE_THRESHOLD: float = 1.5

    # Telemetry Polling Interval
    MONITORING_POLL_INTERVAL_SECONDS: int = 3

    # Microservices Ports mapping
    SERVICE_PORTS: dict = {
        "auth-service": 8001,
        "ride-service": 8002,
        "driver-service": 8003,
        "trip-service": 8004,
        "pricing-service": 8005,
        "location-service": 8006,
        "notification-service": 8007,
        "api-gateway": 8000,
    }

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors(cls, v):
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="allow",
    )


settings = Settings()

# Ensure SECRET_KEY is never empty or hardcoded for production security;
# generate an ephemeral runtime key in development/test when unset.
if not settings.SECRET_KEY:
    if settings.ENV.lower() == "production":
        raise RuntimeError("SECRET_KEY environment variable must be set in production")
    settings.SECRET_KEY = secrets.token_urlsafe(32)
