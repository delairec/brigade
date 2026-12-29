import unittest

from brigade.profiles.shell_call import ShellCommand
from brigade.profiles.split_shell_call import split_shell_call

NO_VARIABLES = {}
BOTH_IN_THE_LOG = (ShellCommand(("a",), group_written_to="log"), ShellCommand(("b",), group_written_to="log"))
BOTH_FILTERED = (ShellCommand(("a",), filtered=True), ShellCommand(("b",), filtered=True))


class SplitShellCallTest(unittest.TestCase):
    def test_should_cut_a_call_into_its_simple_commands_the_first_of_each_pipeline(self):
        for text, commands in [
            ("git status && git diff", (ShellCommand(("git", "status")), ShellCommand(("git", "diff")))),
            ("ls brigade | wc -l; pwd", (ShellCommand(("ls", "brigade"), filtered=True), ShellCommand(("pwd",)))),
            ("git fetch || git status &", (ShellCommand(("git", "fetch")), ShellCommand(("git", "status")))),
            ("git add -A\ngit status", (ShellCommand(("git", "add", "-A")), ShellCommand(("git", "status")))),
            ("git log \\\n  --oneline", (ShellCommand(("git", "log", "--oneline")),)),
            ("(git status)", (ShellCommand(("git", "status")),)),
            ("grep 'a|b;c' file", (ShellCommand(("grep", "a|b;c", "file")),)),
            ("git status # the tree; git diff", (ShellCommand(("git", "status")),)),
            ("# the tree\ngit status", (ShellCommand(("git", "status")),)),
            ("SHA=$(git rev-parse HEAD)", (ShellCommand(("git", "rev-parse", "HEAD"), filtered=True),)),
            (
                "make $(cat goals) 2>&1 | tail -3",
                (ShellCommand(("cat", "goals"), filtered=True), ShellCommand(("make", "$(cat goals)"), filtered=True)),
            ),
            (
                "make a$(cat $(find goals) | sort)b; pwd",
                (
                    ShellCommand(("find", "goals"), filtered=True),
                    ShellCommand(("cat", "$(find goals)"), filtered=True),
                    ShellCommand(("make", "a$(cat $(find goals) | sort)b")),
                    ShellCommand(("pwd",)),
                ),
            ),
            (
                "make > $(cat place) | tail -3",
                (
                    ShellCommand(("cat", "place"), filtered=True),
                    ShellCommand(("make",), written_to="$(cat place)", filtered=True),
                ),
            ),
            (
                "make | grep $(cat pattern)",
                (ShellCommand(("cat", "pattern"), filtered=True), ShellCommand(("make",), filtered=True)),
            ),
            (
                """make $(grep ')' "a) b" \\) file)""",
                (
                    ShellCommand(("grep", ")", "a) b", ")", "file"), filtered=True),
                    ShellCommand(("make", """$(grep ')' "a) b" \\) file)""")),
                ),
            ),
            ("make '$(cat goals)'", (ShellCommand(("make", "$(cat goals)")),)),
            ('make "$(cat goals)"', (ShellCommand(("make", "$(cat goals)")),)),
            (
                "if git diff --quiet; then git push; fi",
                (ShellCommand(("git", "diff", "--quiet")), ShellCommand(("git", "push"))),
            ),
            ("for f in a b; do cat $f; done", (ShellCommand(("cat", "$f")),)),
            (
                "cat > notes <<'EOF'\ngit push; rm x\nEOF\ngit status",
                (ShellCommand(("cat",), written_to="notes"), ShellCommand(("git", "status"))),
            ),
            ("LANG=C git status 2>&1", (ShellCommand(("git", "status")),)),
            ("git status # the tree\ngit diff", (ShellCommand(("git", "status")), ShellCommand(("git", "diff")))),
            ("git show main:a#b; pwd", (ShellCommand(("git", "show", "main:a#b")), ShellCommand(("pwd",)))),
            ("grep '' file", (ShellCommand(("grep", "", "file")),)),
            ("make |", (ShellCommand(("make",)),)),
            ("> log; make", (ShellCommand(("make",)),)),
            (
                "if a; then b; elif c; then d; else e; fi",
                (
                    ShellCommand(("a",)),
                    ShellCommand(("b",)),
                    ShellCommand(("c",)),
                    ShellCommand(("d",)),
                    ShellCommand(("e",)),
                ),
            ),
            ("while ! a; do b; done", (ShellCommand(("a",)), ShellCommand(("b",)))),
            ("until a; do b; done", (ShellCommand(("a",)), ShellCommand(("b",)))),
            ("{ time a; }", (ShellCommand(("a",)),)),
            ("grep '|' file", (ShellCommand(("grep", "|", "file")),)),
            ("cut -d ';' -f1 file; pwd", (ShellCommand(("cut", "-d", ";", "-f1", "file")), ShellCommand(("pwd",)))),
            ("find . -exec rm {} \\; -print", (ShellCommand(("find", ".", "-exec", "rm", "{}", ";", "-print")),)),
            ('grep ">" file', (ShellCommand(("grep", ">", "file")),)),
            (r'grep "a\"; b" file', (ShellCommand(("grep", 'a"; b', "file")),)),
            ("grep '#' file", (ShellCommand(("grep", "#", "file")),)),
            ("git status # don't stop\ngit diff", (ShellCommand(("git", "status")), ShellCommand(("git", "diff")))),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.commands, commands)

    def test_should_leave_out_the_words_that_place_or_label_the_other_commands(self):
        for text, commands in [
            ("cd /srv && echo go && git status", (ShellCommand(("git", "status")),)),
            ("cd /srv", (ShellCommand(("cd", "/srv")),)),
            ("set -e; export A=1; source env; . env; printf go; git status", (ShellCommand(("git", "status")),)),
            ("[ -f a ] && [[ -f a ]] && test -f a && git status", (ShellCommand(("git", "status")),)),
            ("git status || true || : || exit 1", (ShellCommand(("git", "status")),)),
            (
                "echo done > notes; git status",
                (ShellCommand(("echo", "done"), written_to="notes"), ShellCommand(("git", "status"))),
            ),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.commands, commands)

    def test_should_replace_the_variables_brigade_and_the_call_set(self):
        # Arrange
        variables = {"BRIGADE_RUN_DIR": "/state/runs/r1"}

        # Act
        call = split_shell_call("P=$BRIGADE_RUN_DIR/notes; cat ${P} $HOME", variables)

        # Assert
        self.assertEqual(call.commands, (ShellCommand(words=("cat", "/state/runs/r1/notes", "$HOME")),))

    def test_should_tell_where_a_command_writes_and_whether_a_pipeline_filters_it(self):
        for text, command in [
            ("make > log 2>&1", ShellCommand(words=("make",), written_to="log")),
            ("make >> log", ShellCommand(words=("make",), written_to="log")),
            ("make 2>/dev/null", ShellCommand(words=("make",))),
            ("make >/dev/null", ShellCommand(words=("make",))),
            ("make >&2", ShellCommand(words=("make",))),
            ("make 2> errors", ShellCommand(words=("make",))),
            ("make < input", ShellCommand(words=("make",))),
            ("make | tail -5", ShellCommand(words=("make",), filtered=True)),
            ("make | tee log", ShellCommand(words=("make",), written_to="log")),
            ("make | cat", ShellCommand(words=("make",))),
            ("make > 'the log'", ShellCommand(words=("make",), written_to="the log")),
            ("make >", ShellCommand(words=("make",))),
            ("make | cat > log", ShellCommand(words=("make",), written_to="log")),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.commands, (command,))

    def test_should_give_each_command_of_a_group_the_file_or_the_filter_that_follows_the_group(self):
        for text, commands in [
            ("(a; b) > log 2>&1", BOTH_IN_THE_LOG),
            ("(a; b)>log", BOTH_IN_THE_LOG),
            ("(a; b) | tee log", BOTH_IN_THE_LOG),
            ("{ a; b; } > log", BOTH_IN_THE_LOG),
            ("(a; b) 2>&1 | tail -3", BOTH_FILTERED),
            ("(a; b)|tail -3", BOTH_FILTERED),
            ("{ a; b; } | tail -3", BOTH_FILTERED),
            ("if a; then b; fi | tail -3", BOTH_FILTERED),
            ("while a; do b; done | tail -3", BOTH_FILTERED),
            ("until a; do b; done | tail -3", BOTH_FILTERED),
            ("((a; b)) | tail -3", BOTH_FILTERED),
            ("((a); b) | tail -3", BOTH_FILTERED),
            ("(a; { b; }) | tail -3", BOTH_FILTERED),
            (
                "(diff <(git show x) y; b) | tail",
                (
                    ShellCommand(("diff", "show", "x"), filtered=True),
                    ShellCommand(("y",), filtered=True),
                    ShellCommand(("b",), filtered=True),
                ),
            ),
            ("for f in x y; do a; b; done | tail -3", BOTH_FILTERED),
            (
                "case x in y) a; b;; esac | tail -3",
                (ShellCommand(("case", "x", "in", "y"), filtered=True), *BOTH_FILTERED),
            ),
            ("(a; b) | cat", (ShellCommand(("a",)), ShellCommand(("b",)))),
            ("a; (b) | tail -3", (ShellCommand(("a",)), ShellCommand(("b",), filtered=True))),
            ("(a) && b | tail -3", (ShellCommand(("a",)), ShellCommand(("b",), filtered=True))),
            ("(a) | tail -3 && b", (ShellCommand(("a",), filtered=True), ShellCommand(("b",)))),
            ("a | (b)", (ShellCommand(("a",), filtered=True), ShellCommand(("b",)))),
            (
                "(a > own; b) > log",
                (ShellCommand(("a",), written_to="own"), ShellCommand(("b",), group_written_to="log")),
            ),
            (
                "((a) > log; b) | tail",
                (ShellCommand(("a",), group_written_to="log"), ShellCommand(("b",), filtered=True)),
            ),
            ("(echo go; a) > log", (ShellCommand(("a",), group_written_to="log"),)),
            ("echo } | tail; a", (ShellCommand(("a",)),)),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.commands, commands)

    def test_should_tell_whether_each_command_runs_only_once_the_one_before_it_passed(self):
        for text, chained in [
            ("a && b", True),
            ("a", True),
            ("a &&\nb\n", True),
            ("# go\na && b", True),
            ("a; b", False),
            ("a && b || c", False),
            ("a &", False),
            ("a && b &\n", False),
            ("a & # go", False),
            ("(a) &", False),
            ("a;", True),
            ("(a) && b", True),
            ("a $(b) && c", False),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.chained, chained)

    def test_should_tell_the_commands_that_follow_one_another_on_success_from_the_others(self):
        for text, chains in [
            ("a && b; c && d", (0, 0, 1, 1)),
            ("a && cd x && b", (0, 0)),
            ("a || b & c", (0, 1, 2)),
            ("a $(b) && c; d", (0, 0, 0, 1)),
        ]:
            with self.subTest(text=text):
                # Act
                call = split_shell_call(text, NO_VARIABLES)

                # Assert
                self.assertEqual(call.chains, chains)

    def test_should_not_read_a_call_whose_quotes_never_close(self):
        # Act
        call = split_shell_call("echo 'never closed", NO_VARIABLES)

        # Assert
        self.assertIsNone(call)
