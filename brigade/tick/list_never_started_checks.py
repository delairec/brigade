from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.system.missing_check import NOT_STARTED
from brigade.tick.head_proof import BLOCKED
from brigade.tick.last_cycle import LastCycle
from brigade.tick.list_open_pull_requests import list_open_pull_requests


def list_never_started_checks(last_cycle: LastCycle) -> tuple[NeverStartedCheck, ...]:
    on_pull_requests = tuple(
        NeverStartedCheck(project=project, check=check.name, place=f"pull request {pull_request.number}")
        for project, pull_request in list_open_pull_requests(last_cycle.snapshot)
        for check in pull_request.checks
        if check.conclusion == NOT_STARTED
    )
    on_holding_heads = tuple(
        NeverStartedCheck(project=held.action.project, check=check, place=held.held_by.branch)
        for held in last_cycle.held
        if held.held_by.proof.state == BLOCKED
        for check in held.held_by.proof.failed_commands
    )
    return on_pull_requests + on_holding_heads
