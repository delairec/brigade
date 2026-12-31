from brigade.system.is_conclusion_passing import is_conclusion_passing
from brigade.system.missing_check import AWAITED, NOT_STARTED
from brigade.tick.head_proof import BLOCKED, GREEN, PENDING, RED, UNPROVEN, HeadEvidence, HeadProof

PENDING_CHECK = "pending"
PASSED_EXIT_CODE = 0


def _list_forge_failures(evidence: HeadEvidence) -> tuple[str, ...] | None:
    if not evidence.forge_checks:
        return None
    return tuple(check.name for check in evidence.forge_checks if not is_conclusion_passing(check.conclusion))


def _list_task_check_failures(evidence: HeadEvidence) -> tuple[str, ...] | None:
    if evidence.build_check is None or evidence.build_check.head != evidence.commit:
        return None
    return evidence.build_check.failed_commands


def _list_commit_check_failures(evidence: HeadEvidence) -> tuple[str, ...] | None:
    if evidence.commit_checks is None:
        return None
    return tuple(result.command for result in evidence.commit_checks.results if result.exit_code != PASSED_EXIT_CODE)


def _list_missing_tools(evidence: HeadEvidence) -> tuple[str, ...]:
    if evidence.commit_checks is None:
        return ()
    return tuple(tool.name for tool in evidence.commit_checks.tools if not tool.found)


def _is_forge_pending(evidence: HeadEvidence) -> bool:
    return any(check.conclusion == PENDING_CHECK for check in evidence.forge_checks)


def _judge_readings(evidence: HeadEvidence) -> HeadProof:
    readings = tuple(
        failures
        for failures in (
            _list_forge_failures(evidence),
            _list_task_check_failures(evidence),
            _list_commit_check_failures(evidence),
        )
        if failures is not None
    )
    if any(not failures for failures in readings):
        return HeadProof(commit=evidence.commit, state=GREEN, failed_commands=())
    if _is_forge_pending(evidence):
        return HeadProof(commit=evidence.commit, state=PENDING, failed_commands=())
    if readings:
        return HeadProof(
            commit=evidence.commit,
            state=RED,
            failed_commands=readings[0],
            missing_tools=_list_missing_tools(evidence),
        )
    return HeadProof(commit=evidence.commit, state=UNPROVEN, failed_commands=())


def _list_checks_concluded(evidence: HeadEvidence, conclusion: str) -> tuple[str, ...]:
    return tuple(check.name for check in evidence.forge_checks if check.conclusion == conclusion)


def _judge_missing_checks(evidence: HeadEvidence) -> HeadProof | None:
    for conclusion, state in ((NOT_STARTED, BLOCKED), (AWAITED, PENDING)):
        missing = _list_checks_concluded(evidence, conclusion)
        if missing:
            return HeadProof(commit=evidence.commit, state=state, failed_commands=missing)
    return None


def judge_head(evidence: HeadEvidence) -> HeadProof:
    return _judge_missing_checks(evidence) or _judge_readings(evidence)
