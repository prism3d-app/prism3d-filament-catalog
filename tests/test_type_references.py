"""The types' references: what several makers' products of a type were measured at (issue #232)."""

import json
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from catalog.collect import collect
from catalog.storage import type_references
from catalog.storage.dolt import Connection, commit, connect, read_committed, rows
from catalog.storage.schema import migrate
from catalog.storage.type_references import FILE, products, references
from tests.test_collect import snapshots, with_sheets

REPO = Path(__file__).resolve().parents[1]
SAYS = "Infill 100%"
MAKERS = ["Aa", "Bb", "Cc", "Dd", "Ee"]


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Connection]:
    held = connect(str(tmp_path / "references.db"))
    migrate(held)
    yield held
    held.close()


def add(db: Connection, filament: str, *results: tuple[str | None, float | None, float | None, float | None]) -> None:
    """A PLA whose sheet gives each result: its direction, value, low and high."""
    db.execute(
        "insert into filaments (id, brand_id, name, type_id) values (?, 'brand', ?, 'pla')", (filament, filament)
    )
    record = json.dumps({"specimen": {"process": "printed", "source_quote": f"Nozzle 210 °C; {SAYS}"}})
    db.execute(
        "insert into sheet_reads values (?, 'sha', ?, ?)", (filament, f"https://example.test/{filament}", record)
    )
    for at, (direction, value, low, high) in enumerate(results):
        db.execute(
            "insert into measurements"
            " (filament_id, position, property, direction, value, unit, source, low, high, made)"
            " values (?, ?, 'tensile_strength', ?, ?, 'MPa', 'maker', ?, ?, 'printed')",
            (filament, at, direction, value, low, high),
        )


def product(filament: str, maker: str, more: str = "", type_id: str = "pla", says: str = SAYS) -> str:
    return f'[[products]]\ntype = "{type_id}"\nmaker = "{maker}"\nfilament = "{filament}"\nsays = "{says}"\n{more}\n'


def listed(tmp_path: Path, *entries: str) -> Path:
    path = tmp_path / FILE
    path.write_text("\n".join(entries), encoding="utf-8")
    return path


def five(db: Connection) -> list[str]:
    """Five makers' products, each with a result along the layers, 41 to 45 MPa."""
    for at, maker in enumerate(MAKERS, start=1):
        add(db, maker, ("XY", 40.0 + at, None, None))
    return [product(maker, maker) for maker in MAKERS]


def test_a_reference_is_the_range_of_five_makers_products_with_each_behind_it(db: Connection, tmp_path: Path) -> None:
    found = references(db, listed(tmp_path, *five(db)))
    assert found.ranges == [("pla", "tensile_strength", "XY", "printed", "MPa", 41, 45, 5)]
    assert found.evidence[0] == (
        "pla", "tensile_strength", "XY", "printed", "Aa", "Aa", 41, 41, "https://example.test/Aa",
    )  # fmt: skip
    assert len(found.evidence) == 5
    assert found.left_out == []


def test_a_makers_second_product_widens_the_range_but_is_no_other_maker(db: Connection, tmp_path: Path) -> None:
    entries = five(db)
    add(db, "second", ("XY", 60, None, None))
    assert references(db, listed(tmp_path, *entries, product("second", "Aa"))).ranges[0][-2:] == (60, 5)
    # With one of the five gone, the second does not make up for it.
    found = references(db, listed(tmp_path, *entries[:4], product("second", "Aa")))
    assert (found.ranges, found.evidence) == ([], [])
    assert found.left_out == ["pla XY: 4 makers, fewer than 5"]


def test_each_direction_is_a_reference_of_its_own(db: Connection, tmp_path: Path) -> None:
    entries = five(db)
    add(db, "both", ("XY", 50, None, None), ("Z", 20, None, None))
    found = references(db, listed(tmp_path, *entries, product("both", "Ff")))
    assert [(row[2], row[-3:]) for row in found.ranges] == [("XY", (41, 50, 6))]
    assert found.left_out == ["pla Z: 1 makers, fewer than 5"]


def test_a_result_given_as_a_range_counts_with_both_ends_and_a_bound_does_not(db: Connection, tmp_path: Path) -> None:
    entries = five(db)
    add(db, "range", ("XY", None, 36, 42))
    add(db, "bound", ("XY", None, 80, None))
    found = references(db, listed(tmp_path, *entries, product("range", "Ff"), product("bound", "Gg")))
    assert found.ranges[0][-3:] == (36, 45, 6)
    assert found.left_out == ["bound has no printed tensile_strength in a direction"]


