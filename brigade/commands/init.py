import argparse
from pathlib import Path
from string import Template

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._find_answering_clients import find_answering_clients
from brigade.commands._find_installed_scheduler import find_installed_scheduler
from brigade.corpus.lint_corpus import lint_corpus
from brigade.corpus.locate_corpus_lock import locate_corpus_lock
from brigade.corpus.shipped_data import SHIPPED_DATA, SHIPPED_SCHEMA
from brigade.errors import BrigadeError, CorpusLintFailed, ToolFailure
from brigade.git.add_origin import add_origin
from brigade.git.commit_files import CommitRequest, commit_files
from brigade.git.create_repository import create_repository
from brigade.git.read_git_identity import read_git_identity
from brigade.git.read_origin_url import read_origin_url
from brigade.git.unstage_files import unstage_files
from brigade.registry.read_projects import read_projects
from brigade.runtime import Runtime
from brigade.system.create_directory import create_directory
from brigade.system.hold_lock import hold_lock
from brigade.system.read_configuration import CONFIGURATION_REQUIRED, read_configuration
from brigade.system.write_bytes_file import write_bytes_file

DOCUMENT_SCHEMA_VERSION = 1
GITIGNORE_FILE = ".gitignore"
GITIGNORE_CONTENT = "config.toml\n"
COMMIT_MESSAGE = "brigade init: the registry"
UPGRADE_MESSAGE = "brigade init: upgrade the schema of the registry"
STATE_WIDTH = 9
NAME_WIDTH = 13
STATES = ("created", "present", "upgraded", "differs")
COMMENTED_CLIENT_LINE = '# client = ""'
DOCTOR_STEP = "brigade doctor"
PROJECT_STEP = "brigade project add <path>"
SCHEDULER_STEP = "brigade scheduler install"
STEP_INDENT = "  "


def _require_identity(runtime: Runtime) -> None:
    identity = read_git_identity(runtime.run_process)
    missing = [key for key, value in (("user.name", identity.name), ("user.email", identity.email)) if value is None]
    if missing:
        raise BrigadeError(f"the git identity lacks {' and '.join(missing)}; set it with git config --global")


def _ensure_repository(runtime: Runtime) -> dict:
    config_root = runtime.paths.config_root
    item = {"name": "repository", "path": str(config_root)}
    if (config_root / ".git").exists():
        return {**item, "state": "present"}
    create_directory(config_root)
    create_repository(runtime.run_process, config_root)
    return {**item, "state": "created"}


def _ensure_remote(url: str, runtime: Runtime) -> dict:
    config_root = runtime.paths.config_root
    item = {"name": "remote", "path": url}
    origin = read_origin_url(runtime.run_process, config_root)
    if origin == url:
        return {**item, "state": "present"}
    if origin is not None:
        raise BrigadeError(
            f"the origin of {config_root} is {origin}; set it with git -C {config_root} remote set-url origin {url}"
        )
    add_origin(runtime.run_process, config_root, url)
    return {**item, "state": "created"}


def _write_client_line(clients: tuple[str, ...]) -> str:
    if len(clients) == 1:
        return f'client = "{clients[0]}"'
    return COMMENTED_CLIENT_LINE


def _render_configuration(runtime: Runtime, clients: tuple[str, ...]) -> str:
    template = Template((SHIPPED_DATA / "config.toml.tpl").read_text(encoding="utf-8"))
    return template.substitute(
        state_root=runtime.paths.state_root,
        cache_root=runtime.paths.cache_root,
        client_line=_write_client_line(clients),
    )


def _read_configured_client(runtime: Runtime) -> str | None:
    try:
        return read_configuration(runtime, CONFIGURATION_REQUIRED).client
    except BrigadeError:
        return None


def _has_projects(runtime: Runtime) -> bool:
    try:
        return bool(read_projects(runtime))
    except ToolFailure:
        return False


def _list_steps(client: str | None, runtime: Runtime) -> list[str]:
    client_step = [] if client is not None else [f"set the client key in {runtime.paths.configuration_file}"]
    project_step = [] if _has_projects(runtime) else [PROJECT_STEP]
    scheduler_step = [] if find_installed_scheduler(runtime)[1].installed else [SCHEDULER_STEP]
    return [DOCTOR_STEP, *client_step, *project_step, *scheduler_step]


def _ensure_file(name: str, path: Path, content: bytes) -> dict:
    item = {"name": name, "path": str(path)}
    if not path.is_file():
        write_bytes_file(path, content)
        return {**item, "state": "created"}
    if path.read_bytes() == content:
        return {**item, "state": "present"}
    return {**item, "state": "differs"}


