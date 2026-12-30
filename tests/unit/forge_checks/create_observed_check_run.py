from brigade.forge_checks.observed_check_run import ObservedCheckRun


def create_observed_check_run(name: str, conclusion: str, **overrides: object) -> ObservedCheckRun:
    return ObservedCheckRun(
        **{
            "repository": "/srv/oak",
            "pull_request": 12,
            "branch": "feature/B7-tides",
            "base": "integration/carts",
            "head": "0123abc",
            "name": name,
            "conclusion": conclusion,
            "completed_at": "2026-10-19T08:00:00Z",
            **overrides,
        }
    )
