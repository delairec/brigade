from brigade.ledger.run_profiled import RunProfiled
from brigade.profiles.act_families import (
    ANSWER,
    BRIGADE_STATE,
    CODE_READ,
    DELIVERY,
    DIFF,
    EDIT,
    FORGE_STATE,
    FORMAT,
    GATE,
    HELP,
    INSTRUCTIONS_CORPUS,
    LINT,
    MUTATION,
    OTHER,
    OVERSIZED_OUTPUT,
    PACKAGE,
    PROGRESS,
    PROJECT_CORPUS,
    REPOSITORY_STATE,
    SCRATCH,
    SCRIPT,
    SEARCH,
    TEST,
    TEXT,
    WAIT,
)

STEPS_A_PROGRAM_COULD_DO = "steps_a_program_could_do"
FAMILIES_BY_PART = {
    "finding_and_reading_code": (
        SEARCH,
        CODE_READ,
        DIFF,
        PROJECT_CORPUS,
        INSTRUCTIONS_CORPUS,
        REPOSITORY_STATE,
        FORGE_STATE,
        BRIGADE_STATE,
    ),
    STEPS_A_PROGRAM_COULD_DO: (
        PACKAGE,
        PROGRESS,
        FORMAT,
        DELIVERY,
        ANSWER,
        WAIT,
        SCRATCH,
        OVERSIZED_OUTPUT,
        HELP,
    ),
    "deciding_and_writing": (EDIT, TEXT, SCRIPT),
    "tests_and_checks": (TEST, LINT, GATE, MUTATION),
    OTHER: (OTHER,),
}
PART_OF_FAMILY = {family: part for part, families in FAMILIES_BY_PART.items() for family in families}


def fold_cost_by_part(profile: RunProfiled) -> dict[str, float]:
    costs = [(PART_OF_FAMILY[family], measured.cost_usd) for family, measured in profile.families.items()]
    if profile.first_context is not None:
        costs.append((STEPS_A_PROGRAM_COULD_DO, profile.first_context.cost_usd))
    by_part: dict[str, float] = {}
    for part, cost_usd in costs:
        if cost_usd is not None:
            by_part[part] = by_part.get(part, 0.0) + cost_usd
    return by_part
