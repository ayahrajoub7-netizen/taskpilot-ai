def run_agent(request: str) -> dict:
    """Replace with the actual model-driven agent; never simulate success."""
    return {"status": "not_implemented", "message": "Agent integration pending.", "trace": [], "pending_action": None}


def resolve_approval(action_id: str, approved: bool) -> dict:
    """Implement server-side approval validation before executing a write."""
    raise NotImplementedError("Approval integration pending")
