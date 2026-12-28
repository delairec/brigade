import unittest

from tests.unit.dashboard.measure_contrast import measure_contrast
from tests.unit.dashboard.stylesheet_reader import (
    read_colour_literals_of_the_views,
    read_dark_properties,
    read_light_properties,
    read_rule,
    read_stylesheet,
    read_tone_classes,
)


class DashboardStylesheetTest(unittest.TestCase):
    def test_should_declare_the_tones_the_neutrals_the_spacing_the_radius_the_fonts_and_the_sizes(self):
        # Act
        properties = read_light_properties()

        # Assert
        self.assertEqual(
            properties,
            {
                "--you": "#b36b00",
                "--work": "#2f6fdb",
                "--review": "#138a8a",
                "--done": "#2e8b3e",
                "--limit": "#8a3fc7",
                "--failed": "#c4372f",
                "--off": "#7a7a7a",
                "--bg": "#f4f6f8",
                "--surface": "#ffffff",
                "--sunken": "#eceff3",
                "--line": "#d9dee5",
                "--line-strong": "#b8c0cb",
                "--text": "#171c22",
                "--muted": "#5a6573",
                "--faint": "#8893a1",
                "--ink": "#1d2733",
                "--on-ink": "#ffffff",
                "--space-1": "4px",
                "--space-2": "8px",
                "--space-3": "12px",
                "--space-4": "16px",
                "--space-5": "24px",
                "--space-6": "32px",
                "--space-7": "48px",
                "--radius": "3px",
                "--font-sans": 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
                "--font-mono": 'ui-monospace, "SF Mono", "Cascadia Mono", Menlo, Consolas, "Liberation Mono", monospace',
                "--size-1": "26px",
                "--size-2": "19px",
                "--size-3": "16px",
                "--size-4": "14px",
                "--size-5": "13px",
                "--size-6": "11px",
            },
        )

    def test_should_declare_the_dark_tones_and_neutrals_under_the_dark_colour_scheme(self):
        # Act
        properties = read_dark_properties()

        # Assert
        self.assertEqual(
            properties,
            {
                "--you": "#e0a04b",
                "--work": "#6fa3f7",
                "--review": "#4fc1c1",
                "--done": "#6cc47a",
                "--limit": "#b58cf0",
                "--failed": "#f0796f",
                "--off": "#8c8c8c",
                "--bg": "#0e1216",
                "--surface": "#161b21",
                "--sunken": "#1c232b",
                "--line": "#29313b",
                "--line-strong": "#3b4653",
                "--text": "#e7ebf0",
                "--muted": "#9ca8b6",
                "--faint": "#6f7b89",
                "--ink": "#e7ebf0",
                "--on-ink": "#10151a",
            },
        )

    def test_should_give_each_tone_class_the_custom_property_of_its_tone(self):
        # Act
        classes = read_tone_classes()

        # Assert
        self.assertEqual(
            classes,
            [
                ("you", "you"),
                ("work", "work"),
                ("review", "review"),
                ("done", "done"),
                ("limit", "limit"),
                ("failed", "failed"),
                ("off", "off"),
                ("faint", "faint"),
            ],
        )

    def test_should_write_no_colour_as_a_literal_in_a_rule_of_a_view(self):
        # Act
        literals = read_colour_literals_of_the_views()

        # Assert
        self.assertEqual(literals, [])

    def test_should_draw_with_borders_and_no_shadow_on_system_fonts_and_tabular_figures(self):
        # Act
        stylesheet = read_stylesheet()

        # Assert
        self.assertNotIn("box-shadow", stylesheet)
        self.assertNotIn("@font-face", stylesheet)
        self.assertIn("font-variant-numeric: tabular-nums;", stylesheet)

    def test_should_lay_the_stat_tiles_of_a_view_in_one_ruled_band_of_cells(self):
        # Act
        rule = read_rule(".stat-tiles")

        # Assert
        self.assertEqual(
            rule,
            {
                "display": "grid",
                "grid-template-columns": "repeat(auto-fit, minmax(150px, 1fr))",
                "gap": "1px",
                "background": "var(--line)",
                "border": "1px solid var(--line)",
                "border-radius": "var(--radius)",
                "overflow": "hidden",
            },
        )

    def test_should_draw_a_missing_verdict_and_a_missing_date_in_the_faint_neutral(self):
        # Act
        rule = read_rule(".no-verdict,\n.no-date")

        # Assert
        self.assertEqual(rule, {"color": "var(--faint)"})

    def test_should_show_the_loading_of_the_view_while_the_main_area_is_empty_and_keep_it_to_screen_readers_after(self):
        # Act
        shown = read_rule(".loading")
        hidden = read_rule("main:not(:empty) + .loading")
        spinner = read_rule('.next-tick[aria-busy="true"] h2::after,\n.loading:not(:empty)::before')

        # Assert
        self.assertEqual(
            shown,
            {"display": "flex", "gap": "var(--space-2)", "align-items": "center", "color": "var(--muted)"},
        )
        self.assertEqual(spinner["animation"], "busy-spin 0.8s linear infinite")
        self.assertEqual(
            hidden,
            {
                "position": "absolute",
                "width": "1px",
                "height": "1px",
                "overflow": "hidden",
                "clip-path": "inset(50%)",
                "white-space": "nowrap",
            },
        )

    def test_should_still_the_spinner_of_the_loading_when_the_user_asks_for_less_motion(self):
        # Act
        stylesheet = read_stylesheet()

        # Assert
        self.assertIn(
            '  .next-tick[aria-busy="true"] h2::after,\n  .loading:not(:empty)::before {\n    animation: none;\n',
            stylesheet,
        )

    def test_should_draw_the_button_of_the_next_tick_as_waiting_while_its_dry_run_is_running(self):
        # Act
        rule = read_rule('button[aria-disabled="true"]')

        # Assert
        self.assertEqual(rule, {"opacity": "0.6", "cursor": "progress"})

    def test_should_keep_the_next_tick_within_a_narrow_window(self):
        # Act
        rule = read_rule(".next-tick")

        # Assert
        self.assertEqual(rule["grid-template-columns"], "minmax(0, 1fr)")
        self.assertEqual(rule["overflow-wrap"], "anywhere")

    def test_should_write_the_loading_and_the_words_of_the_next_tick_in_the_muted_neutral(self):
        # Act
        rule = read_rule(".skipped,\n.next-tick-empty,\n.next-tick-status")

        # Assert
        self.assertEqual(rule, {"color": "var(--muted)", "font-size": "var(--size-5)"})

    def test_should_keep_the_muted_neutral_at_a_contrast_of_4_5_or_more_in_both_themes(self):
        # Arrange
        rows = [
            ("light", read_light_properties, "--bg"),
            ("light", read_light_properties, "--surface"),
            ("dark", read_dark_properties, "--bg"),
            ("dark", read_dark_properties, "--surface"),
        ]
        for theme, read_properties, background in rows:
            with self.subTest(theme=theme, background=background):
                properties = read_properties()

                # Act
                contrast = measure_contrast(properties["--muted"], properties[background])

                # Assert
                self.assertGreaterEqual(contrast, 4.5)

    def test_should_keep_the_label_of_a_button_at_a_contrast_of_4_5_or_more_in_both_themes(self):
        # Arrange
        rows = [("light", read_light_properties), ("dark", read_dark_properties)]
        for theme, read_properties in rows:
            with self.subTest(theme=theme):
                properties = read_properties()

                # Act
                contrast = measure_contrast(properties["--text"], properties["--surface"])

                # Assert
                self.assertGreaterEqual(contrast, 4.5)

    def test_should_wrap_the_button_that_wakes_the_tick_within_a_narrow_window(self):
        # Act
        rule = read_rule(".heartbeat-region button")

        # Assert
        self.assertEqual(
            rule,
            {"max-width": "100%", "margin-top": "var(--space-2)", "line-height": "1.3", "white-space": "normal"},
        )

    def test_should_keep_what_a_press_did_to_screen_readers(self):
        # Act
        rule = read_rule(".done")

        # Assert
        self.assertEqual(
            rule,
            {
                "position": "absolute",
                "width": "1px",
                "height": "1px",
                "overflow": "hidden",
                "clip-path": "inset(50%)",
            },
        )

    def test_should_wrap_the_rows_of_needs_you_and_their_commands_in_a_narrow_window(self):
        # Act
        stylesheet = read_stylesheet()

        # Assert
        self.assertEqual(read_rule(".needs-you > div"), {"overflow-wrap": "anywhere"})
        self.assertIn(
            "@media (max-width: 620px) {\n"
            "  .needs-you {\n"
            "    grid-template-columns: auto minmax(0, 1fr);\n"
            "  }\n"
            "\n"
            "  .needs-you .cmd {\n"
            "    white-space: pre-wrap;\n"
            "  }\n",
            stylesheet,
        )

    def test_should_turn_the_rail_into_a_top_bar_under_900px(self):
        # Act
        stylesheet = read_stylesheet()

        # Assert
        self.assertIn("@media (max-width: 900px) {\n  body {\n    grid-template-columns: 1fr;", stylesheet)


