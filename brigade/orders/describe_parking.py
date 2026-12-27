def describe_parking(step: str | None, reason: str) -> str:
    place = "on its recipe" if step is None else f"at {step}"
    return f"parked {place}: {reason}"
