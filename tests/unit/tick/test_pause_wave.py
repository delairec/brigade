import io
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.append_event import append_event
from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_parked import WaveParked
from brigade.tick.actions import PauseWave
from brigade.tick.pause_wave import pause_wave
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime


class PauseWaveTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = create_test_paths(Path(directory.name))
        self.runtime = create_test_runtime(self.paths)

    def pause(self, reason: str, resume_at: str | None) -> str:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            pause_wave(self.runtime, PauseWave(wave="shop_w1", reason=reason, resume_at=resume_at))
        return stderr.getvalue()

    def test_should_name_the_login_lost_in_the_course_of_the_tick_and_say_the_wave_resumes_by_itself(self):
        # Arrange
        append_event(
            self.paths,
            datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
            ForgeAccountUnavailable(login="octo-build", key="build"),
        )

        # Act
        stderr = self.pause("forge_account", resume_at=None)

        # Assert
        self.assertEqual(
            stderr,
            "brigade tick: the wave shop_w1 is parked: the forge account does not answer: the keyring of this machine"
            " did not give the token of the login octo-build; it resumes by itself once the account answers\n",
        )

    def test_should_send_the_user_to_the_client_login_of_a_wave_parked_on_it(self):
        # Act
        stderr = self.pause("client_login", resume_at=None)

        # Assert
        self.assertEqual(
            stderr,
            "brigade tick: the wave shop_w1 parked: the login of its AI client is lost; sign in to the client again,"
            " then run brigade wave resume shop_w1\n",
        )

    def test_should_record_the_park_or_the_block_of_the_wave(self):
        # Arrange
        rows = [
            ("client_login", None, WaveParked(wave="shop_w1", reason="client_login")),
            (
                "quota",
                "2026-10-19T10:00:00Z",
                WaveBlocked(wave="shop_w1", reason="quota", resume_at="2026-10-19T10:00:00Z"),
            ),
        ]
        for reason, resume_at, expected in rows:
            with self.subTest(reason):
                # Act
                self.pause(reason, resume_at)

                # Assert
                self.assertEqual(
                    self.runtime.read_ledger(self.paths.state_root).entries[-1].event,
                    expected,
                )
