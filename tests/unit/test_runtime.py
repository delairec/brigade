import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brigade.runtime import Invocation, build_runtime
from brigade.system.process_trace import ProcessTrace
from brigade.system.run_process import ProcessRequest
from brigade.system.spawn_process import SpawnRequest
from brigade.system.start_piped_process import PipedProcessRequest
from tests.unit.create_executable import create_executable

TRACE = ProcessTrace(argv=("git", "status"), cwd="/srv/shop", outcome="exited", exit_code=0, duration_ms=12)


class BuildRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.environment = {
            "HOME": str(self.root),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }

    def report(self, *, verbose: bool) -> str:
        runtime = build_runtime(Invocation(command="run list", verbose=verbose), self.environment)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            runtime.trail.append(TRACE)
        return stderr.getvalue()

    def test_should_root_the_runtime_in_the_directories_of_the_environment(self):
        # Act
        runtime = build_runtime(Invocation(command="run list", verbose=False), self.environment)

        # Assert
        self.assertEqual(runtime.paths.config_root, self.root / "config" / "brigade")
        self.assertEqual(runtime.paths.state_root, self.root / "state" / "brigade")
        self.assertEqual(runtime.entry_point.is_absolute(), True)

    def test_should_report_each_process_on_stderr_when_verbose(self):
        # Act
        report = self.report(verbose=True)

        # Assert
        self.assertEqual(report, "brigade run list: ran git status, exit 0 in 12 ms\n")

    def test_should_report_nothing_when_quiet(self):
        # Act
        report = self.report(verbose=False)

        # Assert
        self.assertEqual(report, "")

    def test_should_withhold_the_stderr_of_a_failed_process_when_the_projects_cannot_be_read(self):
        # Arrange
        runtime = build_runtime(
            Invocation(command="run list", verbose=False), {**self.environment, "PATH": str(self.root / "no-tool")}
        )
        trail = self.root / "trail.jsonl"
        runtime.trail.locate(trail)

        # Act
        runtime.trail.append(
            ProcessTrace(("git", "push"), "/srv/shop", "exited", 1, 30, stderr="fatal: refused for AcmeBilling")
        )

        # Assert
        last_record = json.loads(trail.read_text().splitlines()[-1])
        self.assertEqual(
            last_record["stderr"], "[withheld: the PRIVATE patterns of the registered projects could not be read]"
        )


class BuildRuntimeWithARegisteredToolTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        create_executable(self.root / "opt" / "node", "#!/bin/sh\necho registered\n")
        create_executable(self.root / "bin" / "node", "#!/bin/sh\necho from the PATH\n")
        create_executable(self.root / "bin" / "bun", "#!/bin/sh\nnode\n")
        self.environment = {
            "HOME": str(self.root),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "PATH": f"{self.root / 'bin'}:/usr/bin:/bin",
        }
        self.configuration = self.root / "config" / "brigade" / "config.toml"
        self.configuration.parent.mkdir(parents=True)
        self.configuration.write_text(f'[tools]\nnode = "{self.root}/opt/node"\n', encoding="utf-8")

    def build(self):
        return build_runtime(Invocation(command="run list", verbose=False), self.environment)

    def run_bun(self) -> str:
        return self.build().run_process(ProcessRequest(argv=("bun",), cwd=str(self.root), timeout_s=10)).stdout

    def test_should_find_the_registered_tool_first_in_the_process_a_program_starts(self):
        # Act
        printed = self.run_bun()

        # Assert
        self.assertEqual(printed, "registered\n")

    def test_should_find_the_registered_tool_first_in_a_login_shell_whose_start_file_puts_the_path_ahead(self):
        # Arrange
        (self.root / ".profile").write_text(f'PATH="{self.root}/bin:$PATH"\n', encoding="utf-8")
        login_shell = str(self.root / "state" / "brigade" / "shells" / "sh")
        request = ProcessRequest(argv=(login_shell, "-lc", 'node; echo "$0"', "named"), cwd="/", timeout_s=10)

        # Act
        printed = self.build().run_process(request).stdout

        # Assert
        self.assertEqual(printed, "registered\nnamed\n")

    def test_should_run_the_registered_shell_in_place_of_the_one_of_the_path(self):
        # Arrange
        create_executable(self.root / "opt" / "sh", '#!/bin/sh\necho "registered $1"\n')
        self.configuration.write_text(f'[tools]\nsh = "{self.root}/opt/sh"\n', encoding="utf-8")
        login_shell = str(self.root / "state" / "brigade" / "shells" / "sh")
        request = ProcessRequest(argv=(login_shell, "-lc", "echo from the PATH"), cwd="/", timeout_s=10)

        # Act
        printed = self.build().run_process(request).stdout

        # Assert
        self.assertEqual(printed, "registered -lc\n")

    def test_should_leave_any_other_call_of_a_shell_as_it_is(self):
        # Arrange
        shell = str(self.root / "state" / "brigade" / "shells" / "sh")
        request = ProcessRequest(argv=(shell, "-c", 'echo "$1"', "named", "first"), cwd="/", timeout_s=10)

        # Act
        printed = self.build().run_process(request).stdout

        # Assert
        self.assertEqual(printed, "first\n")

    def test_should_find_the_tool_of_the_path_once_the_registered_path_is_gone(self):
        # Arrange
        (self.root / "opt" / "node").unlink()

        # Act
        printed = self.run_bun()

        # Assert
        self.assertEqual(printed, "from the PATH\n")

    def test_should_find_the_registered_tool_first_in_a_process_left_running(self):
        # Arrange
        output = self.root / "output"
        request = SpawnRequest(
            argv=("bun",), cwd=str(self.root), environment={}, stdin=None, stdout=output, stderr=output
        )

        # Act
        self.build().spawn_process(request).wait()

        # Assert
        self.assertEqual(output.read_text(encoding="utf-8"), "registered\n")

    def test_should_find_the_registered_tool_first_in_a_process_it_talks_to(self):
        # Arrange
        process = self.build().start_piped_process(PipedProcessRequest(argv=("bun",), cwd=str(self.root)))
        self.addCleanup(process.stop)

        # Act
        line = process.receive(10)

        # Assert
        self.assertEqual(line.strip(), "registered")

    def test_should_keep_the_tools_as_they_stand_under_a_configuration_that_cannot_be_read(self):
        # Arrange
        self.build()
        self.configuration.write_text("[tools\n", encoding="utf-8")

        # Act
        printed = self.run_bun()

        # Assert
        self.assertEqual(printed, "registered\n")
