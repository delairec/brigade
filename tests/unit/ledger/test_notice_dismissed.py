import unittest

from brigade.ledger.notice_dismissed import NoticeDismissed


class NoticeDismissedTest(unittest.TestCase):
    def test_should_read_the_notice_dismissed(self):
        # Act
        event = NoticeDismissed.from_document({"event": "notice.dismissed", "notice": "20261227T141500Z"})

        # Assert
        self.assertEqual(event, NoticeDismissed(notice="20261227T141500Z"))

    def test_should_write_the_notice_dismissed(self):
        # Act
        document = NoticeDismissed(notice="20261227T141500Z").to_document()

        # Assert
        self.assertEqual(document, {"notice": "20261227T141500Z"})
