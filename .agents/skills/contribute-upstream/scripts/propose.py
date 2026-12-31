"""Prepares the next makers' pull requests to the Open Filament Database, for the weekly upstream workflow.

Run it in a checkout of the database's own ``main``, in that checkout's environment:

    uv run python <this file> <records.json> <pulls.json> <folder> <most>

``records.json`` is what catalog-gather wrote, and ``pulls.json`` the operator's pull requests there, of
any state (``gh pr list --json files,title,state``). The makers with the most values clear to send are taken
(``clear``), ``most`` at most. A filament sent before is looked at again, so a value goes once a rule or a link
makes it clear; one whose pull request is still open, or was closed unmerged, is passed over. What the operator
decided to leave out is in this repository's ``left-out.toml``. The makers' files are changed in the checkout,
and ``folder`` gets a folder for each, ``01`` onward, with:

- ``title`` and ``body.md``, of the pull request, and ``maker``, for its branch;
- ``files``, the changed files that are its own, one a line.

Of every maker, also of those not taken, ``folder`` gets what is not clear: ``waiting.md``, the text of the one
issue that lists it, and ``held.md``, each value and its row. It opens nothing itself.
"""

import json
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Collection
from pathlib import Path
from typing import Any

from clear import WAITING  # type: ignore[import-not-found]
from prepare import Database, Unread, fill, written  # type: ignore[import-not-found]
from sources import FOUND, STORE  # type: ignore[import-not-found]

TEMPLATE = Path(".github/PULL_REQUEST_TEMPLATE/data-addition.md")
#: The terms the operator accepted, for every pull request this sends. Of any other version the box is left empty.
TERMS = "docs/contribution-terms/v1.0.md)"
#: What the template asks that is done here, or by the workflow before the pull request is opened.
DONE = (
    "Updating existing data",
    "Ran `python -m ofd validate --folder-names`",
    "Ran `python -m ofd validate --json-files`",
    "Ran `python -m ofd validate --store-ids`",
    "All validation checks pass",
    "Used proper folder structure",
    "Used correct JSON schema format",
    "Technical specifications verified from official sources",
    "Data sheets/safety sheets linked where available",
)
CHANGED = "**What's being added/changed:**\n"
NOTES = "**Additional Notes:**"
#: The longest text GitHub takes is 65536 characters.
MOST = 60000


#: What the operator decided not to send.
LEFT_OUT = Path(__file__).resolve().parents[4] / "left-out.toml"


def under_way(pulls: list[dict[str, Any]]) -> set[str]:
    """The files of our pull requests with values that are not merged: still open, or turned down. One that only
    changes links sends none."""
    return {
        file["path"]
        for pull in pulls
        if " values from " in pull["title"] and pull["state"] != "MERGED"
        for file in pull["files"]
    }


def left_out(path: Path) -> dict[str, set[tuple[str, float]]]:
    """For each filament, the properties and values the operator decided not to send."""
    found: dict[str, set[tuple[str, float]]] = {}
    for each in tomllib.loads(path.read_text(encoding="utf-8")).get("left_out", []):
        if not all(isinstance(each.get(name), str) and each[name] for name in ("filament", "name", "property", "why")):
            raise SystemExit(f"{path.name}: an entry has no filament, name, property or why: {each}")
        found.setdefault(each["filament"], set()).add((each["property"], float(each["value"])))
    return found


def claimed(root: Path) -> set[str]:
    """The brands whose own people sign off a change to them, which a person sends."""
    claims = json.loads((root / "ofd/brand_claims.json").read_text(encoding="utf-8"))["claims"]
    return set(claims)


def ticked(template: str, item: str) -> str:
    """The template with ``item`` ticked, which it must have."""
    found, count = re.subn(rf"^- \[ \] {re.escape(item)}", f"- [x] {item}", template, count=1, flags=re.MULTILINE)
    if count != 1:
        raise SystemExit(f"the database's template has no line {item!r} now: read it, and bring this script up to date")
    return found


def _sources(done: list[dict[str, Any]]) -> set[str | None]:
    """What the filaments with values to send were read from (``sources.source_of``)."""
    return {each["source"] for each in done if each["added"] or each["entries"]}


def title(maker: str, done: list[dict[str, Any]]) -> str:
    """``under_way`` knows a pull request with values by its " values from "."""
    pages = "product pages" if _sources(done) == {STORE} else "data sheets"
    return f"Add {maker} values from its {pages}"


