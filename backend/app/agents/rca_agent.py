from app.agents.diagnostic_agent import run_diagnostic_agent
from app.agents.state import HealOpsState


def run_rca_agent(state: HealOpsState) -> HealOpsState:
    """Backward-compatible entry point delegating to DiagnosticAgent."""
    return run_diagnostic_agent(state)
