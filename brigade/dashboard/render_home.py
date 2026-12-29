from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from shlex import quote as quote_argument
from urllib.parse import quote

from brigade.dashboard.format_short_instant import format_short_instant
from brigade.dashboard.render_action import render_action
from brigade.dashboard.render_block import Block, render_block
from brigade.dashboard.render_empty_state import render_empty_state
from brigade.dashboard.render_html_table import render_html_table
from brigade.dashboard.render_needs_you_row import NeedsYou, render_needs_you_row
from brigade.dashboard.render_page_head import PageHead, render_page_head
from brigade.dashboard.render_resume_notice import render_resume_notice
from brigade.dashboard.render_segment_strip import Segment, render_segment_strip
from brigade.dashboard.render_stat_tile import StatTile, render_stat_tile
from brigade.dashboard.render_status_pill import render_status_pill
from brigade.dashboard.render_verdict import Verdict, VerdictLink, render_verdict
from brigade.inbox.render_age import render_age
from brigade.orders.describe_parking import describe_parking
from brigade.system.instant_formats import COMPACT_INSTANT_FORMAT
from brigade.tick.rest import NOTHING_LEFT, USER_ALONE
from brigade.waves.describe_account_park_document import describe_account_park_document
from brigade.waves.group_resume_notices import group_resume_notices
from brigade.waves.unanswered_login import REFUSED

HOME_HEAD = PageHead("Home", "Whether brigade is working, what waits for you, and what it will do next.")
STOPPED = "brigade is stopped: the scheduler reports the tick stale."
WORKING = "brigade is working: a run is live."
ASLEEP = {
    NOTHING_LEFT: "brigade sleeps: nothing is left to do.",
    USER_ALONE: "brigade sleeps: what is left waits for you.",
}
NEW_WORK = "new work"
IDLE_WITHOUT_WAVE = "brigade is idle: no wave is open."
IDLE_ON_HALTED_WAVES = "brigade is idle: every open wave is halted."
IDLE_UNTIL_THE_TICK = "brigade is idle: the open waves wait for the next tick."
FAILED = "failed"
RUNNING = "running"
PARKED = "parked"
BLOCKED = "blocked"
IDLE = "idle"
ACTIVE = "active"
PAUSED = "paused"
MERGED = "merged"
HALTED_MARK = "II"
QUESTION_MARK = "?"
STALE_MARK = "~"
NO_COMMAND = ""
NO_LINK = None
FORGE_ACCOUNT_REASON = "forge_account"
INBOX_LINK = "#inbox"
NOT_LOOKED_AT = "not looked at yet"
CAUSES_TO_COME = "The causes come with the next tick."
NOTHING = "\u2013"
RUN_ID_SEPARATOR = "-"
LAST_RUN_FORMAT = "%m-%d %H:%MZ"
NEEDS_YOU_LEDE = "What stays stopped until you act, most blocking first."
RESUMED_LEDE = "What waited for the forge account and works again: nothing to do but dismiss it."
AT_WORK_LEDE = "Open waves and live runs."
STUDIES_LEDE = "The studies that are due or stopped, and the scans holding new signals."
NO_LEDE = ""
WAVE_STARTED_EVENT = "wave.started"
RUN_FINISHED_EVENT = "run.finished"
MILESTONE_REPORTED_EVENT = "milestone.reported"


@dataclass(frozen=True)
class LastDayCount:
    kind: str
    one: str
    many: str
    view: str


LAST_DAY_LINES = (
    (
        LastDayCount(WAVE_STARTED_EVENT, "wave started", "waves started", "waves"),
        LastDayCount("wave.closed", "closed", "closed", "waves"),
    ),
    (
        LastDayCount("task.pr_opened", "pull request opened", "pull requests opened", "waves"),
        LastDayCount("pr.merged", "merged", "merged", "waves"),
    ),
    (LastDayCount(MILESTONE_REPORTED_EVENT, "milestone reported", "milestones reported", "reports"),),
    (LastDayCount(RUN_FINISHED_EVENT, "run segment finished", "run segments finished", "runs"),),
    (LastDayCount("tick.action_failed", "failed tick action", "failed tick actions", "ledger"),),
)


@dataclass(frozen=True)
class HomeDocuments:
    status: dict
    scheduler: dict
    ledger: dict
    inbox: dict


def _describe_halt(wave: str, halt: dict) -> str:
    if halt["reason"] == FORGE_ACCOUNT_REASON:
        return describe_account_park_document(wave, halt, format_short_instant(halt["since"]))
    if halt["resume_at"] is None:
        return f"parked on {halt['reason']}"
    return f"blocked on {halt['reason']} until {halt['resume_at']}"


