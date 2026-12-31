"""What each maker's site says of reading it automatically, as a person read its terms of use:
site-terms.toml at the repository's root.

Each ``[[site]]`` entry is one person's reading of one site's terms on one day, and gives a verdict:

- ``allowed``: the terms were read, and nothing in them forbids automated reading.
- ``permission``: the maker gave permission; ``recorded`` says where that is kept.
- ``unconsidered``: the terms have wording against it that the maker did not write for the purpose,
  as a store platform's stock clause or a limit to personal use; ``clause`` quotes it, briefly.
- ``refused``: the maker wrote its own words against automated reading; ``clause`` quotes where,
  briefly.

Only ``refused`` stops a fetch; an ``unconsidered`` site is read, and no longer once its maker asks.
A sheet or store page on a ``refused`` site is never fetched: that is a failure, as a sheet that
could not be fetched is, and the record the filament had is kept. A site with no entry is still
fetched, and every run lists the ones it fetched from (:func:`report`), so the gap shows until a
person has worked through it (``catalog-terms`` lists them all). Nothing here reads a site's terms:
the verdict is a person's.

An entry covers its ``host`` and every host under it, so ``example.com`` covers ``www.example.com``,
and, with ``path``, only the addresses there that begin with it: a maker's bucket on a file host many
owners share, as ``storage.googleapis.com/<bucket>/``, is a site of its own. Of two entries that
cover an address, the one with the longer host decides, then the longer path.

The open sources' own snapshots (catalog.feeds) are not looked up here: their licenses, not a
site's terms of use, are what lets the catalog read them.
"""

import datetime
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard
from urllib.parse import urlsplit

PATH = Path("site-terms.toml")

ALLOWED, PERMISSION, UNCONSIDERED, REFUSED = "allowed", "permission", "unconsidered", "refused"
VERDICTS = (ALLOWED, PERMISSION, UNCONSIDERED, REFUSED)

#: The verdicts that rest on words in the terms, which the entry quotes.
_QUOTING = (UNCONSIDERED, REFUSED)

#: Why a sheet on a site whose terms refuse it is not fetched.
REFUSAL = f"its site's terms refuse automated reading ({PATH})"

#: What an entry may give, and what every one must.
_KEYS = frozenset({"host", "path", "terms", "reviewed", "verdict", "clause", "recorded", "note"})
_NEEDED = ("host", "terms", "reviewed", "verdict", "note")


@dataclass(frozen=True)
class Entry:
    """One site's terms as a person read them."""

    host: str
    #: What an address's path must begin with for the entry to cover it; "/" covers the whole host.
    path: str
    #: The address of the terms that were read.
    terms: str
    #: The day they were read.
    reviewed: str
    verdict: str
    note: str
    #: For ``refused`` and ``unconsidered``, the clause the verdict rests on, quoted briefly.
    clause: str | None = None
    #: For ``permission``, where the maker's permission is kept.
    recorded: str | None = None

    def covers(self, host: str, path: str) -> bool:
        return (host == self.host or host.endswith(f".{self.host}")) and path.startswith(self.path)


def load(path: Path = PATH) -> list[Entry]:
    """The file's entries; none when there is no file. Refuses an entry that does not say what it must,
    or says anything else, and two entries for one host and path."""
    try:
        with path.open("rb") as file:
            document = tomllib.load(file)
    except FileNotFoundError:
        return []
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{path}: {error}") from error
    found = document.get("site", [])
    if document.keys() - {"site"} or not isinstance(found, list) or not all(isinstance(row, dict) for row in found):
        raise ValueError(f"{path}: expected [[site]] entries")
    entries = [_entry(row, f"{path}: site {at + 1}") for at, row in enumerate(found)]
    places = [(entry.host, entry.path) for entry in entries]
    twice = sorted({f"{host}{where}" for host, where in places if places.count((host, where)) > 1})
    if twice:
        raise ValueError(f"{path}: more than one entry for {', '.join(twice)}")
    return entries


