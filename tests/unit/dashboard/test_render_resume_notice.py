import unittest

from brigade.dashboard.render_resume_notice import render_resume_notice

OAK_W2 = {
    "notice": "20261019T082000Z",
    "wave": "oak_w2",
    "project": "oak",
    "resumed_at": "2026-10-19T08:20:00Z",
    "parked_s": 7800,
}
ELM_W1 = {**OAK_W2, "wave": "elm_w1", "project": "elm", "parked_s": 600}


class RenderResumeNoticeTest(unittest.TestCase):
    def test_should_say_of_each_wave_how_long_it_was_parked_beside_one_button_dismissing_them_all(self):
        # Act
        fragment = render_resume_notice([OAK_W2, ELM_W1])

        # Assert
        self.assertEqual(
            fragment,
            '<li class="needs-you tone-done"><span class="mark" aria-hidden="true">✓</span><div>'
            '<p><a href="#waves/oak_w2">oak_w2</a> was parked on the forge account for 2h10m'
            " and resumed by itself 2026-10-19 08:20Z</p>"
            '<p><a href="#waves/elm_w1">elm_w1</a> was parked on the forge account for 0h10m'
            " and resumed by itself 2026-10-19 08:20Z</p></div>"
            '<div class="act"><button class="btn" type="button" data-post="/api/notices/20261019T082000Z/dismiss"'
            ' aria-label="Dismiss the notice of 2026-10-19 08:20Z">Dismiss</button></div></li>',
        )

    def test_should_escape_the_name_of_the_wave_in_its_link_and_its_label(self):
        # Act
        fragment = render_resume_notice([{**OAK_W2, "wave": "a/<w1>"}])

        # Assert
        self.assertIn('<a href="#waves/a%2F%3Cw1%3E">a/&lt;w1&gt;</a>', fragment)
