import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.cli.temporary_machine import CLONE_ENTRY_POINT, TemporaryMachine
from tests.unit.create_executable import create_executable


class RegisteredToolTest(unittest.TestCase):
    def test_should_be_found_before_the_program_of_the_path_by_a_program_brigade_starts(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        machine = TemporaryMachine(root)
        machine.write_configuration("# the machine of Ada\n")
        create_executable(
            root / "bin" / "git",
            f'#!/bin/sh\n[ "$1" = --version ] && exec echo "git version $(release)"\nexec {shutil.which("git")} "$@"\n',
        )
        create_executable(root / "bin" / "release", "#!/bin/sh\necho 1.0.0\n")
        registered = create_executable(root / "opt" / "release", "#!/bin/sh\necho 9.9.9\n")
        machine.search_path = f"{root}/bin:{os.environ['PATH']}"
        machine.run_brigade(CLONE_ENTRY_POINT, "tool", "add", "release", str(registered))

        # Act
        inspected = machine.run_brigade(CLONE_ENTRY_POINT, "doctor", "--json")

        # Assert
        items = json.loads(inspected.stdout)["items"]
        self.assertIn(
            {
                "name": "git",
                "kind": "prerequisite",
                "state": "ok",
                "detail": "9.9.9 (no floor)",
                "fallback": None,
            },
            items,
        )
        self.assertIn(
            {
                "name": "tool",
                "kind": "prerequisite",
                "state": "ok",
                "detail": f"release is {registered}, which overrides {root}/bin/release on the PATH",
                "fallback": None,
            },
            items,
        )
