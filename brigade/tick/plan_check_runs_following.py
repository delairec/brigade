from brigade.corpus.read_entities import Entity
from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.registry.read_project_field import read_project_field
from brigade.tick.actions import FollowCheckRuns

PAUSED_STATUS = "paused"


def plan_check_runs_following(
    projects: tuple[Entity, ...], observed: tuple[ObservedCheckRun, ...], never_started: tuple[NeverStartedCheck, ...]
) -> tuple[FollowCheckRuns, ...]:
    return tuple(
        FollowCheckRuns(
            project=project.name,
            observed=tuple(
                check_run for check_run in observed if check_run.repository == read_project_field(project, "PATH")
            ),
            never_started=tuple(check for check in never_started if check.project == project.name),
        )
        for project in projects
        if is_on_a_forge(project) and read_project_field(project, "STATUS") != PAUSED_STATUS
    )
