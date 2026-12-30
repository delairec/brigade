from pathlib import PurePosixPath

from brigade.profiles.act_families import (
    CODE_READ,
    EDIT,
    FORMAT,
    INSTRUCTIONS_CORPUS,
    LINT,
    OVERSIZED_OUTPUT,
    PROGRESS,
    PROJECT_CORPUS,
    SCRATCH,
    SEARCH,
)
from brigade.profiles.act_places import ActPlaces

PROGRESS_STEM = "progress"
CORPUS_SUFFIX = ".awawa"
ROOTS_OUTSIDE_THE_WORKTREE = ("/", "~", "$HOME")
PROJECT = "project"
OUTSIDE = "outside"
FAMILIES_TOLD_BY_THEIR_TARGET = (SEARCH, CODE_READ, EDIT)
FAMILIES_OF_THE_CORPUS = (PROJECT_CORPUS, FORMAT, LINT)


def _tell_target_kind(target: str, places: ActPlaces) -> str:
    path = PurePosixPath(target)
    if target in places.oversized_outputs:
        return OVERSIZED_OUTPUT
    if path.is_relative_to(places.worktree) or not target.startswith(ROOTS_OUTSIDE_THE_WORKTREE):
        return PROJECT
    if path.parent == PurePosixPath(places.run_directory) and path.stem == PROGRESS_STEM:
        return PROGRESS
    if path.is_relative_to(places.run_directory) or path.is_relative_to(places.temporary_directory):
        return SCRATCH
    return OUTSIDE


def _tell_corpus(kinds: list[str]) -> str:
    return INSTRUCTIONS_CORPUS if OUTSIDE in kinds else PROJECT_CORPUS


def aim_family(family: str, targets: tuple[str, ...], places: ActPlaces) -> str:
    if family not in FAMILIES_TOLD_BY_THEIR_TARGET + FAMILIES_OF_THE_CORPUS:
        return family
    kinds = [_tell_target_kind(target, places) for target in targets]
    if PROGRESS in kinds:
        return PROGRESS
    if family == PROJECT_CORPUS:
        return _tell_corpus(kinds)
    if family in FAMILIES_OF_THE_CORPUS:
        return family
    kept_elsewhere = next((kind for kind in (OVERSIZED_OUTPUT, SCRATCH) if kind in kinds), None)
    if kept_elsewhere is not None:
        return kept_elsewhere
    corpus_kinds = [kind for target, kind in zip(targets, kinds, strict=True) if target.endswith(CORPUS_SUFFIX)]
    return _tell_corpus(corpus_kinds) if corpus_kinds and family != EDIT else family
