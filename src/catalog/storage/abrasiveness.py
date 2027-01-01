"""The ``color_abrasiveness`` rows, worked out once every color and filament type is written."""

from collections.abc import Mapping

from catalog.jsontext import loads
from catalog.merge.abrasiveness import TRAIT, Described, answer, filled, names_filler
from catalog.merge.model import AbrasiveStatement, Color
from catalog.sources import OFDB, RETIRED, SOURCES
from catalog.storage.dolt import Connection, Row, rows

AbrasivenessRow = tuple[str, int, str, str | None, str | None, str | None, str | None]


def abrasiveness_rows(db: Connection, listed: Mapping[str, Color]) -> list[AbrasivenessRow]:
    """A row for each color with an answer. ``listed`` is each color the sources list now, by id;
    a color kept after its source dropped it keeps what was last said of it, and the rule reads it
    as it was last listed."""
    found: list[AbrasivenessRow] = []
    for row in rows(
        db,
        """select c.id, c.name color, c.traits, c.sources, f.name filament, f.material, f.made_of, f.type_id,
             a.abrasive, a.source, a.url, a.quote
           from colors c join filaments f on f.id = c.filament_id
             left join color_abrasiveness a on a.color_id = c.id
           order by c.id""",
    ):
        id, traits = str(row["id"]), loads(row["traits"] or "[]")
        color = listed.get(id)
        statements, unclear = _last_said(row, traits) if color is None else (color.abrasive, color.abrasive_unclear)
        described = Described(row["type_id"], row["filament"], row["material"], row["made_of"], row["color"], traits)
        if (given := answer(statements, described, unclear)) is not None:
            found.append(
                (id, int(given.abrasive), given.basis, given.source, given.rule, given.url, given.quote)
            )  # fmt: skip
    return found


def _last_said(row: Row, traits: list[str]) -> tuple[list[AbrasiveStatement], set[str]]:
    """What a source said of a color none lists any more: its row's, or, for one kept since before the
    table was, its traits'; and the source that is unclear about it. A source since retired says nothing."""
    if row["source"] in RETIRED:
        return [], set()
    if row["source"] is not None:
        return [AbrasiveStatement(row["source"], bool(row["abrasive"]), row["url"], row["quote"])], set()
    source = loads(row["sources"] or "{}").get("traits")
    return _traits_said(row, traits, source) if source in SOURCES else ([], set())


def _traits_said(row: Row, traits: list[str], source: str) -> tuple[list[AbrasiveStatement], set[str]]:
    """What ``source``'s traits say. OpenPrintTag's are unclear when they say filled and the color's names
    do not: they may be another product's it was matched to (catalog.merge.combine), and the row that
    would tell is not there."""
    said = [AbrasiveStatement(source, True)] if TRAIT in traits else []
    matched = source != OFDB and filled(traits)
    return said, {source} if matched and not names_filler(row["filament"], row["material"], row["color"]) else set()


def check_abrasiveness(db: Connection) -> None:
    """Refuses, at publication, a row that no color or source answers for. The published table's own
    checks refuse one whose basis does not fit its source and rule."""
    adrift = rows(
        db,
        "select color_id from color_abrasiveness where color_id not in (select id from colors)"
        " or source not in (select id from sources) order by color_id",
    )
    if adrift:
        shown = ", ".join(str(row["color_id"]) for row in adrift[:5])
        raise ValueError(f"color_abrasiveness: {len(adrift)} rows name no color or no credited source ({shown})")
