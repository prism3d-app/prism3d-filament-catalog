"""Where a filament's values are from when the database links no sheet for it: a sheet we found, whose link is
sent with them, or a page in the maker's own store that gives what a sheet would, which is no sheet to link."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

#: The sheets this repository found for filaments the database links none for, one file a maker.
TARGETS = Path(__file__).resolve().parents[4] / "targets"
#: The makers whose store's product pages are read for want of sheets, and their website. The database takes a
#: maker's own product page as a source ("Mechanical data" in its docs/manual.md).
STORES = {"Amolen": "amolen.com", "ELEGOO": "elegoo.com"}

#: What ``source_of`` finds: a sheet whose link goes with its values, or a store's page.
FOUND = "found"
STORE = "store"


def found_sheets(folder: Path = TARGETS) -> dict[str, str]:
    """Each filament's sheet that we found, by the filament's id."""
    files = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))]
    return {each["filament"]: each["url"] for file in files for each in file}


def _on(url: str, site: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == site or host.endswith(f".{site}")


def source_of(record: dict[str, Any], linked: str | None, found: dict[str, str]) -> str | None:
    """What the record was read from when the database links no sheet: ``None`` when it links one, or when the
    record's sheet is neither one we found for this very filament nor a page of its maker's store."""
    url = record["sheet"]["url"]
    if linked:
        return None
    if site := STORES.get(record["brand"]):
        return STORE if _on(url, site) else None
    return FOUND if found.get(record["filament"]) == url else None
