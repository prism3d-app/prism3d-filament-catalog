"""Fills what the Open Filament Database lacks of one maker from its data sheets, in a checkout of it.

Run it in that checkout's own environment, whose schema and checks it uses:

    uv run catalog-gather <scratch>/records.json                          # here
    cd <checkout of the database>
    uv run python <this file> <scratch>/records.json "<maker>" <scratch>/report

It fills empty fields, adds results of a kind the database has none of, and never changes a value the
database has: where the two differ, the report says so. Where it links no sheet and we found one, the link
goes with the values (``sources``). A sheet on a site whose terms refuse automated reading is not
fetched (``terms``), so nothing of it is filled. The report is written as ``report.json`` and
``report.md``, whose tables go in the pull request.
"""

import argparse
import gzip
import json
import urllib.request
from collections import defaultdict
from collections.abc import Collection
from pathlib import Path
from typing import Any

from clear import (  # type: ignore[import-not-found]
    above_most,
    annealed_as,
    below_least,
    conditioned,
    laid,
    noted,
    other_sheet,
    settings_words,
    swapped_loads,
    unclear_entry,
)
from entries import Sheet, entries_of, lacking, settings_of  # type: ignore[import-not-found]
from ofd.enrich.verify import Fetcher, html_text, normalize, pdf_text  # type: ignore[import-not-found]
from ofd.review.sustainability import verify_sourced  # type: ignore[import-not-found]
from sources import FOUND, STORE, found_sheets, source_of  # type: ignore[import-not-found]
from terms import honor  # type: ignore[import-not-found]

SNAPSHOT = "https://api.openfilamentdatabase.org/json/all.json.gz"
#: How the catalog's own collect names itself (catalog.web).
AGENT = {"User-Agent": "prism3d-filament-catalog (+https://github.com/prism3d-app/prism3d-filament-catalog)"}


#: Why a result is left out where the database has the property already.
OTHER_VALUE = "the database gives another value for it: compare them by hand"


#: What the report says of the filaments the database links no sheet for, by ``source_of``.
UNLINKED = {
    FOUND: "The database linked no sheet for these. Where values are added, `data_sheet_url` is too:",
    STORE: "Read from the maker's own product page. It is no data sheet, so it is not linked as one:",
    None: "The database links no sheet for these:",
}


class Unread(Exception):
    """A sheet that could not be had, or not be read, now."""


class Database:
    """The checkout, and where each filament of the published snapshot is in it."""

    def __init__(self, root: Path) -> None:
        honor()  # before anything is fetched
        self.root = root
        filament, mechanical = (
            json.loads((root / f"schemas/{name}_schema.json").read_text(encoding="utf-8"))
            for name in ("filament", "mechanical")
        )
        self.fields: dict[str, Any] = filament["properties"]
        self.entry = list(mechanical["items"]["properties"])
        with urllib.request.urlopen(urllib.request.Request(SNAPSHOT, headers=AGENT)) as answer:
            snapshot = json.loads(gzip.decompress(answer.read()))
        brands = {brand["id"]: brand["slug"] for brand in snapshot["brands"]}
        self.paths = {
            each["id"]: f"data/{brands[each['brand_id']]}/{each['material']}/{each['slug']}/filament.json"
            for each in snapshot["filaments"]
        }
        self.fetcher = Fetcher()
        self.found = found_sheets()

    def sheet(self, record: dict[str, Any], linked: str | None) -> Sheet:
        """The record's sheet, at the address the database links it from when that is the same file."""
        url = record["sheet"]["url"]
        if linked and other_sheet(linked, url) is None:
            url = linked
        page = self.fetcher.get(url)  # says what went wrong, and raises nothing
        if not page.ok:
            raise Unread(f"{url}: {page.error}")
        got = self.fetcher.download(url)
        # Not the text of ``page``, which is in lower case and has "°c" for "℃": a quote is as the sheet prints it.
        text = pdf_text(got.data) if got.data[:4] == b"%PDF" else " ".join(html_text(got.text()).split())
        return Sheet(url, record["sheet"]["retrieved"], text, normalize)

    def wrong(self, entry: dict[str, Any]) -> list[str]:
        """What the database's review finds wrong with an entry."""
        errors: list[str] = verify_sourced("mechanical", entry, self.fetcher, None)[0]
        return errors


