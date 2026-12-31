from collections.abc import Callable

from brigade.runtime import Runtime

OPERATION = "list_required_checks"


class RequiredChecksKeeper:
    def __init__(self, forge: object):
        self.forge = forge
        self.answers: dict[tuple[str, str], dict] = {}

    def _ask_once(self, ask: Callable[[dict, Runtime], dict]) -> Callable[[dict, Runtime], dict]:
        def ask_or_remember(request: dict, runtime: Runtime) -> dict:
            branch = (request["repository"], request["branch"])
            if branch not in self.answers:
                self.answers[branch] = ask(request, runtime)
            return self.answers[branch]

        return ask_or_remember

    def __getattr__(self, operation: str):
        ask = getattr(self.forge, operation)
        return self._ask_once(ask) if operation == OPERATION else ask
