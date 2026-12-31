from brigade.forge_checks.check_rules import CheckRules

LEFT_OUT_CONCLUSIONS = ("neutral", "skipped")


def is_check_run_counted(rules: CheckRules, name: str, conclusion: str) -> bool:
    if rules.counts_every_run:
        return conclusion not in LEFT_OUT_CONCLUSIONS
    return name in rules.required
