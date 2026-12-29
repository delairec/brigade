FAILING_CONCLUSIONS = ("failure", "timed_out", "startup_failure")


def is_conclusion_failing(conclusion: str) -> bool:
    return conclusion in FAILING_CONCLUSIONS
