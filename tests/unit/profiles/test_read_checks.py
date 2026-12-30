import unittest

from brigade.ledger.run_profiled import CheckProfile
from brigade.profiles.act_places import ActPlaces
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.classify_act import classify_act
from brigade.profiles.measure_times import SegmentTimes
from brigade.profiles.read_checks import read_checks
from brigade.system.recorded_acts_answer import RecordedAct
from tests.unit.profiles.create_recorded_acts import create_act, create_shell_act

NO_TIMES = None
SUITE = "python3 -m unittest"
RED_SUITE = "FAIL: test_a\n\nRan 2 tests in 0.1s\n\nFAILED (failures=1)\n"
GREEN_SUITE = "Ran 2 tests in 0.1s\n\nOK (skipped=1)\n"
LOG = "/client/tasks/t1.output"
UNREADABLE_LINT = CheckProfile(kind="lint", outcome="not_readable")
UNREADABLE_LINTS = (UNREADABLE_LINT, UNREADABLE_LINT)
UNREADABLE_TEST = CheckProfile(kind="test", outcome="not_readable")
UNREADABLE_TESTS = (UNREADABLE_TEST, UNREADABLE_TEST)
UNREADABLE_GATE = (CheckProfile(kind="gate", outcome="not_readable"),)


def classify_in_the_worktree(act: RecordedAct) -> ClassifiedAct:
    places = ActPlaces(worktree="/srv/oak", run_directory="/state/runs/r1", temporary_directory="/scratch")
    return classify_act(act, places)


def classify(*acts: RecordedAct) -> tuple[ClassifiedAct, ...]:
    return tuple(map(classify_in_the_worktree, acts))


