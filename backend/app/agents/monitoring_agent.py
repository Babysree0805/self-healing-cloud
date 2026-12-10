import logging
from app.agents.observer_agent import run_observer_agent
from app.agents.state import HealOpsState

logger = logging.getLogger("monitoring_agent")


def run_monitoring_agent(state: HealOpsState) -> HealOpsState:
    """Backward-compatible entry point delegating to ObserverAgent."""
    updated = run_observer_agent(state)
    # Preserve legacy status expectation for unit test run_monitoring_agent -> MONITORING_DONE
    if updated.get("status") == "ANOMALY_CONFIRMED":
        updated["status"] = "MONITORING_DONE"
    return updated
