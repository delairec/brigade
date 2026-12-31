import shlex
import unittest

from tests.cli.forgeless_wave_rehearser import MILESTONE_BRANCH, ForgelessWaveRehearserUnderNoPolicy


class PlanLeftToTheUserWithoutAForgeTest(unittest.TestCase):
    def test_should_build_nothing_of_the_plan_until_the_user_merged_it_whatever_the_way(self):
        for way in ("the command named", "a squash"):
            with self.subTest(way=way):
                # Arrange
                rehearser = ForgelessWaveRehearserUnderNoPolicy(self)
                self.addCleanup(rehearser.list_finished_runs)
                command = f"git -C {rehearser.project.path} merge plan/shop_r1"
                merges = {
                    "the command named": [shlex.split(command)[1:]],
                    "a squash": [
                        ("merge", "--quiet", "--squash", "plan/shop_r1"),
                        ("commit", "--quiet", "-m", "docs(plan): empty cart"),
                    ],
                }

                # Act
                recorded = rehearser.record_the_plan_of_a_request()
                before = rehearser.run_brigade("tick", "--once")
                events_before = rehearser.list_event_names()
                branches_before = rehearser.project.run_git("branch", "--list", MILESTONE_BRANCH)
                for arguments in merges[way]:
                    rehearser.project.run_git(*arguments)
                after = rehearser.run_brigade("tick", "--once")

                # Assert
                self.assertIn(f"to merge: {command}\n", recorded.stdout)
                self.assertIn(f"to merge: {command}\n", before.stdout)
                self.assertNotIn("wave.started", events_before)
                self.assertEqual(branches_before, "")
                self.assertNotIn("to merge: ", after.stdout)
                self.assertIn(MILESTONE_BRANCH, rehearser.project.run_git("branch", "--list", MILESTONE_BRANCH))


if __name__ == "__main__":
    unittest.main()
