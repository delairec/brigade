from brigade.system.missing_check import AWAITED, NOT_STARTED

OUTSTANDING_CONCLUSIONS = ("pending", AWAITED, NOT_STARTED)


def is_conclusion_outstanding(conclusion: str) -> bool:
    return conclusion in OUTSTANDING_CONCLUSIONS
