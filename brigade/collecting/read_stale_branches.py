from brigade.collecting.collector_equipment import CollectorEquipment
from brigade.collecting.read_local_branches import read_local_branches
from brigade.corpus.read_entities import Entity
from brigade.registry.describe_remote import NO_FORGE
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime


def read_stale_branches(project: Entity, equipment: CollectorEquipment, runtime: Runtime) -> list[dict]:
    if read_project_field(project, "FORGE") == NO_FORGE:
        return []
    return [
        {
            "branch": stale["branch"],
            "pull_requests": [
                {"number": pr["number"], "state": pr["state"], "head_sha": pr["head_sha"]}
                for pr in stale["pull_requests"]
            ],
        }
        for stale in read_local_branches(project, equipment, runtime).stale
    ]