def summary(maker: str, done: list[dict[str, Any]]) -> str:
    """What the pull request does, and where its values are from."""
    sources = _sources(done)
    kinds = ["technical data sheets"] if sources != {STORE} else []
    kinds += ["product pages"] if STORE in sources else []
    says = [
        f"Adds values from {maker}'s own {' and '.join(kinds)}. Only empty fields are filled, and only results of"
        " a kind the entry has none of are added; no existing value changes. Each value is copied in the source's"
        " own unit."
    ]
    if None in sources:
        says.append("A sheet is the file the entry already links as `data_sheet_url`.")
    if FOUND in sources:
        says.append("Where an entry had no `data_sheet_url`, the sheet's link is added; those are listed below.")
    if STORE in sources:
        says.append(
            "A product page gives the maker's specifications where we found no data sheet, and is not added as"
            " `data_sheet_url`."
        )
    return " ".join(says)


def body(template: str, maker: str, done: list[dict[str, Any]]) -> str:
    """The database's own template, filled in."""
    for item in DONE:
        template = ticked(template, item)
    terms = next((line for line in template.splitlines() if "I agree to the [contribution terms]" in line), "")
    if TERMS in terms:
        template = template.replace(terms, terms.replace("- [ ]", "- [x]", 1))
    for anchor in (CHANGED, NOTES):
        if template.count(anchor) != 1:
            raise SystemExit(f"the database's template has no {anchor.strip()} now: bring this script up to date")
    said = summary(maker, done)
    rows = [f'- {each["name"]}, `{name}`: "{words}"' for each in done for name, words in each.get("words", {}).items()]
    words = ["", "<details><summary>The source's words for each setting</summary>", "", *rows, "", "</details>"]
    notes = (
        " Prepared by a script that sends only values with a plain row or label of their own in the source."
        " Values it was unsure of are left out."
    )

    def filled(more: list[str]) -> str:
        text = template.replace(CHANGED, "\n".join([CHANGED, said, "", written(done).rstrip(), *more, ""]))
        return text.replace(NOTES, NOTES + notes)

    whole = filled(words if rows else [])
    return whole if len(whole) <= MOST else filled([])


def held(maker: str, done: list[dict[str, Any]]) -> str:
    """Each value of a maker's that is not clear, why, and its row on the sheet."""
    lines = []
    for each in done:
        if each["held"]:
            lines += ["", f"**{maker} {each['name']}**, <{each['sheet']}>", ""]
            lines += [_row(*one) for one in each["held"]]
    return "\n".join(lines)


def _row(name: str, value: float, why: str, quote: str) -> str:
    row = " ".join(quote.replace("`", "'").split())
    return f"- `{name}` {value}: {why}" + ("" if why.endswith("?") else ".") + (f" `{row}`" if row else "")


def waiting(read: dict[str, list[dict[str, Any]]], unread: Counter[str]) -> str | None:
    """The text of the issue with what is not clear, or ``None`` when all of it is: first the values a person
    decides on, each with its row, then how many wait for a rule or a link, and whose sheets could not be read."""
    whys = {maker: Counter(why for each in done for _, _, why, _ in each["held"]) for maker, done in read.items()}
    every = sum(whys.values(), Counter())
    if not every:
        return None
    asks = {
        maker: [{**each, "held": [one for one in each["held"] if one[2] not in WAITING]} for each in done]
        for maker, done in read.items()
    }
    decide = sum(count for why, count in every.items() if why not in WAITING)
    lines = [
        f"{every.total()} values of makers' data sheets are not in the Open Filament Database, and were not sent to it:"
        " a script could not tell for sure that they are right. Each run of the upstream workflow looks at all of them"
        " again, sends what has become clear, and rewrites this.",
        "",
        f"## To decide: {decide}",
        "",
        "Something about these looks wrong. Check each against its sheet. One that is right is sent by hand; one that"
        " is not goes in `left-out.toml`, and is listed no more.",
        *(held(maker, done) for maker, done in asks.items() if any(each["held"] for each in done)),
        "",
        f"## Waiting for a rule or a link: {every.total() - decide}",
        "",
        "Nobody needs to decide on these one by one.",
        "",
        "| Why | Values | Makers |",
        "|---|---|---|",
    ]
    for why, count in every.most_common():
        if why in WAITING:
            makers = Counter({maker: found[why] for maker, found in whys.items() if found[why]}).most_common()
            lines.append(f"| {why} | {count} | {', '.join(f'{maker} {of}' for maker, of in makers)} |")
    if unread:
        makers = ", ".join(f"{maker} {count}" for maker, count in unread.most_common())
        lines += [
            "",
            "Sheets that could not be read this time, or whose site's terms refuse it, so nothing of them is counted:"
            f" {makers}.",
        ]
    text = "\n".join(lines)
    return text if len(text) <= MOST else text[:MOST].rsplit("\n", 1)[0] + "\n\nAnd more."


