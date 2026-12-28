import copy
import functools
import operator
import unittest
from itertools import repeat

from brigade.errors import BrigadeError
from brigade.system.client_question import ClientQuestion
from brigade.system.read_client_answer import read_client_answer
from brigade.system.recorded_acts_answer import (
    RecordedAct,
    RecordedActsAnswer,
    RecordedTurn,
    TokenWeights,
    TurnUsage,
)
from brigade.system.recorded_acts_request import RecordedActsRequest

USAGE = {
    "input_tokens": 1,
    "output_tokens": 2,
    "cache_creation_input_tokens": None,
    "cache_read_input_tokens": 4,
}
WEIGHTS = {
    "input_tokens": 1,
    "output_tokens": 5,
    "cache_creation_input_tokens": 2,
    "cache_read_input_tokens": 0.05,
}
ACT = {
    "turn": 0,
    "shape": "shell",
    "command": "ls",
    "target": None,
    "issued_at": "2026-11-20T10:00:00Z",
    "answered_at": None,
    "result": "absent",
    "result_size": 0,
    "output": "",
    "output_path": None,
    "failed": False,
}
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
ACT_KEYS = (
    "turn",
    "shape",
    "command",
    "target",
    "issued_at",
    "answered_at",
    "result",
    "result_size",
    "output",
    "output_path",
    "failed",
)
WHOLE_DOCUMENT = {
    "schema_version": 1,
    "cut": False,
    "started_at": None,
    "token_weights": WEIGHTS,
    "turns": [
        {"message_instants": ["2026-11-20T10:00:00Z"], "finished": True, "usage": USAGE},
        {"message_instants": [], "finished": False, "usage": None},
    ],
    "acts": [ACT],
}
BARE_DOCUMENT = {**WHOLE_DOCUMENT, "token_weights": None, "turns": [], "acts": []}


class RecordedActsAnswerTest(unittest.TestCase):
    def test_should_read_the_turns_the_acts_and_the_weights_the_adapter_states(self):
        # Arrange
        question = ClientQuestion("claude-code", RecordedActsRequest(output=""))

        # Act
        recorded = read_client_answer(question, WHOLE_DOCUMENT)

        # Assert
        self.assertEqual(
            recorded,
            RecordedActsAnswer(
                cut=False,
                started_at=None,
                token_weights=TokenWeights(
                    input_tokens=1, output_tokens=5, cache_creation_input_tokens=2, cache_read_input_tokens=0.05
                ),
                turns=(
                    RecordedTurn(
                        message_instants=("2026-11-20T10:00:00Z",),
                        finished=True,
                        usage=TurnUsage(
                            input_tokens=1,
                            output_tokens=2,
                            cache_creation_input_tokens=None,
                            cache_read_input_tokens=4,
                        ),
                    ),
                    RecordedTurn(message_instants=(), finished=False, usage=None),
                ),
                acts=(
                    RecordedAct(
                        turn=0,
                        shape="shell",
                        command="ls",
                        target=None,
                        issued_at="2026-11-20T10:00:00Z",
                        answered_at=None,
                        result="absent",
                        result_size=0,
                        output="",
                        output_path=None,
                        failed=False,
                    ),
                ),
            ),
        )

    def test_should_refuse_an_answer_a_key_is_missing_from(self):
        # Arrange
        question = ClientQuestion("claude-code", RecordedActsRequest(output=""))
        for key, holder in [
            *zip(("schema_version", "cut", "started_at", "token_weights", "turns", "acts"), repeat(())),
            *zip(TOKEN_KEYS, repeat(("token_weights",))),
            *zip(("message_instants", "finished", "usage"), repeat(("turns", 0))),
            *zip(TOKEN_KEYS, repeat(("turns", 0, "usage"))),
            *zip(ACT_KEYS, repeat(("acts", 0))),
        ]:
            with self.subTest(key=key, holder=holder):
                document = copy.deepcopy(WHOLE_DOCUMENT)
                functools.reduce(operator.getitem, holder, document).pop(key)

                # Assert
                with self.assertRaises(BrigadeError):
                    # Act
                    read_client_answer(question, document)

    def test_should_write_back_the_document_it_was_read_from(self):
        for document in (WHOLE_DOCUMENT, BARE_DOCUMENT):
            with self.subTest(turns=document["turns"]):
                # Arrange
                recorded = RecordedActsAnswer.from_document(document)

                # Act
                written = recorded.to_document()

                # Assert
                self.assertEqual(written, document)
