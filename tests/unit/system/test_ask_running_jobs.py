import unittest

from brigade.errors import BrigadeError
from brigade.system.ask_running_jobs import RunningJobsQuery, ask_running_jobs
from tests.unit.forge_double import ForgeDouble

NO_RUNTIME_NEEDED = None
QUERY = RunningJobsQuery(repository="/projects/shop", commit="0123abc", environment={"GH_TOKEN": "token-of-octo-cli"})


class AskRunningJobsTest(unittest.TestCase):
    def test_should_answer_whether_jobs_of_the_commit_are_running(self):
        for running in (True, False):
            with self.subTest(running=running):
                # Arrange
                answer = {"schema_version": 1, "running": running}
                forge = ForgeDouble({"read_running_jobs": lambda request, answer=answer: answer})

                # Act
                is_running = ask_running_jobs(forge, "github", QUERY, NO_RUNTIME_NEEDED)

                # Assert
                self.assertIs(is_running, running)

    def test_should_name_the_repository_the_commit_and_the_login_to_the_forge(self):
        # Arrange
        forge = ForgeDouble({"read_running_jobs": lambda request: {"schema_version": 1, "running": False}})

        # Act
        ask_running_jobs(forge, "github", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(
            forge.list_requests("read_running_jobs"),
            [
                {
                    "schema_version": 1,
                    "repository": "/projects/shop",
                    "commit": "0123abc",
                    "environment": {"GH_TOKEN": "token-of-octo-cli"},
                }
            ],
        )

    def test_should_refuse_an_answer_that_is_no_boolean_naming_the_forge(self):
        # Arrange
        forge = ForgeDouble({"read_running_jobs": lambda request: {"schema_version": 1, "running": "yes"}})

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            ask_running_jobs(forge, "github", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "forge plugin github answered read_running_jobs: running is a string, not a boolean",
        )
