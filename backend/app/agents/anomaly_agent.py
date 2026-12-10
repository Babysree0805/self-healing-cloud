from app.agents.observer_agent import run_observer_agent
from app.agents.state import HealOpsState


def run_anomaly_agent(state: HealOpsState) -> HealOpsState:
    """Backward-compatible entry point delegating to ObserverAgent."""
    return run_observer_agent(state)
