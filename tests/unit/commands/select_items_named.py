def select_items_named(document: dict, name: str) -> list[dict]:
    return [item for item in document["items"] if item["name"] == name]
