from brigade.tick.head_proof import BLOCKED, RED, HoldingHead


def _quote_commands(held_by: HoldingHead) -> str:
    return ", ".join(f"`{command}`" for command in held_by.proof.failed_commands)


def describe_holding_head(held_by: HoldingHead) -> str:
    proof = held_by.proof
    if proof.state == RED:
        return f"{held_by.branch} is red at {proof.commit}, {_quote_commands(held_by)} failed"
    if proof.state == BLOCKED:
        return f"{held_by.branch} is blocked at {proof.commit}, required and never started: {_quote_commands(held_by)}"
    return f"{held_by.branch} is {proof.state} at {proof.commit}"