def _hold(done: dict[str, Any], sheet: Sheet, has: dict[str, Any]) -> None:
    """Moves what is not clear enough to send unread (``clear``) from what is filled to ``held``."""
    if done["source"] is None and (why := other_sheet(done["linked"], done["sheet"])) is not None:
        done["held"] += [(name, value, why, "") for name, value in done["added"].items()]
        done["held"] += [(each["property"], each["value"], why, each["source_quote"]) for each in done["entries"]]
        done["added"], done["entries"] = {}, []
        return
    clear, unclear = settings_words(done["added"], sheet.text)
    # One end of a range is not sent beside another's end.
    for name in list(clear):
        other = name.replace("min_", "max_") if name.startswith("min_") else name.replace("max_", "min_")
        if other in done["differs"]:
            unclear[name] = f"the database has another `{other}` than the sheet"
            del clear[name]
    for name, why in {**above_most(done["added"], has), **below_least(done["added"], has)}.items():
        unclear[name] = why
        clear.pop(name, None)
    done["held"] += [(name, done["added"][name], why, "") for name, why in unclear.items()]
    done["added"], done["words"] = {name: done["added"][name] for name in clear}, clear
    entries = []
    swapped = swapped_loads([*done["entries"], *(has.get("mechanical") or [])])
    for at, each in enumerate(done["entries"]):
        why = unclear_entry(each, sheet.text)
        if why is None and at in swapped:
            why = "the sheet gives a lower heat deflection temperature under the lighter load"
        if why is None:
            entries.append(each)
        else:
            done["held"].append((each["property"], each["value"], why, each["source_quote"]))
    done["entries"] = entries


