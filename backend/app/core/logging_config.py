import contextvars
import json
import logging
from datetime import datetime, timezone
from typing import Optional

trace_id_ctx: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("trace_id", default=None)
incident_id_ctx: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("incident_id", default=None)
service_name_ctx: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("service_name", default=None)


class StructuredJsonFormatter(logging.Formatter):
    """Formats logs as structured JSON enriched with trace and incident correlation IDs."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        tid = trace_id_ctx.get()
        iid = incident_id_ctx.get()
        svc = service_name_ctx.get()
        if tid:
            payload["trace_id"] = tid
        if iid:
            payload["incident_id"] = iid
        if svc:
            payload["service_name"] = svc
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_structured_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    else:
        for h in root.handlers:
            h.setFormatter(StructuredJsonFormatter())
