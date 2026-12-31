"""Fetching each open source within its budget."""

import gzip
import io
import json
import tarfile
from collections.abc import Iterator

import httpx
import pytest

from catalog.feeds import download
from catalog.web import client


def tarball(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"openprinttag-database-main/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def test_ofdb_download_returns_the_snapshot_inside_the_gzip() -> None:
    snapshot = {"filaments": [{"id": "acme-pla", "density": 1.24}]}
    data = gzip.compress(json.dumps(snapshot).encode())

    def page(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url == httpx.URL(download.OFDB_URL)
        return httpx.Response(200, content=data)

    assert download.ofdb(client(httpx.MockTransport(page))) == snapshot


def test_the_openprinttag_download_reads_only_the_feed_folders_in_name_order() -> None:
    data = tarball(
        {
            "data/brands/acme.yaml": b"slug: acme\n",
            "data/materials/acme/pla.yaml": b"slug: acme-pla\n",
            "data/materials/acme/abs.yaml": b"slug: acme-abs\n",
            "data/material-packages/acme/pla.yaml": b"material: {slug: acme-pla}\n",
            "data/materials/acme/notes.txt": b"not a material\n",
            "examples/materials/pla.yaml": b"slug: example-pla\n",
        }
    )

    def page(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url == httpx.URL(download.OPENPRINTTAG_URL)
        return httpx.Response(200, content=data)

    assert download.openprinttag(client(httpx.MockTransport(page))) == {
        "brands": [{"slug": "acme"}],
        "materials": [{"slug": "acme-abs"}, {"slug": "acme-pla"}],
        "packages": [{"material": {"slug": "acme-pla"}}],
    }


@pytest.mark.parametrize(
    ("budget", "value", "message"),
    [
        ("MOST_ENTRIES", 2, "more than 2 entries"),
        ("MOST_EXTRACTED", 20, "holds more than"),
        ("MOST_FILE", 15, "is larger than"),
    ],
)
def test_an_openprinttag_tarball_over_budget_is_refused(
    monkeypatch: pytest.MonkeyPatch, budget: str, value: int, message: str
) -> None:
    monkeypatch.setattr(download, budget, value)
    data = tarball({f"data/brands/b{at}.yaml": b"slug: a-long-slug\n" for at in range(3)})
    with pytest.raises(download.TooLarge, match=message):
        download.openprinttag_from_tarball(data)


def test_a_download_over_budget_is_refused() -> None:
    http = client(httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * 100)))
    with http, pytest.raises(download.TooLarge, match="larger than"):
        download._get(http, "https://example.test/all.json.gz", most=10)


def test_a_snapshot_that_unpacks_over_budget_is_refused() -> None:
    packed = gzip.compress(json.dumps({"brands": ["x" * 1000]}).encode())
    assert json.loads(download._gunzip(packed)) == {"brands": ["x" * 1000]}
    with pytest.raises(download.TooLarge, match="unpacks to more than"):
        download._gunzip(packed, most=100)


def test_a_transient_failure_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catalog.feeds.download.time.sleep", lambda _: None)
    answers: Iterator[httpx.Response | Exception] = iter(
        [
            httpx.ReadTimeout("slow"),
            httpx.Response(504),
            httpx.Response(200, content=b"answered"),
        ]
    )

    def page(request: httpx.Request) -> httpx.Response:
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    with client(httpx.MockTransport(page)) as http:
        assert download._get(http, "https://example.test/all.json.gz") == b"answered"


def test_a_failure_that_lasts_is_raised_after_the_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr("catalog.feeds.download.time.sleep", waits.append)
    tries = 0

    def page(request: httpx.Request) -> httpx.Response:
        nonlocal tries
        tries += 1
        raise httpx.ReadTimeout("slow")

    with client(httpx.MockTransport(page)) as http, pytest.raises(httpx.ReadTimeout):
        download._get(http, "https://example.test/all.json.gz")
    assert tries == len(download.RETRY_WAITS) + 1
    assert waits == list(download.RETRY_WAITS)


def test_a_refusal_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("catalog.feeds.download.time.sleep", lambda _: pytest.fail("a 404 was tried again"))
    with pytest.raises(httpx.HTTPStatusError):
        download.ofdb(client(httpx.MockTransport(lambda request: httpx.Response(404))))


class TestRobots:
    """A source's snapshot is not fetched against its host's robots.txt."""

    def serving(self, robots: dict[str, str], hops: dict[str, str] | None = None) -> tuple[httpx.Client, list[str]]:
        asked: list[str] = []

        def page(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            if request.url.path == "/robots.txt":
                given = robots.get(request.url.host)
                return httpx.Response(404) if given is None else httpx.Response(200, text=given)
            if str(request.url) in (hops or {}):
                return httpx.Response(302, headers={"location": (hops or {})[str(request.url)]})
            return httpx.Response(200, content=b"snapshot")

        return client(httpx.MockTransport(page)), asked

    @pytest.mark.usefixtures("robots_asked")
    def test_a_snapshot_it_allows_is_fetched_after_asking_once(self) -> None:
        http, asked = self.serving({"source.test": "User-agent: *\nDisallow: /private/"})
        with http:
            assert download._get(http, "https://source.test/all.json") == b"snapshot"
            assert download._get(http, "https://source.test/more.json") == b"snapshot"
        assert asked == [
            "https://source.test/robots.txt",
            "https://source.test/all.json",
            "https://source.test/more.json",
        ]

    @pytest.mark.usefixtures("robots_asked")
    def test_one_it_disallows_stops_the_run_without_trying_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("time.sleep", lambda _: pytest.fail("a refusal is not tried again"))
        http, asked = self.serving({"source.test": "User-agent: *\nDisallow: /private/"})
        with http, pytest.raises(download.Disallowed, match=r"private/all\.json: robots\.txt disallows it"):
            download._get(http, "https://source.test/private/all.json")
        assert asked == ["https://source.test/robots.txt"]

    @pytest.mark.usefixtures("robots_asked")
    def test_where_a_redirect_leads_is_asked_of_its_own_host(self) -> None:
        hops = {"https://source.test/all.json": "https://files.test/kept/all.json"}
        http, asked = self.serving({"files.test": "User-agent: *\nDisallow: /kept/"}, hops)
        with (
            http,
            pytest.raises(download.Disallowed, match=r"https://files\.test/kept/all\.json: robots\.txt disallows"),
        ):
            download._get(http, "https://source.test/all.json")
        assert asked == [
            "https://source.test/robots.txt",
            "https://source.test/all.json",
            "https://files.test/robots.txt",
        ]

    def test_a_redirect_is_followed_or_is_the_answer_when_none_is_to_be(self) -> None:
        hops = {"https://source.test/all.json": "/moved/all.json"}
        http, asked = self.serving({}, hops)
        with http:
            assert download._get(http, "https://source.test/all.json") == b"snapshot"
            assert asked == ["https://source.test/all.json", "https://source.test/moved/all.json"]
            with pytest.raises(httpx.HTTPStatusError, match="302"):
                download._get(http, "https://source.test/all.json", redirects=False)

    def test_redirects_without_end_are_given_up(self) -> None:
        asked: list[str] = []

        def page(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            return httpx.Response(302, headers={"location": f"/again/{len(asked)}"})

        with client(httpx.MockTransport(page)) as http, pytest.raises(httpx.TooManyRedirects):
            download._get(http, "https://source.test/all.json")
        assert len(asked) == download.MOST_REDIRECTS + 1