def propose(
    database: Database,
    records: list[dict[str, Any]],
    passed: set[str],
    most: int,
    without: dict[str, set[tuple[str, float]]] | None = None,
    only: str = "",
) -> tuple[list[tuple[str, list[dict[str, Any]]]], dict[str, list[dict[str, Any]]], Counter[str]]:
    """The makers with the most values clear to send with what was filled for each one's filaments, what was read
    of every maker's, and how many of its sheets could not be read. The files of those not taken, and those in
    ``passed``, are put back as they were. With ``only``, no other maker is taken."""
    signed = claimed(database.root)
    makers: dict[str, list[dict[str, Any]]] = {}
    for record in sorted(records, key=lambda each: (each["brand"].casefold(), each["name"].casefold())):
        path = database.paths.get(record["filament"])
        if path and path.split("/")[1] not in signed and (database.root / path).is_file():
            makers.setdefault(record["brand"], []).append(record)
    if only and only not in makers:
        raise SystemExit(f"no maker {only!r} to send: name one of {', '.join(makers)}")
    read: dict[str, list[dict[str, Any]]] = {}
    unread: Counter[str] = Counter()
    found = []
    was: dict[str, dict[Path, bytes]] = {}
    for maker, theirs in makers.items():
        was[maker], read[maker], ready = {}, [], []
        for record in theirs:
            path = database.paths[record["filament"]]
            file = database.root / path
            raw = file.read_bytes()
            leave: Collection[tuple[str, float]] = (without or {}).get(record["filament"], ())
            try:
                done = fill(database, record, clear_only=True, without=leave)
            except Unread as error:  # it waits for another week
                print(f"{maker} {record['name']}: passed over: {error}")
                unread[maker] += 1
                continue
            read[maker].append(done)
            if path in passed:
                file.write_bytes(raw)
            else:
                was[maker][file] = raw
                ready.append(done)
        count = sum(len(each["added"]) + len(each["entries"]) for each in ready)
        print(f"{maker}: {count} values clear, {sum(len(each['held']) for each in read[maker])} held", flush=True)
        if count:
            found.append((count, maker, ready))
    if makers and not any(read.values()):
        raise SystemExit("no sheet could be read: this is no quiet week")
    # Of two with as many, the first by name.
    found.sort(key=lambda each: -each[0])
    taken = [each for each in found if only in ("", each[1])][:most]
    for _, maker, _ in (each for each in found if each not in taken):
        for file, raw in was[maker].items():
            file.write_bytes(raw)
    return [(maker, done) for _, maker, done in taken], read, unread


def main() -> None:
    records, pulls, folder = (Path(each) for each in sys.argv[1:4])
    most, only = int(sys.argv[4]), sys.argv[5] if len(sys.argv) > 5 else ""
    passed = under_way(json.loads(pulls.read_text(encoding="utf-8")))
    given = json.loads(records.read_text(encoding="utf-8"))["records"]
    found, read, unread = propose(Database(Path.cwd()), given, passed, most, left_out(LEFT_OUT), only)
    folder.mkdir(parents=True)
    if (text := waiting(read, unread)) is not None:
        (folder / "waiting.md").write_text(text + "\n", encoding="utf-8")
        every = [held(maker, done) for maker, done in read.items()]
        (folder / "held.md").write_text("\n".join(each for each in every if each) + "\n", encoding="utf-8")
    if not found:
        print("nothing is sent")
        return
    template = TEMPLATE.read_text(encoding="utf-8")
    for number, (maker, done) in enumerate(found, start=1):
        own = folder / f"{number:02}"
        own.mkdir()
        out = {
            "maker": maker,
            "title": title(maker, done),
            "body.md": body(template, maker, done),
            "files": "".join(f"{each['path']}\n" for each in done if each["added"] or each["entries"]),
        }
        for name, text in out.items():
            (own / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
