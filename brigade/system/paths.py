import getpass
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import brigade

APPLICATION_DIRECTORY = "brigade"
CONFIGURATION_FILE = "config.toml"
LOCK_DIRECTORY = "locks"
SETUP_DIRECTORY = "setups"
HEARTBEAT_FILE = "tick.json"
TASKS_NOT_LAUNCHED_FILE = "tasks-not-launched.json"
FORGE_ACCOUNT_FILE = "forge-account.json"
SLEEP_RECORD_FILE = "sleep.json"
SCHEMA_FILE = "_schema.awawa"
TOOL_DIRECTORY = "tools"
SHELL_DIRECTORY = "shells"
GONE_TOOLS_FILE = "tools-gone.json"
PROGRESS_FILE_VARIABLE = "BRIGADE_PROGRESS_FILE"
RUN_DIRECTORY_VARIABLE = "BRIGADE_RUN_DIR"
HOME_VARIABLE = "HOME"
USER_VARIABLE = "USER"
SESSION_BUS_VARIABLE = "DBUS_SESSION_BUS_ADDRESS"


@dataclass(frozen=True)
class Paths:
    config_root: Path
    state_root: Path
    cache_root: Path
    home: Path
    executable_search_path: str
    package_file: Path
    user: str
    run_directory: Path | None = None
    session_bus_address: str | None = None

    @property
    def configuration_file(self) -> Path:
        return self.config_root / CONFIGURATION_FILE

    @property
    def lock_directory(self) -> Path:
        return self.state_root / LOCK_DIRECTORY

    @property
    def setup_directory(self) -> Path:
        return self.state_root / SETUP_DIRECTORY

    @property
    def heartbeat_file(self) -> Path:
        return self.state_root / HEARTBEAT_FILE

    @property
    def tasks_not_launched_file(self) -> Path:
        return self.state_root / TASKS_NOT_LAUNCHED_FILE

    @property
    def forge_account_file(self) -> Path:
        return self.state_root / FORGE_ACCOUNT_FILE

    @property
    def sleep_record_file(self) -> Path:
        return self.state_root / SLEEP_RECORD_FILE

    @property
    def schema_file(self) -> Path:
        return self.config_root / SCHEMA_FILE

    @property
    def tool_directory(self) -> Path:
        return self.state_root / TOOL_DIRECTORY

    @property
    def shell_directory(self) -> Path:
        return self.state_root / SHELL_DIRECTORY

    @property
    def gone_tools_file(self) -> Path:
        return self.state_root / GONE_TOOLS_FILE

    @property
    def machine_search_path(self) -> str:
        return _leave_out_the_directories_of_brigade(self.state_root, self.executable_search_path)


def _leave_out_the_directories_of_brigade(state_root: Path, search_path: str) -> str:
    left_out = (str(state_root / TOOL_DIRECTORY), str(state_root / SHELL_DIRECTORY))
    return os.pathsep.join(entry for entry in search_path.split(os.pathsep) if entry not in left_out)


def _resolve_base(environment: Mapping[str, str], variable: str, home: Path, home_relative_default: str) -> Path:
    base = Path(environment.get(variable, ""))
    if base.is_absolute():
        return base
    return home / home_relative_default


def _resolve_absolute_path(environment: Mapping[str, str], variable: str) -> Path | None:
    path = Path(environment.get(variable, ""))
    if path.is_absolute():
        return path
    return None


def _resolve_user(environment: Mapping[str, str]) -> str:
    if USER_VARIABLE in environment:
        return environment[USER_VARIABLE]
    return getpass.getuser()


def _resolve_home(environment: Mapping[str, str]) -> Path:
    if HOME_VARIABLE in environment:
        return Path(environment[HOME_VARIABLE])
    return Path.home()


def build_paths(environment: Mapping[str, str]) -> Paths:
    home = _resolve_home(environment)
    state_root = _resolve_base(environment, "XDG_STATE_HOME", home, ".local/state") / APPLICATION_DIRECTORY
    machine_search_path = _leave_out_the_directories_of_brigade(state_root, environment.get("PATH", os.defpath))
    return Paths(
        config_root=_resolve_base(environment, "XDG_CONFIG_HOME", home, ".config") / APPLICATION_DIRECTORY,
        state_root=state_root,
        cache_root=_resolve_base(environment, "XDG_CACHE_HOME", home, ".cache") / APPLICATION_DIRECTORY,
        home=home,
        executable_search_path=f"{state_root / TOOL_DIRECTORY}{os.pathsep}{machine_search_path}",
        package_file=Path(brigade.__file__),
        user=_resolve_user(environment),
        run_directory=_resolve_absolute_path(environment, RUN_DIRECTORY_VARIABLE),
        session_bus_address=environment.get(SESSION_BUS_VARIABLE),
    )
