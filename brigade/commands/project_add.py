import argparse
import dataclasses
import functools
import posixpath
import re
import sys
from pathlib import Path, PurePosixPath

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._read_forge_environment import ForgeSlot, read_forge_environment
from brigade.commands._resolve_project_forge import resolve_project_forge
from brigade.corpus.format_text import format_text
from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import BrigadeError, UsageError
from brigade.git.detect_repository import detect_repository
from brigade.git.list_tracked_files import list_tracked_files
from brigade.git.read_file_at import read_file_at
from brigade.registry.change_registry import change_registry
from brigade.registry.choose_removed_settings import choose_removed_settings
from brigade.registry.derive_project_name import derive_project_name
from brigade.registry.discover_project import CORPUS_FILES, ProjectDiscovery, discover_project
from brigade.registry.install_project_corpus import SCHEMA_FILE, CorpusInstallation, install_project_corpus
from brigade.registry.is_area_schema import is_area_schema
from brigade.registry.list_project_settings import STATUS_FIELD
from brigade.registry.read_project_forge import read_project_forge
from brigade.registry.read_projects import read_projects
from brigade.registry.render_project_entity import render_project_entity
from brigade.registry.require_operational_corpus import require_operational_corpus
from brigade.registry.rewrite_project_entity import ProjectRewrite, rewrite_project_entity
from brigade.runtime import Runtime
from brigade.system.read_configuration import CONFIGURATION_REQUIRED, read_configuration

DOCUMENT_SCHEMA_VERSION = 1
IDENTIFIER = re.compile(r"[A-Za-z0-9_]+")
INITIAL_STATUS = "active"
FIELD_NAME_WIDTH = 12
DEFAULT_CORPUS_FOLDER = "corpus"
PARENT_DIRECTORY = ".."
NOTHING_INSTALLED = None
NOTHING_REMOVED = ()
CONTROL_MODE = "control"
AREA_MODE = "area"
CORPUS_MODES = (CONTROL_MODE, AREA_MODE)
DEFAULT_AREA_FOLDER = "brigade"
FORCE_EFFECT = "--force rewrites what is discovered of it and keeps its settings and its status"
MODE_QUESTION = "Corpus mode, control or area: "
AREA_ANCHORS_WARNING = (
    "brigade project add: in area the lint does not check the IMPL anchors;"
    " the promotion check at the preflight is their only check"
)


class _Registration:
    def __init__(self, runtime: Runtime, entity: Entity, *, force: bool):
        self.runtime = runtime
        self.entity = entity
        self.force = force
        self.removed = NOTHING_REMOVED
        self.replaced = False

    def find_registered(self) -> Entity | None:
        projects = read_projects(self.runtime)
        path = next(field for field in self.entity.fields if field.name == "PATH")
        same_path = [project for project in projects if path in project.fields]
        if same_path and not self.force:
            raise BrigadeError(f"{path.value} is already registered as @PROJECT.{same_path[0].name}; {FORCE_EFFECT}")
        same_name = [project for project in projects if project.name == self.entity.name]
        if same_name and not self.force:
            raise BrigadeError(f"@PROJECT.{self.entity.name} is already registered; {FORCE_EFFECT}")
        return next(iter(same_path + same_name), None)

    def choose_removed(self) -> None:
        registered = self.find_registered()
        if registered is not None:
            self.removed = choose_removed_settings(registered, self.runtime.ask_on_terminal)

    def rewrite(self, text: str) -> str:
        registered = self.find_registered()
        if registered is not None:
            formatted = format_text(self.runtime.run_process, text)
            rewritten = rewrite_project_entity(formatted, ProjectRewrite(registered, self.entity, self.removed))
            self.entity = rewritten.project
            self.replaced = True
            return rewritten.text
        status = EntityField(name=STATUS_FIELD, value=INITIAL_STATUS)
        self.entity = Entity(name=self.entity.name, fields=(*self.entity.fields, status))
        kept = text.rstrip("\n")
        separator = "\n\n" if kept else ""
        return kept + separator + render_project_entity(self.entity)


