import unittest
from importlib.resources import files

from tests.unit.dashboard.page_elements_collector import PageElementsCollector

PAGE = files("brigade.dashboard") / "data" / "index.html"


def collect_page_elements() -> PageElementsCollector:
    collector = PageElementsCollector()
    collector.feed(PAGE.read_text(encoding="utf-8"))
    return collector


class DashboardPageTest(unittest.TestCase):
    def test_should_load_its_script_and_its_stylesheet_from_the_server(self):
        # Act
        collector = collect_page_elements()

        # Assert
        self.assertEqual(
            collector.loaded,
            [
                ("link", {"rel": "stylesheet", "href": "/dashboard.css"}),
                ("script", {"src": "/dashboard.js", "defer": None}),
            ],
        )

    def test_should_hold_no_inline_script_no_inline_style_and_no_style_attribute(self):
        # Act
        collector = collect_page_elements()

        # Assert
        self.assertEqual(collector.inline_scripts, [])
        self.assertEqual(collector.style_elements, [])
        self.assertEqual(collector.inline_attributes, [])

    def test_should_open_its_rail_on_the_brand_mark_linking_home(self):
        # Act
        page = PAGE.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            '<a class="brand" href="#status" aria-label="brigade, home">'
            '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 6l7-3 7 3M3 11l7-3 7 3M3 16l7-3 7 3"/></svg>'
            "brigade</a>",
            page,
        )

    def test_should_hold_outside_every_region_the_line_a_screen_reader_announces_what_a_press_did_from(self):
        # Act
        page = PAGE.read_text(encoding="utf-8")

        # Assert
        self.assertIn('</nav>\n<p id="done" class="done" role="status"></p>\n<div class="page">', page)

    def test_should_leave_the_views_of_its_rail_to_their_region_and_keep_the_addons_group(self):
        # Act
        collector = collect_page_elements()

        # Assert
        self.assertEqual(collector.groups, [("Addons", [])])

    def test_should_hold_the_selector_the_views_the_addons_then_the_heartbeat_at_the_foot_as_regions(self):
        # Act
        collector = collect_page_elements()

        # Assert
        self.assertEqual(
            collector.regions,
            [
                (
                    "form",
                    {"class": "project-selector", "method": "get", "action": "/", "data-region": "/views/selector"},
                ),
                ("div", {"class": "rail-views", "data-region": "/views/rail"}),
                ("div", {"class": "addons-region", "data-region": "/views/addons"}),
                ("div", {"class": "heartbeat-region", "data-region": "/views/heartbeat"}),
            ],
        )

    def test_should_hold_the_next_tick_above_the_view_saying_what_its_button_does_and_empty_until_it_is_pressed(self):
        # Act
        page = PAGE.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            '<section class="next-tick" hidden><h2>Next tick</h2>'
            '<button type="button" data-refresh-next-tick>simulate the next tick</button>'
            '<p class="next-tick-status" role="status"></p>'
            '<div class="next-tick-decisions" data-next-tick="/views/next-tick"><p class="next-tick-empty">'
            "The button runs brigade tick --dry-run, which can take half a minute, and lists here what the next tick"
            " would do; it applies nothing.</p></div></section>\n"
            '<main id="view"></main>',
            page,
        )

    def test_should_hold_after_the_view_the_status_a_screen_reader_announces_the_loading_of_the_view_from(self):
        # Act
        page = PAGE.read_text(encoding="utf-8")

        # Assert
        self.assertIn('<main id="view"></main>\n<p id="loading" class="loading" role="status"></p>', page)

    def test_should_hold_the_notice_a_refused_post_is_shown_in(self):
        # Act
        collector = collect_page_elements()

        # Assert
        self.assertEqual(
            collector.alerts, [("p", {"id": "notice", "class": "notice", "role": "alert", "hidden": None})]
        )
