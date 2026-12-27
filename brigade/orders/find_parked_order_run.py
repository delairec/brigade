from brigade.ledger.order_parked import OrderParked
from brigade.ledger.read_ledger import read_ledger
from brigade.orders.convert_order import Order
from brigade.orders.find_last_order_event import find_last_order_event
from brigade.runtime import Runtime

NO_PARKED_RUN = None


def find_parked_order_run(runtime: Runtime, order: Order) -> str | None:
    last_event = find_last_order_event(read_ledger(runtime.paths.state_root).entries, order)
    return last_event.run if isinstance(last_event, OrderParked) else NO_PARKED_RUN
