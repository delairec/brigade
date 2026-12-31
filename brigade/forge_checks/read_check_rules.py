from brigade.forge_checks.check_rules import CheckRules
from brigade.forge_checks.project_forge import ProjectForge
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.ask_required_checks import RequiredChecksQuery, ask_required_checks

NO_REQUIRED_CHECK = ()
COUNT_ALL_FIELD = "COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED"
COUNTED_AS_OPTIONAL = "false"


def _list_required_checks(access: ProjectForge, branch: str, runtime: Runtime) -> tuple[str, ...]:
    query = RequiredChecksQuery(
        repository=read_project_field(access.project, "PATH"), branch=branch, environment=access.environment
    )
    return ask_required_checks(access.forge, access.forge_name, query, runtime)


def read_check_rules(access: ProjectForge, branch: str, runtime: Runtime) -> CheckRules:
    main = read_project_field(access.project, "MAIN")
    required_on_main = _list_required_checks(access, main, runtime)
    if not required_on_main:
        counts_every_run = read_project_field(access.project, COUNT_ALL_FIELD) != COUNTED_AS_OPTIONAL
        return CheckRules(required=NO_REQUIRED_CHECK, counts_every_run=counts_every_run)
    if branch == main:
        return CheckRules(required=required_on_main, counts_every_run=False)
    return CheckRules(
        required=_list_required_checks(access, branch, runtime) or required_on_main, counts_every_run=False
    )
