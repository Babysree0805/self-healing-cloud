from app.agents.action_agent import run_action_agent
from app.agents.state import HealOpsState


def run_execution_agent(state: HealOpsState) -> HealOpsState:
    """Backward-compatible entry point delegating to ActionAgent."""
    return run_action_agent(state)
