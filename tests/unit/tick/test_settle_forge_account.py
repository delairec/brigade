import io
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.append_event import append_event
from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_cancelled import WaveCancelled
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted
from brigade.tick.settle_forge_account import ForgeAccountDemand, SettledForgeAccount, settle_forge_account
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.unanswered_login import UnansweredLogin
from brigade.waves.write_forge_account_record import write_forge_account_record
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events

TOKENLESS = UnansweredLogin(login="octo-cli", finding="token_not_given")
UNREACHED = UnansweredLogin(login="octo-cli", finding="forge_out_of_reach")
REFUSED = UnansweredLogin(login="octo-cli", finding="token_refused")
UNAVAILABLE = ForgeAccountUnavailable(login="octo-cli", key="cli")
PARKED = WaveParked(wave="shop_w1", reason="forge_account")
ANSWERING = {"login": "octo-cli"}
SILENT = {"login": None}
REFUSING = {"login": None, "refused": True}
NO_TOKEN_REFUSED = ()
DIGEST_OF_WHAT_THE_FORGE_REFUSED = "f7892a11f155da2b69da4bde2796fd8e7b2ad11ab03b0e2fd751ea537c876778"


def at(hour: int, minute: int) -> datetime:
    return datetime(2026, 10, 19, hour, minute, tzinfo=UTC)


def start_wave(wave: str) -> WaveStarted:
    return WaveStarted(wave=wave, project="shop", branch="main", tasks=("S1",))


class CliForgeDouble:
    def __init__(self, token: str | None, account: dict):
        self.token = token
        self.account = account
        self.asked = []

    def read_login_environment(self, request: dict, runtime) -> dict:
        self.asked.append("token")
        return {"schema_version": 1, "environment": None if self.token is None else {"GH_TOKEN": self.token}}

    def describe_account(self, request: dict, runtime) -> dict:
        self.asked.append("account")
        return {"schema_version": 1, **self.account}


def _refuse_to_resolve_forges() -> dict:
    raise AssertionError("no forge should be resolved")


class SettleForgeAccountTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = create_test_paths(Path(directory.name))
        self.runtime = create_test_runtime(self.paths)
        self.stderr = io.StringIO()

    def record(self, *events: tuple) -> None:
        for instant, event in events:
            append_event(self.paths, instant, event)

    def settle(self, resolve_forges) -> SettledForgeAccount:
        with redirect_stderr(self.stderr):
            return settle_forge_account(
                self.runtime, ForgeAccountDemand(logins=("octo-cli",), resolve_forges=resolve_forges)
            )

    def read_events(self) -> list:
        return list_recorded_events(self.paths.state_root)

    def read_record(self) -> ForgeAccountRecord:
        return read_forge_account_record(self.paths.forge_account_file)

    def test_should_resume_every_wave_parked_on_the_account_once_every_login_answers(self):
        # Arrange
        rows = [
            ("an unavailability before the park", (at(6, 0), UNAVAILABLE)),
            ("an unavailability dated past this tick", (at(23, 0), UNAVAILABLE)),
        ]
        for name, unavailability in rows:
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                self.paths = create_test_paths(Path(directory))
                self.runtime = create_test_runtime(self.paths)
                self.record(
                    (at(5, 0), start_wave("shop_w1")),
                    (at(5, 30), start_wave("shop_w2")),
                    unavailability,
                    (at(6, 5), PARKED),
                    (at(6, 5), WaveParked(wave="shop_w2", reason="forge_account")),
                )
                forge = CliForgeDouble("token-of-cli", ANSWERING)

                # Act
                settled = self.settle(lambda forge=forge: {"github": forge})

                # Assert
                self.assertEqual(settled, SettledForgeAccount(unanswered=(), recorded=2))
                self.assertEqual(
                    self.read_events()[-2:],
                    [
                        WaveResumed(wave="shop_w1", reason="forge_account", by_tick=True),
                        WaveResumed(wave="shop_w2", reason="forge_account", by_tick=True),
                    ],
                )
                self.assertEqual(self.read_record(), ForgeAccountRecord(unavailabilities_answered=1, unanswered=()))

    def test_should_say_on_stderr_that_the_wave_resumed(self):
        # Arrange
        self.record((at(5, 0), start_wave("shop_w1")), (at(6, 5), PARKED))

        # Act
        self.settle(lambda: {"github": CliForgeDouble("token-of-cli", ANSWERING)})

        # Assert
        self.assertEqual(
            self.stderr.getvalue(), "brigade tick: the wave shop_w1 resumed: the forge account answers again\n"
        )

    def test_should_keep_the_wave_parked_with_no_new_event_while_a_login_does_not_answer(self):
        # Arrange
        rows = [
            ("a token not given", None, ANSWERING, ["token"], TOKENLESS, NO_TOKEN_REFUSED),
            ("a forge out of reach", "token-of-cli", SILENT, ["token", "account"], UNREACHED, NO_TOKEN_REFUSED),
            (
                "a refused token",
                "token-of-cli",
                REFUSING,
                ["token", "account"],
                REFUSED,
                (DIGEST_OF_WHAT_THE_FORGE_REFUSED,),
            ),
        ]
        self.record((at(5, 0), start_wave("shop_w1")), (at(6, 0), UNAVAILABLE), (at(6, 5), PARKED))
        for name, token, account, asked, finding, refused_tokens in rows:
            with self.subTest(name):
                forge = CliForgeDouble(token, account)

                # Act
                settled = self.settle(lambda forge=forge: {"github": forge})

                # Assert
                self.assertEqual(settled, SettledForgeAccount(unanswered=(finding,), recorded=0))
                self.assertEqual(self.read_events(), [start_wave("shop_w1"), UNAVAILABLE, PARKED])
                self.assertEqual(
                    self.read_record(), ForgeAccountRecord(unanswered=(finding,), refused_tokens=refused_tokens)
                )
                self.assertEqual(forge.asked, asked)

    def test_should_ask_again_at_the_next_tick_a_forge_out_of_reach_and_never_a_refused_token(self):
        # Arrange
        rows = [("out of reach", SILENT, ["token", "account"]), ("refused", REFUSING, ["token"])]
        self.record((at(5, 0), start_wave("shop_w1")), (at(6, 5), PARKED))
        for name, account, asked in rows:
            with self.subTest(name):
                write_forge_account_record(self.paths.forge_account_file, ForgeAccountRecord())
                first_forge = CliForgeDouble("token-of-cli", account)
                self.settle(lambda forge=first_forge: {"github": forge})
                next_forge = CliForgeDouble("token-of-cli", account)

                # Act
                self.settle(lambda forge=next_forge: {"github": forge})

                # Assert
                self.assertEqual(next_forge.asked, asked)

    def test_should_name_on_stderr_the_login_and_how_the_park_ends(self):
        # Arrange
        rows = [
            (
                "a token not given",
                CliForgeDouble(None, ANSWERING),
                (
                    "brigade tick: the wave shop_w1 is parked: the forge account does not answer: the keyring of this"
                    " machine did not give the token of the login octo-cli; it resumes by itself once the account answers\n"
                ),
            ),
            (
                "a refused token",
                CliForgeDouble("token-of-cli", REFUSING),
                (
                    "brigade tick: the wave shop_w1 is parked: the forge account does not answer: the token of the login"
                    " octo-cli is refused by the forge; repair the login octo-cli, then run brigade wave resume shop_w1\n"
                ),
            ),
        ]
        self.record((at(5, 0), start_wave("shop_w1")), (at(6, 5), PARKED))
        for name, forge, expected in rows:
            with self.subTest(name):
                self.stderr = io.StringIO()

                # Act
                self.settle(lambda forge=forge: {"github": forge})

                # Assert
                self.assertEqual(self.stderr.getvalue(), expected)

    def test_should_park_no_wave_for_an_unavailability_the_account_answered_since(self):
        # Arrange
        self.record((at(6, 0), UNAVAILABLE), (at(8, 0), start_wave("shop_w1")))

        # Act
        settled = self.settle(lambda: {"github": CliForgeDouble("token-of-cli", ANSWERING)})

        # Assert
        self.assertEqual(settled, SettledForgeAccount(unanswered=(), recorded=0))
        self.assertEqual(self.read_events(), [UNAVAILABLE, start_wave("shop_w1")])
        self.assertEqual(self.read_record(), ForgeAccountRecord(unavailabilities_answered=1))

    def test_should_park_every_running_wave_while_a_recorded_unavailability_lasts(self):
        # Arrange
        self.record(
            (at(5, 0), start_wave("shop_w1")),
            (at(5, 0), start_wave("shop_w2")),
            (at(5, 0), start_wave("shop_w3")),
            (at(5, 30), WaveClosed(wave="shop_w2", pr=12)),
            (at(5, 40), WaveBlocked(wave="shop_w3", reason="quota", resume_at="2026-10-19T10:00:00Z")),
            (at(6, 0), UNAVAILABLE),
        )

        # Act
        settled = self.settle(lambda: {"github": CliForgeDouble(None, ANSWERING)})

        # Assert
        self.assertEqual(settled, SettledForgeAccount(unanswered=(TOKENLESS,), recorded=1))
        self.assertEqual(self.read_events()[6:], [PARKED])
        self.assertIn("the wave shop_w1 is parked", self.stderr.getvalue())

    def test_should_park_no_other_wave_for_a_preflight_that_failed_with_no_unavailability(self):
        # Arrange
        self.record((at(5, 0), start_wave("shop_w1")), (at(5, 0), start_wave("shop_w2")), (at(5, 0), PARKED))

        # Act
        settled = self.settle(lambda: {"github": CliForgeDouble(None, ANSWERING)})

        # Assert
        self.assertEqual(settled, SettledForgeAccount(unanswered=(TOKENLESS,), recorded=0))
        self.assertEqual(self.read_events()[3:], [])

    def test_should_ask_nothing_while_no_wave_is_parked_on_the_account_and_it_is_not_unavailable(self):
        # Arrange
        rows = [
            ("a running wave", (at(5, 0), start_wave("shop_w1"))),
            ("a wave parked on the client login", (at(6, 0), WaveParked(wave="shop_w1", reason="client_login"))),
            ("a closed wave", (at(6, 30), WaveClosed(wave="shop_w1", pr=12))),
        ]
        for name, event in rows:
            with self.subTest(name):
                self.record(event)
                events = self.read_events()

                # Act
                settled = self.settle(_refuse_to_resolve_forges)

                # Assert
                self.assertEqual(settled, SettledForgeAccount(unanswered=(), recorded=0))
                self.assertEqual(self.read_events(), events)
                self.assertFalse(self.paths.forge_account_file.exists())

    def test_should_forget_the_refused_login_and_hold_back_its_token_once_no_wave_is_parked_on_the_account(self):
        # Arrange
        write_forge_account_record(
            self.paths.forge_account_file,
            ForgeAccountRecord(
                unavailabilities_answered=3,
                unanswered=(REFUSED,),
                refused_tokens=(DIGEST_OF_WHAT_THE_FORGE_REFUSED,),
            ),
        )

        # Act
        self.settle(_refuse_to_resolve_forges)

        # Assert
        self.assertEqual(
            self.read_record(),
            ForgeAccountRecord(
                unavailabilities_answered=3, unanswered=(), refused_tokens=(DIGEST_OF_WHAT_THE_FORGE_REFUSED,)
            ),
        )

    def test_should_send_once_a_refused_token_and_ask_the_token_of_the_repaired_login_with_no_wave_parked(self):
        # Arrange
        rows = [
            ("no wave open", ()),
            (
                "the parked wave cancelled",
                (
                    (at(5, 0), start_wave("shop_w1")),
                    (at(6, 5), PARKED),
                    (at(6, 30), WaveCancelled(wave="shop_w1", reason="given up")),
                ),
            ),
        ]
        for name, events in rows:
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                self.paths = create_test_paths(Path(directory))
                self.runtime = create_test_runtime(self.paths)
                self.record((at(4, 0), UNAVAILABLE), *events)
                refusing_forge = CliForgeDouble("token-of-cli", REFUSING)
                repaired_forge = CliForgeDouble("token-of-the-repaired-cli", ANSWERING)

                # Act
                refused = self.settle(lambda forge=refusing_forge: {"github": forge})
                held_back = self.settle(lambda forge=refusing_forge: {"github": forge})
                repaired = self.settle(lambda forge=repaired_forge: {"github": forge})

                # Assert
                self.assertEqual(refused, SettledForgeAccount(unanswered=(REFUSED,), recorded=0))
                self.assertEqual(held_back, SettledForgeAccount(unanswered=(REFUSED,), recorded=0))
                self.assertEqual(refusing_forge.asked, ["token", "account", "token"])
                self.assertEqual(repaired, SettledForgeAccount(unanswered=(), recorded=0))

    def test_should_never_send_again_a_refused_token_given_back_after_another_finding(self):
        # Arrange
        rows = [
            ("a token not given in between", CliForgeDouble(None, ANSWERING)),
            ("another token, the forge out of reach", CliForgeDouble("token-of-the-repaired-cli", SILENT)),
            ("another token, refused too", CliForgeDouble("token-of-the-repaired-cli", REFUSING)),
        ]
        for name, forge_in_between in rows:
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                self.paths = create_test_paths(Path(directory))
                self.runtime = create_test_runtime(self.paths)
                self.record((at(4, 0), UNAVAILABLE))
                self.settle(lambda: {"github": CliForgeDouble("token-of-cli", REFUSING)})
                self.settle(lambda forge=forge_in_between: {"github": forge})
                forge = CliForgeDouble("token-of-cli", REFUSING)

                # Act
                settled = self.settle(lambda forge=forge: {"github": forge})

                # Assert
                self.assertEqual(settled, SettledForgeAccount(unanswered=(REFUSED,), recorded=0))
                self.assertEqual(forge.asked, ["token"])

    def test_should_never_send_a_refused_token_for_an_unavailability_recorded_after_an_answer(self):
        # Arrange
        self.record((at(4, 0), UNAVAILABLE))
        self.settle(lambda: {"github": CliForgeDouble("token-of-cli", REFUSING)})
        self.settle(lambda: {"github": CliForgeDouble("token-of-the-repaired-cli", ANSWERING)})
        self.record((at(7, 0), UNAVAILABLE))
        forge = CliForgeDouble("token-of-cli", REFUSING)

        # Act
        settled = self.settle(lambda: {"github": forge})

        # Assert
        self.assertEqual(settled, SettledForgeAccount(unanswered=(REFUSED,), recorded=0))
        self.assertEqual(forge.asked, ["token"])

    def test_should_keep_a_wave_parked_until_it_is_resumed_by_hand_though_its_refused_login_gives_another_token(self):
        # Arrange
        self.record((at(5, 0), start_wave("shop_w1")), (at(6, 0), UNAVAILABLE), (at(6, 5), PARKED))
        self.settle(lambda: {"github": CliForgeDouble("token-of-cli", REFUSING)})
        forge = CliForgeDouble("token-of-the-repaired-cli", ANSWERING)

        # Act
        settled = self.settle(lambda: {"github": forge})

        # Assert
        self.assertEqual(settled, SettledForgeAccount(unanswered=(REFUSED,), recorded=0))
        self.assertEqual(forge.asked, ["token"])
