"""Which sites catalog-terms lists, and in what order."""

from catalog.site_terms import Entry
from catalog.terms import Site, lines, sites

REFUSED = Entry("files.test", "/maker-bucket/", "https://maker.test/terms", "2026-12-30", "refused", "read", "x")
ALLOWED = Entry("reviewed.test", "/", "https://reviewed.test/terms", "2026-11-02", "allowed", "read")

URLS = [
    "https://www.small.test/a.pdf",
    "https://big.test/a.pdf",
    "https://big.test/b.pdf",
    "https://big.test/b.pdf",
    "https://cdn.reviewed.test/a.pdf",
    "https://files.test/maker-bucket/a.pdf",
    "https://files.test/maker-bucket/b.pdf",
    "https://files.test/other-bucket/a.pdf",
    "not an address",
]


def test_the_unreviewed_come_first_the_one_with_the_most_sheets_before_the_rest() -> None:
    assert sites(URLS, [REFUSED, ALLOWED]) == [
        Site("big.test", 2, "https://big.test/a.pdf", None),
        Site("files.test", 1, "https://files.test/other-bucket/a.pdf", None),
        Site("www.small.test", 1, "https://www.small.test/a.pdf", None),
        Site("files.test/maker-bucket", 2, "https://files.test/maker-bucket/a.pdf", REFUSED),
        Site("reviewed.test", 1, "https://cdn.reviewed.test/a.pdf", ALLOWED),
    ]


def test_the_reviewed_are_said_only_when_asked_for() -> None:
    found = sites(URLS, [REFUSED, ALLOWED])
    unreviewed = [
        "unreviewed: big.test: 2 sheets, as <https://big.test/a.pdf>",
        "unreviewed: files.test: 1 sheets, as <https://files.test/other-bucket/a.pdf>",
        "unreviewed: www.small.test: 1 sheets, as <https://www.small.test/a.pdf>",
    ]
    count = "3 of 5 sites have no reviewed terms in site-terms.toml"
    assert lines(found) == [*unreviewed, count]
    assert lines(found, everything=True) == [
        *unreviewed,
        "refused: files.test/maker-bucket: 2 sheets; reviewed 2026-12-30",
        "allowed: reviewed.test: 1 sheets; reviewed 2026-11-02",
        count,
    ]
    assert lines([]) == ["0 of 0 sites have no reviewed terms in site-terms.toml"]
