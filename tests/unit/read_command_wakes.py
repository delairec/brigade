import importlib

from brigade.list_command_modules import COMMANDS_PACKAGE, list_command_modules


def read_command_wakes() -> dict[str, str]:
    commands = [importlib.import_module(f"{COMMANDS_PACKAGE}.{name}").COMMAND for name in list_command_modules()]
    return {" ".join(command.path): command.wake for command in commands}
