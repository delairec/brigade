import unittest
from pathlib import Path

from brigade.corpus.format_text import format_text
from brigade.system.run_process import ProcessRecord, ProcessRequest
from tests.unit.commands.command_runtime import answer

HAND_WRITTEN = 'PROJECT shop\n  PATH "/srv/été"\n'
CANONICAL = 'PROJECT shop\n\tPATH "/srv/été"\n'


class _AwawaFormatterDouble:
    def __init__(self):
        self.formatted_file = None

    def run(self, request: ProcessRequest) -> ProcessRecord:
        self.formatted_file = Path(request.argv[2])
        texts = {HAND_WRITTEN: CANONICAL}
        self.formatted_file.write_text(texts[self.formatted_file.read_text(encoding="utf-8")], encoding="utf-8")
        return answer(request, "")


class FormatTextTest(unittest.TestCase):
    def setUp(self):
        self.awawa = _AwawaFormatterDouble()

    def test_should_give_the_text_in_the_form_awawa_writes(self):
        # Act
        formatted = format_text(self.awawa.run, HAND_WRITTEN)

        # Assert
        self.assertEqual(formatted, 'PROJECT shop\n\tPATH "/srv/été"\n')

    def test_should_leave_no_file_behind(self):
        # Act
        format_text(self.awawa.run, HAND_WRITTEN)

        # Assert
        self.assertFalse(self.awawa.formatted_file.parent.exists())