def _is_text(value: object) -> TypeGuard[str]:
    """Whether ``value`` is a text an entry may give: nonblank, printable, with no space around it."""
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def _texts(row: dict[str, object], context: str) -> dict[str, str]:
    """An entry's keys and texts: only keys an entry has, each text nonblank, and every key it needs."""
    unknown = sorted(row.keys() - _KEYS)
    if unknown:
        raise ValueError(f"{context}: unknown {', '.join(unknown)}")
    given: dict[str, str] = {}
    for key, value in row.items():
        if not _is_text(value):
            raise ValueError(f"{context}: expected nonblank {key}")
        given[key] = value
    missing = [key for key in _NEEDED if key not in given]
    if missing:
        raise ValueError(f"{context}: expected {', '.join(missing)}")
    return given


def _is_date(text: str) -> bool:
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _expected(given: dict[str, str], host: str, path: str, verdict: str) -> str | None:
    """What an entry should have said and did not, the first of them; ``None`` when it says all it must."""
    checks = [
        (
            host != host.lower() or not host.strip(".") or any(mark in host for mark in "/:@ "),
            "host as a bare name in small letters, as example.com",
        ),
        (not path.startswith("/"), 'path to begin with "/"'),
        (not given["terms"].startswith("https://"), "terms as an https:// address"),
        (not _is_date(given["reviewed"]), "reviewed as a date, as 2026-12-30"),
        (verdict not in VERDICTS, f"verdict as one of {', '.join(VERDICTS)}"),
        *(
            ((key in given) != (verdict in needing), f"{key} for {' and '.join(needing)}, and only then")
            for key, needing in (("clause", _QUOTING), ("recorded", (PERMISSION,)))
        ),
    ]
    return next((message for wrong, message in checks if wrong), None)


def _entry(row: dict[str, object], context: str) -> Entry:
    """One entry, checked: its texts nonblank, its host a bare name, its day a date, and its verdict
    one of ``VERDICTS`` with what that verdict must say besides."""
    given = _texts(row, context)
    host, path, verdict = given["host"], given.get("path", "/"), given["verdict"]
    expected = _expected(given, host, path, verdict)
    if expected:
        raise ValueError(f"{context}: expected {expected}")
    return Entry(
        host,
        path,
        given["terms"],
        given["reviewed"],
        verdict,
        given["note"],
        given.get("clause"),
        given.get("recorded"),
    )


def place(url: str) -> tuple[str, str] | None:
    """The host and path of ``url``, as entries cover them; ``None`` when it names no host."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    return (host.rstrip("."), parts.path or "/") if host else None


def covering(url: str, entries: list[Entry]) -> Entry | None:
    """The entry that covers ``url``: of several, the one with the longest host, then the longest path."""
    where = place(url)
    if where is None:
        return None
    found = [entry for entry in entries if entry.covers(*where)]
    return max(found, key=lambda entry: (len(entry.host), len(entry.path)), default=None)


#: The file's entries, read the first time a run asks; and the hosts this run fetched from that no
#: entry covers.
_entries: list[Entry] | None = None
_unreviewed: set[str] = set()
_guard = threading.Lock()


def reviewed() -> list[Entry]:
    """The entries of site-terms.toml, read once in a run."""
    global _entries  # noqa: PLW0603  (read once, as the run's pacing is kept)
    with _guard:
        if _entries is None:
            _entries = load()
        return _entries


def refusal(url: str) -> str | None:
    """Why ``url`` is not to be fetched, when its site's terms refuse it, or ``None``."""
    entry = covering(url, reviewed())
    return REFUSAL if entry is not None and entry.verdict == REFUSED else None


def fetched(url: str) -> None:
    """Notes that this run asks for ``url``: its host is listed at the run's end when no entry covers it."""
    where = place(url)
    if where is not None and covering(url, reviewed()) is None:
        with _guard:
            _unreviewed.add(where[0])


def unreviewed() -> list[str]:
    """The hosts this run fetched from whose terms no one has reviewed, in order."""
    with _guard:
        return sorted(_unreviewed)


def report() -> list[str]:
    """What a run says of them at its end; nothing when it fetched from none."""
    hosts = unreviewed()
    if not hosts:
        return []
    return [f"terms: fetched from {len(hosts)} sites with no reviewed terms in {PATH}: {', '.join(hosts)}"]
