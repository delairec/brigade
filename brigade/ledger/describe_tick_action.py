import re

from brigade.ledger.tick_action import TickAction

START_OF_A_WORD = re.compile(r"(?<!^)(?=[A-Z])")


def describe_tick_action(acted: TickAction) -> str:
    action, *names = acted.to_document().items()
    done = START_OF_A_WORD.sub(" ", action[1]).lower()
    return f"{done} on {', '.join(f'{name} {value}' for name, value in names if value is not None)}"
