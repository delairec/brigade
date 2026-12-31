import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.forge_checks.describe_counted_checks import describe_counted_checks


class DescribeCountedChecksTest(unittest.TestCase):
    def test_should_name_the_project_what_counts_and_both_ways_out(self):
        # Arrange
        project = Entity(name="oak", fields=(EntityField(name="MAIN", value="trunk"),))

        # Act
        description = describe_counted_checks(project)

        # Assert
        self.assertEqual(
            description,
            "oak: trunk requires no check on the forge, so every check run counts; set the required checks of trunk"
            " on the forge, or COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false on @PROJECT.oak",
        )
