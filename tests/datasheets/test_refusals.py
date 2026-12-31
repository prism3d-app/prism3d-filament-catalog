"""A sheet is not fetched against its site's word: its terms of use, as site-terms.toml has them, and
its host's robots.txt. No test touches the network."""

from pathlib import Path

import httpx
import pytest

from catalog import site_terms
from catalog.datasheets import pdf
from catalog.site_terms import Entry
from catalog.web import client

SHEET = b"%PDF-1.7"
DISALLOWED = "robots.txt disallows it"
REFUSED = "its site's terms refuse automated reading (site-terms.toml)"


def serve(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, robots: dict[str, str | int], hops: dict[str, str] | None = None
) -> list[str]:
    """Serves each host's robots.txt (its text, or the status it answers with; 404 for a host not
    given), a redirect from each of ``hops``, and a PDF anywhere else. Answers what was asked for."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path == "/robots.txt":
            given = robots.get(request.url.host, 404)
            return httpx.Response(given) if isinstance(given, int) else httpx.Response(200, text=given)
        if str(request.url) in (hops or {}):
            return httpx.Response(302, headers={"location": (hops or {})[str(request.url)]})
        return httpx.Response(200, content=SHEET)

    monkeypatch.setattr(pdf, "CACHE", tmp_path)
    monkeypatch.setattr(pdf, "client", lambda: client(httpx.MockTransport(handler)))
    return asked


def refuses(monkeypatch: pytest.MonkeyPatch, host: str, path: str = "/") -> None:
    entry = Entry(host, path, "https://maker.test/terms", "2026-12-30", "refused", "read", '"no scraping"')
    monkeypatch.setattr(site_terms, "_entries", [entry])


@pytest.mark.usefixtures("robots_asked")
class TestRobots:
    def test_a_sheet_its_robots_txt_disallows_is_not_fetched(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked = serve(monkeypatch, tmp_path, {"www.maker.test": "User-agent: *\nDisallow: /*.pdf"})
        assert pdf.fetch_sheet("https://www.maker.test/file/1/a.pdf") == DISALLOWED
        assert asked == ["https://www.maker.test/robots.txt"]
        assert list(tmp_path.iterdir()) == []
        assert site_terms.unreviewed() == []

    def test_one_it_allows_is_fetched_and_it_is_asked_for_once_a_run(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked = serve(monkeypatch, tmp_path, {"www.maker.test": "User-agent: *\nDisallow: /cart"})
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf") == SHEET
        assert pdf.fetch_sheet("https://www.maker.test/b.pdf") == SHEET
        assert pdf.fetch_sheet("https://www.maker.test/cart/c.pdf") == DISALLOWED
        assert asked == [
            "https://www.maker.test/robots.txt",
            "https://www.maker.test/a.pdf",
            "https://www.maker.test/b.pdf",
        ]

    def test_a_site_with_none_is_fetched_and_one_whose_cannot_be_read_is_not(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked = serve(monkeypatch, tmp_path, {"none.test": 404, "down.test": 503})
        assert pdf.fetch_sheet("https://none.test/a.pdf") == SHEET
        why = "its site's robots.txt could not be read (HTTP 503), so nothing there is fetched this run"
        assert pdf.fetch_sheet("https://down.test/a.pdf") == why
        assert pdf.fetch_sheet("https://down.test/b.pdf") == why
        assert asked == ["https://none.test/robots.txt", "https://none.test/a.pdf", "https://down.test/robots.txt"]

    def test_where_a_redirect_leads_is_asked_of_its_own_host(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked = serve(
            monkeypatch,
            tmp_path,
            {"files.maker.test": "User-agent: *\nDisallow: /private/"},
            {
                "https://www.maker.test/a.pdf": "https://files.maker.test/private/a.pdf",
                "https://www.maker.test/b.pdf": "https://files.maker.test/public/b.pdf",
            },
        )
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf") == (
            f"a redirect to <https://files.maker.test/private/a.pdf> not followed: {DISALLOWED}"
        )
        assert pdf.fetch_sheet("https://www.maker.test/b.pdf") == SHEET
        assert asked == [
            "https://www.maker.test/robots.txt",
            "https://www.maker.test/a.pdf",
            "https://files.maker.test/robots.txt",
            "https://www.maker.test/b.pdf",
            "https://files.maker.test/public/b.pdf",
        ]

    def test_a_cached_sheet_asks_no_one(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        asked = serve(monkeypatch, tmp_path, {"www.maker.test": "User-agent: *\nDisallow: /"})
        (tmp_path / f"{pdf.sha256(SHEET)}.pdf").write_bytes(SHEET)
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf", pdf.sha256(SHEET)) == SHEET
        assert asked == []

    def test_the_request_for_it_takes_the_sites_turn(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unhurried_fetches: list[float]
    ) -> None:
        serve(monkeypatch, tmp_path, {})
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf") == SHEET
        # The sheet is asked for one pause after the robots.txt, as after any request to its site.
        assert unhurried_fetches == [pdf.SITE_PAUSE]

    def test_a_longer_crawl_delay_is_kept_and_a_shorter_one_is_not(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unhurried_fetches: list[float]
    ) -> None:
        serve(
            monkeypatch,
            tmp_path,
            {
                "slow.test": "User-agent: *\nCrawl-delay: 20",
                "quick.test": "User-agent: *\nCrawl-delay: 1",
                "glacial.test": "User-agent: *\nCrawl-delay: 3600",
            },
        )
        for host in ("slow.test", "quick.test", "glacial.test"):
            assert pdf.fetch_sheet(f"https://{host}/a.pdf") == SHEET
            assert pdf.fetch_sheet(f"https://{host}/b.pdf") == SHEET
        # After each robots.txt its sheet waits the delay it named, and so does the next.
        assert unhurried_fetches == [20.0, 20.0, pdf.SITE_PAUSE, pdf.SITE_PAUSE, 60.0, 60.0]

    def test_a_slow_sites_own_pause_stands_when_it_is_the_longer(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unhurried_fetches: list[float]
    ) -> None:
        serve(monkeypatch, tmp_path, {"eu.elegoo.com": "User-agent: *\nCrawl-delay: 20"})
        assert pdf.fetch_sheet("https://eu.elegoo.com/products/pla", slow=True) == SHEET
        assert unhurried_fetches == [pdf.SLOW_SITES["elegoo.com"]]


class TestTerms:
    def test_a_sheet_on_a_site_whose_terms_refuse_is_not_fetched_nor_its_robots_txt(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, robots_asked: None
    ) -> None:
        asked = serve(monkeypatch, tmp_path, {})
        refuses(monkeypatch, "maker.test")
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf") == REFUSED
        assert asked == []
        assert list(tmp_path.iterdir()) == []
        assert site_terms.report() == []

    def test_a_redirect_to_such_a_site_is_not_followed(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        asked = serve(monkeypatch, tmp_path, {}, {"https://links.test/a": "https://files.test/maker-bucket/a.pdf"})
        refuses(monkeypatch, "files.test", "/maker-bucket/")
        assert pdf.fetch_sheet("https://links.test/a") == (
            f"a redirect to <https://files.test/maker-bucket/a.pdf> not followed: {REFUSED}"
        )
        # Another maker's bucket on the same host is not this entry's.
        assert pdf.fetch_sheet("https://files.test/other-bucket/a.pdf") == SHEET
        assert asked == ["https://links.test/a", "https://files.test/other-bucket/a.pdf"]

    def test_a_site_with_no_entry_is_fetched_and_named_at_the_runs_end(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        serve(monkeypatch, tmp_path, {}, {"https://www.maker.test/a.pdf": "https://cdn.files.test/a.pdf"})
        monkeypatch.setattr(
            site_terms,
            "_entries",
            [Entry("reviewed.test", "/", "https://reviewed.test/terms", "2026-12-30", "allowed", "read")],
        )
        assert pdf.fetch_sheet("https://www.maker.test/a.pdf") == SHEET
        assert pdf.fetch_sheet("https://reviewed.test/a.pdf") == SHEET
        assert site_terms.report() == [
            "terms: fetched from 2 sites with no reviewed terms in site-terms.toml: cdn.files.test, www.maker.test"
        ]