def _read_wave_state(wave: dict) -> str:
    halt = wave["halt"]
    if halt is None:
        return RUNNING
    return PARKED if halt["resume_at"] is None else BLOCKED


def _render_section(heading: str, lede: str, body: str) -> str:
    return render_block(Block(title=heading, lede=lede, body=body))


def _halted_waves(status: dict) -> list[dict]:
    return [wave for wave in status["waves"] if wave["halt"] is not None]


def _judge_brigade(home: HomeDocuments) -> tuple[str, str]:
    status = home.status
    if home.scheduler["stale"]:
        return STOPPED, FAILED
    if status["live_runs"]:
        return WORKING, RUNNING
    idle_tone = PARKED if _list_needs_you(home) else IDLE
    if status["sleep"]["asleep"] is not None:
        return ASLEEP[status["sleep"]["asleep"]["reason"]], idle_tone
    if not status["waves"]:
        return IDLE_WITHOUT_WAVE, idle_tone
    if len(_halted_waves(status)) == len(status["waves"]):
        return IDLE_ON_HALTED_WAVES, idle_tone
    return IDLE_UNTIL_THE_TICK, idle_tone


def _explain_what_waits(needs_you: list[NeedsYou]) -> str:
    if not needs_you:
        return "Nothing waits for you."
    return f"Waiting for you: {len(needs_you)}, listed under Needs you."


def _explain_the_sleep(asleep: dict) -> str:
    awaited = "; ".join(awaited["act"] for awaited in asleep["awaits"]) or NEW_WORK
    return f" Asleep since {format_short_instant(asleep['since'])}, it awaits {awaited}."


def _explain_the_tick(home: HomeDocuments) -> str:
    scheduler = home.scheduler
    if scheduler["stale"] or scheduler["last_tick"] is None:
        return ""
    if home.status["sleep"]["asleep"] is not None:
        return _explain_the_sleep(home.status["sleep"]["asleep"])
    return f" The tick is healthy: it last ran {format_short_instant(scheduler['last_tick']['ts'])}."


def _count_merged(wave: dict) -> str:
    if wave["merged"] == wave["tasks"]:
        return "every task merged"
    return f"{wave['merged']} of its {wave['tasks']} tasks merged"


def _recall_last_wave(wave: dict) -> tuple[str | VerdictLink, ...]:
    name = wave["wave"]
    return (
        " The last wave, ",
        VerdictLink(name, f"#waves/{quote(name, safe='')}"),
        f", closed {format_short_instant(wave['closed_at'])} with {_count_merged(wave)}",
    )


def _recall_last_milestone(milestone: dict, opening: str) -> str:
    reached = "was reported" if milestone["reached_main_at"] is None else "reached main"
    return f"{opening} {milestone['milestone']} of {milestone['project']} {reached}"


def _recall_last_deliveries(status: dict) -> tuple[str | VerdictLink, ...]:
    wave, milestone = status["last_closed_wave"], status["last_milestone_reported"]
    if wave is None and milestone is None:
        return ()
    recalled_wave = () if wave is None else _recall_last_wave(wave)
    opening = " Milestone" if wave is None else ", and milestone"
    recalled_milestone = () if milestone is None else (_recall_last_milestone(milestone, opening),)
    return (*recalled_wave, *recalled_milestone, ".")


def _list_scan_rows(scans: list[dict]) -> list[NeedsYou]:
    if not scans:
        return []
    studies = ", ".join(scan["study"] for scan in scans)
    holders = "1 scan holds" if len(scans) == 1 else f"{len(scans)} scans hold"
    signals = sum(scan["signals"] for scan in scans)
    oldest = max(scan["oldest_age_s"] for scan in scans)
    return [
        NeedsYou(
            f"{holders} new signals: {studies}",
            f"{signals} new {'signal' if signals == 1 else 'signals'}, the oldest {render_age(oldest)}",
            NO_COMMAND,
            oldest,
            QUESTION_MARK,
            PARKED,
            ("Read them in the Inbox", INBOX_LINK),
        )
    ]


def _describe_coverage(inbox: dict) -> str:
    cited = {signal for pattern in inbox["patterns"] for signal in pattern["signals"]}
    signals = [signal["id"] for signal in inbox["signals"]]
    covered = sum(signal in cited for signal in signals)
    return f"they cover {covered} of the {len(signals)} new signals"


