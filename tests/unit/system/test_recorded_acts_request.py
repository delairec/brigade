import unittest

from brigade.errors import BrigadeError
from brigade.system.read_client_request import read_client_request
from brigade.system.recorded_acts_request import RecordedActsRequest


class RecordedActsRequestTest(unittest.TestCase):
    def test_should_read_the_output_whose_acts_are_asked_for(self):
        # Act
        request = read_client_request("recorded-acts", '{"schema_version": 1, "output": "Reading the task"}')

        # Assert
        self.assertEqual(request, RecordedActsRequest(output="Reading the task"))

    def test_should_refuse_a_request_a_key_is_missing_from(self):
        for request in ('{"schema_version": 1}', '{"output": "Reading the task"}'):
            with (
                self.subTest(request=request),
                # Assert
                self.assertRaises(BrigadeError),
            ):
                # Act
                read_client_request("recorded-acts", request)

    def test_should_write_the_output_it_carries(self):
        # Act
        document = RecordedActsRequest(output="Reading the task").to_document()

        # Assert
        self.assertEqual(document, {"schema_version": 1, "output": "Reading the task"})
