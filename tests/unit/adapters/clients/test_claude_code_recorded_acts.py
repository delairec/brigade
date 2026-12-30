import json
import unittest

from brigade.adapters.clients.claude_code import answer
from brigade.errors import BrigadeError
from brigade.system.client_shapes import CLIENT_ANSWER_SHAPES
from brigade.system.validate_document import validate_document

USAGE = {
    "input_tokens": 2,
    "output_tokens": 3,
    "cache_creation_input_tokens": 100,
    "cache_read_input_tokens": 50,
}
TOKEN_WEIGHTS = {
    "input_tokens": 1,
    "output_tokens": 5,
    "cache_creation_input_tokens": 2,
    "cache_read_input_tokens": 0.05,
}
NO_RESULT = {"output": "", "result": "absent", "result_size": 0, "output_path": None, "failed": False}


def create_message(message_id: str, second: int, *content: dict) -> dict:
    return {
        "type": "assistant",
        "timestamp": f"2026-11-20T10:00:{second:02d}.000Z",
        "message": {"id": message_id, "role": "assistant", "content": list(content), "usage": USAGE},
    }


def create_call(call_id: str, name: str, **arguments) -> dict:
    return {"type": "tool_use", "id": call_id, "name": name, "input": arguments}


def create_result(call_id: str, second: int, content: str | list, **changes) -> dict:
    is_error = changes.pop("is_error", False)
    item = {"type": "tool_result", "tool_use_id": call_id, "content": content, "is_error": is_error}
    return {
        "type": "user",
        "timestamp": f"2026-11-20T10:00:{second:02d}.000Z",
        "message": {"role": "user", "content": [item]},
        "tool_use_result": changes,
    }


def write_line(event: dict) -> str:
    return json.dumps(event) + "\n"


def read_recorded_acts(*events: dict, tail: str = "") -> dict:
    output = "".join(map(write_line, events)) + tail
    document = answer(
        "recorded-acts",
        {"schema_version": 1, "output": output, "reasoning_table": {}, "settings": {}, "home": "/srv/homes/ada"},
    )
    validate_document(document, CLIENT_ANSWER_SHAPES["recorded-acts"])
    return document


