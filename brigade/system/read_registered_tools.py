from pathlib import Path

from brigade.system.read_configuration_document import ConfigurationMissing, read_configuration_document
from brigade.system.read_tools_table import read_tools_table

NO_TOOL_REGISTERED = {}


def read_registered_tools(configuration_file: Path) -> dict[str, str]:
    try:
        document = read_configuration_document(configuration_file)
    except ConfigurationMissing:
        return NO_TOOL_REGISTERED
    return read_tools_table(document, configuration_file)
