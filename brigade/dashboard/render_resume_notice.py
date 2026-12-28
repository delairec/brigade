from html import escape
from urllib.parse import quote

from brigade.dashboard.format_short_instant import format_short_instant
from brigade.dashboard.read_state_tone import read_state_tone
from brigade.ledger.format_duration import format_duration

MILLISECONDS_PER_SECOND = 1000
DONE = "done"


def _render_wave(resumed: dict) -> str:
    name = resumed["wave"]
    parked_for = format_duration(resumed["parked_s"] * MILLISECONDS_PER_SECOND)
    return (
        f'<p><a href="#waves/{escape(quote(name, safe=""))}">{escape(name)}</a> was parked on the forge account'
        f" for {parked_for} and resumed by itself {format_short_instant(resumed['resumed_at'])}</p>"
    )


def render_resume_notice(waves: list[dict]) -> str:
    notice, resumed_at = waves[0]["notice"], format_short_instant(waves[0]["resumed_at"])
    return (
        f'<li class="needs-you tone-{read_state_tone(DONE)}"><span class="mark" aria-hidden="true">✓</span>'
        f"<div>{''.join(_render_wave(resumed) for resumed in waves)}</div>"
        f'<div class="act"><button class="btn" type="button" data-post="/api/notices/{notice}/dismiss"'
        f' aria-label="Dismiss the notice of {resumed_at}">Dismiss</button></div></li>'
    )