class ClaudeCodeRecordedActsTest(unittest.TestCase):
    def test_should_give_each_act_with_its_instants_its_command_its_result_and_the_tokens_of_its_turn(self):
        # Arrange
        thinking = {"type": "thinking", "thinking": "hm"}

        # Act
        recorded = read_recorded_acts(
            {"type": "system", "subtype": "init"},
            create_message("m1", 1, thinking),
            create_message("m1", 2, create_call("c1", "Bash", command="git status")),
            create_message("m1", 3, create_call("c2", "Read", file_path="/srv/oak/a.py")),
            create_result("c1", 4, "clean"),
            create_result("c2", 6, "print()"),
            create_message("m2", 9, {"type": "text", "text": "Done."}),
            {"type": "result", "subtype": "success", "result": "Done."},
        )

        # Assert
        self.assertEqual(
            recorded,
            {
                "schema_version": 1,
                "cut": False,
                "started_at": None,
                "token_weights": TOKEN_WEIGHTS,
                "turns": [
                    {
                        "message_instants": [
                            "2026-11-20T10:00:01.000Z",
                            "2026-11-20T10:00:02.000Z",
                            "2026-11-20T10:00:03.000Z",
                        ],
                        "finished": False,
                        "usage": USAGE,
                    },
                    {"message_instants": ["2026-11-20T10:00:09.000Z"], "finished": True, "usage": USAGE},
                ],
                "acts": [
                    {
                        "turn": 0,
                        "shape": "shell",
                        "command": "git status",
                        "target": None,
                        "issued_at": "2026-11-20T10:00:02.000Z",
                        "answered_at": "2026-11-20T10:00:04.000Z",
                        "result": "whole",
                        "result_size": 5,
                        "output": "clean",
                        "output_path": None,
                        "failed": False,
                    },
                    {
                        "turn": 0,
                        "shape": "read",
                        "command": None,
                        "target": "/srv/oak/a.py",
                        "issued_at": "2026-11-20T10:00:03.000Z",
                        "answered_at": "2026-11-20T10:00:06.000Z",
                        "result": "whole",
                        "result_size": 7,
                        "output": "print()",
                        "output_path": None,
                        "failed": False,
                    },
                    {
                        "turn": 1,
                        "shape": "text",
                        "command": None,
                        "target": None,
                        "issued_at": "2026-11-20T10:00:09.000Z",
                        "answered_at": None,
                        **NO_RESULT,
                    },
                ],
            },
        )

    def test_should_name_the_shape_of_each_tool_and_its_target(self):
        for name, arguments, shape, target in [
            ("Edit", {"file_path": "/srv/a.py"}, "edit", "/srv/a.py"),
            ("Write", {"file_path": "/srv/a.py"}, "edit", "/srv/a.py"),
            ("NotebookEdit", {"notebook_path": "/srv/a.ipynb"}, "edit", "/srv/a.ipynb"),
            ("Grep", {"pattern": "wave", "path": "/srv"}, "search", "/srv"),
            ("Glob", {"pattern": "*.py"}, "search", None),
            ("WebSearch", {"query": "wave"}, "search", None),
            ("WebFetch", {"url": "https://example.org"}, "search", None),
            ("Monitor", {"command": "tail -f log"}, "wait", None),
            ("ToolSearch", {"query": "wave"}, "other", None),
        ]:
            with self.subTest(name=name):
                # Act
                recorded = read_recorded_acts(create_message("m1", 1, create_call("c1", name, **arguments)))

                # Assert
                self.assertEqual(
                    recorded["acts"],
                    [
                        {
                            "turn": 0,
                            "shape": shape,
                            "command": None,
                            "target": target,
                            "issued_at": "2026-11-20T10:00:01.000Z",
                            "answered_at": None,
                            **NO_RESULT,
                        }
                    ],
                )

    def test_should_tell_what_the_stream_holds_of_a_result(self):
        # Arrange
        persisted = "<persisted-output>\nOutput too large (95KB). Full output saved to: /srv/out/o1.txt\n\nPreview"
        background = "Command running in background with ID: b1. Output is being written to: /srv/t/b1.output. You will"
        moved = "[… earlier output omitted; full output: /srv/t/b2.output]\nRan 3 tests"
        for arguments, result, expected in [
            ({}, create_result("c1", 2, "out"), {"result": "whole", "output": "out", "result_size": 3}),
            ({}, create_result("c1", 2, "Exit code 1\nout", is_error=True), {"result": "whole", "failed": True}),
            ({}, create_result("c1", 2, "Exit code 137\nout", is_error=True), {"result": "killed", "failed": True}),
            ({}, create_result("c1", 2, "Exit code 143", is_error=True), {"result": "killed"}),
            ({}, create_result("c1", 2, "out", interrupted=True), {"result": "killed"}),
            ({}, create_result("c1", 2, persisted), {"result": "oversized", "output_path": "/srv/out/o1.txt"}),
            (
                {},
                create_result("c1", 2, background, backgroundTaskId="b1"),
                {"result": "background", "output_path": "/srv/t/b1.output"},
            ),
            (
                {},
                create_result("c1", 2, moved, backgroundTaskId="b2"),
                {"result": "background", "output_path": "/srv/t/b2.output"},
            ),
            (
                {},
                create_result("c1", 2, "moved to the background", backgroundTaskId="b3"),
                {"result": "background", "output_path": None},
            ),
            ({"offset": 5}, create_result("c1", 2, "out"), {"result": "cut"}),
            ({"limit": 5}, create_result("c1", 2, "out"), {"result": "cut"}),
            (
                {},
                create_result("c1", 2, [{"type": "text", "text": "out"}, {"type": "image"}]),
                {"output": "out", "result_size": 3},
            ),
        ]:
            with self.subTest(expected=expected, arguments=arguments):
                # Act
                recorded = read_recorded_acts(create_message("m1", 1, create_call("c1", "Bash", **arguments)), result)

                # Assert
                self.assertEqual({**recorded["acts"][0], **expected}, recorded["acts"][0])

    def test_should_read_a_result_whose_details_are_a_text(self):
        # Arrange
        refused = {**create_result("c1", 2, "denied", is_error=True), "tool_use_result": "Error: denied"}

        # Act
        recorded = read_recorded_acts(create_message("m1", 1, create_call("c1", "Bash", command="ls")), refused)

        # Assert
        self.assertEqual(recorded["acts"][0]["result"], "whole")

    def test_should_read_past_a_message_of_the_user_that_answers_no_call(self):
        # Arrange
        call = create_message("m1", 1, create_call("c1", "Bash", command="ls"))
        for content in ("Go on.", [{"type": "text", "text": "Go on."}]):
            with self.subTest(content=content):
                # Act
                recorded = read_recorded_acts(call, {"type": "user", "message": {"content": content}})

                # Assert
                self.assertEqual(recorded["acts"][0]["result"], "absent")

    def test_should_refuse_a_stream_whose_messages_it_does_not_know(self):
        for message in ({"id": "m1"}, None):
            with (
                self.subTest(message=message),
                # Assert
                self.assertRaises(BrigadeError),
            ):
                # Act
                read_recorded_acts({"type": "assistant", "message": message})

    def test_should_give_no_turn_of_a_session_ended_before_its_first_message(self):
        # Act
        recorded = read_recorded_acts({"type": "result", "subtype": "error_during_execution"})

        # Assert
        self.assertEqual(recorded["turns"], [])
        self.assertFalse(recorded["cut"])

    def test_should_keep_the_output_tokens_each_message_carries_when_none_shows_anything(self):
        # Act
        recorded = read_recorded_acts(
            create_message("m1", 1, {"type": "thinking", "thinking": ""}),
            {"type": "result", "subtype": "success", "usage": {"output_tokens": 900}},
        )

        # Assert
        self.assertEqual(recorded["turns"][0]["usage"], USAGE)

    def test_should_share_the_output_tokens_of_the_session_among_its_turns_by_what_each_one_shows(self):
        # Arrange
        counters = {"inputTokens": 4, "outputTokens": 900, "cacheCreationInputTokens": 200, "cacheReadInputTokens": 100}

        # Act
        recorded = read_recorded_acts(
            create_message("m1", 1, create_call("c1", "Bash", command="ls")),
            create_result("c1", 2, ""),
            create_message("m2", 3, {"type": "text", "text": "Thirty-four characters are shown.."}),
            {"type": "result", "subtype": "success", "modelUsage": {"m": counters}},
        )

        # Assert
        self.assertEqual(recorded["turns"][0]["usage"], {**USAGE, "output_tokens": 300})
        self.assertEqual(recorded["turns"][1]["usage"], {**USAGE, "output_tokens": 600})

    def test_should_give_the_acts_read_up_to_the_cut_of_a_stream(self):
        # Act
        recorded = read_recorded_acts(
            create_message("m1", 1, create_call("c1", "Bash", command="ls")), tail='{"type": "user", "mess'
        )

        # Assert
        self.assertTrue(recorded["cut"])
        self.assertEqual(recorded["acts"][0]["command"], "ls")
        self.assertEqual(recorded["turns"][0]["usage"], USAGE)

    def test_should_give_no_turn_of_an_output_that_holds_no_message(self):
        # Act
        recorded = read_recorded_acts(tail="claude: command not found\n")

        # Assert
        self.assertEqual(
            recorded,
            {
                "schema_version": 1,
                "cut": True,
                "started_at": None,
                "token_weights": TOKEN_WEIGHTS,
                "turns": [],
                "acts": [],
            },
        )
