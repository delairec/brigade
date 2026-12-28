from dataclasses import dataclass
from pathlib import Path

from brigade.collecting.collector_equipment import CollectorEquipment
from brigade.corpus.read_entities import Entity
from brigade.git.list_local_branches import list_local_branches
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.ask_pull_requests import PullRequestsQuery, ask_pull_requests
from brigade.system.parse_configuration import CLI_KEY
from brigade.system.read_account_environment import ForgeAccount, read_account_environment

EVERY_STATE = "all"
OPEN_STATE = "open"


@dataclass(frozen=True)
class LocalBranches:
    stale: tuple[dict, ...] = ()
    unproposed: tuple[str, ...] = ()


def _read_pull_requests(repository: Path, equipment: CollectorEquipment, runtime: Runtime) -> list[dict]:
    account = ForgeAccount(forge=equipment.forge, forge_name=equipment.forge_name, key=CLI_KEY)
    query = PullRequestsQuery(
        repository=str(repository),
        state=EVERY_STATE,
        environment=read_account_environment(account, equipment.configuration, runtime),
    )
    return ask_pull_requests(equipment.forge, equipment.forge_name, query, runtime)


def read_local_branches(project: Entity, equipment: CollectorEquipment, runtime: Runtime) -> LocalBranches:
    repository = Path(read_project_field(project, "PATH"))
    main = read_project_field(project, "MAIN")
    branches = list_local_branches(runtime.run_process, repository)
    pull_requests = _read_pull_requests(repository, equipment, runtime)
    headed = {branch: [pr for pr in pull_requests if pr["head"] == branch] for branch in branches}
    return LocalBranches(
        stale=tuple(
            {"branch": branch, "pull_requests": own}
            for branch, own in headed.items()
            if branch != main and own and all(pr["state"] != OPEN_STATE for pr in own)
        ),
        unproposed=tuple(branch for branch, own in headed.items() if not own),
    )