def _list_inbox_rows(home: HomeDocuments) -> list[NeedsYou]:
    patterns = len(home.inbox["patterns"])
    proposed = [
        NeedsYou(
            f"{patterns} proposed patterns wait for a decision",
            _describe_coverage(home.inbox),
            NO_COMMAND,
            mark=QUESTION_MARK,
            state=PARKED,
            link=("Decide in the inbox", INBOX_LINK),
        )
    ]
    return [*(proposed if patterns else []), *_list_scan_rows(home.status["inbox"]["scans"])]


def _list_merges_and_orders(status: dict) -> list[NeedsYou]:
    merges = [
        NeedsYou(
            f"Milestone {merge['milestone']} of {merge['project']} waits for your merge",
            f"pull request {merge['pr']} is open",
            f"cd {quote_argument(merge['repository'])} && gh pr merge {merge['pr']}",
            merge["age_s"],
            QUESTION_MARK,
            PARKED,
        )
        for merge in status["awaiting_merge"]
    ]
    orders = [
        NeedsYou(
            f"Order {order['name']} of {order['project']} is parked",
            describe_parking(order["step"], order["reason"]),
            f"brigade recipe lint {order['recipe']}"
            if order["step"] is None
            else f"brigade order resume {order['name']}",
            order["age_s"],
            HALTED_MARK,
            PARKED,
        )
        for order in status["orders"]
    ]
    return [*merges, *orders]


def _list_parked_studies(status: dict) -> list[NeedsYou]:
    parked = [(study["name"], study["parking"]) for study in status["studies"] if study["parking"] is not None]
    return [
        NeedsYou(
            f"Study {name} is parked",
            f"{render_age(parking['age_s'])} ago, {describe_parking(parking['step'], parking['reason'])}",
            f"brigade study run {quote_argument(name)}",
            parking["age_s"],
            HALTED_MARK,
            PARKED,
        )
        for name, parking in parked
    ]


def _is_resumed_by_itself(halt: dict) -> bool:
    return halt["reason"] == FORGE_ACCOUNT_REASON and all(
        login["finding"] != REFUSED for login in halt["unanswered_logins"]
    )


def _describe_halted_wave(wave: dict) -> NeedsYou:
    name, halt = wave["wave"], wave["halt"]
    return NeedsYou(
        f"Wave {name} is halted",
        _describe_halt(name, halt),
        f"brigade wave resume {name}",
        halt["age_s"],
        HALTED_MARK,
        _read_wave_state(wave),
        (f"Open wave {name}", f"#waves/{quote(name, safe='')}") if _is_resumed_by_itself(halt) else NO_LINK,
    )


def _list_needs_you(home: HomeDocuments) -> list[NeedsYou]:
    halted = [_describe_halted_wave(wave) for wave in _halted_waves(home.status)]
    return [
        *halted,
        *_list_inbox_rows(home),
        *_list_merges_and_orders(home.status),
        *_list_parked_studies(home.status),
    ]


def _list_stale_stalls(status: dict) -> list[NeedsYou]:
    merged = [stall for stall in status["inbox"]["stalls"] if stall["merged"]]
    if not merged:
        return []
    tasks = ", ".join(f"{stall['task']} of {stall['wave']}" for stall in merged)
    return [
        NeedsYou(
            f"{len(merged)} stall signals name tasks that merged since",
            tasks,
            NO_COMMAND,
            mark=STALE_MARK,
            link=("Review", INBOX_LINK),
        )
    ]


def _describe_oldest(needs_you: list[NeedsYou]) -> str:
    ages = [row.age_s for row in needs_you if row.age_s is not None]
    return f"the oldest {render_age(max(ages))}" if ages else "no age recorded"


def _render_tiles(home: HomeDocuments, needs_you: list[NeedsYou]) -> str:
    status = home.status
    quota = status["quota"]
    blocked = ", ".join(wave["wave"] for wave in quota["blocked_waves"]) or "no wave"
    tiles = [
        StatTile("open waves", str(len(status["waves"])), f"{len(_halted_waves(status))} halted"),
        StatTile("live runs", str(len(status["live_runs"])), "now"),
        StatTile("need you", str(len(needs_you)), _describe_oldest(needs_you)),
        StatTile(
            "quota tokens",
            f"{sum(quota['usage'].values()):,}",
            f"over {quota['window_hours']} hours, blocking {blocked}",
        ),
    ]
    return f'<div class="stat-tiles">{"".join(render_stat_tile(tile) for tile in tiles)}</div>'


