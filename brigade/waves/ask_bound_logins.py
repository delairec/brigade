from collections.abc import Mapping
from dataclasses import dataclass

from brigade.errors import ToolFailure
from brigade.runtime import Runtime
from brigade.system.ask_forge_account import ask_forge_account
from brigade.system.ask_login_environment import ask_login_environment
from brigade.waves.unanswered_login import NOT_GIVEN, OUT_OF_REACH, REFUSED, UnansweredLogin

NO_ENVIRONMENT = None
ANSWERS = None


@dataclass(frozen=True)
class BoundLogins:
    logins: tuple[str, ...]
    forges: Mapping[str, object]
    refused: frozenset[str]


@dataclass(frozen=True)
class _AskedForge:
    name: str
    plugin: object


def _read_environment(forge: _AskedForge, login: str, runtime: Runtime) -> dict | None:
    try:
        return ask_login_environment(forge.plugin, forge.name, login, runtime)
    except ToolFailure:
        return NO_ENVIRONMENT


def _find_token_finding(login: str, environment: dict | None, refused: frozenset[str]) -> str | None:
    if login in refused:
        return REFUSED
    return NOT_GIVEN if environment is NO_ENVIRONMENT else ANSWERS


def _find_account_finding(forge: _AskedForge, login: str, environment: dict, runtime: Runtime) -> str | None:
    try:
        account = ask_forge_account(forge.plugin, forge.name, environment, runtime)
    except ToolFailure:
        return OUT_OF_REACH
    if account.refused:
        return REFUSED
    if account.login is None:
        return OUT_OF_REACH
    return ANSWERS if account.login.casefold() == login.casefold() else REFUSED


def _ask_forge(forge: _AskedForge, bound: BoundLogins, runtime: Runtime) -> dict[str, str | None]:
    environments = {login: _read_environment(forge, login, runtime) for login in bound.logins}
    findings = {
        login: _find_token_finding(login, environment, bound.refused) for login, environment in environments.items()
    }
    if NOT_GIVEN in findings.values():
        return findings
    return {
        login: _find_account_finding(forge, login, environments[login], runtime) if finding is ANSWERS else finding
        for login, finding in findings.items()
    }


def ask_bound_logins(bound: BoundLogins, runtime: Runtime) -> tuple[UnansweredLogin, ...]:
    return tuple(
        UnansweredLogin(login=login, finding=finding)
        for name, plugin in bound.forges.items()
        for login, finding in _ask_forge(_AskedForge(name, plugin), bound, runtime).items()
        if finding is not ANSWERS
    )
