import unittest

from brigade.waves.group_resume_notices import group_resume_notices

SHOP_W1 = {"notice": "20261227T141500Z", "wave": "shop_w1"}
CAFE_W1 = {"notice": "20261227T141500Z", "wave": "cafe_w1"}
SHOP_W2 = {"notice": "20261228T091000Z", "wave": "shop_w2"}


class GroupResumeNoticesTest(unittest.TestCase):
    def test_should_hold_in_one_notice_the_waves_one_tick_resumed(self):
        # Act
        notices = group_resume_notices([SHOP_W1, CAFE_W1, SHOP_W2])

        # Assert
        self.assertEqual(
            notices,
            [
                [
                    {"notice": "20261227T141500Z", "wave": "shop_w1"},
                    {"notice": "20261227T141500Z", "wave": "cafe_w1"},
                ],
                [{"notice": "20261228T091000Z", "wave": "shop_w2"}],
            ],
        )