def _describe_fields(discovery: ProjectDiscovery) -> tuple[EntityField, ...]:
    discovered = (
        ("PATH", str(discovery.path)),
        ("REMOTE", discovery.remote),
        ("MAIN", discovery.main),
        ("CORPUS", discovery.corpus),
        ("MODE", discovery.mode),
    )
    return (
        *(EntityField(name=name, value=value) for name, value in discovered if value is not None),
        EntityField(name="FORGE", value=discovery.forge),
    )


def _choose_name(request, path: Path) -> str:
    if request.name is None:
        return derive_project_name(path)
    if IDENTIFIER.fullmatch(request.name) is None:
        raise UsageError(f"--name {request.name} is not an identifier: letters, digits and _ only")
    return request.name


def _validate_corpus_folder(given: str) -> str:
    folder = posixpath.normpath(given)
    if posixpath.isabs(folder) or folder.split(posixpath.sep)[0] == PARENT_DIRECTORY:
        raise UsageError(f"--corpus {given} is not a folder inside the repository")
    return folder


def _choose_corpus_mode(request, runtime: Runtime, path: Path, tracked: tuple[str, ...]) -> str:
    if request.corpus_mode is not None:
        return request.corpus_mode
    answer = runtime.ask_on_terminal(MODE_QUESTION)
    if answer is None:
        raise UsageError(f"{path} tracks {tracked[0]}: --corpus-mode control|area says how brigade uses it")
    if answer not in CORPUS_MODES:
        raise UsageError(f"{answer} is not a corpus mode: --corpus-mode control|area")
    return answer


def _confirm_corpus_folder(request, runtime: Runtime, proposed: str) -> str:
    if request.corpus is not None:
        return _validate_corpus_folder(request.corpus)
    return _validate_corpus_folder(runtime.ask_on_terminal(f"Corpus folder [{proposed}]: ") or proposed)


def _refuse_the_corpus_of_the_project(runtime: Runtime, path: Path, tracked: tuple[str, ...], folder: str) -> None:
    held = [file for file in tracked if PurePosixPath(file).is_relative_to(folder)]
    if held and not is_area_schema(read_file_at(runtime.run_process, path, f"HEAD:{folder}/{SCHEMA_FILE}")):
        raise UsageError(f"{folder} holds {held[0]}, a corpus that is not brigade's: --corpus names another folder")


def _adopt_tracked_corpus(request, runtime: Runtime, path: Path, discovery: ProjectDiscovery) -> ProjectDiscovery:
    tracked = list_tracked_files(runtime.run_process, path, CORPUS_FILES)
    mode = _choose_corpus_mode(request, runtime, path, tracked)
    if mode == AREA_MODE:
        folder = _confirm_corpus_folder(request, runtime, DEFAULT_AREA_FOLDER)
        _refuse_the_corpus_of_the_project(runtime, path, tracked, folder)
        return dataclasses.replace(discovery, corpus=folder, mode=AREA_MODE)
    return dataclasses.replace(discovery, corpus=_confirm_corpus_folder(request, runtime, discovery.corpus))


def _refuse_a_corpus_already_tracked(runtime: Runtime, path: Path) -> None:
    tracked = list_tracked_files(runtime.run_process, path, CORPUS_FILES)
    if tracked:
        raise BrigadeError(f"{path} already tracks {tracked[0]}; --init-corpus would add a second corpus")


def _discover(request, runtime: Runtime, path: Path) -> ProjectDiscovery:
    discovery = discover_project(runtime.run_process, path)
    if request.init_corpus:
        _refuse_a_corpus_already_tracked(runtime, path)
    if discovery.corpus is None and request.corpus_mode is not None:
        raise UsageError(f"--corpus-mode reads a corpus {path} does not track")
    if request.init_corpus:
        return dataclasses.replace(discovery, corpus=_validate_corpus_folder(request.corpus or DEFAULT_CORPUS_FOLDER))
    if discovery.corpus is None:
        if request.corpus is not None:
            raise UsageError("--corpus names the folder of --init-corpus and needs it")
        return discovery
    return _adopt_tracked_corpus(request, runtime, path, discovery)


