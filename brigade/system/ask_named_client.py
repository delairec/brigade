import os

from brigade.runtime import Runtime
from brigade.system.actions_answer import ActionsAnswer
from brigade.system.client_command import ClientCommand
from brigade.system.client_question import ClientQuestion
from brigade.system.parse_configuration import Configuration
from brigade.system.parse_result_answer import ParseResultAnswer
from brigade.system.paths import Paths
from brigade.system.probe_answer import ProbeAnswer
from brigade.system.read_client_answer import read_client_answer
from brigade.system.recorded_acts_answer import RecordedActsAnswer
from brigade.system.transcripts_answer import TranscriptsAnswer


def _locate_login_shells(paths: Paths) -> str | None:
    if not paths.shell_directory.is_dir():
        return None
    return f"{paths.shell_directory}{os.pathsep}{paths.executable_search_path}"


def ask_named_client(
    client: object, question: ClientQuestion, configuration: Configuration, runtime: Runtime
) -> ProbeAnswer | ClientCommand | ParseResultAnswer | TranscriptsAnswer | ActionsAnswer | RecordedActsAnswer:
    request = {
        **question.request.to_document(),
        "reasoning_table": {
            level: {"model": row.model, "effort": row.effort} for level, row in configuration.reasoning.items()
        },
        "settings": configuration.clients.get(question.client_name, {}),
        "home": str(runtime.paths.home),
        "session_bus_address": runtime.paths.session_bus_address,
        "login_shell_search_path": _locate_login_shells(runtime.paths),
    }
    return read_client_answer(question, client.answer(question.request.operation, request))
