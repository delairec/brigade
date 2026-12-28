UNDATED_BRANCH_KIND = "undated_branch"


def fingerprint_undated_branch(project: str, branch: str, head: str) -> str:
    return f"{UNDATED_BRANCH_KIND}:{project}:{branch}:{head}"
