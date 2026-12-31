from urllib.parse import parse_qs, unquote, urlsplit

from brigade.dashboard.route_command import OPTION_PREFIX, PATH_SEPARATOR, CommandRoute, Listing
from brigade.system.is_tool_name import is_tool_name

KIND_PARAMETER = "kind"
PATH_PARAMETER = "path"
NO_PATH = ""
INBOX_LIST = ("inbox", "list", "--json")
PATTERN_LISTING = Listing(arguments=INBOX_LIST, names=(("patterns", "name"),))
SIGNAL_LISTING = Listing(arguments=INBOX_LIST, names=(("signals", "id"),))
PATTERN_OR_SIGNAL_LISTING = Listing(arguments=INBOX_LIST, names=(("patterns", "name"), ("signals", "id")))
TOOL_LISTING = Listing(arguments=("tool", "list", "--json"), names=(("tools", "name"),))


def _route_ratification(pattern: str, query: dict) -> CommandRoute:
    kinds = tuple(f"--{KIND_PARAMETER}={kind}" for kind in query.get(KIND_PARAMETER, ()))
    return CommandRoute(
        arguments=("inbox", "ratify", *kinds, "--json", pattern), identifier=pattern, listing=PATTERN_LISTING
    )


def _route_dismissal(identifier: str, query: dict) -> CommandRoute:
    return CommandRoute(
        arguments=("inbox", "dismiss", "--json", identifier), identifier=identifier, listing=PATTERN_OR_SIGNAL_LISTING
    )


def _route_dismissal_with_repeats(pattern: str, query: dict) -> CommandRoute:
    return CommandRoute(
        arguments=("inbox", "dismiss", "--with-repeats", "--json", pattern), identifier=pattern, listing=PATTERN_LISTING
    )


def _route_retry(signal: str, query: dict) -> CommandRoute:
    return CommandRoute(arguments=("inbox", "retry", "--json", signal), identifier=signal, listing=SIGNAL_LISTING)


def _route_tool_addition(quoted_name: str, query: dict) -> CommandRoute | None:
    name = unquote(quoted_name)
    path = next(iter(query.get(PATH_PARAMETER, ())), NO_PATH)
    if not is_tool_name(name) or not path.startswith(PATH_SEPARATOR):
        return None
    return CommandRoute(arguments=("tool", "add", "--json", name, path), identifier=name, listing=TOOL_LISTING)


ROUTES = {
    ("tools", "add"): _route_tool_addition,
    ("inbox", "ratify"): _route_ratification,
    ("inbox", "dismiss"): _route_dismissal,
    ("inbox", "dismiss-all"): _route_dismissal_with_repeats,
    ("inbox", "retry"): _route_retry,
}


def route_change(target: str) -> CommandRoute | None:
    address = urlsplit(target)
    *action, identifier = address.path.split(PATH_SEPARATOR)
    route = ROUTES.get(tuple(action))
    if route is None or not identifier or identifier.startswith(OPTION_PREFIX):
        return None
    return route(identifier, parse_qs(address.query))
