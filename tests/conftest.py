"""What every test shares."""

import pytest

from catalog import robots, site_terms
from catalog.datasheets import pdf

#: How a robots.txt is really read, kept before any test replaces it.
_READ = robots._read


@pytest.fixture(autouse=True)
def unhurried_fetches(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """A fetch's pacing starts afresh in each test, on a clock of its own: each wait is noted and
    moves the clock on, rather than being slept."""
    waits: list[float] = []
    now = [0.0]

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(pdf, "_asked", {})
    monkeypatch.setattr(pdf, "_busy", set())
    monkeypatch.setattr(pdf, "clock", lambda: now[0])
    monkeypatch.setattr(pdf, "sleep", sleep)
    return waits


@pytest.fixture(autouse=True)
def unasked_sites(monkeypatch: pytest.MonkeyPatch) -> None:
    """No site has a robots.txt, and none has reviewed terms, unless a test gives them: a test's
    handler is asked only for what the test fetches, and the repository's own site-terms.toml decides
    nothing in it. What a run keeps of either starts afresh in each test."""
    monkeypatch.setattr(robots, "_read", lambda http, site, pace=None: robots.OPEN)
    monkeypatch.setattr(robots, "_known", {})
    monkeypatch.setattr(robots, "_reading", {})
    monkeypatch.setattr(site_terms, "_entries", [])
    monkeypatch.setattr(site_terms, "_unreviewed", set())


@pytest.fixture
def robots_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each site is asked for its robots.txt in this test, as a run asks: its handler serves it."""
    monkeypatch.setattr(robots, "_read", _READ)
