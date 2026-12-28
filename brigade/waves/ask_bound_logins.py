import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass

from brigade.errors import ToolFailure
from brigade.runtime import Runtime
from brigade.system.ask_forge_account import ask_forge_account
from brigade.system.ask_login_environment import ask_login_environment
from brigade.waves.digest_login_environment import digest_login_environment
from brigade.waves.unanswered_login import NOT_GIVEN, OUT_OF_REACH, REFUSED, UnansweredLogin

NO_ENVIRONMENT = None
ANSWERS = None


@dataclass(frozen=True)
class BoundLogins:
    logins: tuple[str, ...]
    forges: Mapping[str, object]
    held_logins: frozenset[str]
    refused_tokens: tuple[str, ...]


@dataclass(frozen=True)
class AskedLogins:
    unanswered: tuple[UnansweredLogin, ...]
    refused_tokens: tuple[str, ...]


@dataclass(frozen=True)
class _AskedForge:
    name: str
    plugin: object


@dataclass(frozen=True)
class _AskedToken:
    login: str
    environment: dict | None
    finding: str | None


def _read_environment(forge: _AskedForge, login: str, runtime: Runtime) -> dict | None:
    try:
        return ask_login_environment(forge.plugin, forge.name, login, runtime)
    except ToolFailure:
        return NO_ENVIRONMENT


def _find_token_finding(login: str, environment: dict | None, bound: BoundLogins) -> str | None:
    if login in bound.held_logins:
        return REFUSED
    if environment is NO_ENVIRONMENT:
        return NOT_GIVEN
    return REFUSED if digest_login_environment(environment) in bound.refused_tokens else ANSWERS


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


def _ask_account(forge: _AskedForge, asked: _AskedToken, runtime: Runtime) -> _AskedToken:
    if asked.finding is not ANSWERS:
        return asked
    return dataclasses.replace(asked, finding=_find_account_finding(forge, asked.login, asked.environment, runtime))


def _ask_token(forge: _AskedForge, login: str, bound: BoundLogins, runtime: Runtime) -> _AskedToken:
    environment = _read_environment(forge, login, runtime)
    return _AskedToken(login=login, environment=environment, finding=_find_token_finding(login, environment, bound))


def _ask_forge(forge: _AskedForge, bound: BoundLogins, runtime: Runtime) -> tuple[_AskedToken, ...]:
    tokens = tuple(_ask_token(forge, login, bound, runtime) for login in bound.logins)
    if any(asked.finding == NOT_GIVEN for asked in tokens):
        return tokens
    return tuple(_ask_account(forge, asked, runtime) for asked in tokens)


def _list_refused_tokens(asked_tokens: tuple[_AskedToken, ...], bound: BoundLogins) -> tuple[str, ...]:
    refused = (
        digest_login_environment(asked.environment)
        for asked in asked_tokens
        if asked.finding == REFUSED and asked.login not in bound.held_logins
    )
    return tuple(dict.fromkeys((*bound.refused_tokens, *refused)))


def ask_bound_logins(bound: BoundLogins, runtime: Runtime) -> AskedLogins:
    asked_tokens = tuple(
        asked
        for name, plugin in bound.forges.items()
        for asked in _ask_forge(_AskedForge(name, plugin), bound, runtime)
    )
    return AskedLogins(
        unanswered=tuple(
            UnansweredLogin(login=asked.login, finding=asked.finding)
            for asked in asked_tokens
            if asked.finding is not ANSWERS
        ),
        refused_tokens=_list_refused_tokens(asked_tokens, bound),
    )