def _render_needs_you(status: dict, needs_you: list[NeedsYou]) -> str:
    rows = [*needs_you, *_list_stale_stalls(status)]
    if not rows:
        return _render_section(
            "Needs you",
            NEEDS_YOU_LEDE,
            render_empty_state(
                "nothing needs you",
                "a halted wave, a proposed pattern, a scan holding new signals, a pull request to merge,"
                " a parked order or a parked study would show here",
            ),
        )
    return _render_section(
        "Needs you",
        NEEDS_YOU_LEDE,
        f'<ul class="needs-you-list">{"".join(render_needs_you_row(row) for row in rows)}</ul>',
    )


def _render_link(view: str, name: str) -> str:
    return f'<a href="#{view}/{escape(quote(name, safe=""))}">{escape(name)}</a>'


def _render_tasks(wave: dict) -> str:
    states = wave["task_states"]
    segments = [Segment(f"{state} {count}", state, count) for state, count in states.items()]
    strip = render_segment_strip(f"tasks of {wave['wave']}", segments)
    return f'{strip} <span class="muted num">{states.get(MERGED, 0)} of {wave["tasks"]} merged</span>'


def _render_live_runs(name: str, live_runs: list[dict]) -> str:
    runs = [
        f'{_render_link("runs", run["run"])}<br><span class="muted">{escape(run["slot"])} · {escape(str(run["task"]))}</span>'
        for run in live_runs
        if run["wave"] == name
    ]
    return "<br>".join(runs) or NOTHING


def _read_causes(status: dict) -> dict[tuple[str, str], str]:
    reading = status["tasks_not_launched"]
    return {} if reading is None else {(task["wave"], task["task"]): task["cause"] for task in reading["tasks"]}


def _render_waiting_tasks(wave: dict, causes: dict[tuple[str, str], str]) -> str:
    waiting = [
        f"{escape(task)}: {escape(causes.get((wave['wave'], task), NOT_LOOKED_AT))}" for task in wave["waiting_tasks"]
    ]
    return "<br>".join(waiting) or NOTHING


def _render_wave_row(wave: dict, live_runs: list[dict], causes: dict[tuple[str, str], str]) -> tuple[str, ...]:
    name = wave["wave"]
    return (
        f'{_render_link("waves", name)}<br><span class="muted">{escape(wave["project"])}</span>',
        render_status_pill(_read_wave_state(wave)),
        _render_tasks(wave),
        _render_live_runs(name, live_runs),
        _render_waiting_tasks(wave, causes),
    )


def _date_the_causes(status: dict) -> str:
    reading = status["tasks_not_launched"]
    if reading is None:
        return CAUSES_TO_COME
    read_by = f"Causes read by the tick of {format_short_instant(reading['ts'])}"
    if status["sleep"]["asleep"] is None:
        return f"{read_by}."
    return f"{read_by}, the last before the sleep: they hold until brigade wakes."


def _render_at_work(status: dict) -> str:
    lede = f"{AT_WORK_LEDE} {_date_the_causes(status)}"
    if not status["waves"]:
        return _render_section(
            "At work",
            lede,
            render_empty_state("no wave is open", "the tick starts a wave once a milestone holds a ratified task"),
        )
    causes = _read_causes(status)
    rows = [_render_wave_row(wave, status["live_runs"], causes) for wave in status["waves"]]
    header = ("wave", "state", "tasks", "live run", "why nothing runs")
    return _render_section("At work", lede, render_html_table(header, rows, ""))


def _name_waves_started(waves_started: dict) -> str:
    names = [name for started in waves_started.values() for name in started]
    if not names:
        return ""
    return f" ({', '.join(_render_link('waves', name) for name in names)})"


def _break_segments_down(outcomes: dict) -> str:
    if not outcomes:
        return ""
    return ": " + ", ".join(f"{count} {outcome.replace('_', ' ')}" for outcome, count in outcomes.items())


def _link_last_report(ledger: dict, milestone: dict | None) -> str:
    if milestone is None or datetime.fromisoformat(milestone["reported_at"]) < datetime.fromisoformat(ledger["since"]):
        return ""
    address = escape(quote(milestone["report"], safe=""))
    return f': <a href="#reports/{address}">the report of {escape(milestone["milestone"])}</a>'


def _detail_last_day_count(home: HomeDocuments, kind: str) -> str:
    ledger = home.ledger
    if kind == WAVE_STARTED_EVENT:
        return _name_waves_started(ledger["waves_started"])
    if kind == RUN_FINISHED_EVENT:
        return _break_segments_down(ledger["segments"]["outcomes"])
    if kind == MILESTONE_REPORTED_EVENT:
        return _link_last_report(ledger, home.status["last_milestone_reported"])
    return ""


