import unittest

from brigade.system.registered_tool import RegisteredTool
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.head_proof import ForgeCheck, HeadEvidence, HeadProof, TaskCheck
from brigade.tick.judge_head import judge_head

NO_FORGE_CHECK = ()
NO_TASK_CHECK = None
NO_COMMIT_CHECKS = None
NOTHING_FAILED = ()
PASSING_CONCLUSIONS = ("success", "neutral", "skipped")
MISSING_CONCLUSIONS_AND_STATES = [("awaited", "pending"), ("not_started", "blocked")]


class JudgeHeadCheckedWithRegisteredToolsTest(unittest.TestCase):
    def test_should_name_the_tools_not_found_behind_a_red_head(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=NO_TASK_CHECK,
            commit_checks=CommitChecks(
                project="oak",
                commit="c0ffee",
                results=(CommandResult(command="npm test", exit_code=1),),
                tools=(
                    RegisteredTool(name="node", path="/opt/node", found=False),
                    RegisteredTool(name="npm", path="/opt/npm", found=True),
                ),
            ),
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(
            proof, HeadProof(commit="c0ffee", state="red", failed_commands=("npm test",), missing_tools=("node",))
        )


class JudgeHeadTest(unittest.TestCase):
    def test_should_prove_green_a_head_whose_check_runs_of_the_forge_all_passed(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=(ForgeCheck(name="unit", conclusion="success"), ForgeCheck(name="lint", conclusion="success")),
            build_check=NO_TASK_CHECK,
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="green", failed_commands=()))

    def test_should_prove_green_a_head_whose_task_check_of_that_commit_passed(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=TaskCheck(head="c0ffee", failed_commands=NOTHING_FAILED),
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="green", failed_commands=()))

    def test_should_not_take_a_passed_task_check_of_another_commit_as_proof(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=TaskCheck(head="5e2a7c1", failed_commands=NOTHING_FAILED),
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="unproven", failed_commands=()))

    def test_should_prove_green_a_head_whose_commands_the_tick_ran_all_passed(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=NO_TASK_CHECK,
            commit_checks=CommitChecks(
                project="oak", commit="c0ffee", results=(CommandResult(command="npm test", exit_code=0),)
            ),
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="green", failed_commands=()))

    def test_should_wait_for_a_check_run_of_the_forge_pending_on_the_commit(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=(ForgeCheck(name="unit", conclusion="pending"), ForgeCheck(name="lint", conclusion="success")),
            build_check=NO_TASK_CHECK,
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="pending", failed_commands=()))

    def test_should_name_red_the_check_runs_of_the_forge_that_failed_on_the_commit(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=(ForgeCheck(name="unit", conclusion="failure"), ForgeCheck(name="lint", conclusion="success")),
            build_check=NO_TASK_CHECK,
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="red", failed_commands=("unit",)))

    def test_should_name_red_the_commands_of_the_task_check_that_failed_on_the_commit(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=TaskCheck(head="c0ffee", failed_commands=("python3 -m unittest",)),
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="red", failed_commands=("python3 -m unittest",)))

    def test_should_name_red_the_commands_the_tick_ran_that_failed_on_the_commit(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=NO_FORGE_CHECK,
            build_check=NO_TASK_CHECK,
            commit_checks=CommitChecks(
                project="oak",
                commit="c0ffee",
                results=(
                    CommandResult(command="npm ci", exit_code=0),
                    CommandResult(command="npm test", exit_code=1),
                ),
            ),
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="red", failed_commands=("npm test",)))

    def test_should_leave_unproven_a_head_with_no_check_run_and_no_record(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee", forge_checks=NO_FORGE_CHECK, build_check=NO_TASK_CHECK, commit_checks=NO_COMMIT_CHECKS
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="unproven", failed_commands=()))

    def test_should_prove_green_a_head_the_tick_checked_whatever_a_failed_check_run_of_the_forge(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=(ForgeCheck(name="unit", conclusion="failure"),),
            build_check=NO_TASK_CHECK,
            commit_checks=CommitChecks(
                project="oak", commit="c0ffee", results=(CommandResult(command="npm test", exit_code=0),)
            ),
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="green", failed_commands=()))

    def test_should_prove_green_a_head_whose_required_check_run_passed_was_neutral_or_was_skipped(self):
        for conclusion in PASSING_CONCLUSIONS:
            with self.subTest(conclusion=conclusion):
                # Arrange
                evidence = HeadEvidence(
                    commit="c0ffee",
                    forge_checks=(ForgeCheck(name="unit", conclusion=conclusion),),
                    build_check=NO_TASK_CHECK,
                    commit_checks=NO_COMMIT_CHECKS,
                )

                # Act
                proof = judge_head(evidence)

                # Assert
                self.assertEqual(proof, HeadProof(commit="c0ffee", state="green", failed_commands=()))

    def test_should_name_red_a_head_whose_required_check_run_was_cancelled(self):
        # Arrange
        evidence = HeadEvidence(
            commit="c0ffee",
            forge_checks=(ForgeCheck(name="unit", conclusion="cancelled"),),
            build_check=NO_TASK_CHECK,
            commit_checks=NO_COMMIT_CHECKS,
        )

        # Act
        proof = judge_head(evidence)

        # Assert
        self.assertEqual(proof, HeadProof(commit="c0ffee", state="red", failed_commands=("unit",)))

    def test_should_never_prove_green_a_head_a_required_check_did_not_run_on(self):
        for conclusion, expected_state in MISSING_CONCLUSIONS_AND_STATES:
            with self.subTest(conclusion=conclusion):
                # Arrange
                evidence = HeadEvidence(
                    commit="c0ffee",
                    forge_checks=(
                        ForgeCheck(name="unit", conclusion="success"),
                        ForgeCheck(name="lint", conclusion=conclusion),
                    ),
                    build_check=TaskCheck(head="c0ffee", failed_commands=NOTHING_FAILED),
                    commit_checks=CommitChecks(
                        project="oak", commit="c0ffee", results=(CommandResult(command="npm test", exit_code=0),)
                    ),
                )

                # Act
                proof = judge_head(evidence)

                # Assert
                self.assertEqual(proof, HeadProof(commit="c0ffee", state=expected_state, failed_commands=("lint",)))
