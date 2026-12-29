from brigade.corpus.read_entities import read_entities
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.orders.convert_order import convert_order
from brigade.orders.is_order_due import is_order_due
from brigade.orders.read_order_facts import read_order_facts
from brigade.runtime import Runtime
from brigade.studies.read_last_study_orders import read_last_study_orders
from brigade.studies.read_quota_resumes import read_quota_resumes
from brigade.studies.read_studies import read_studies
from brigade.tick.build_snapshot import ORDER_ENTITY_TYPE
from brigade.tick.describe_study_facts import describe_study_facts
from brigade.tick.is_study_due import is_study_due


def _list_due_studies(runtime: Runtime, entries: tuple[LedgerEntry, ...]) -> tuple[str, ...]:
    last_orders = read_last_study_orders(entries)
    resumes = read_quota_resumes(runtime.paths.state_root, entries)
    now = runtime.now.astimezone()
    return tuple(
        f"@STUDY.{study.name} is due"
        for study in read_studies(runtime)
        if is_study_due(describe_study_facts(study, last_orders.get(study.name), resumes), now)
    )


def _list_due_orders(runtime: Runtime, entries: tuple[LedgerEntry, ...]) -> tuple[str, ...]:
    entities = read_entities(runtime.run_process, runtime.paths.config_root, ORDER_ENTITY_TYPE)
    orders = read_order_facts(tuple(convert_order(entity) for entity in entities), entries)
    now = runtime.now.astimezone()
    return tuple(f"@ORDER.{order.name} is due" for order in orders if is_order_due(order, now))


def list_due_runs(runtime: Runtime, entries: tuple[LedgerEntry, ...]) -> tuple[str, ...]:
    if not runtime.paths.schema_file.exists():
        return ()
    return _list_due_studies(runtime, entries) + _list_due_orders(runtime, entries)
