import http.client
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from tests.cli.temporary_machine import CLONE_ENTRY_POINT, TemporaryMachine
from tests.process_launcher import ProcessLauncher

STOP_WAIT_S = 20.0
TWO_WAVES_RESUMED_BY_ONE_TICK = (
    '{"schema_version": 2, "ts": "2026-11-18T09:00:00Z", "event": "wave.started", "wave": "shop_w1",'
    ' "project": "shop", "branch": "integration/M1-empty-cart", "tasks": ["S3"]}\n'
    '{"schema_version": 2, "ts": "2026-11-18T09:00:00Z", "event": "wave.started", "wave": "shop_w2",'
    ' "project": "shop", "branch": "main", "tasks": ["S4"]}\n'
    '{"schema_version": 1, "ts": "2026-11-18T10:00:00Z", "event": "wave.parked", "wave": "shop_w1",'
    ' "reason": "forge_account"}\n'
    '{"schema_version": 1, "ts": "2026-11-18T10:00:00Z", "event": "wave.parked", "wave": "shop_w2",'
    ' "reason": "forge_account"}\n'
    '{"schema_version": 1, "ts": "2026-11-18T10:30:00Z", "event": "wave.resumed", "wave": "shop_w1",'
    ' "reason": "forge_account", "by_tick": true}\n'
    '{"schema_version": 1, "ts": "2026-11-18T10:30:00Z", "event": "wave.resumed", "wave": "shop_w2",'
    ' "reason": "forge_account", "by_tick": true}\n'
)
RESUMED_A_SECOND_TIME = (
    '{"schema_version": 1, "ts": "2026-11-19T08:00:00Z", "event": "wave.parked", "wave": "shop_w1",'
    ' "reason": "forge_account"}\n'
    '{"schema_version": 1, "ts": "2026-11-19T08:05:00Z", "event": "wave.resumed", "wave": "shop_w1",'
    ' "reason": "forge_account", "by_tick": true}\n'
)


def request(url: str, method: str, path: str, headers: dict) -> tuple[int, str]:
    address = urlsplit(url)
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=STOP_WAIT_S)
    try:
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


class BrigadeNoticeDismissTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.machine = TemporaryMachine(Path(directory.name).resolve())
        self.machine.install_awawa(self)
        self.machine.run_init()
        self.ledger = self.machine.state_home / "brigade" / "ledger"
        self.ledger.mkdir(parents=True, exist_ok=True)
        (self.ledger / "2026-11.jsonl").write_text(TWO_WAVES_RESUMED_BY_ONE_TICK)

    def start_serving(self) -> str:
        process = ProcessLauncher.start(
            [sys.executable, str(CLONE_ENTRY_POINT), "serve", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=self.machine.describe_environment(),
        )
        self.addCleanup(process.communicate, timeout=STOP_WAIT_S)
        self.addCleanup(process.terminate)
        return process.stdout.readline().strip()

    def press_dismiss(self, url: str) -> int:
        _, page = request(url, "GET", "/", {})
        token = re.search(r'name="brigade-token" content="([^"]+)"', page).group(1)
        _, home = request(url, "GET", "/views/status", {})
        address = re.search(r'data-post="(/api/notices/[^"]+)"', home).group(1)
        address_of_the_page = urlsplit(url)
        origin = f"{address_of_the_page.scheme}://{address_of_the_page.netloc}"
        status, _ = request(url, "POST", address, {"X-Brigade-Token": token, "Origin": origin, "Content-Length": "0"})
        return status

    def list_waves_shown_resumed(self) -> list[dict]:
        completed = self.machine.run_brigade(CLONE_ENTRY_POINT, "status", "--json")
        return json.loads(completed.stdout)["self_resumed_waves"]

    def test_should_dismiss_from_the_page_the_waves_one_tick_resumed(self):
        # Arrange
        url = self.start_serving()

        # Act
        status = self.press_dismiss(url)

        # Assert
        _, home = request(url, "GET", "/views/status", {})
        self.assertEqual(status, 200)
        self.assertNotIn("resumed by itself", home)
        self.assertEqual(self.list_waves_shown_resumed(), [])

    def test_should_dismiss_by_the_command_brigade_status_names(self):
        # Arrange
        shown = self.machine.run_brigade(CLONE_ENTRY_POINT, "status").stdout
        command = re.search(r"^dismiss    brigade (.+)$", shown, re.MULTILINE).group(1)

        # Act
        completed = self.machine.run_brigade(CLONE_ENTRY_POINT, *command.split())

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout, "dismissed the notice 20261118T103000Z of the resume of shop_w1, shop_w2\n")
        self.assertEqual(self.list_waves_shown_resumed(), [])

    def test_should_show_a_later_resume_again_once_the_first_is_dismissed(self):
        # Arrange
        self.machine.run_brigade(CLONE_ENTRY_POINT, "notice", "dismiss", "20261118T103000Z")

        # Act
        with (self.ledger / "2026-11.jsonl").open("a") as ledger:
            ledger.write(RESUMED_A_SECOND_TIME)

        # Assert
        self.assertEqual(
            self.list_waves_shown_resumed(),
            [
                {
                    "notice": "20261119T080500Z",
                    "wave": "shop_w1",
                    "project": "shop",
                    "resumed_at": "2026-11-19T08:05:00Z",
                    "parked_s": 300,
                }
            ],
        )
