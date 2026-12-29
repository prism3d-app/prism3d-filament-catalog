"""What several makers' plain products of a type were measured at (issue #232), such as printed PLA's
tensile strength along the layers: a range for a filament of the type that has no such result itself.

It is an observed range, never a default or a limit: the makers printed their test pieces at settings
of their own. The products are listed by hand in type-references.toml, since a type also holds products
a plain one is not like, as PLA's holds wood-filled and matte ones. The numbers are the catalog's own
measurements of them, so a sheet read better, or a new one, corrects the range.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from catalog.jsontext import loads
from catalog.storage.dolt import Connection, Row, rows
from catalog.storage.reviewed import entries, text

FILE = "type-references.toml"
#: The fewest independent makers a reference is given for.
FEWEST_MAKERS = 5
#: What a reference is of. Another result needs its own reading of each sheet first.
PROPERTY, UNIT, MADE = "tensile_strength", "MPa", "printed"
DIRECTIONS = ("XY", "Z")
_FIELDS = {"type", "maker", "filament", "says", "direction", "why"}


@dataclass(frozen=True)
class Product:
    type_id: str
    #: Who made and tested it, which is not always its brand: one maker's brands count once.
    maker: str
    filament: str
    #: Words of the sheet on how the pieces were printed, as its record has them.
    says: str
    #: The direction of the results whose row names none, where the sheet gives it for the whole test.
    direction: str | None


@dataclass
class References:
    #: The rows of ``type_references`` and of ``type_reference_evidence``.
    ranges: list[tuple[object, ...]] = field(default_factory=list)
    evidence: list[tuple[object, ...]] = field(default_factory=list)
    #: Each product listed that counts for no reference, and why.
    left_out: list[str] = field(default_factory=list)


def products(path: Path) -> list[Product]:
    """The products listed by hand. Refuses an entry that is not whole, or a filament listed twice."""
    found: list[Product] = []
    for at, entry in enumerate(entries(path, "products"), start=1):
        context = f"{path} product #{at}"
        if unknown := entry.keys() - _FIELDS:
            raise ValueError(f"{context}: unknown fields {', '.join(sorted(unknown))}")
        direction = text(entry, "direction", context) if "direction" in entry else None
        if direction is not None:
            text(entry, "why", context)
            if direction not in DIRECTIONS:
                raise ValueError(f"{context}: expected direction {' or '.join(DIRECTIONS)}")
        type_id, maker, filament, says = (text(entry, key, context) for key in ("type", "maker", "filament", "says"))
        if any(filament == each.filament for each in found):
            raise ValueError(f"{context}: {filament} is listed twice")
        found.append(Product(type_id, maker, filament, says, direction))
    return found


def references(db: Connection, path: Path) -> References:
    """Each type's range in each direction that enough makers' products have a result for, from the
    measurements the catalog holds now, and the products behind it."""
    done = References()
    behind: defaultdict[tuple[str, str], list[tuple[Product, float, float, str]]] = defaultdict(list)
    for product in products(path):
        url = _sheet(db, product)
        measured = _measured(db, product) if url is not None else {}
        if url is None:
            done.left_out.append(
                f"{product.filament} is not a listed {product.type_id} whose sheet says {product.says!r}"
            )
        elif not measured:
            done.left_out.append(f"{product.filament} has no {MADE} {PROPERTY} in a direction")
        else:
            for direction, (low, high) in measured.items():
                behind[product.type_id, direction].append((product, low, high, url))
    for (type_id, direction), found in sorted(behind.items()):
        makers = len({product.maker for product, *_ in found})
        if makers < FEWEST_MAKERS:
            done.left_out.append(f"{type_id} {direction}: {makers} makers, fewer than {FEWEST_MAKERS}")
            continue
        of = (type_id, PROPERTY, direction, MADE)
        ends = min(low for _, low, _, _ in found), max(high for _, _, high, _ in found)
        done.ranges.append((*of, UNIT, *ends, makers))
        done.evidence += [(*of, product.filament, product.maker, low, high, url) for product, low, high, url in found]
    return done


def _sheet(db: Connection, product: Product) -> str | None:
    """The address of the sheet that says what the product was listed for, while a source lists the
    filament and it is of the type; ``None`` otherwise, as when the maker's new sheet says it no more."""
    found = rows(
        db,
        "select r.url, r.record from sheet_reads r join filaments f on f.id = r.filament_id"
        " where f.id = ? and f.type_id = ? and f.missing_since is null",
        product.filament,
        product.type_id,
    )
    return next((str(row["url"]) for row in found if product.says in _specimen(row)), None)


def _specimen(row: Row) -> str:
    specimen = loads(row["record"]).get("specimen")
    return str(specimen["source_quote"]) if specimen else ""


def _measured(db: Connection, product: Product) -> dict[str, tuple[float, float]]:
    """The ends of the product's results in each direction. A bound, "> 30", has one end and is not one."""
    ends: defaultdict[str, list[float]] = defaultdict(list)
    for row in rows(
        db,
        "select direction, value, low, high from measurements"
        " where filament_id = ? and property = ? and unit = ? and made = ?",
        product.filament,
        PROPERTY,
        UNIT,
        MADE,
    ):
        direction = row["direction"] or product.direction
        low, high = (row["low"], row["high"]) if row["value"] is None else (row["value"], row["value"])
        if direction in DIRECTIONS and low is not None and high is not None:
            ends[str(direction)] += [float(low), float(high)]
    return {direction: (min(each), max(each)) for direction, each in ends.items()}
