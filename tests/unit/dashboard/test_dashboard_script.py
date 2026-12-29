import unittest
from importlib.resources import files

SCRIPT = files("brigade.dashboard") / "data" / "dashboard.js"


class DashboardScriptTest(unittest.TestCase):
    def test_should_show_a_refused_post_in_the_page_and_never_in_an_alert(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertNotIn("window.alert", script)
        self.assertIn('document.getElementById("notice")', script)

    def test_should_poll_every_region_of_the_page(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn('document.querySelectorAll("[data-region]")', script)

    def test_should_keep_the_open_details_and_the_focus_across_a_swap(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn('querySelectorAll("details[open] > summary")', script)
        self.assertIn("document.activeElement", script)

    def test_should_run_the_dry_run_on_the_button_of_the_next_tick_alone(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertEqual(script.count("region.dataset.nextTick"), 1)
        self.assertEqual(script.count("simulateNextTick"), 2)
        self.assertIn('document.addEventListener("click", simulateNextTick);', script)
        self.assertIn(
            "async function simulateNextTick(event) {\n"
            '  const button = event.target.closest("[data-refresh-next-tick]");\n'
            '  const region = document.querySelector("[data-next-tick]");\n'
            "  if (button === null || isPending(region)) {\n"
            "    return;\n"
            "  }\n",
            script,
        )

    def test_should_start_no_poll_of_a_region_while_its_last_request_is_pending(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("function isPending(region) {\n  return lastRequests.has(region);\n}\n", script)
        self.assertIn("    return;\n  }\n  showRegions(isPending);\n}\n", script)
        self.assertIn('document.addEventListener("visibilitychange", () => showRegions(isPending));', script)
        self.assertIn("  const shown = isLeftOut(view) ? Promise.resolve() : showView(view,", script)
        self.assertIn("    if (!isLeftOut(region)) {\n", script)

    def test_should_show_the_answer_of_the_last_request_of_a_region_alone(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("    if (lastRequests.get(region) !== request) {\n      return false;\n    }\n", script)

    def test_should_announce_the_loading_of_a_view_until_its_content_shows(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn('const LOADING_VIEW = "Loading the view\u2026";\n', script)
        self.assertIn(
            "async function showView(region, path) {\n"
            '  const loading = document.getElementById("loading");\n'
            "  if (path !== shownView) {\n"
            "    loading.textContent = LOADING_VIEW;\n"
            "  }\n"
            "  const isShown = await showRegion(region, path);\n"
            "  if (!isPending(region)) {\n"
            '    loading.textContent = "";\n'
            "  }\n",
            script,
        )

    def test_should_keep_announcing_the_loading_of_a_view_the_server_did_not_answer_and_give_it_no_read_time(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("  if (isShown) {\n    shownView = path;\n    stampReadTime(region);\n  }\n", script)

    def test_should_show_the_next_tick_on_home_alone(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn('document.querySelector(".next-tick").hidden = selectView() !== FIRST_VIEW;', script)

    def test_should_keep_the_open_state_the_server_renders_for_a_details_the_replaced_fragment_did_not_show(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("if (shownSummaries.has(summary.textContent))", script)

    def test_should_poll_at_the_interval_the_server_writes_into_the_page(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "const POLL_INTERVAL_MS = Number("
            "document.querySelector('meta[name=\"brigade-poll-interval-ms\"]').content);",
            script,
        )
        self.assertNotIn("5000", script)

    def test_should_mark_a_wait_busy_only_once_it_lasts_300_ms_and_clear_it_when_the_wait_ends(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("const BUSY_DELAY_MS = 300;\n", script)
        self.assertIn(
            "async function waitVisibly(element, wait) {\n"
            '  const shown = window.setTimeout(() => element.setAttribute("aria-busy", "true"), BUSY_DELAY_MS);\n'
            "  try {\n"
            "    return await wait;\n"
            "  } finally {\n"
            "    window.clearTimeout(shown);\n"
            '    element.removeAttribute("aria-busy");\n'
            "  }\n"
            "}\n",
            script,
        )

    def test_should_show_the_view_busy_on_a_navigation_the_user_chose_and_never_on_the_poll(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            'function showChosenView() {\n  return waitVisibly(document.getElementById("view"), showRegions());\n}\n',
            script,
        )
        self.assertIn('window.addEventListener("hashchange", showChosenView);', script)
        self.assertIn("    return;\n  }\n  showRegions(isPending);\n}\n", script)

    def test_should_hold_every_post_button_of_an_address_disabled_until_its_request_and_the_refresh_end(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "function markPendingPosts() {\n"
            '  for (const button of document.querySelectorAll("button[data-post]")) {\n'
            "    button.disabled = pendingPosts.has(button.dataset.post);\n"
            "  }\n"
            "}\n",
            script,
        )
        self.assertIn(
            "  pendingPosts.add(address);\n"
            "  markPendingPosts();\n"
            "  try {\n"
            '    const response = await fetch(address, { method: "POST", headers: { [TOKEN_HEADER]: readToken() } });\n'
            '    showNotice(response.ok ? "" : (await response.json()).error);\n'
            "    if (response.ok) {\n"
            "      await showOutcome(button);\n"
            "    }\n"
            "    await showRegions();\n"
            "  } catch {\n"
            "    showNotice(`The dashboard server did not answer ${address}.`);\n"
            "  } finally {\n"
            "    pendingPosts.delete(address);\n"
            "    markPendingPosts();\n"
            "    if (document.activeElement === document.body) {\n"
            "      button.focus();\n"
            "    }\n"
            "  }\n",
            script,
        )
        self.assertIn('  await waitVisibly(document.getElementById("view"), sendPost(button));\n', script)

    def test_should_keep_a_pending_post_button_disabled_across_a_swap(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn("  shownFragments.set(region, fragment);\n  markPendingPosts();\n", script)

    def test_should_say_the_dry_run_is_running_and_then_when_it_was_read_and_keep_the_focus_on_its_button(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            '  button.setAttribute("aria-disabled", "true");\n'
            "  status.textContent = RUNNING_DRY_RUN;\n"
            "  const isShown = await waitVisibly(\n"
            '    button.closest(".next-tick"),\n'
            "    showRegion(region, region.dataset.nextTick),\n"
            "  );\n"
            '  status.textContent = isShown ? `Read at ${readClock()}Z.` : "";\n'
            '  button.removeAttribute("aria-disabled");\n',
            script,
        )

    def test_should_compare_the_four_days_picked_as_soon_as_a_change_leaves_them_all_valid(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "function submitRanges(event) {\n"
            '  const form = event.target.closest("form[data-ranges]");\n'
            '  if (form === null || event.target.type !== "date" || !form.checkValidity()) {\n'
            "    return;\n"
            "  }\n"
            "  const day = (name) => form.elements[name].value;\n"
            '  window.location.hash = `ledger?range=${day("before-start")}..${day("before-end")}'
            '&range=${day("after-start")}..${day("after-end")}`;\n'
            "}\n",
            script,
        )
        self.assertIn('document.addEventListener("change", submitRanges);', script)

    def test_should_say_in_the_notice_a_region_the_server_did_not_answer(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "  } catch {\n"
            "    showNotice(`The dashboard server did not answer ${path}.`);\n"
            "    return false;\n"
            "  } finally {\n"
            "    if (lastRequests.get(region) === request) {\n"
            "      lastRequests.delete(region);\n"
            "    }\n"
            "  }\n"
            "}\n",
            script,
        )

    def test_should_announce_what_a_press_did_and_move_the_focus_to_what_replaces_the_button(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "async function showOutcome(button) {\n"
            '  const region = button.closest("[data-region], #view");\n'
            "  if (button.dataset.done === undefined || region === null) {\n"
            "    return;\n"
            "  }\n"
            "  await showRegion(region, region.dataset.region ?? `/views/${selectView()}`);\n"
            '  document.getElementById("done").textContent = button.dataset.done;\n'
            "  restoreFocus(region, button.id);\n"
            "}\n",
            script,
        )

    def test_should_keep_the_button_and_its_focus_when_the_press_fails(self):
        # Act
        script = SCRIPT.read_text(encoding="utf-8")

        # Assert
        self.assertIn(
            "    markPendingPosts();\n    if (document.activeElement === document.body) {\n      button.focus();\n    }\n",
            script,
        )
