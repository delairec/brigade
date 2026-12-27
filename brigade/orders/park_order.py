from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.append_event import append_event
from brigade.ledger.order_parked import OrderParked
from brigade.runtime import Runtime
from brigade.system.instant_formats import COMPACT_INSTANT_FORMAT

SIGNAL_KIND = "order_parked"


def park_order(runtime: Runtime, parked: OrderParked) -> None:
    parking = parked.run or runtime.now.strftime(COMPACT_INSTANT_FORMAT)
    append_event(runtime.paths, runtime.now, parked)
    record_signal(
        runtime.paths,
        runtime.now,
        NewSignal(
            kind=SIGNAL_KIND,
            project=parked.project,
            fingerprint=f"{SIGNAL_KIND}:{parked.order}:{parking}",
            evidence={
                "order": parked.order,
                "recipe": parked.kind,
                "run": parked.run,
                "step": parked.step,
                "reason": parked.reason,
            },
        ),
    )
