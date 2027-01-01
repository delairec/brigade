from brigade.corpus.read_entities import read_entities
from brigade.registry.read_policy_field import read_policy_field
from brigade.runtime import Runtime

POLICY_TYPE = "POLICY"
ASKING_REVIEW = "ask"
AUTOMATIC_REVIEW = "auto"


def read_plan_review(runtime: Runtime, project: str) -> str:
    policies = read_entities(runtime.run_process, runtime.paths.config_root, POLICY_TYPE)
    return read_policy_field(policies, project, "PLAN_REVIEW", ASKING_REVIEW)
