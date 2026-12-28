import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brigade.adapters.clients.vibe import answer
from brigade.errors import BrigadeError
from brigade.system.client_shapes import CLIENT_ANSWER_SHAPES
from brigade.system.validate_document import validate_document

FIXTURES = Path(__file__).parent / "fixtures" / "vibe"
DONE_SESSION = "371f67df-093f-dab2-01fa-38834689f662"
CUT_SESSION = "50627de2-dcf5-d0d0-0d79-a612bb6f5ae8"
SESSION = "s1"
STREAM = '{"sessionId": "s1", "type": "message"}\n'
USAGE = {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 9}


def write_line(record: dict) -> str:
    return json.dumps(record) + "\n"


def create_completion(action_id: str, *parts: dict, finish_reason: str = "tool_call") -> list[dict]:
    completed = {"finish_reason": finish_reason, "parts": list(parts), "usage": USAGE}
    return [
        {"type": "action_intent", "payload": {"action_id": action_id, "kind": "completion"}},
        {"type": "action_result", "payload": {"action_id": action_id, "result": {"result": completed}}},
    ]


def create_effect(tool: str, arguments: dict, output: dict | None, status: str = "completed") -> list[dict]:
    entry = {
        "id": "effect-1",
        "type": "effect",
        "createdAt": 1000,
        "updatedAt": 3000,
        "generationStatus": status,
        "detail": {"toolName": tool, "input": arguments},
        "state": {} if output is None else {"output": output},
    }
    return [{"type": "projection_delta", "payload": {"delta": [{"op": "append_entry", "entry": entry}]}}]


def create_success(**content) -> dict:
    return {"type": "success", "structured_content": content}


class VibeRecordedActsTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.sessions = Path(self.home.name) / ".vibe" / "logs" / "session" / "unified"

    def read_recorded_acts(self, output: str) -> dict:
        request = {"schema_version": 1, "output": output, "reasoning_table": {}, "settings": {}, "home": self.home.name}
        document = answer("recorded-acts", request)
        validate_document(document, CLIENT_ANSWER_SHAPES["recorded-acts"])
        return document

    def read_captured_session(self, session_id: str, stream: str) -> dict:
        shutil.copytree(FIXTURES / "session-store" / session_id, self.sessions / session_id)
        return self.read_recorded_acts((FIXTURES / "streams" / stream).read_text(encoding="utf-8"))

    def write_journal(self, records: list[dict], tail: str = "") -> None:
        journal = self.sessions / SESSION / "journal"
        journal.mkdir(parents=True, exist_ok=True)
        lines = "".join(map(write_line, records))
        (journal / "0000000000000001.jsonl").write_text(lines + tail, encoding="utf-8")

    def test_should_give_each_act_of_a_captured_session_with_its_instants_its_result_and_the_tokens_of_its_turn(self):
        # Act
        recorded = self.read_captured_session(DONE_SESSION, "done.jsonl")

        # Assert
        self.assertEqual(
            recorded,
            {
                "schema_version": 1,
                "cut": False,
                "started_at": "2026-11-01T22:10:36.257+00:00",
                "token_weights": None,
                "turns": [
                    {
                        "message_instants": ["2026-11-01T22:10:38.549+00:00"],
                        "finished": False,
                        "usage": {
                            "input_tokens": 7772,
                            "output_tokens": 100,
                            "cache_creation_input_tokens": None,
                            "cache_read_input_tokens": 2944,
                        },
                    },
                    {
                        "message_instants": ["2026-11-01T22:10:39.568+00:00"],
                        "finished": True,
                        "usage": {
                            "input_tokens": 409,
                            "output_tokens": 80,
                            "cache_creation_input_tokens": None,
                            "cache_read_input_tokens": 10496,
                        },
                    },
                ],
                "acts": [
                    {
                        "turn": 0,
                        "shape": "read",
                        "command": None,
                        "target": "notes.txt",
                        "issued_at": "2026-11-01T22:10:38.566+00:00",
                        "answered_at": "2026-11-01T22:10:38.577+00:00",
                        "result": "whole",
                        "result_size": 28,
                        "output": "The ferry returns at seven.\n",
                        "output_path": None,
                        "failed": False,
                    },
                    {
                        "turn": 1,
                        "shape": "text",
                        "command": None,
                        "target": None,
                        "issued_at": "2026-11-01T22:10:39.568+00:00",
                        "answered_at": None,
                        "result": "absent",
                        "result_size": 0,
                        "output": "",
                        "output_path": None,
                        "failed": False,
                    },
                ],
            },
        )

    def test_should_say_that_a_session_ended_on_the_call_of_a_tool_was_cut(self):
        # Act
        recorded = self.read_captured_session(CUT_SESSION, "cut.jsonl")

        # Assert
        self.assertTrue(recorded["cut"])
        self.assertEqual(recorded["acts"][0]["target"], "notes.txt")

    def test_should_give_the_acts_read_up_to_the_line_a_cut_left_unfinished(self):
        # Arrange
        self.write_journal(create_completion("a1"), tail='{"type": "action_int')

        # Act
        recorded = self.read_recorded_acts(STREAM)

        # Assert
        self.assertTrue(recorded["cut"])
        self.assertEqual(
            recorded["turns"],
            [
                {
                    "message_instants": [],
                    "finished": False,
                    "usage": {
                        "input_tokens": 60,
                        "output_tokens": 9,
                        "cache_creation_input_tokens": None,
                        "cache_read_input_tokens": 40,
                    },
                }
            ],
        )

    def test_should_name_the_shape_the_command_and_the_target_of_each_tool(self):
        for tool, arguments, expected in [
            ("file_system.bash", {"command": "ls"}, {"shape": "shell", "command": "ls", "target": None}),
            ("read_file", {"path": "a.py"}, {"shape": "read", "command": None, "target": "a.py"}),
            ("file_system.grep", {"pattern": "a", "path": "b"}, {"shape": "search", "target": "b"}),
            ("file_system.edit", {"file_path": "a.py"}, {"shape": "edit", "target": "a.py"}),
            ("file_system.write_file", {"path": "a.py"}, {"shape": "edit", "target": "a.py"}),
            ("web.web_search", {"query": "a"}, {"shape": "search", "target": None}),
            ("web.web_fetch", {"url": "a"}, {"shape": "search", "target": None}),
            ("ui.ask", {}, {"shape": "other", "target": None}),
        ]:
            with self.subTest(tool=tool):
                # Arrange
                self.write_journal([*create_completion("a1"), *create_effect(tool, arguments, None, "in_progress")])

                # Act
                recorded = self.read_recorded_acts(STREAM)

                # Assert
                self.assertEqual({**recorded["acts"][0], **expected}, recorded["acts"][0])

    def test_should_tell_what_the_journal_holds_of_a_result(self):
        for output, status, expected in [
            (None, "in_progress", {"result": "absent", "answered_at": None}),
            (
                create_success(stdout="out", stderr="err", returncode=0),
                "completed",
                {"result": "whole", "output": "outerr", "result_size": 6, "failed": False},
            ),
            (create_success(stdout="out", returncode=1), "completed", {"result": "whole", "failed": True}),
            (create_success(stdout="out", returncode=137), "completed", {"result": "killed", "failed": True}),
            (create_success(stdout="out", returncode=143), "completed", {"result": "killed"}),
            (create_success(stdout="out", returncode=-9), "completed", {"result": "killed"}),
            (create_success(stdout="out", returncode=-15), "completed", {"result": "killed"}),
            (create_success(content="out", was_truncated=True), "completed", {"result": "cut", "output": "out"}),
            ({"type": "error"}, "completed", {"result": "whole", "output": "", "failed": True}),
        ]:
            with self.subTest(output=output):
                # Arrange
                self.write_journal(
                    [*create_completion("a1"), *create_effect("bash", {"command": "ls"}, output, status)]
                )

                # Act
                recorded = self.read_recorded_acts(STREAM)

                # Assert
                self.assertEqual({**recorded["acts"][0], **expected}, recorded["acts"][0])

    def test_should_count_as_one_act_a_message_whose_text_comes_with_the_call_of_a_tool(self):
        # Arrange
        parts = ({"type": "text", "text": "I list the files."}, {"type": "tool_call"})
        self.write_journal(
            [*create_completion("a1", *parts), *create_effect("bash", {"command": "ls"}, None, "in_progress")]
        )

        # Act
        recorded = self.read_recorded_acts(STREAM)

        # Assert
        [act] = recorded["acts"]
        self.assertEqual(act["shape"], "shell")

    def test_should_say_that_a_session_ended_before_its_first_completion_was_cut(self):
        # Arrange
        self.write_journal([{"type": "session_start", "payload": {}}])

        # Act
        recorded = self.read_recorded_acts(STREAM)

        # Assert
        self.assertTrue(recorded["cut"])
        self.assertEqual(recorded["turns"], [])

    def test_should_refuse_a_journal_whose_records_it_does_not_know(self):
        for record in ({"type": "action_intent"}, {"type": "action_intent", "payload": None}):
            with self.subTest(record=record):
                # Arrange
                self.write_journal([record])

                # Assert
                with self.assertRaises(BrigadeError):
                    # Act
                    self.read_recorded_acts(STREAM)

    def test_should_refuse_an_output_that_names_no_session_or_one_whose_journal_it_cannot_read(self):
        # Arrange
        self.write_journal([{"type": "action_result"}])
        for output in ("", "not JSON\n", '{"type": "message"}\n', '{"sessionId": "gone"}\n', STREAM):
            with (
                self.subTest(output=output),
                # Assert
                self.assertRaises(BrigadeError),
            ):
                # Act
                self.read_recorded_acts(output)