def fill(
    database: Database,
    record: dict[str, Any],
    clear_only: bool = False,
    without: Collection[tuple[str, float]] = (),
) -> dict[str, Any]:
    """Fills one filament's file from its record, and says what was filled, left out and differs. With
    ``clear_only``, what a person should look at first is not filled but listed as ``held``. A property and
    value in ``without`` is passed over, as the operator decided."""
    path = database.root / database.paths[record["filament"]]
    raw = path.read_text(encoding="utf-8")
    has = json.loads(raw)
    sheet = database.sheet(record, has.get("data_sheet_url"))
    done: dict[str, Any] = {
        "name": has["name"],
        "path": str(path.relative_to(database.root)),
        "sheet": sheet.url,
        "linked": has.get("data_sheet_url"),
        "source": source_of(record, has.get("data_sheet_url"), database.found),
        "added": {},
        "differs": {},
        "left": [],
        "entries": [],
        "held": [],
    }
    for name, value in settings_of(record).items():
        whole = database.fields[name].get("type") == "integer"
        if has.get(name) is not None:
            if float(has[name]) != float(value):
                done["differs"][name] = [has[name], value]
        elif whole and value != int(value):
            done["left"].append((name, "the database takes a whole number", str(value)))
        else:
            done["added"][name] = int(value) if whole else value
    theirs = has.get("mechanical") or []
    entries, left = entries_of(record, sheet, database.wrong)
    done["entries"], other = lacking(
        [noted(laid(conditioned(entry, sheet.text), sheet.text)) for entry in entries], theirs
    )
    done["left"] += left + [(each["property"], OTHER_VALUE, each["source_quote"]) for each in other]
    done["added"] = {name: value for name, value in done["added"].items() if (name, value) not in without}
    done["entries"] = [each for each in done["entries"] if (each["property"], each["value"]) not in without]
    if not annealed_as(sheet.text) and any(each.get("made") == "annealed" for each in record["measurements"]):
        done["left"].append(("conditioning", "the pieces were annealed: add how, as the sheet writes it", ""))
    if clear_only:
        _hold(done, sheet, has)
    filled = {**has, **done["added"]}
    if done["entries"]:
        ours = [{key: each[key] for key in database.entry if key in each} for each in done["entries"]]
        filled["mechanical"] = [*theirs, *ours]
    if done["source"] == FOUND and filled != has:
        filled["data_sheet_url"] = sheet.url
    if filled != has:
        filled = {key: filled[key] for key in database.fields if key in filled}
        indent = len(second := raw.split("\n")[1]) - len(second.lstrip())
        path.write_text(json.dumps(filled, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8")
    return done


def written(done: list[dict[str, Any]]) -> str:
    """The report's tables: what was filled, what was left out and why, and what differs."""
    filled = [each for each in done if each["added"] or each["entries"]]
    lines = ["| Filament | Path under `data/` | Settings added | Mechanical entries | Sheet |", "|---|---|---|---|---|"]
    for each in filled:
        settings = ", ".join(f"`{name}` {value}" for name, value in each["added"].items()) or "–"
        folder = each["path"].split("/", 2)[2].rsplit("/", 1)[0]
        lines.append(f"| {each['name']} | `{folder}` | {settings} | {len(each['entries']) or '–'} | {each['sheet']} |")
    settings, entries = (sum(len(each[what]) for each in filled) for what in ("added", "entries"))
    lines += ["", f"{len(filled)} files, {settings} settings, {entries} mechanical entries.", "", "Left out:"]
    why: defaultdict[str, set[str]] = defaultdict(set)
    for each in done:
        for name, reason, _ in each["left"]:
            why[reason].add(name.replace("_", " "))
    lines += [f"- **{', '.join(sorted(names))}**: {reason}." for reason, names in why.items()] or ["- nothing"]
    lines += ["", "Where the database and the sheet differ, not changed:"]
    differs = [
        f"- {each['name']}: `{name}` is {theirs} in the database, {ours} on the sheet."
        for each in done
        for name, (theirs, ours) in each["differs"].items()
    ]
    lines += differs or ["- nowhere"]
    others = [each for each in done if each["linked"] and each["linked"] != each["sheet"]]
    if others:
        lines += ["", "Read from another sheet than the database links:"]
        lines += [f"- {each['name']}: links {each['linked']}, read from {each['sheet']}." for each in others]
    for source, says in UNLINKED.items():
        if unlinked := [each for each in done if not each["linked"] and each["source"] == source]:
            lines += ["", says]
            lines += [f"- {each['name']}: read from {each['sheet']}." for each in unlinked]
    return "\n".join([*lines, ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("records", type=Path, help="what catalog-gather wrote")
    parser.add_argument("maker", help="the brand's name, as the records have it")
    parser.add_argument("report", type=Path, help="where to write the report, without .json or .md")
    given = parser.parse_args()
    records = [each for each in json.loads(given.records.read_text("utf-8"))["records"] if each["brand"] == given.maker]
    if not records:
        parser.error(f"no records of {given.maker}")
    database = Database(Path.cwd())
    done = []
    for record in records:
        if record["filament"] not in database.paths:
            print(f"not in the database: {record['name']}")
            continue
        try:
            done.append(fill(database, record))
        except Unread as error:
            print(f"{record['name']}: passed over: {error}")
            continue
        print(f"{record['name']}: {len(done[-1]['added'])} settings, {len(done[-1]['entries'])} entries")
    given.report.with_suffix(".json").write_text(json.dumps(done, indent=1, ensure_ascii=False), encoding="utf-8")
    given.report.with_suffix(".md").write_text(written(done), encoding="utf-8")


if __name__ == "__main__":
    main()
