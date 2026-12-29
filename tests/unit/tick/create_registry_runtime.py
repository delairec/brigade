from datetime import datetime
from pathlib import Path

from brigade.runtime import Runtime
from brigade.system.paths import Paths
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.commands.command_runtime import create_corpus_double, write_operational_corpus
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime

PAUSED_STUDY = (("SLOT", "none"), ("OUTPUT", "inbox"), ("ANSWER", "ANSWER"), ("STATUS", "paused"))
BUILT_IN_STUDIES = (
    "triage",
    "mine_transcripts",
    "corpus_lint_shop",
    "corpus_fmt_shop",
    "stale_branches_shop",
    "worktrees_shop",
    "corpus_lint_oak",
    "corpus_fmt_oak",
    "stale_branches_oak",
    "worktrees_oak",
)
PAUSED_BUILT_IN_STUDIES = dict.fromkeys(BUILT_IN_STUDIES, PAUSED_STUDY)


def create_registry_paths(root: Path) -> Paths:
    write_operational_corpus(root)
    return create_test_paths(root)


def create_registry_runtime(paths: Paths, entities: dict, reader: BranchReaderDouble, now: datetime) -> Runtime:
    corpus = {**entities, "STUDY": {**PAUSED_BUILT_IN_STUDIES, **entities.get("STUDY", {})}}
    return create_test_runtime(
        paths, run_process=create_corpus_double(corpus), read_branch_commits=reader.read, now=now
    )