def _installs_a_corpus(request, runtime: Runtime, path: Path, discovery: ProjectDiscovery) -> bool:
    if request.init_corpus:
        return True
    if discovery.mode != AREA_MODE:
        return False
    return f"{discovery.corpus}/{SCHEMA_FILE}" not in list_tracked_files(runtime.run_process, path, CORPUS_FILES)


def _install_corpus(runtime: Runtime, project: Entity) -> dict:
    configuration = read_configuration(runtime, CONFIGURATION_REQUIRED)
    forge_name = read_project_forge(project)
    return install_project_corpus(
        runtime,
        CorpusInstallation(
            project=project,
            forge=resolve_project_forge(project, runtime),
            read_environment=functools.cache(
                lambda key: read_forge_environment(configuration, ForgeSlot(forge_name, key), runtime)
            ),
        ),
    )


def _answer_nothing(question: str) -> None:
    return None


def _silence_questions(request, runtime: Runtime) -> Runtime:
    if request.yes:
        return dataclasses.replace(runtime, ask_on_terminal=_answer_nothing)
    return runtime


def _describe_entries(fields: tuple[EntityField, ...]) -> list[dict]:
    return [{"name": field.name, "value": field.value} for field in fields]


def _render_field(field: dict) -> str:
    return f"{field['name']:<{FIELD_NAME_WIDTH}}{field['value']}"


def _render_text(document: dict) -> str:
    project = document["project"]
    lines = [
        f"{document['action']} @PROJECT.{project['name']}",
        *(_render_field(field) for field in project["fields"]),
        *(f"removed {_render_field(field)}" for field in document["removed"]),
    ]
    installed = document["installed_corpus"]
    if installed is not NOTHING_INSTALLED:
        lines.append(f"branch {installed['branch']}")
        lines.append(installed["merge_command"] or f"pull request #{installed['pull_request']}")
    return "\n".join(lines)


def project_add(request: argparse.Namespace, runtime: Runtime) -> dict:
    require_operational_corpus(runtime.paths)
    runtime = _silence_questions(request, runtime)
    path = Path(request.path).resolve()
    name = _choose_name(request, path)
    if not detect_repository(runtime.run_process, path):
        raise BrigadeError(f"{path} is not a git repository")
    discovery = _discover(request, runtime, path)
    project = Entity(name=name, fields=_describe_fields(discovery))
    registration = _Registration(runtime, project, force=request.force)
    registration.choose_removed()
    installed = NOTHING_INSTALLED
    if _installs_a_corpus(request, runtime, path, discovery):
        installed = _install_corpus(runtime, project)
    change_registry(runtime, f"brigade project add: {name}", registration.rewrite)
    if discovery.mode == AREA_MODE:
        sys.stderr.write(f"{AREA_ANCHORS_WARNING}\n")
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "action": "replaced" if registration.replaced else "added",
        "project": {"name": name, "fields": _describe_entries(registration.entity.fields)},
        "removed": _describe_entries(registration.removed),
        "installed_corpus": installed,
    }


COMMAND = Command(
    path=("project", "add"),
    help="register a git repository in the registry",
    group_help="register the projects brigade works on, list and show them",
    arguments=(
        Argument(("path",)),
        Argument(("--name",), {"help": "the name of the PROJECT entity; the basename of the path by default"}),
        Argument(
            ("--force",),
            {
                "action": "store_true",
                "help": "rewrite what is discovered of the project already registered, and keep its settings and its"
                " status; a terminal is asked which settings to keep",
            },
        ),
        Argument(("--yes",), {"action": "store_true", "help": "ask nothing, and keep every setting"}),
        Argument(
            ("--init-corpus",),
            {"action": "store_true", "help": "install a corpus on a branch of a repository that tracks no .awawa file"},
        ),
        Argument(
            ("--corpus-mode",),
            {"choices": CORPUS_MODES, "help": "how brigade uses the corpus the repository already tracks"},
        ),
        Argument(
            ("--corpus",),
            {"help": "the folder of the corpus: corpus for --init-corpus, brigade in area, the discovered one else"},
        ),
    ),
    run=project_add,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
