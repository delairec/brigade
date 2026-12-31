import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import UsageError
from brigade.registry.choose_removed_settings import choose_removed_settings
from tests.unit.terminal_double import TerminalDouble

PATH = EntityField(name="PATH", value="/srv/app")
STATUS = EntityField(name="STATUS", value="paused")
MERGE = EntityField(name="MERGE", value="squash")
SLOTS = EntityField(name="SLOTS", value="2")
PRIVATE = EntityField(name="PRIVATE", value="stn_[0-9a-f]{12}")
PUBLIC = EntityField(name="PUBLIC", value="alice@example\\.org")
PROJECT_OF_FOUR_SETTINGS = Entity(name="app", fields=(PATH, MERGE, SLOTS, PRIVATE, PUBLIC, STATUS))
SETTINGS_QUESTION = (
    "@PROJECT.app holds these settings:\n"
    "  1  MERGE       squash\n"
    "  2  SLOTS       2\n"
    "  3  PRIVATE     stn_[0-9a-f]{12}\n"
    "  4  PUBLIC      alice@example\\.org\n"
    "Settings: keep all, select or discard all [keep all]: "
)
SELECTION_QUESTION = "Numbers to keep, separated by commas, as 1,3: "


class ChooseRemovedSettingsTest(unittest.TestCase):
    def test_should_ask_one_question_listing_the_settings_numbered_from_1(self):
        # Arrange
        terminal = TerminalDouble("keep all")

        # Act
        choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

        # Assert
        self.assertEqual(terminal.questions, [SETTINGS_QUESTION])

    def test_should_remove_no_setting_when_all_are_kept(self):
        for answer in ["keep all", ""]:
            with self.subTest(answer=answer):
                # Arrange
                terminal = TerminalDouble(answer)

                # Act
                removed = choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

                # Assert
                self.assertEqual(removed, ())

    def test_should_remove_every_setting_with_no_second_question_when_all_are_discarded(self):
        # Arrange
        terminal = TerminalDouble("discard all")

        # Act
        removed = choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

        # Assert
        self.assertEqual(removed, (MERGE, SLOTS, PRIVATE, PUBLIC))
        self.assertEqual(terminal.questions, [SETTINGS_QUESTION])

    def test_should_remove_the_settings_whose_number_is_not_selected(self):
        for selection in ["1,3", " 3 , 1 "]:
            with self.subTest(selection=selection):
                # Arrange
                terminal = TerminalDouble("select", selection)

                # Act
                removed = choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

                # Assert
                self.assertEqual(removed, (SLOTS, PUBLIC))
                self.assertEqual(terminal.questions, [SETTINGS_QUESTION, SELECTION_QUESTION])

    def test_should_refuse_an_answer_that_is_none_of_the_three(self):
        # Arrange
        terminal = TerminalDouble("discard")

        # Act
        with self.assertRaises(UsageError) as refusal:
            choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

        # Assert
        self.assertEqual(str(refusal.exception), "'discard' is not an answer: keep all, select or discard all")

    def test_should_refuse_numbers_that_are_not_all_of_the_list(self):
        for selection in ["1,5", "0", "1,,3", "one", ""]:
            with self.subTest(selection=selection):
                # Arrange
                terminal = TerminalDouble("select", selection)

                # Act
                with self.assertRaises(UsageError) as refusal:
                    choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

                # Assert
                self.assertEqual(
                    str(refusal.exception),
                    f"'{selection}' is not a list of numbers from 1 to 4, separated by commas",
                )

    def test_should_ask_nothing_with_no_setting_held(self):
        # Arrange
        terminal = TerminalDouble()
        project = Entity(name="app", fields=(PATH, STATUS))

        # Act
        removed = choose_removed_settings(project, terminal.ask)

        # Assert
        self.assertEqual(removed, ())
        self.assertEqual(terminal.questions, [])

    def test_should_remove_no_setting_when_no_terminal_answers(self):
        # Arrange
        terminal = TerminalDouble(None)

        # Act
        removed = choose_removed_settings(PROJECT_OF_FOUR_SETTINGS, terminal.ask)

        # Assert
        self.assertEqual(removed, ())