def _render_last_day_count(home: HomeDocuments, count: LastDayCount) -> str:
    number = home.ledger["events"].get(count.kind, 0)
    link = f'<a href="#{count.view}">{number} {count.one if number == 1 else count.many}</a>'
    return f"{link}{_detail_last_day_count(home, count.kind)}"


def _render_last_day_line(home: HomeDocuments, counts: tuple[LastDayCount, ...]) -> str:
    return f"<li>{', '.join(_render_last_day_count(home, count) for count in counts)}</li>"


def _render_resume_notices(status: dict) -> str:
    notices = group_resume_notices(status["self_resumed_waves"])
    if not notices:
        return ""
    rows = "".join(render_resume_notice(waves) for waves in notices)
    return _render_section("Resumed by itself", RESUMED_LEDE, f'<ul class="needs-you-list">{rows}</ul>')


def _render_last_day(home: HomeDocuments) -> str:
    ledger = home.ledger
    lines = "".join(_render_last_day_line(home, counts) for counts in LAST_DAY_LINES)
    lede = f"Since {format_short_instant(ledger['since'])}."
    return _render_section("Last 24 hours", lede, f'<ul class="lines">{lines}</ul>')


def _render_forge(project: dict) -> str:
    if project["remote"] is None:
        return escape(project["forge"])
    return f'{escape(project["forge"])} · <span class="mono">{escape(project["remote"])}</span>'


def _render_corpus(project: dict) -> str:
    if not project["corpus"]:
        return NOTHING
    return f'<a href="#awawa/{escape(quote(project["name"], safe=""))}">corpus</a>'


def _render_project_row(project: dict, waves: list[dict]) -> tuple[str, ...]:
    name = project["name"]
    open_waves = sum(1 for wave in waves if wave["project"] == name)
    state, action = (PAUSED, "resume") if project["paused"] else (ACTIVE, "pause")
    return (
        escape(name),
        render_status_pill(state),
        _render_forge(project),
        str(open_waves),
        _render_corpus(project),
        render_action(("projects", name, action), action),
    )


def _render_projects(status: dict) -> str:
    rows = [_render_project_row(project, status["waves"]) for project in status["projects"]]
    table = render_html_table(
        ("project", "state", "forge", "open waves", "corpus", ""), rows, "no project is registered"
    )
    return _render_section("Projects", NO_LEDE, table)


def _format_last_run(run: str | None) -> str:
    if run is None:
        return NOTHING
    started = datetime.strptime(run.split(RUN_ID_SEPARATOR)[0], COMPACT_INSTANT_FORMAT).replace(tzinfo=UTC)
    return started.strftime(LAST_RUN_FORMAT)


def _render_study_row(study: dict, signals: dict[str, int]) -> tuple[str, ...]:
    name = study["name"]
    outcome = study["outcome"]
    now = (
        "due, runs at the next tick"
        if study["due"]
        else f'waits for <code class="cmd">brigade study run {escape(quote_argument(name))}</code>'
    )
    return (
        escape(name),
        escape(study["every"]),
        _format_last_run(study["last_run"]),
        NOTHING if outcome is None else render_status_pill(outcome),
        now,
        str(signals[name]) if name in signals else NOTHING,
    )


def _render_studies(status: dict) -> str:
    signals = {scan["study"]: scan["signals"] for scan in status["inbox"]["scans"]}
    rows = [_render_study_row(study, signals) for study in status["studies"]]
    header = ("study", "every", "last run", "outcome", "now", "new signals")
    table = render_html_table(header, rows, "no study is registered")
    return _render_section("Studies", STUDIES_LEDE, table)


def render_home(home: HomeDocuments) -> str:
    status = home.status
    needs_you = _list_needs_you(home)
    sentence, state = _judge_brigade(home)
    return "".join(
        [
            render_page_head(HOME_HEAD),
            render_verdict(
                Verdict(
                    sentence,
                    (
                        _explain_what_waits(needs_you),
                        *_recall_last_deliveries(status),
                        _explain_the_tick(home),
                    ),
                    state,
                )
            ),
            _render_tiles(home, needs_you),
            _render_needs_you(status, needs_you),
            _render_resume_notices(status),
            _render_at_work(status),
            _render_last_day(home),
            _render_projects(status),
            _render_studies(status),
        ]
    )
