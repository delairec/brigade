STANDS_FOR_ANY_WORD_HOLDING_A_DIGIT = "0"


def _list_words(error: str) -> list[str]:
    return [
        STANDS_FOR_ANY_WORD_HOLDING_A_DIGIT if any(character.isdigit() for character in word) else word
        for word in error.split()
    ]


def is_same_error(first: str, second: str) -> bool:
    return _list_words(first) == _list_words(second)
