"""The color_abrasiveness rows: worked out, kept for a color no source lists any more, and published."""

import gzip
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from catalog.collect import Snapshots, collect
from catalog.export.artifact import SCHEMA
from catalog.merge.abrasiveness import RULE
from catalog.merge.filament_types import placement
from catalog.merge.model import AbrasiveStatement, Color
from catalog.publish import publish
from catalog.sources import MAKER, OFDB, OPENPRINTTAG
from catalog.storage import plain
from catalog.storage.abrasiveness import abrasiveness_rows, check_abrasiveness
from catalog.storage.dolt import Connection, commit, connect, open_catalog, read_committed, rows
from tests.helpers import fixture

#: What the sources say of the fixture's colors, which its rows are worked out from.
SAID = {
    "says-abrasive": [AbrasiveStatement(OFDB, True)],
    "says-not-abrasive": [
        AbrasiveStatement(MAKER, False, "https://example.com/galaxy.pdf", "Not abrasive to the nozzle")
    ],
    "unknown-disagree": [AbrasiveStatement(OFDB, True), AbrasiveStatement(MAKER, False)],
}
UNCLEAR = {"unknown-which-product": {OPENPRINTTAG}}


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Connection]:
    catalog = open_catalog(str(tmp_path / "working.db"))
    yield catalog
    catalog.close()


def test_the_fixture_prism3d_reads_is_what_the_catalog_works_out_and_fits_the_published_tables(db: Connection) -> None:
    sql = fixture("color-abrasiveness.sql")
    with closing(sqlite3.connect(":memory:")) as published:
        published.executescript("\n".join(SCHEMA) + sql)
        wanted = published.execute("select * from color_abrasiveness order by color_id").fetchall()
        types = published.execute("select id, name, base, trait from types").fetchall()
        # Prism3D refuses a catalog that names a type, or aliases a color, it does not hold.
        lacking = published.execute(
            "select type_id from filaments where type_id not in (select id from types)"
            " union select color_id from color_aliases where color_id not in (select id from colors)"
        ).fetchall()
    assert set(types) <= {(type.id, type.name, type.base, type.trait) for type in placement().types()}
    assert lacking == []
    db.executescript(sql)
    listed = {
        id: Color(id, OFDB, "", abrasive=SAID.get(id, []), abrasive_unclear=UNCLEAR.get(id, set()))
        for id in (str(row["id"]) for row in rows(db, "select id from colors"))
    }
    assert abrasiveness_rows(db, listed) == wanted
    assert {id for id in listed if id.startswith("unknown")}.isdisjoint(row[0] for row in wanted)
    check_abrasiveness(db)


def kept(db: Connection, id: str, name: str, traits: str, sources: str) -> None:
    db.execute(
        "insert into colors (id, filament_id, name, traits, sources, missing_since) values (?, 'f', ?, ?, ?, 'x')",
        (id, name, traits, sources),
    )


def test_a_color_no_source_lists_any_more_keeps_what_was_last_said_of_it(db: Connection) -> None:
    db.execute("insert into filaments (id, brand_id, name, material, type_id) values ('f', 'b', 'PLA', 'PLA', 'pla')")
    tag, tagged = '{"traits":"openprinttag"}', '["abrasive"]'
    kept(db, "row", "Red", "[]", "{}")
    kept(db, "retired", "Red", "[]", "{}")
    kept(db, "ruled", "Red", "[]", "{}")
    kept(db, "ofdb", "Red", tagged, '{"traits":"ofdb"}')
    kept(db, "named", "CF Black", tagged, tag)
    # It may be the tag of a filled product it was matched to, which nothing tells now.
    kept(db, "doubtful", "Black", tagged, tag)
    kept(db, "unsourced", "Black", tagged, "{}")
    db.executemany(
        "insert into color_abrasiveness (color_id, abrasive, basis, source, rule, quote) values (?, ?, ?, ?, ?, ?)",
        [
            ("row", 0, "maker", MAKER, None, "Abrasive: no"),
            ("retired", 1, "database", "filamentcolors", None, None),
            ("ruled", 1, "rule", None, "abrasiveness/0", None),
        ],
    )
    assert abrasiveness_rows(db, {}) == [
        ("named", 1, "database", OPENPRINTTAG, None, None, None),
        ("ofdb", 1, "database", OFDB, None, None, None),
        ("retired", 0, "rule", None, RULE, None, None),
        ("row", 0, "maker", MAKER, None, None, "Abrasive: no"),
        ("ruled", 0, "rule", None, RULE, None, None),
    ]


def snapshot(*variants: dict[str, Any]) -> Snapshots:
    return Snapshots.of(
        {
            "brands": [{"id": "acme", "name": "Acme"}],
            "filaments": [{"id": "pla", "brand_id": "acme", "name": "PLA", "material": "PLA"}],
            "variants": [{"filament_id": "pla", **variant} for variant in variants],
        }
    )


WEARS = {"id": "wears", "name": "Armor", "traits": {"abrasive": True}}
#: The published table's own checks refuse a row in the process that writes the plain copy.
PLAIN_COPY = "catalog.storage.plain"
OFF = {"id": "off", "name": "Red", "traits": {"abrasive": False}}


def test_a_collect_writes_the_rows_and_a_release_carries_them(tmp_path: Path) -> None:
    path, out = str(tmp_path / "catalog.db"), tmp_path / "out"
    collect(snapshot(WEARS, OFF), "2027-01-01", path)
    # Dropped by its source, the color keeps its answer.
    collect(snapshot(OFF), "2027-01-02", path)
    assert collect(snapshot(OFF), "2027-01-03", path) is None
    publish(str(out), "1", path)
    sqlite = tmp_path / "catalog.sqlite"
    sqlite.write_bytes(gzip.decompress((out / "catalog.sqlite.gz").read_bytes()))
    assert plain.read(str(sqlite), "select * from color_abrasiveness order by color_id") == [
        ["off", 0, "rule", None, RULE, None, None],
        ["wears", 1, "database", OFDB, None, None, None],
    ]


@pytest.mark.parametrize(
    ("values", "message"),
    [
        (("gone", 1, "database", OFDB, None), "no color or no credited source"),
        (("off", 1, "database", "stranger", None), "no color or no credited source"),
        (("off", 1, "rule", OFDB, RULE), PLAIN_COPY),
        (("off", 1, "database", None, None), PLAIN_COPY),
        (("off", 2, "database", OFDB, None), PLAIN_COPY),
        (("off", 1, "guess", OFDB, None), PLAIN_COPY),
    ],
)
def test_a_release_refuses_a_row_that_does_not_hold_together(
    tmp_path: Path, values: tuple[object, ...], message: str
) -> None:
    path = str(tmp_path / "catalog.db")
    collect(snapshot(OFF), "2027-01-01", path)
    with closing(connect(path)) as db:
        db.execute("delete from color_abrasiveness")
        db.execute("insert into color_abrasiveness values (?, ?, ?, ?, ?, null, null)", values)
        commit(db, "Broken")
    with read_committed(path) as saved:
        assert len(rows(saved.db, "select * from color_abrasiveness")) == 1
    with pytest.raises(Exception, match=message):
        publish(str(tmp_path / "out"), "1", path)