def _lint_and_commit_schema(runtime: Runtime, installed: bytes) -> None:
    config_root = runtime.paths.config_root
    schema = runtime.paths.schema_file
    try:
        report = lint_corpus(runtime.run_process, config_root)
    except BrigadeError:
        write_bytes_file(schema, installed)
        raise
    if not report.clean:
        write_bytes_file(schema, installed)
        raise CorpusLintFailed(
            f"awawa lint --strict refused the registry against the shipped schema:\n{report.output}\n"
            "the registry is restored, its schema as it was installed: correct the entities lint names,"
            " then run brigade init again"
        )
    try:
        commit_files(
            runtime.run_process,
            CommitRequest(repository=config_root, files=(schema.name,), message=UPGRADE_MESSAGE),
        )
    except BrigadeError:
        write_bytes_file(schema, installed)
        unstage_files(runtime.run_process, config_root, (schema.name,))
        raise


def _upgrade_schema(runtime: Runtime, item: dict, shipped: bytes) -> dict:
    schema = runtime.paths.schema_file
    with hold_lock(locate_corpus_lock(runtime.paths.lock_directory, runtime.paths.config_root)):
        installed = schema.read_bytes()
        write_bytes_file(schema, shipped)
        _lint_and_commit_schema(runtime, installed)
    return {**item, "state": "upgraded"}


def _ensure_schema(runtime: Runtime) -> dict:
    shipped = SHIPPED_SCHEMA.read_bytes()
    item = _ensure_file("schema", runtime.paths.schema_file, shipped)
    if item["state"] != "differs":
        return item
    return _upgrade_schema(runtime, item, shipped)


def _render_item(item: dict) -> str:
    return f"{item['state']:<{STATE_WIDTH}}{item['name']:<{NAME_WIDTH}}{item['path']}"


def _summarise(items: list[dict]) -> str:
    counts = " · ".join(f"{state} {sum(1 for item in items if item['state'] == state)}" for state in STATES)
    return f"init: {counts}"


def _warn(item: dict) -> str:
    return f"warning: {item['name']} differs from the shipped file and is left as it is"


def _describe_clients(document: dict) -> list[str]:
    if document["client"] is not None:
        return []
    clients = document["clients"]
    found = f"{', '.join(clients)} answer their probe" if clients else "no supported client answers its probe"
    return [f"client: {found}; the client key is left commented"]


def _render_text(document: dict) -> str:
    items = document["items"]
    lines = [
        *(_render_item(item) for item in items),
        "",
        _summarise(items),
        *(_warn(item) for item in items if item["state"] == "differs"),
        *_describe_clients(document),
        "",
        "next steps:",
        *(f"{STEP_INDENT}{step}" for step in document["steps"]),
    ]
    return "\n".join(lines)


def _ensure_shipped_files(runtime: Runtime, clients: tuple[str, ...]) -> list[dict]:
    gitignore = runtime.paths.config_root / GITIGNORE_FILE
    shipped_files = [
        (".gitignore", gitignore, GITIGNORE_CONTENT.encode("utf-8")),
        ("config.toml", runtime.paths.configuration_file, _render_configuration(runtime, clients).encode("utf-8")),
    ]
    committed_files = (str(runtime.paths.schema_file), str(gitignore))
    file_items = [
        _ensure_schema(runtime),
        *(_ensure_file(name, path, content) for name, path, content in shipped_files),
    ]
    created_to_commit = tuple(
        Path(item["path"]).name for item in file_items if item["path"] in committed_files and item["state"] == "created"
    )
    if created_to_commit:
        commit_files(
            runtime.run_process,
            CommitRequest(repository=runtime.paths.config_root, files=created_to_commit, message=COMMIT_MESSAGE),
        )
    return file_items


def init(request: argparse.Namespace, runtime: Runtime) -> dict:
    _require_identity(runtime)
    repository = _ensure_repository(runtime)
    remote = [] if request.remote is None else [_ensure_remote(request.remote, runtime)]
    clients = find_answering_clients(runtime)
    file_items = _ensure_shipped_files(runtime, clients)
    client = _read_configured_client(runtime)
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "items": [repository, *remote, *file_items],
        "clients": list(clients),
        "client": client,
        "steps": _list_steps(client, runtime),
    }


COMMAND = Command(
    path=("init",),
    help="create the registry repository, its schema and config.toml",
    run=init,
    render_text=_render_text,
    arguments=(Argument(("--remote",), {"help": "the url set as origin of the configuration repository"}),),
    wake=WAKES_ONCE_RUN,
)