def test_a_result_with_no_direction_counts_only_where_the_entry_says_which(db: Connection, tmp_path: Path) -> None:
    entries = five(db)
    add(db, "flat", (None, 50, None, None))
    assert references(db, listed(tmp_path, *entries, product("flat", "Ff"))).ranges[0][-1] == 5
    said = product("flat", "Ff", 'direction = "XY"\nwhy = "The test says: printed flat"')
    assert references(db, listed(tmp_path, *entries, said)).ranges[0][-2:] == (50, 6)


@pytest.mark.parametrize(
    "change",
    [
        "update filaments set missing_since = '2026-12-29' where id = 'Aa'",
        "update filaments set type_id = 'matte-pla' where id = 'Aa'",
        "update sheet_reads set record = '{\"specimen\": null}' where filament_id = 'Aa'",
        "update sheet_reads set record = replace(record, '100%', '50%') where filament_id = 'Aa'",
        "update measurements set made = 'annealed' where filament_id = 'Aa'",
        "update measurements set unit = 'psi' where filament_id = 'Aa'",
    ],
)
def test_a_product_no_longer_as_it_was_listed_counts_no_more(db: Connection, tmp_path: Path, change: str) -> None:
    path = listed(tmp_path, *five(db))
    db.execute(change)
    found = references(db, path)
    assert found.ranges == []
    assert found.left_out[0].startswith("Aa ")


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (product("a", "A") * 2, "listed twice"),
        (product("a", "A", "value = 3"), "unknown fields value"),
        (product("a", ""), "nonblank maker"),
        (product("a", "A", 'direction = "XY"'), "nonblank why"),
        (product("a", "A", 'direction = "flat"\nwhy = "So"'), "expected direction XY or Z"),
        ("ranges = 1", "expected"),
    ],
)
def test_an_entry_that_is_not_whole_is_refused(tmp_path: Path, entry: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        products(listed(tmp_path, entry))


def test_a_collect_writes_the_references_and_takes_them_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(type_references, "FEWEST_MAKERS", 1)
    path = str(tmp_path / "catalog.db")
    with_sheets(path)
    with closing(connect(path)) as sheets:
        said = json.dumps({"process": "printed", "source_quote": SAYS})
        sheets.execute("update sheet_reads set record = json_set(record, '$.specimen', json(?))", (said,))
        commit(sheets, "Say how the pieces were printed")
    collect(snapshots(), "2026-12-12", path)
    with read_committed(path) as saved:
        assert rows(saved.db, "select * from type_references") == []
        measured = rows(
            saved.db,
            "select f.id, f.type_id, m.value from measurements m"
            " join filaments f on f.id = m.filament_id"
            " where m.property = 'tensile_strength' and m.made = 'printed' and m.unit = 'MPa' and m.value is not null",
        )[0]
    listed(
        tmp_path,
        product(measured["id"], "Maker", 'direction = "XY"\nwhy = "A test"', measured["type_id"]),
        product("gone", "Other"),
    )
    assert collect(snapshots(), "2026-12-13", path) is not None
    assert "type-references.toml: gone is not a listed pla" in capsys.readouterr().out
    with read_committed(path) as saved:
        assert rows(saved.db, "select type_id, high, makers from type_references") == [
            {"type_id": measured["type_id"], "high": measured["value"], "makers": 1}
        ]
        assert rows(saved.db, "select filament_id, maker from type_reference_evidence") == [
            {"filament_id": measured["id"], "maker": "Maker"}
        ]
    assert collect(snapshots(), "2026-12-14", path) is None
    (tmp_path / FILE).unlink()
    assert collect(snapshots(), "2026-12-15", path) is not None
    with read_committed(path) as saved:
        assert rows(saved.db, "select * from type_references") == []
        assert rows(saved.db, "select * from type_reference_evidence") == []


def test_the_listed_products_are_filaments_of_the_catalog() -> None:
    found = products(REPO / FILE)
    assert found
    with read_committed(str(REPO / "catalog.db")) as saved:
        for each in found:
            assert rows(saved.db, "select 1 from filaments where id = ?", each.filament), each
