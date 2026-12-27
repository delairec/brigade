from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.order_done import OrderDone
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.orders.convert_order import Order


def find_last_order_event(
    entries: tuple[LedgerEntry, ...], order: Order
) -> OrderStarted | OrderParked | OrderDone | None:
    events = (entry.event for entry in reversed(entries))
    return next(
        (
            event
            for event in events
            if isinstance(event, OrderStarted | OrderParked | OrderDone)
            and (event.kind, event.order) == (order.recipe, order.name)
        ),
        None,
    )
