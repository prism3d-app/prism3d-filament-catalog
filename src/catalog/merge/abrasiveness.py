"""Whether a color's filament wears the nozzle it is printed through, and on what basis (issue #354).

A source that says so gives the answer. Sources that disagree give none, a maker and a database too.
One source
that lists both a filled and a plain product for one color gives none either: which of them the color is
is not known. For a color no source speaks of, one reviewed rule gives an expected answer, labelled as the rule's:
abrasive when it is filled with wood, carbon fiber, glass, stone, metal or glow powder; not abrasive
when its base plastic is identified and nothing suggests a filler. Otherwise it is unknown, and gets no
answer. No answer is a measurement. The evidence each one needs is in Prism3D's ARCH-0006:
https://github.com/prism3d-app/prism3d-architecture/blob/main/docs/adr/0006-filament-abrasiveness.md
"""

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from catalog.merge.model import AbrasiveStatement
from catalog.sources import MAKER, rank

#: The rule and its version, as each answer it gives names it. A change to what it answers is a new version.
RULE = "abrasiveness/1"

#: The trait by which both open databases say a filament is abrasive. OpenPrintTag's omission of it is
#: unknown, and the Open Filament Database's ``false`` only turns off one the filament passes down.
TRAIT = "abrasive"

#: The fillers that make a filament expected to be abrasive: as a filament type's id says them, when a
#: name does too, and as traits do. Cork, a soft bark, is not counted as wood.
_FILLED_TYPES = frozenset({"cf", "gf", "wood", "glow"})
_FILLED_TRAITS = frozenset(
    {
        "contains_carbon_fiber",
        "contains_glass_fiber",
        "contains_glass",
        "contains_wood",
        "contains_pine",
        "contains_stone",
        "contains_metal",
        "contains_aluminium",
        "contains_brass",
        "contains_bronze",
        "contains_copper",
        "contains_iron",
        "contains_magnetite",
        "contains_silver",
        "contains_steel",
        "glow",
        "glow_in_the_dark",
    }
)

#: What keeps the rule from expecting a filament not to be abrasive. Traits that name what it holds or
#: looks like, or a property an additive gives it:
_held_trait = re.compile(
    r"^(?:contains|imitates)_|abrasi|conductive|esd|emi_shielding|magnetic|glitter|glow|illuminescent|matte"
)
#: words in its type, material, names or composition that suggest a filler,
_filler_word = re.compile(
    r"cf\b|\bcf\d+\b|gf\b|\bgf\d+\b|\bgk\d|\bcs\d|carbon|fib(?:er|re)|glass|basalt|kevlar|aramid|graphene|nanotube"
    r"|metal|bronze|copper|brass|steel|\biron|tungsten|alumin|magnet|wood|cork|bamboo"
    r"|stone|marble|granite|ceramic|mineral|talc|clay|concrete|filled|glow|lumin|phosph",
    re.IGNORECASE,
)
#: or another additive not reviewed yet;
_additive_word = re.compile(r"additive|glitter|spark|galaxy|esd|conduct|matte", re.IGNORECASE)
#: and nylon, which makers often fill without saying so.
_nylon = re.compile(r"\b(?:ppa|pa|paht|copa)\d*\b|nylon", re.IGNORECASE)


@dataclass(frozen=True)
class Described:
    """What the catalog says of a color and its filament, as the rule reads it."""

    #: Its filament type's id, or ``None`` when its material names no base.
    type_id: str | None
    filament: str
    material: str | None = None
    made_of: str | None = None
    color: str | None = None
    traits: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Answer:
    abrasive: bool
    #: ``maker`` or ``database`` for a source's answer, ``rule`` for an expected one.
    basis: str
    #: The source whose answer it is, with the address and words it gave, if any; ``None`` for the rule's.
    source: str | None = None
    #: The rule's id and version; ``None`` for a source's.
    rule: str | None = None
    url: str | None = None
    quote: str | None = None


def filled(traits: Iterable[str]) -> bool:
    """Whether a source's traits say a filament is abrasive, or holds what makes it expected to be."""
    return not ({TRAIT} | _FILLED_TRAITS).isdisjoint(traits)


def names_filler(*names: str | None) -> bool:
    """Whether any of a filament's or a color's names has a word for a filler, such as CF or Wood."""
    return any(name is not None and _filler_word.search(name) for name in names)


def answer(
    statements: Iterable[AbrasiveStatement], described: Described, unclear: Collection[str] = ()
) -> Answer | None:
    """The answer for a color, or ``None`` when it is unknown. Any source's statement beats the rule, and
    of sources that agree the one that wins is named. ``unclear`` are the sources whose entries for it may
    be another product's: what they say counts for nothing, and as its traits may be theirs, the rule
    gives no answer then."""
    said = sorted((s for s in statements if s.source not in unclear), key=lambda statement: rank(statement.source))
    if said:
        first = said[0]
        if any(statement.abrasive != first.abrasive for statement in said):
            return None
        basis = "maker" if first.source == MAKER else "database"
        return Answer(first.abrasive, basis, source=first.source, url=first.url, quote=first.quote)
    abrasive = None if unclear else expected(described)
    return None if abrasive is None else Answer(abrasive, "rule", rule=RULE)


def expected(described: Described) -> bool | None:
    """What the rule expects, or ``None`` when it expects nothing."""
    if _holds_filler(described):
        return True
    return None if described.type_id is None or _in_doubt(described) else False


def _holds_filler(described: Described) -> bool:
    """Whether its traits say it is filled, or its filament's type does. A type is that of most of a
    filament's colors, so it speaks for one only when its names agree."""
    if not _FILLED_TRAITS.isdisjoint(described.traits):
        return True
    typed = not _FILLED_TYPES.isdisjoint((described.type_id or "").split("-"))
    return typed and names_filler(described.filament, described.material, described.color)


def _in_doubt(described: Described) -> bool:
    """Whether anything suggests a filler, an additive not reviewed yet, or nylon."""
    told = (described.type_id, described.material, described.filament, described.made_of, described.color)
    text = "\n".join(part for part in told if part)
    return any(map(_held_trait.search, described.traits)) or any(
        held.search(text) for held in (_filler_word, _additive_word, _nylon)
    )