class DashboardStylesheetOfTheMockupComponentsTest(unittest.TestCase):
    def test_should_give_each_component_of_the_mockup_a_rule(self):
        # Arrange
        selectors = [
            ".crumbs",
            ".block",
            ".block-head",
            ".block-head p",
            ".panel",
            ".pad",
            "details.fold > summary",
            "details.fold > summary span",
            "details.fold",
            ".kv",
            ".kv dt",
            "figure.chart",
            ".legend",
            ".legend span::before",
            ".legend .soft::before",
            ".lines li",
            ".lines .tag",
            ".steps",
            ".steps li",
            ".steps li::before",
            ".field",
            ".field select,\n.field input",
            ".cmd",
            ".filters",
            '#view[aria-busy="true"]::before',
            '.next-tick[aria-busy="true"] h2::after',
            "button:disabled",
        ]
        for selector in selectors:
            with self.subTest(selector=selector):
                # Act
                rule = read_rule(selector)

                # Assert
                self.assertNotEqual(rule, {})


class DashboardStylesheetOfTheBusyStateTest(unittest.TestCase):
    def test_should_show_the_progress_cursor_over_whatever_is_busy(self):
        # Act
        rule = read_rule('[aria-busy="true"]')

        # Assert
        self.assertEqual(rule, {"cursor": "progress"})
