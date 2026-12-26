from brigade.corpus.read_entity import read_entity
from brigade.orders.convert_order import Order, convert_order
from brigade.runtime import Runtime

ENTITY_TYPE = "ORDER"


def read_order(runtime: Runtime, name: str) -> Order:
    return convert_order(read_entity(runtime.run_process, runtime.paths.config_root, ENTITY_TYPE, name))
