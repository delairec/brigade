from brigade.profiles.read_verdicts import Verdict


def find_verdict(verdicts: tuple[Verdict, ...]) -> Verdict | None:
    return next((verdict for verdict in verdicts if not verdict.passed), next(iter(verdicts), None))
