"""Keeps the scripts that read sheets in the database's own environment off the sites whose terms refuse
automated reading (site-terms.toml, catalog.site_terms), as collect is kept off them. A site whose maker gave
permission is asked as the maker was told: under the catalog's own name, with pauses, and about once a month."""

import datetime
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.append(str(ROOT / "src"))  # not installed in the database's environment; this module needs nothing else

from catalog import site_terms  # noqa: E402

#: How the catalog's own collect names itself (catalog.web).
AGENT = {"User-Agent": "prism3d-filament-catalog (+https://github.com/prism3d-app/prism3d-filament-catalog)"}
#: Seconds between two requests to a host whose maker gave permission, as collect has it (catalog.datasheets.pdf).
PAUSE = 5.0
#: The weekly run asks such a host only until this day of the month, so in one week of it.
LAST_DAY = 7
NOT_THIS_WEEK = "its maker agreed to about one visit a month: the first week's run reads it"


def today() -> datetime.date:
    return datetime.datetime.now(datetime.UTC).date()


class Terms(urllib.request.BaseHandler):
    """Fails a request to a refused site before it is made, also one that a redirect leads to, and makes one to
    a site with permission as its maker agreed to."""

    def __init__(self, entries: list[site_terms.Entry]) -> None:
        self.entries = entries
        self.asked: dict[str, float] = {}

    def https_request(self, request: urllib.request.Request) -> urllib.request.Request:
        entry = site_terms.covering(request.full_url, self.entries)
        if entry is not None and entry.verdict == site_terms.REFUSED:
            raise urllib.error.URLError(site_terms.REFUSAL)
        if entry is not None and entry.verdict == site_terms.PERMISSION:
            self._as_agreed(request)
        return request

    http_request = https_request

    def _as_agreed(self, request: urllib.request.Request) -> None:
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and today().day > LAST_DAY:
            raise urllib.error.URLError(NOT_THIS_WEEK)
        for name, value in AGENT.items():
            request.add_header(name, value)
        if (last := self.asked.get(request.host)) is not None:
            time.sleep(max(0.0, last + PAUSE - time.monotonic()))
        self.asked[request.host] = time.monotonic()


def honor(path: Path = ROOT / site_terms.PATH) -> None:
    """Has every ``urlopen`` of this process, the database's own fetcher's too, honor the reviewed terms."""
    entries = site_terms.load(path)
    if not entries:  # ``load`` takes a missing file for one with no entries
        raise SystemExit(f"{path}: no reviewed terms to honor")
    urllib.request.install_opener(urllib.request.build_opener(Terms(entries)))
