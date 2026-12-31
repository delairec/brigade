PASSING_CONCLUSIONS = ("success", "neutral", "skipped")


def is_conclusion_passing(conclusion: str) -> bool:
    return conclusion in PASSING_CONCLUSIONS
