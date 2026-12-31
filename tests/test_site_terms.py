"""site-terms.toml: what a person found each site's terms to say, which addresses an entry covers, and
what a run does with a site that refuses and one no one has reviewed."""

from pathlib import Path

import pytest

from catalog import site_terms
from catalog.site_terms import ALLOWED, PERMISSION, REFUSED, Entry, covering, load

REPOSITORY = Path(__file__).parent.parent
TERMS = "https://maker.test/terms"


def entry(host: str, verdict: str = REFUSED, path: str = "/") -> Entry:
    return Entry(host, path, TERMS, "2026-12-30", verdict, "read", '"no scraping"' if verdict == REFUSED else None)


def written(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "site-terms.toml"
    path.write_text(text, encoding="utf-8")
    return path


def site(**given: str) -> str:
    fields = {"host": "maker.test", "terms": TERMS, "reviewed": "2026-12-30", "verdict": "allowed", "note": "read"}
    fields |= given
    return "[[site]]\n" + "".join(f"{key} = '{value}'\n" for key, value in fields.items() if value)


class TestTheFile:
    def test_each_verdict_is_read_with_what_it_must_say(self, tmp_path: Path) -> None:
        text = (
            site()
            + site(host="shop.test", verdict="permission", recorded="issue 12")
            + site(host="files.test", path="/bucket/", verdict="refused", clause='4.2: "no robots"')
        )
        assert load(written(tmp_path, text)) == [
            Entry("maker.test", "/", TERMS, "2026-12-30", ALLOWED, "read"),
            Entry("shop.test", "/", TERMS, "2026-12-30", PERMISSION, "read", recorded="issue 12"),
            Entry("files.test", "/bucket/", TERMS, "2026-12-30", REFUSED, "read", clause='4.2: "no robots"'),
        ]

    def test_no_file_is_no_entries(self, tmp_path: Path) -> None:
        assert load(tmp_path / "site-terms.toml") == []

    @pytest.mark.parametrize(
        ("text", "error"),
        [
            ("[[site]\n", "site-terms.toml: "),
            ("[[page]]\n", "expected [[site]] entries"),
            ("site = 'maker.test'\n", "expected [[site]] entries"),
            (site(host=""), "site 1: expected host"),
            (site(note=""), "site 1: expected note"),
            (site(terms=""), "site 1: expected terms"),
            (site() + site(host="b.test", reviewed=""), "site 2: expected reviewed"),
            (site(verdict=""), "site 1: expected verdict"),
            (site(colour="red"), "site 1: unknown colour"),
            (site(note=" padded "), "site 1: expected nonblank note"),
            ("[[site]]\nhost = 7\n", "site 1: expected nonblank host"),
            (site(host="https://maker.test"), "expected host as a bare name"),
            (site(host="Maker.test"), "expected host as a bare name"),
            (site(host="maker.test/files"), "expected host as a bare name"),
            (site(host="."), "expected host as a bare name"),
            (site(path="bucket/"), 'expected path to begin with "/"'),
            (site(terms="http://maker.test/terms"), "expected terms as an https:// address"),
            (site(reviewed="last week"), "expected reviewed as a date"),
            (site(verdict="fine"), "expected verdict as one of allowed, permission, unconsidered, refused"),
            (site(verdict="refused"), "expected clause for unconsidered and refused"),
            (site(verdict="unconsidered"), "expected clause for unconsidered and refused"),
            (site(clause="4.2"), "expected clause for unconsidered and refused, and only then"),
            (site(verdict="permission"), "expected recorded for permission"),
            (site(recorded="issue 12"), "expected recorded for permission, and only then"),
            (site() + site(), "more than one entry for maker.test/"),
        ],
    )
    def test_an_entry_that_does_not_say_what_it_must_is_refused(self, tmp_path: Path, text: str, error: str) -> None:
        with pytest.raises(ValueError, match=r"site-terms\.toml") as refused:
            load(written(tmp_path, text))
        assert error in str(refused.value)

    def test_the_repositorys_own_file_is_well_formed_and_every_refusal_quotes_its_clause(self) -> None:
        entries = load(REPOSITORY / "site-terms.toml")
        assert entries
        assert all(each.clause and '"' in each.clause for each in entries if each.verdict == REFUSED)
        refused = [
            url for url in REFUSING if (found := covering(url, entries)) is not None and found.verdict == REFUSED
        ]
        assert refused == REFUSING


#: A sheet at each place the Open Filament Database links those of a maker whose terms refuse.
REFUSING = [
    "https://www.prusa3d.com/file/3464616/prusament-petg-technical-data-sheet.pdf",
    "https://prusament.com/wp-content/uploads/2023/07/PETG_V0_ENG.pdf",
    "https://storage.googleapis.com/prusa3d-content-prod-14e8-wordpress-prusament-prod/2024/05/bc8551ef-tds.pdf",
    "https://s3.us-west-2.amazonaws.com/snapmaker.com/download/manual/Snapmaker+ABS+Technical+Data+Sheet+V1.0.2.pdf",
    "https://cdn.shopify.com/s/files/1/0245/5519/2380/files/ANYCUBIC_TDS_ASA_V3.0.pdf?v=1758535865",
    "https://cdn.shopify.com/s/files/1/0685/7578/9245/files/ANYCUBIC_TDS_ABS_V3.0.pdf?v=1757562279",
    "https://cdn.shopify.com/s/files/1/0698/1235/5357/files/ANYCUBIC_TDS_PETG_V3.0.pdf?v=1757584046",
    "https://media.sunlu.com/prod/20260326/9ecc53a5-f50a-4687-97fc-fab43b1db35b.pdf?filename=TDS",
    "https://novtau.com/downloads/novtau-abs-cf-tds-v1.pdf",
    "https://amolen.com/products/pla-wood",
    "https://cdn.shopify.com/s/files/1/0685/9168/1815/files/SIDDAMENT_PLA_Datasheet_a648ea82-cfd4-4a84-b071-e15356a46dbf.pdf?v=1777571417",
]


class TestWhatAnEntryCovers:
    def test_its_host_and_every_host_under_it_but_no_other(self) -> None:
        entries = [entry("maker.test")]
        assert covering("https://maker.test/a.pdf", entries) == entries[0]
        assert covering("https://WWW.Maker.test./a.pdf", entries) == entries[0]
        assert covering("https://files.eu.maker.test:8443/a.pdf", entries) == entries[0]
        assert covering("https://notmaker.test/a.pdf", entries) is None
        assert covering("https://maker.test.evil.test/a.pdf", entries) is None

    def test_with_a_path_only_the_addresses_that_begin_with_it(self) -> None:
        entries = [entry("files.test", path="/maker-bucket/")]
        assert covering("https://files.test/maker-bucket/2026/a.pdf", entries) == entries[0]
        assert covering("https://files.test/other-bucket/a.pdf", entries) is None
        assert covering("https://files.test/maker-bucket", entries) is None
        assert covering("https://files.test", entries) is None

    def test_the_longest_host_decides_and_then_the_longest_path(self) -> None:
        site, shop, sheets = (
            entry("maker.test"),
            entry("shop.maker.test", ALLOWED),
            entry("maker.test", ALLOWED, "/tds/"),
        )
        entries = [site, shop, sheets]
        assert covering("https://shop.maker.test/tds/a.pdf", entries) == shop
        assert covering("https://www.maker.test/tds/a.pdf", entries) == sheets
        assert covering("https://www.maker.test/cart", entries) == site

    def test_what_names_no_host_is_covered_by_nothing(self) -> None:
        assert covering("not an address", [entry("maker.test")]) is None
        assert covering("https://[bad/a.pdf", [entry("maker.test")]) is None


class TestARun:
    def test_only_a_refused_site_is_not_fetched(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            site_terms, "_entries", [entry("no.test"), entry("yes.test", ALLOWED), entry("asked.test", PERMISSION)]
        )
        assert site_terms.refusal("https://www.no.test/a.pdf") == (
            "its site's terms refuse automated reading (site-terms.toml)"
        )
        assert site_terms.refusal("https://yes.test/a.pdf") is None
        assert site_terms.refusal("https://asked.test/a.pdf") is None
        assert site_terms.refusal("https://unreviewed.test/a.pdf") is None

    def test_the_hosts_fetched_from_with_no_entry_are_listed_once_each(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            site_terms, "_entries", [entry("yes.test", ALLOWED), entry("files.test", ALLOWED, "/ours/")]
        )
        assert site_terms.report() == []
        for url in (
            "https://www.maker.test/a.pdf",
            "https://www.maker.test/b.pdf",
            "https://yes.test/a.pdf",
            "https://files.test/ours/a.pdf",
            "https://files.test/theirs/a.pdf",
            "https://cdn.another.test/a.pdf",
            "not an address",
        ):
            site_terms.fetched(url)
        assert site_terms.unreviewed() == ["cdn.another.test", "files.test", "www.maker.test"]
        assert site_terms.report() == [
            "terms: fetched from 3 sites with no reviewed terms in site-terms.toml: "
            "cdn.another.test, files.test, www.maker.test"
        ]

    def test_the_file_is_read_once_from_the_working_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(site_terms, "_entries", None)
        written(tmp_path, site(verdict="refused", clause='"no robots"'))
        assert site_terms.refusal("https://maker.test/a.pdf") is not None
        written(tmp_path, "")
        assert site_terms.refusal("https://maker.test/a.pdf") is not None

    def test_a_site_whose_clause_its_maker_did_not_write_is_still_fetched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(site_terms, "_entries", None)
        monkeypatch.setattr(site_terms, "_unreviewed", set())
        written(tmp_path, site(verdict="unconsidered", clause='12(i): "spider, crawl, or scrape"'))
        assert site_terms.refusal("https://www.maker.test/a.pdf") is None
        site_terms.fetched("https://www.maker.test/a.pdf")
        assert site_terms.unreviewed() == []
