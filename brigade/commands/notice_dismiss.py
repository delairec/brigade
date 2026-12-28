import argparse

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.errors import BrigadeError
from brigade.ledger.append_event import append_event
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.read_ledger import read_ledger
from brigade.runtime import Runtime
from brigade.waves.group_resume_notices import group_resume_notices
from brigade.waves.list_self_resumed_waves import list_self_resumed_waves

DOCUMENT_SCHEMA_VERSION = 1


def _render_text(document: dict) -> str:
    return f"dismissed the notice {document['notice']} of the resume of {', '.join(document['waves'])}"


def notice_dismiss(request: argparse.Namespace, runtime: Runtime) -> dict:
    resumed = list_self_resumed_waves(read_ledger(runtime.paths.state_root).entries)
    shown = {waves[0]["notice"]: [wave["wave"] for wave in waves] for waves in group_resume_notices(resumed)}
    if request.notice not in shown:
        raise BrigadeError(f"no notice {request.notice} is shown: brigade status names those that are")
    append_event(runtime.paths, runtime.now, NoticeDismissed(notice=request.notice))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "notice": request.notice, "waves": shown[request.notice]}


COMMAND = Command(
    path=("notice", "dismiss"),
    help="dismiss the notice of the waves a tick resumed by itself",
    group_help="dismiss the notices Home and brigade status show",
    arguments=(Argument(("notice",), {"help": "the notice brigade status names"}),),
    run=notice_dismiss,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
