"""The scripts that send values upstream fetch nothing from a site whose terms refuse it (site-terms.toml)."""

import datetime
import email.message
import io
import urllib.error
import urllib.request
import urllib.response
from pathlib import Path

import pytest

from catalog import site_terms
from catalog.web import USER_AGENT
from tests.test_resolution_skills import script

terms = script("contribute-upstream/scripts/terms.py")

REFUSED = "https://store.anycubic.com/sheet.pdf"
OTHER = "https://example.com/sheet.pdf"
AGREED = "https://novtau.com/downloads/novtau-abs-cf-tds-v1.pdf"


class Web(urllib.request.HTTPSHandler):
    """Answers in place of the network, and keeps what was asked for."""

    def __init__(self, leads_to: str | None = None) -> None:
        super().__init__()
        self.leads_to = leads_to
        self.asked: list[str] = []
        self.agents: list[str | None] = []

    def https_open(self, request: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        self.asked.append(request.full_url)
        self.agents.append(request.get_header("User-agent"))
        headers = email.message.Message()
        if self.leads_to:
            headers["Location"] = self.leads_to
        answer = urllib.response.addinfourl(
            io.BytesIO(b"sheet"), headers, request.full_url, 302 if self.leads_to else 200
        )
        answer.msg = ""  # type: ignore[attr-defined]
        return answer


@pytest.fixture(autouse=True)
def _opener(monkeypatch: pytest.MonkeyPatch) -> None:
    """Puts back the process's own opener."""
    monkeypatch.setattr(urllib.request, "_opener", None)


def _on(web: Web, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    build = urllib.request.build_opener
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: build(web, *handlers))
    monkeypatch.chdir(tmp_path)  # as in the database's checkout, which has no site-terms.toml
    terms.honor()


def test_a_refused_site_is_not_asked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    web = Web()
    _on(web, monkeypatch, tmp_path)
    with pytest.raises(urllib.error.URLError, match="terms refuse automated reading"):
        urllib.request.urlopen(REFUSED)
    assert web.asked == []


def test_a_redirect_to_a_refused_site_is_not_followed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    web = Web(leads_to=REFUSED)
    _on(web, monkeypatch, tmp_path)
    with pytest.raises(urllib.error.URLError, match="terms refuse automated reading"):
        urllib.request.urlopen(OTHER)
    assert web.asked == [OTHER]


def test_another_site_is_asked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    web = Web()
    _on(web, monkeypatch, tmp_path)
    assert urllib.request.urlopen(OTHER).read() == b"sheet"


def test_no_reviewed_terms_is_no_leave_to_fetch(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no reviewed terms"):
        terms.honor(tmp_path / site_terms.PATH)


def test_the_sheets_are_fetched_only_once_the_terms_are_honored() -> None:
    text = Path(".agents/skills/contribute-upstream/scripts/prepare.py").read_text(encoding="utf-8")
    assert 0 < text.index("        honor()") < text.index("urlopen(")


def test_a_site_with_permission_is_asked_by_our_name_and_with_pauses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    web = Web()
    waited: list[float] = []
    _on(web, monkeypatch, tmp_path)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    monkeypatch.setattr(terms.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(terms.time, "sleep", waited.append)
    for url in (AGREED, OTHER, AGREED, OTHER):
        urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "the database's"}))
    ours = terms.AGENT["User-Agent"]
    assert web.agents == [ours, "the database's", ours, "the database's"]
    assert waited == [terms.PAUSE]


@pytest.mark.parametrize(
    ("event", "day", "read"), [("schedule", 7, 1), ("schedule", 8, 0), ("workflow_dispatch", 8, 1)]
)
def test_a_scheduled_run_asks_a_site_with_permission_in_one_week_a_month(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, event: str, day: int, read: int
) -> None:
    web = Web()
    _on(web, monkeypatch, tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setattr(terms, "today", lambda: datetime.date(2027, 1, day))
    if read:
        urllib.request.urlopen(AGREED)
    else:
        with pytest.raises(urllib.error.URLError, match="about one visit a month"):
            urllib.request.urlopen(AGREED)
    assert len(web.asked) == read


def test_our_name_is_collects() -> None:
    assert terms.AGENT["User-Agent"] == USER_AGENT
