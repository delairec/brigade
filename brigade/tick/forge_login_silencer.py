from brigade.runtime import Runtime
from brigade.system.login_silenced import LoginSilenced


class ForgeLoginSilencer:
    def __init__(self, forge: object, logins: frozenset[str]):
        self.forge = forge
        self.logins = logins

    def read_login_environment(self, request: dict, runtime: Runtime) -> dict:
        if request["login"] in self.logins:
            raise LoginSilenced(f"the login {request['login']} is not asked again: it did not answer the last tick")
        return self.forge.read_login_environment(request, runtime)

    def __getattr__(self, operation: str):
        return getattr(self.forge, operation)
