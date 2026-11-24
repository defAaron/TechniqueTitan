"""Live wording may pair a reviewed observation with the policy's selected action."""

def wording_contract(plan: dict, config: dict, problem: str, fix: str) -> dict:
    cell = config["criteria"][plan["criterion"]][plan["severity"]][plan["direction"]]
    observations = [problem, *(item["problem"] for item in cell.get("variants", []))]
    return {
        "version": 2,
        "hand": plan["hand"],
        "action_id": f"{plan['criterion']}/{plan['direction']}",
        "observation": problem,
        "observations": list(dict.fromkeys(observations)),
        "action": fix,
        "history_status": "comparable" if plan.get("trend_delta") is not None else "insufficient",
        "trend_delta": plan.get("trend_delta"),
    }


WORDING_INSTRUCTION = (
    " Select one supplied observation verbatim as problem. "
    "Copy the approved action verbatim as fix."
)
