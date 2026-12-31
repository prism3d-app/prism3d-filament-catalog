"""Lists the sites the catalog's sheets are on whose terms of use no one has reviewed.

    catalog-terms [--all]

Every sheet and store page catalog.db has checked or read is looked up in site-terms.toml
(catalog.site_terms). Each host no entry covers is listed with how many sheets are on it and one of
them, the host with the most first, for a person to read its terms and add an entry; ``--all`` lists
the reviewed sites too, each with its verdict and the day it was reviewed. Nothing is fetched. A
host a sheet's address only redirects to is not known here: the run that follows the redirect names
it at its end. Exits 1 when a site is unreviewed, so a workflow can tell.
"""

from catalog.storage.dolt import read_committed, sheet_checks  # isort: skip  (loads DoltLite first)

import argparse
import sys
from dataclasses import dataclass

from catalog import site_terms


@dataclass(frozen=True)
class Site:
    """One host, or one entry's part of it: how many sheets are there, one of them, and the entry
    that covers them, ``None`` when no one has reviewed its terms."""

    where: str
    sheets: int
    example: str
    entry: site_terms.Entry | None


def sites(urls: list[str], entries: list[site_terms.Entry]) -> list[Site]:
    """The sites ``urls`` are on: the unreviewed first, and of those the one with the most sheets first.
    Sheets an entry covers are counted under it, the others under their host."""
    found: dict[str, tuple[list[str], site_terms.Entry | None]] = {}
    for url in sorted(set(urls)):
        place = site_terms.place(url)
        if place is None:
            continue
        entry = site_terms.covering(url, entries)
        where = place[0] if entry is None else entry.host + entry.path.rstrip("/")
        found.setdefault(where, ([], entry))[0].append(url)
    listed = [Site(where, len(on), on[0], entry) for where, (on, entry) in found.items()]
    return sorted(listed, key=lambda site: (site.entry is not None, -site.sheets, site.where))


def lines(found: list[Site], everything: bool = False) -> list[str]:
    """What is said of ``found``: each unreviewed site, and with ``everything`` each reviewed one."""
    said = [f"unreviewed: {site.where}: {site.sheets} sheets, as <{site.example}>" for site in found if not site.entry]
    if everything:
        said += [
            f"{site.entry.verdict}: {site.where}: {site.sheets} sheets; reviewed {site.entry.reviewed}"
            for site in found
            if site.entry
        ]
    unreviewed = sum(site.entry is None for site in found)
    return [*said, f"{unreviewed} of {len(found)} sites have no reviewed terms in {site_terms.PATH}"]


def catalog_sites(path: str | None = None) -> list[Site]:
    """The sites of every sheet the catalog at ``path`` has checked or read."""
    with read_committed(*([path] if path else [])) as committed:
        urls = [url for _, url in sheet_checks(committed.db)]
    return sites(urls, site_terms.reviewed())


def main() -> None:
    parser = argparse.ArgumentParser(prog="catalog-terms", description=__doc__.split("\n\n")[0])
    parser.add_argument("--all", action="store_true", help="list the reviewed sites too, with their verdicts")
    args = parser.parse_args()
    found = catalog_sites()
    for line in lines(found, args.all):
        print(line)
    sys.exit(any(site.entry is None for site in found))


if __name__ == "__main__":
    main()
