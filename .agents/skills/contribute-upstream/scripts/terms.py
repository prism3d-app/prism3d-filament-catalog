"""Keeps the scripts that read sheets in the database's own environment off the sites whose terms refuse
automated reading (site-terms.toml, catalog.site_terms), as collect is kept off them."""

import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.append(str(ROOT / "src"))  # not installed in the database's environment; this module needs nothing else

from catalog import site_terms  # noqa: E402


class Terms(urllib.request.BaseHandler):
    """Fails a request to a refused site before it is made, also one that a redirect leads to."""

    def __init__(self, entries: list[site_terms.Entry]) -> None:
        self.entries = entries

    def https_request(self, request: urllib.request.Request) -> urllib.request.Request:
        entry = site_terms.covering(request.full_url, self.entries)
        if entry is not None and entry.verdict == site_terms.REFUSED:
            raise urllib.error.URLError(site_terms.REFUSAL)
        return request

    http_request = https_request


def honor(path: Path = ROOT / site_terms.PATH) -> None:
    """Has every ``urlopen`` of this process, the database's own fetcher's too, honor the reviewed terms."""
    entries = site_terms.load(path)
    if not entries:  # ``load`` takes a missing file for one with no entries
        raise SystemExit(f"{path}: no reviewed terms to honor")
    urllib.request.install_opener(urllib.request.build_opener(Terms(entries)))
