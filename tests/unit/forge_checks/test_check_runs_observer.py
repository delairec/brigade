import unittest

from brigade.forge_checks.check_runs_observer import CheckRunsObserver
from brigade.forge_checks.observed_check_run import ObservedCheckRun
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_double import ForgeDouble

BRANCH_REQUEST = {"repository": "/srv/oak", "branch": "main"}
FAILED_PREVIEW_ON_MAIN = {
    "pull_request": None,
    "branch": "main",
    "base": None,
    "head": "4567def",
    "name": "preview",
    "conclusion": "failure",
    "completed_at": "2026-10-19T08:00:00Z",
}
OBSERVED_PREVIEW_ON_MAIN = ObservedCheckRun(
    repository="/srv/oak",
    pull_request=None,
    branch="main",
    base=None,
    head="4567def",
    name="preview",
    conclusion="failure",
    completed_at="2026-10-19T08:00:00Z",
)


class CheckRunsObserverTest(unittest.TestCase):
    def setUp(self):
        self.observed: dict[ObservedCheckRun, None] = {}

    def test_should_note_once_each_check_run_the_forge_lists_and_hand_its_answer_on(self):
        # Arrange
        listing = {"schema_version": 1, "check_runs": [FAILED_PREVIEW_ON_MAIN]}
        observer = CheckRunsObserver(ForgeDouble({"list_check_runs": lambda request: listing}), self.observed)
        observer.list_check_runs(BRANCH_REQUEST, create_test_runtime())

        # Act
        answer = observer.list_check_runs(BRANCH_REQUEST, create_test_runtime())

        # Assert
        self.assertEqual(answer, listing)
        self.assertEqual(list(self.observed), [OBSERVED_PREVIEW_ON_MAIN])

    def test_should_note_the_checks_of_the_pull_request_the_forge_finds(self):
        # Arrange
        pull_request = {
            "number": 12,
            "base": "integration/carts",
            "head": "0123abc",
            "checks": [{"name": "unit", "conclusion": "success"}],
        }
        observer = CheckRunsObserver(
            ForgeDouble({"find_pull_request": lambda request: {"schema_version": 1, "pull_request": pull_request}}),
            self.observed,
        )

        # Act
        observer.find_pull_request({"repository": "/srv/oak", "branch": "feature/B7-tides"}, create_test_runtime())

        # Assert
        self.assertEqual(
            list(self.observed),
            [
                ObservedCheckRun(
                    repository="/srv/oak",
                    pull_request=12,
                    branch="feature/B7-tides",
                    base="integration/carts",
                    head="0123abc",
                    name="unit",
                    conclusion="success",
                    completed_at=None,
                )
            ],
        )

    def test_should_note_nothing_where_the_forge_finds_no_pull_request_or_answers_another_operation(self):
        for operation, answer in [
            ("find_pull_request", {"schema_version": 1, "pull_request": None}),
            ("describe_account", {"schema_version": 1, "login": "octo"}),
        ]:
            with self.subTest(operation=operation):
                # Arrange
                forge = ForgeDouble({operation: lambda request, answer=answer: answer})
                observer = CheckRunsObserver(forge, self.observed)

                # Act
                observed_answer = getattr(observer, operation)(BRANCH_REQUEST, create_test_runtime())

                # Assert
                self.assertEqual(observed_answer, answer)
                self.assertEqual(self.observed, {})

    def test_should_lack_an_operation_the_forge_lacks(self):
        # Arrange
        no_answer: dict = {}
        observer = CheckRunsObserver(ForgeDouble(no_answer), self.observed)

        # Act
        lists_required_checks = hasattr(observer, "list_required_checks")

        # Assert
        self.assertFalse(lists_required_checks)
