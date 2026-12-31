PLAN_BRANCH_PREFIX = "plan/"


def name_plan_branch(request: str) -> str:
    return f"{PLAN_BRANCH_PREFIX}{request}"