class ReadChecksTest(unittest.TestCase):
    def test_should_name_each_check_with_its_kind_its_outcome_and_the_command_that_failed(self):
        for command, output, failed, checks in [
            (SUITE, GREEN_SUITE, False, (CheckProfile(kind="test", outcome="pass"),)),
            (SUITE, RED_SUITE, True, (CheckProfile(kind="test", outcome="red", failed_command=SUITE),)),
            ("pytest -q", "", False, (CheckProfile(kind="test", outcome="pass"),)),
            ("cd /srv && pytest -q", "", True, (CheckProfile(kind="test", outcome="red", failed_command="pytest -q"),)),
            (
                "ruff check .; git status",
                "Found 2 errors.\n",
                False,
                (CheckProfile(kind="lint", outcome="red", failed_command="ruff check ."),),
            ),
            ("ruff check .; git status", "All checks passed!\n", False, (CheckProfile(kind="lint", outcome="pass"),)),
            (
                "ruff format --check .; git status",
                "Would reformat: a.py\n1 file would be reformatted, 3 files already formatted\n",
                False,
                (CheckProfile(kind="lint", outcome="red", failed_command="ruff format --check ."),),
            ),
            (
                "ruff format --check .; git status",
                "3 files already formatted\n",
                False,
                (CheckProfile(kind="lint", outcome="pass"),),
            ),
            (
                "awawa lint --strict .; git status",
                "./tasks.awawa \u2014 2 error(s), 0 warning(s)\n",
                False,
                (CheckProfile(kind="lint", outcome="red", failed_command="awawa lint --strict ."),),
            ),
            (
                "brigade build check; git status",
                "ok  python3 -m unittest  418.4 s\nfail  ruff check .  0.2 s\nfail  privacy  0.4 s\n",
                False,
                (CheckProfile(kind="gate", outcome="red", failed_command="ruff check ."),),
            ),
            (
                "brigade task check; git status",
                "pass  python3 -m unittest  418.4 s\npass  privacy  0.4 s\n",
                False,
                (CheckProfile(kind="gate", outcome="pass"),),
            ),
            ("pytest; git status", "==== 3 passed in 0.1s ====\n", False, (CheckProfile(kind="test", outcome="pass"),)),
            (
                "pytest; git status",
                "=== 1 failed, 2 passed in 0.1s ===\n",
                False,
                (CheckProfile(kind="test", outcome="red", failed_command="pytest"),),
            ),
            (
                "brigade build check",
                "Traceback\n",
                True,
                (CheckProfile(kind="gate", outcome="red", failed_command="brigade build check"),),
            ),
            (SUITE, GREEN_SUITE + RED_SUITE, False, (CheckProfile(kind="test", outcome="red", failed_command=SUITE),)),
            (
                "ruff check --fix .",
                "Found 4 errors (4 fixed, 0 remaining).\n",
                False,
                (CheckProfile(kind="lint", outcome="pass"),),
            ),
            (
                "ruff check --fix .; git status",
                "Found 1 error (1 fixed, 0 remaining).\n",
                False,
                (CheckProfile(kind="lint", outcome="pass"),),
            ),
            (
                "ruff check --fix .",
                "Found 5 errors (3 fixed, 2 remaining).\n",
                True,
                (CheckProfile(kind="lint", outcome="red", failed_command="ruff check --fix ."),),
            ),
            ("git status", "", False, ()),
        ]:
            with self.subTest(command=command, output=output):
                # Arrange
                acts = classify(create_shell_act(command, output, failed=failed))

                # Act
                read = read_checks(acts, NO_TIMES)

                # Assert
                self.assertEqual(read, checks)

    def test_should_read_each_of_the_checks_one_call_launched(self):
        for command, output, failed, outcomes in [
            (
                f"{SUITE}; {SUITE} b",
                GREEN_SUITE + RED_SUITE,
                True,
                (
                    CheckProfile(kind="test", outcome="pass"),
                    CheckProfile(kind="test", outcome="red", failed_command=f"{SUITE} b"),
                ),
            ),
            (
                f"{SUITE} && ruff check .",
                "",
                False,
                (CheckProfile(kind="test", outcome="pass"), CheckProfile(kind="lint", outcome="pass")),
            ),
            (
                f"{SUITE} a && {SUITE} b",
                GREEN_SUITE + RED_SUITE,
                True,
                (
                    CheckProfile(kind="test", outcome="pass"),
                    CheckProfile(kind="test", outcome="red", failed_command=f"{SUITE} b"),
                ),
            ),
            (
                f"{SUITE} a | tail -3 && {SUITE} b && {SUITE} c",
                GREEN_SUITE + RED_SUITE,
                True,
                (
                    CheckProfile(kind="test", outcome="not_readable"),
                    CheckProfile(kind="test", outcome="not_readable"),
                    CheckProfile(kind="test", outcome="not_readable"),
                ),
            ),
            (
                "awawa fmt --check . && awawa lint --strict .",
                "a.awawa \u2014 1 error(s), 0 warning(s)\nb.awawa \u2014 2 error(s), 0 warning(s)\n",
                True,
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="awawa lint --strict ."),
                ),
            ),
            (
                "awawa lint a; awawa lint b",
                "a/x.awawa \u2014 1 error(s), 0 warning(s)\na/y.awawa \u2014 1 error(s), 0 warning(s)\n",
                True,
                (CheckProfile(kind="lint", outcome="not_readable"), CheckProfile(kind="lint", outcome="not_readable")),
            ),
            (
                "ruff check . && ruff format --check .",
                "All checks passed!\n1 file would be reformatted\n",
                True,
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff format --check ."),
                ),
            ),
            (
                "mypy . && ruff check .",
                "Success: no issues found in 3 source files\nFound 2 errors.\n",
                True,
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff check ."),
                ),
            ),
            (
                "coverage run -m unittest && coverage report",
                GREEN_SUITE + "Coverage failure: total of 80 is less than fail-under=100\n",
                True,
                (
                    CheckProfile(kind="test", outcome="pass"),
                    CheckProfile(kind="test", outcome="red", failed_command="coverage report"),
                ),
            ),
            (
                "mypy . && ruff check .; pytest",
                "Found 2 errors.\n=== 3 passed in 0.1s ===\n",
                False,
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff check ."),
                    CheckProfile(kind="test", outcome="pass"),
                ),
            ),
            (
                "ruff check --exit-zero . && mypy .",
                "Found 2 errors.\n",
                False,
                (
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff check --exit-zero ."),
                    CheckProfile(kind="lint", outcome="pass"),
                ),
            ),
            (
                "npm run lint; ruff check .",
                "Found 3 errors.\nAll checks passed!\n",
                False,
                (
                    CheckProfile(kind="lint", outcome="red", failed_command="npm run lint"),
                    CheckProfile(kind="lint", outcome="pass"),
                ),
            ),
            (
                "pytest && mypy .",
                "",
                True,
                (CheckProfile(kind="test", outcome="not_readable"), CheckProfile(kind="lint", outcome="not_readable")),
            ),
        ]:
            with self.subTest(command=command):
                # Arrange
                acts = classify(create_shell_act(command, output, failed=failed))

                # Act
                read = read_checks(acts, NO_TIMES)

                # Assert
                self.assertEqual(read, outcomes)

    def test_should_not_read_the_checks_of_a_group_in_what_is_left_of_what_the_group_printed(self):
        for command, output, checks in [
            (
                "(ruff check . ; ruff format --check .) > /scratch/log 2>&1; tail -12 /scratch/log",
                "1 file would be reformatted\n",
                UNREADABLE_LINTS,
            ),
            (
                "(coverage run -m unittest ; coverage report) > /scratch/log 2>&1; tail -12 /scratch/log",
                GREEN_SUITE,
                UNREADABLE_TESTS,
            ),
            (
                "(ruff check . ; ruff format --check .) 2>&1 | tail -12",
                "1 file would be reformatted\n",
                UNREADABLE_LINTS,
            ),
            ("{ ruff check . ; ruff format --check .; } | tail -12", "1 file would be reformatted\n", UNREADABLE_LINTS),
            (f"({SUITE} a && {SUITE} b) | tail -3", GREEN_SUITE, UNREADABLE_TESTS),
            ("(brigade build check) > /scratch/log; tail -2 /scratch/log", "ok  privacy  0.4 s\n", UNREADABLE_GATE),
            ("(brigade build check) | tail -2", "ok  privacy  0.4 s\n", UNREADABLE_GATE),
        ]:
            with self.subTest(command=command):
                # Act
                read = read_checks(classify(create_shell_act(command, output)), NO_TIMES)

                # Assert
                self.assertEqual(read, checks)

    def test_should_read_each_check_written_to_a_file_in_what_its_own_program_wrote_there(self):
        for command, output, checks in [
            (
                "(ruff check . ; ruff format --check .) > /scratch/log 2>&1; cat /scratch/log",
                "All checks passed!\n1 file would be reformatted\n",
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff format --check ."),
                ),
            ),
            (
                "ruff check . > /scratch/log; ruff format --check . >> /scratch/log; cat /scratch/log",
                "All checks passed!\n1 file would be reformatted\n",
                (
                    CheckProfile(kind="lint", outcome="pass"),
                    CheckProfile(kind="lint", outcome="red", failed_command="ruff format --check ."),
                ),
            ),
            (
                "(ruff check . && ruff format --check .) > /scratch/log; cat /scratch/log",
                "Found 3 errors.\n",
                (CheckProfile(kind="lint", outcome="red", failed_command="ruff check ."),),
            ),
            (
                "coverage run -m unittest > /scratch/log; tail -2 /scratch/log; coverage json",
                GREEN_SUITE,
                UNREADABLE_TESTS,
            ),
            (f"{SUITE} a > /scratch/log; {SUITE} b; cat /scratch/log", RED_SUITE + GREEN_SUITE, UNREADABLE_TESTS),
            (f"{SUITE} a > /scratch/log; {SUITE} b; cat /scratch/log", GREEN_SUITE, UNREADABLE_TESTS),
            (
                f"({SUITE}) > /scratch/log; (cat /scratch/log) | tail -3",
                GREEN_SUITE,
                (CheckProfile(kind="test", outcome="not_readable"),),
            ),
            (
                f"({SUITE}) > /scratch/log; (cat /scratch/log) > /scratch/copy; tail -3 /scratch/copy",
                GREEN_SUITE,
                (CheckProfile(kind="test", outcome="not_readable"),),
            ),
        ]:
            with self.subTest(command=command):
                # Act
                read = read_checks(classify(create_shell_act(command, output)), NO_TIMES)

                # Assert
                self.assertEqual(read, checks)

    def test_should_read_in_a_file_a_later_act_prints_only_the_checks_written_there(self):
        # Arrange
        acts = classify(
            create_shell_act(f"{SUITE} a > /scratch/a; {SUITE} b > /scratch/b", ""),
            create_shell_act("cat /scratch/a", GREEN_SUITE),
            create_shell_act("cat /scratch/b", RED_SUITE),
        )

        # Act
        read = read_checks(acts, NO_TIMES)

        # Assert
        self.assertEqual(
            read,
            (
                CheckProfile(kind="test", outcome="pass"),
                CheckProfile(kind="test", outcome="red", failed_command=f"{SUITE} b"),
            ),
        )

    def test_should_not_read_a_check_in_a_file_a_later_act_wrote_again(self):
        # Arrange
        acts = classify(
            create_shell_act(f"{SUITE} > /scratch/log", ""),
            create_shell_act(f"{SUITE} b > /scratch/log", ""),
            create_shell_act("cat /scratch/log", GREEN_SUITE),
        )

        # Act
        read = read_checks(acts, NO_TIMES)

        # Assert
        self.assertEqual(
            read, (CheckProfile(kind="test", outcome="not_readable"), CheckProfile(kind="test", outcome="pass"))
        )

    def test_should_name_no_check_that_an_earlier_red_one_kept_from_being_launched(self):
        for command, output, failed_command, kind in [
            (f"{SUITE} a && {SUITE} b", RED_SUITE, f"{SUITE} a", "test"),
            ("coverage run -m unittest && coverage report", RED_SUITE, "coverage run -m unittest", "test"),
            ("ruff check . && ruff format --check .", "Found 3 errors.\n", "ruff check .", "lint"),
            ("mypy . && ruff check .", "Found 3 errors in 2 files (checked 5 source files)\n", "mypy .", "lint"),
            (
                "awawa fmt --check . && awawa lint --strict .",
                "would reformat ./tasks.awawa\n",
                "awawa fmt --check .",
                "lint",
            ),
            (f"ruff check . && {SUITE} | tail -3", "Found 3 errors.\n", "ruff check .", "lint"),
            ("ruff check . && ruff format --check .; git status", "Found 3 errors.\n", "ruff check .", "lint"),
            (f"git status; {SUITE} a && cd b && {SUITE} b", RED_SUITE, f"{SUITE} a", "test"),
        ]:
            with self.subTest(command=command):
                # Arrange
                acts = classify(create_shell_act(command, output, failed=True))

                # Act
                read = read_checks(acts, NO_TIMES)

                # Assert
                self.assertEqual(read, (CheckProfile(kind=kind, outcome="red", failed_command=failed_command),))

    def test_should_read_each_check_of_a_call_left_elsewhere_in_what_the_call_printed(self):
        for launch, output, checks in [
            (
                create_shell_act("ruff check . && ruff format --check .", result="background", output_path=LOG),
                "Found 3 errors.\n",
                (CheckProfile(kind="lint", outcome="red", failed_command="ruff check ."),),
            ),
            (
                create_shell_act("ruff check . && ruff format --check .", result="background", output_path=LOG),
                "All checks passed!\n",
                (CheckProfile(kind="lint", outcome="pass"), CheckProfile(kind="lint", outcome="not_readable")),
            ),
            (
                create_shell_act(
                    "coverage run -m unittest && coverage report", "OK", result="oversized", output_path=LOG
                ),
                GREEN_SUITE,
                (CheckProfile(kind="test", outcome="pass"), CheckProfile(kind="test", outcome="pass")),
            ),
        ]:
            with self.subTest(launch=launch):
                # Arrange
                acts = classify(launch, create_shell_act(f"cat {LOG}", output))

                # Act
                read = read_checks(acts, NO_TIMES)

                # Assert
                self.assertEqual(read, checks)

    def test_should_not_read_the_outcome_of_a_check_killed_never_read_back_or_cut(self):
        for act in (
            create_shell_act(SUITE, GREEN_SUITE, result="killed"),
            create_shell_act(SUITE, "", result="absent"),
            create_shell_act(SUITE, "", result="background", output_path=LOG),
            create_shell_act(SUITE, GREEN_SUITE, result="cut"),
            create_shell_act(f"{SUITE} | tail -3", GREEN_SUITE),
            create_shell_act(f"{SUITE} | grep FAILED", RED_SUITE),
            create_shell_act(f"{SUITE} > /scratch/log", ""),
            create_shell_act(f"{SUITE} > /scratch/log; tail -3 /scratch/log", GREEN_SUITE),
            create_shell_act(f"{SUITE}; git status", ""),
            create_shell_act(f"{SUITE} &", ""),
            create_shell_act(f"{SUITE} $(cat modules.txt) 2>&1 | tail -3", GREEN_SUITE),
            create_shell_act(f"echo $({SUITE} 2>&1) | tail -3", GREEN_SUITE),
        ):
            with self.subTest(act=act):
                # Act
                read = read_checks(classify(act), NO_TIMES)

                # Assert
                self.assertEqual(read, (CheckProfile(kind="test", outcome="not_readable"),))

    def test_should_read_a_check_left_elsewhere_in_the_first_later_result_that_shows_its_outcome(self):
        for launch, later_acts in [
            (
                create_shell_act(SUITE, "", result="background", output_path=LOG),
                (
                    create_shell_act("cat /scratch/other", GREEN_SUITE),
                    create_shell_act(f"tail -3 {LOG}", GREEN_SUITE),
                    create_shell_act(f"cat {LOG}", "still running"),
                    create_shell_act(f"cat {LOG} | head -3", GREEN_SUITE),
                    create_shell_act(f"cat {LOG} > /scratch/copy", GREEN_SUITE),
                    create_act("read", target="/scratch/other", output=GREEN_SUITE),
                    create_act("edit", target=LOG, output=GREEN_SUITE),
                    create_act("read", target=LOG, output=GREEN_SUITE, result="cut"),
                    create_act("read", target=LOG, output=RED_SUITE),
                    create_shell_act(f"cat {LOG}", GREEN_SUITE),
                ),
            ),
            (
                create_shell_act(SUITE, "FAILED", result="oversized", output_path=LOG),
                (create_shell_act(f"cat {LOG}", RED_SUITE),),
            ),
            (create_shell_act(f"{SUITE} > /scratch/log", ""), (create_shell_act("cat /scratch/log", RED_SUITE),)),
            (create_shell_act(f"{SUITE} > /scratch/log; cat /scratch/log", RED_SUITE), ()),
            (create_shell_act(f"{SUITE} > /scratch/log &", ""), (create_shell_act("cat /scratch/log", RED_SUITE),)),
        ]:
            with self.subTest(launch=launch):
                # Arrange
                acts = classify(launch, *later_acts)

                # Act
                read = read_checks(acts, NO_TIMES)

                # Assert
                self.assertEqual(read, (CheckProfile(kind="test", outcome="red", failed_command=SUITE),))

    def test_should_name_the_commit_the_segment_last_showed_as_its_head(self):
        for acts, commit in [
            ((create_shell_act("git commit -m a", "[main 48537f8] a\n"),), "48537f8"),
            ((create_shell_act("git commit -qm a && git log --oneline -1", "ok\n48537f8 a\n"),), "48537f8"),
            ((create_shell_act("git rev-parse HEAD", "48537f8aa\n"),), "48537f8aa"),
            ((create_shell_act("git log --oneline main", "48537f8 a\n"),), None),
            ((create_shell_act("git rev-parse main", "48537f8\n"),), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git commit -m b", "ok\n")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git rebase main", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git reset a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git checkout a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git switch a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git merge a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git cherry-pick a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git revert a", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git pull", "")), None),
            ((create_shell_act("git rev-parse HEAD", "48537f8\n"), create_shell_act("git status", "")), "48537f8"),
        ]:
            with self.subTest(acts=acts):
                # Act
                read = read_checks(classify(*acts, create_shell_act("pytest")), NO_TIMES)

                # Assert
                self.assertEqual(read, (CheckProfile(kind="test", outcome="pass", commit=commit),))

    def test_should_time_a_check_only_when_its_call_holds_it_alone_and_waited_for_it(self):
        # Arrange
        acts = classify(
            create_shell_act("cd /srv && pytest"),
            create_shell_act("pytest && git status"),
            create_shell_act("pytest", result="background", output_path=LOG),
            create_shell_act("pytest"),
        )
        times = SegmentTimes(model_ms=0, tool_ms=0, idle_ms=0, tool_ms_by_act={0: 900, 1: 800, 2: 10})

        # Act
        read = read_checks(acts, times)

        # Assert
        self.assertEqual(
            read,
            (
                CheckProfile(kind="test", outcome="pass", duration_ms=900),
                CheckProfile(kind="test", outcome="pass"),
                CheckProfile(kind="test", outcome="not_readable"),
                CheckProfile(kind="test", outcome="pass"),
            ),
        )
