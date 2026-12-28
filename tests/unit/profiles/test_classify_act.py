import unittest

from brigade.profiles.act_places import ActPlaces
from brigade.profiles.classify_act import classify_act
from tests.unit.profiles.create_recorded_acts import create_act, create_shell_act

PLACES = ActPlaces(
    worktree="/srv/oak",
    run_directory="/state/runs/r1",
    temporary_directory="/scratch",
    oversized_outputs=frozenset({"/client/outputs/o1.txt"}),
)


class ClassifyActTest(unittest.TestCase):
    def test_should_tell_the_family_of_each_shell_command_from_its_program_and_its_subcommand(self):
        for command, family in [
            ("grep -rn wave brigade", "search"),
            ("rg wave", "search"),
            ("find . -name '*.py'", "search"),
            ("ls brigade", "search"),
            ("git grep wave", "search"),
            ("cat brigade/cli.py", "code_read"),
            ("sed -n 1,20p brigade/cli.py", "code_read"),
            ("head -5 brigade/cli.py", "code_read"),
            ("tail -5 brigade/cli.py", "code_read"),
            ("wc -l brigade/cli.py", "code_read"),
            ("jq .name package.json", "code_read"),
            ("git diff main", "diff"),
            ("git show HEAD", "diff"),
            ("gh pr diff 12", "diff"),
            ("diff a b", "diff"),
            ("git status", "repository_state"),
            ("git log --oneline", "repository_state"),
            ("git -C /srv/oak --no-pager branch", "repository_state"),
            ("git rev-parse HEAD", "repository_state"),
            ("git worktree list", "repository_state"),
            ("gh pr view 12", "forge_state"),
            ("gh pr checks 12", "forge_state"),
            ("gh api user", "forge_state"),
            ("gh run view 7", "forge_state"),
            ("brigade wave show w1", "brigade_state"),
            ("/srv/oak/bin/brigade run list", "brigade_state"),
            ("brigade build context", "package"),
            ("brigade study context s1", "package"),
            ("awawa fmt .", "format"),
            ("uvx --from ruff==0.17.2 ruff format .", "format"),
            ("npm run format", "format"),
            ("git add -A", "delivery"),
            ("git commit -m done", "delivery"),
            ("git push", "delivery"),
            ("gh pr create --fill", "delivery"),
            ("gh pr edit 12", "delivery"),
            ("gh pr comment 12", "delivery"),
            ("brigade build push", "delivery"),
            ("brigade build pr", "delivery"),
            ("brigade build promote", "delivery"),
            ("brigade study answer s1", "answer"),
            ("brigade order answer o1", "answer"),
            ("brigade review verdict 12", "answer"),
            ("brigade verify verdict 12", "answer"),
            ("brigade remediate reply 12", "answer"),
            ("sleep 30", "wait"),
            ("wait", "wait"),
            ("gh run watch 7", "wait"),
            ("brigade build --help", "help"),
            ("sed -i s/a/b/ brigade/cli.py", "edit"),
            ("mv a b", "edit"),
            ("rm brigade/cli.py", "edit"),
            ("mkdir brigade/profiles", "edit"),
            ("git checkout -- brigade", "edit"),
            ("git rebase origin/main", "edit"),
            ("cat > brigade/cli.py", "edit"),
            ("echo done > notes.md", "edit"),
            ("python3 -c 'print(1)'", "script"),
            ("python3 - <<'EOF'\nprint(1)\nEOF", "script"),
            ("node tools/measure.js", "script"),
            ("bash tools/measure.sh", "script"),
            ("python3 -m unittest", "test"),
            ("timeout 500 python3.11 -m unittest tests.unit", "test"),
            ("uvx --from coverage==7.17.0 coverage run -m unittest", "test"),
            ("pytest -q", "test"),
            ("npm test", "test"),
            ("npx vitest run", "test"),
            ("awawa lint --strict .", "lint"),
            ("awawa fmt --check .", "lint"),
            ("uvx ruff@0.17.2 check .", "lint"),
            ("ruff format --check .", "lint"),
            ("mypy brigade", "lint"),
            ("npm run lint", "lint"),
            ("brigade build check", "gate"),
            ("python3 -m brigade build check", "gate"),
            ("brigade task check", "gate"),
            ("python3 tools/mutate.py brigade/cli.py", "mutation"),
            ("tree brigade", "search"),
            ("which ruff", "search"),
            ("awk 1 brigade/cli.py", "code_read"),
            ("cut -d: -f1 brigade/cli.py", "code_read"),
            ("sort brigade/cli.py", "code_read"),
            ("cmp a b", "diff"),
            ("brigade corpus awawa status", "project_corpus"),
            ("git rev-list HEAD", "repository_state"),
            ("git merge-base main HEAD", "repository_state"),
            ("git ls-files", "repository_state"),
            ("git ls-remote origin", "repository_state"),
            ("git fetch origin", "repository_state"),
            ("git cherry origin/main", "repository_state"),
            ("git for-each-ref", "repository_state"),
            ("git cat-file -p HEAD", "repository_state"),
            ("brigade order context", "package"),
            ("brigade plan context", "package"),
            ("brigade rebase context", "package"),
            ("brigade remediate context", "package"),
            ("brigade review context", "package"),
            ("brigade task context", "package"),
            ("brigade verify context", "package"),
            ("npx prettier --write .", "format"),
            ("pnpm format", "format"),
            ("yarn format", "format"),
            ("bun run format", "format"),
            ("gh pr ready 12", "delivery"),
            ("gh pr merge 12", "delivery"),
            ("brigade task push", "delivery"),
            ("brigade task pr", "delivery"),
            ("brigade task promote", "delivery"),
            ("brigade rebase pr", "delivery"),
            ("brigade rebase done", "delivery"),
            ("brigade plan record", "answer"),
            ("gh pr review 12", "answer"),
            ("touch brigade/cli.py", "edit"),
            ("ln -s a b", "edit"),
            ("chmod +x bin/brigade", "edit"),
            ("git switch main", "edit"),
            ("git restore brigade", "edit"),
            ("git reset HEAD~1", "edit"),
            ("git stash push", "edit"),
            ("git apply --check change.diff", "edit"),
            ("git rm brigade/cli.py", "edit"),
            ("git mv a b", "edit"),
            ("git merge main", "edit"),
            ("git cherry-pick 48537f8", "edit"),
            ("git revert 48537f8", "edit"),
            ("git pull", "edit"),
            ("git clean -n", "edit"),
            ("sh tools/measure.sh", "script"),
            ("perl -e 1", "script"),
            ("python3 -m", "script"),
            ("npx jest", "test"),
            ("npm run test", "test"),
            ("pnpm test", "test"),
            ("yarn test", "test"),
            ("bun test", "test"),
            ("pytest -m slow tests", "test"),
            ("env LANG=C pytest", "test"),
            ("command pytest", "test"),
            ("uv run pytest", "test"),
            ("rtk proxy pytest", "test"),
            ("npx eslint .", "lint"),
            ("npx tsc", "lint"),
            ("pnpm lint", "lint"),
            ("yarn lint", "lint"),
            ("bun run lint", "lint"),
            ("uvx --from git+https://example.org/awawa-tools awawa lint .", "lint"),
            ("xargs grep wave", "search"),
            ("git -c color.ui=never diff", "diff"),
            ("gh -R oak/brigade pr diff 12", "diff"),
            ("grep -i wave brigade/cli.py", "search"),
            ("cat tools/mutate.py", "code_read"),
            ("env", "other"),
            ("# nothing to run", "other"),
            ("cowsay moo", "other"),
            ("cd /srv", "other"),
            ("echo 'never closed", "other"),
        ]:
            with self.subTest(command=command):
                # Act
                classified = classify_act(create_shell_act(command), PLACES)

                # Assert
                self.assertEqual(classified.families, (family,))

    def test_should_tell_the_family_of_a_file_read_searched_or_written_from_the_kind_of_its_target(self):
        for command, family in [
            ("cat /state/runs/r1/progress.awawa", "progress"),
            ("cat >> /state/runs/r1/progress.md", "progress"),
            ("awawa fmt $BRIGADE_PROGRESS_FILE", "progress"),
            ("P=$BRIGADE_RUN_DIR/progress.awawa; awawa lint --strict $P", "progress"),
            ("cat /state/runs/r1/package.md", "scratch"),
            ("grep wave /scratch/package.md", "scratch"),
            ("cat > /scratch/notes.md", "scratch"),
            ("cp brigade/cli.py /scratch/cli.py", "scratch"),
            ("sed -n 1,20p /client/outputs/o1.txt", "oversized_output"),
            ("grep wave /srv/oak/corpus/tasks.awawa", "project_corpus"),
            ("awawa show @TASK.B1 .", "project_corpus"),
            ("awawa status /srv/oak", "project_corpus"),
            ("cat /srv/instructions/spec/rules.awawa", "instructions_corpus"),
            ("awawa context @RULE.kiss --depth 1 ~/instructions", "instructions_corpus"),
            ("sed -i s/a/b/ corpus/tasks.awawa", "edit"),
            ("awawa status $HOME/instructions", "instructions_corpus"),
            ("cat /state/runs/r1/tmp/progress.md", "scratch"),
            ("grep -rn wave brigade > /scratch/found.txt", "search"),
            ("python3 /scratch/survey.py", "script"),
            ("awawa lint --strict /scratch/copy", "lint"),
        ]:
            with self.subTest(command=command):
                # Act
                classified = classify_act(create_shell_act(command), PLACES)

                # Assert
                self.assertEqual(classified.families, (family,))

    def test_should_tell_the_family_of_an_act_that_is_no_shell_call_from_its_shape_and_its_target(self):
        for shape, target, family in [
            ("read", "/srv/oak/brigade/cli.py", "code_read"),
            ("read", "/client/outputs/o1.txt", "oversized_output"),
            ("search", "brigade", "search"),
            ("search", None, "search"),
            ("shell", None, "other"),
            ("edit", "/srv/oak/brigade/cli.py", "edit"),
            ("edit", "/state/runs/r1/progress.awawa", "progress"),
            ("edit", "/scratch/notes.md", "scratch"),
            ("wait", None, "wait"),
            ("text", None, "text"),
            ("other", None, "other"),
        ]:
            with self.subTest(shape=shape, target=target):
                # Act
                classified = classify_act(create_act(shape, target=target), PLACES)

                # Assert
                self.assertEqual(classified.families, (family,))

    def test_should_read_a_change_tested_then_undone_in_one_call_as_a_mutation(self):
        for command, families in [
            ("sed -i s/a/b/ x.py; python3 -m unittest; git checkout x.py", ("mutation", "mutation", "mutation")),
            (
                "cp x.py /scratch/x.py; sed -i s/a/b/ x.py; pytest; cp /scratch/x.py x.py; git status",
                ("mutation", "mutation", "mutation", "mutation", "repository_state"),
            ),
            ("sed -i s/a/b/ x.py; python3 -m unittest", ("edit", "test")),
            ("python3 -m unittest; sed -i s/a/b/ x.py", ("test", "edit")),
        ]:
            with self.subTest(command=command):
                # Act
                classified = classify_act(create_shell_act(command), PLACES)

                # Assert
                self.assertEqual(classified.families, families)
