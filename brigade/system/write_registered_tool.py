from brigade.system.change_configuration_line import ConfigurationLine, change_configuration_line
from brigade.system.hold_lock import hold_lock
from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.paths import Paths
from brigade.system.read_configuration_document import read_configuration_document
from brigade.system.read_tools_table import TOOLS_KEY, read_tools_table
from brigade.system.write_text_atomically import write_text_atomically

CONFIGURATION_LOCK = "config.lock"


def write_registered_tool(paths: Paths, name: str, path: str | None) -> None:
    configuration = paths.configuration_file
    with hold_lock(paths.lock_directory / CONFIGURATION_LOCK):
        read_tools_table(read_configuration_document(configuration), configuration)
        content = configuration.read_bytes().decode("utf-8")
        line = ConfigurationLine(table=TOOLS_KEY, key=name, value=path)
        write_text_atomically(configuration.resolve(), change_configuration_line(content, line))
        link_registered_tools(paths, read_tools_table(read_configuration_document(configuration), configuration))
