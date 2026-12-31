import tempfile
from collections.abc import Callable
from pathlib import Path

from brigade.corpus.format_files import format_files
from brigade.system.run_process import ProcessRecord, ProcessRequest
from brigade.system.write_text_file import write_text_file

FILE_NAME = "text.awawa"


def format_text(run_process: Callable[[ProcessRequest], ProcessRecord], text: str) -> str:
    with tempfile.TemporaryDirectory() as directory:
        file = Path(directory) / FILE_NAME
        write_text_file(file, text)
        format_files(run_process, (file,))
        return file.read_text(encoding="utf-8")
