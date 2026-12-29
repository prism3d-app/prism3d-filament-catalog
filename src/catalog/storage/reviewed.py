"""Reading the hand-reviewed TOML files at the repository's root, whose entries a collect run writes
into tables of their own."""

import tomllib
from pathlib import Path


def entries(path: Path, key: str) -> list[dict[str, object]]:
    """The file's ``[[key]]`` entries; none when there is no file. Refuses anything else in it."""
    try:
        with path.open("rb") as file:
            document = tomllib.load(file)
    except FileNotFoundError:
        return []
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{path}: {error}") from error
    found = document.get(key, [])
    if document.keys() - {key} or not isinstance(found, list) or not all(isinstance(row, dict) for row in found):
        raise ValueError(f"{path}: expected [[{key}]] entries")
    return found


def text(entry: dict[str, object], key: str, context: str) -> str:
    """An entry's text under ``key``, which it must give."""
    value = entry.get(key)
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"{context}: expected nonblank {key}")
    return value
