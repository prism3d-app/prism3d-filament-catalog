"""Whether a color is abrasive: what sources say, and what the rule expects where none speaks."""

import pytest

from catalog.merge.abrasiveness import RULE, Answer, Described, answer, expected
from catalog.merge.combine import merge
from catalog.merge.model import AbrasiveStatement, Brand, Color, Filament
from catalog.merge.offers import Facts, Offer, Shade
from catalog.sources import MAKER, OFDB, OPENPRINTTAG

PLAIN = Described("pla", "Basic PLA", "PLA", color="Red")
WEARS = AbrasiveStatement(OFDB, True)


def test_any_sources_word_beats_the_rule_and_names_its_basis() -> None:
    assert answer([], PLAIN) == Answer(False, "rule", rule=RULE)
    assert answer([WEARS], PLAIN) == Answer(True, "database", source=OFDB)
    sheet = AbrasiveStatement(MAKER, False, "https://example.com/a.pdf", "Abrasive: no")
    filled = Described("pla-cf", "PLA-CF")
    assert answer([sheet], filled) == Answer(False, "maker", MAKER, None, "https://example.com/a.pdf", "Abrasive: no")


def test_sources_that_agree_name_the_one_that_wins_and_those_that_disagree_give_no_answer() -> None:
    tag = AbrasiveStatement(OPENPRINTTAG, True)
    assert answer([tag, WEARS], PLAIN) == Answer(True, "database", source=OFDB)
    assert answer([tag, AbrasiveStatement(MAKER, False)], PLAIN) is None


def test_a_source_whose_entries_may_be_another_products_says_nothing_and_neither_does_the_rule() -> None:
    tag = AbrasiveStatement(OPENPRINTTAG, True)
    assert answer([tag], PLAIN, {OPENPRINTTAG}) is None
    assert answer([tag, WEARS], PLAIN, {OPENPRINTTAG}) == Answer(True, "database", source=OFDB)


@pytest.mark.parametrize(
    ("described", "abrasive"),
    [
        (Described("petg-cf", "PETG-CF"), True),
        (Described("pla-wood", "PLA Wood"), True),
        (Described("pla", "PLA", traits=["silk", "contains_glass"]), True),
        (Described("pla", "PLA", traits=["glow_in_the_dark"]), True),
        # Its type is that of the filament's other colors, and nothing of its own says fiber.
        (Described("pla-cf", "PLA", "PLA", color="Super Tough Grey"), None),
        (Described("silk-pla", "Silk PLA", "PLA", color="Blue", traits=["silk", "translucent"]), False),
        (Described("tpu", "Flex 95A", "TPU", color="Black"), False),
        (Described(None, "Mystery", "Secret blend"), None),
        (Described("pla", "PLA", traits=["contains_cork"]), None),
        (Described("pla", "PLA", traits=["imitates_marble"]), None),
        (Described("pla", "PLA", traits=["esd_safe"]), None),
        (Described("pla", "PLA", traits=["matte"]), None),
        (Described("pla", "PLA", color="Matte Black"), None),
        (Described("pla", "PLA", color="Silk Copper"), None),
        (Described("pla", "PLA", color="Galaxy Black"), None),
        (Described("abs", "ABS GF15"), None),
        (Described("pla", "PLA", made_of="PLA with talc"), None),
        (Described("pla-additive", "PLA"), None),
        (Described("pa12", "PA12", "PA12"), None),
        (Described("pa-hf", "Fast Nylon", "PA"), None),
    ],
)
def test_the_rule_expects_wear_of_a_filler_none_of_a_plain_base_and_nothing_in_doubt(
    described: Described, abrasive: bool | None
) -> None:
    assert expected(described) is abrasive


def entry(name: str, *tags: str, id: str | None = None) -> Offer:
    words = frozenset(name.lower().split())
    color = Shade(traits=list(tags))
    return Offer(OPENPRINTTAG, id or name, name, "Acme", "ABS", "ABS", name, words, "#101010", Facts(), color, [])


def merged(color: str, *entries: Offer) -> Color:
    """The Open Filament Database's ABS of one color, with OpenPrintTag's entries matched to it."""
    brand = Brand("acme", "Acme", OFDB)
    found = Color("c", OFDB, color, "#101010", traits=["filtration_recommended"])
    filament = Filament("f", OFDB, brand, "ABS", "ABS", colors=[found])
    merge([filament], list(entries), [brand])
    assert filament.colors == [found], "every entry was matched to the one color"
    return found


def test_openprinttags_word_is_kept_though_the_other_databases_traits_are_shown() -> None:
    color = merged("CF Black", entry("abs cf black", "abrasive"))
    assert color.traits == ["filtration_recommended"]
    assert (color.abrasive, color.abrasive_unclear) == ([AbrasiveStatement(OPENPRINTTAG, True)], set())


@pytest.mark.parametrize("turned", [False, True])
def test_a_plain_color_matched_to_a_filled_product_too_is_unclear(turned: bool) -> None:
    both = [entry("abs kevlar black", "abrasive", "contains_kevlar"), entry("abs black")]
    color = merged("Black", *(reversed(both) if turned else both))
    assert color.abrasive_unclear == {OPENPRINTTAG}
    # With the filled one alone it is no clearer, for the color's names say no filler.
    assert merged("Black", both[0]).abrasive_unclear == {OPENPRINTTAG}
    # A color whose names say it is the filled one's, whatever else is matched to it.
    assert merged("Kevlar Black", *(reversed(both) if turned else both)).abrasive_unclear == set()


def test_entries_that_name_no_filler_are_unclear_only_when_some_are_abrasive_and_some_say_nothing() -> None:
    assert merged("Black", entry("abs black", "abrasive")).abrasive_unclear == set()
    mixed = merged("Black", entry("abs black"), entry("pc abs black", "abrasive"))
    assert mixed.abrasive_unclear == {OPENPRINTTAG}
