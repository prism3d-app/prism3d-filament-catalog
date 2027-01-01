"""The rules each step of combining an offer into the catalog keeps, apart from a whole merge."""

import pytest

from catalog.merge.combine import _filled_alike, _Index, _Known, _near, _same, merge
from catalog.merge.model import Brand, Color, Filament
from catalog.merge.offers import Facts, Offer, Shade

ACME = Brand("brand-acme", "Acme", "ofdb")


def offer(words: set[str], hex: str | None = None, material: str = "PLA", product: str = "PLA") -> Offer:
    return Offer(
        "openprinttag", "c-new", "c-new", "Acme", material, product, "Red", frozenset(words), hex, Facts(), Shade(), []
    )


def known(filament: int, words: set[str], hex: str | None) -> _Known:
    return _Known(filament, 0, frozenset(words), hex)


def test_of_colors_with_the_same_words_the_closest_hex_wins_and_the_first_among_equals() -> None:
    colors = [known(0, {"pla", "red"}, None), known(1, {"pla", "red"}, "#FF0000"), known(2, {"pla", "red"}, "#FF0000")]
    assert _same(colors, offer({"pla", "red"}, "#FE0000")) is colors[1]
    # Without a hex of its own, the offer is as far from each: the first listed wins.
    assert _same(colors, offer({"pla", "red"})) is colors[0]
    assert _same(colors, offer({"pla", "blue"})) is None


def test_a_color_whose_words_are_within_the_offers_matches_only_with_a_close_hex() -> None:
    colors = [known(0, {"pla"}, "#000000"), known(1, {"pla", "red"}, "#F00000"), known(2, {"pla"}, None)]
    assert _near(colors, offer({"pla", "red", "matte"}, "#FF0000")) is colors[1]
    # Far from every hex, or without one, the offer is near none.
    assert _near(colors, offer({"pla", "red", "matte"}, "#00FF00")) is None
    assert _near(colors, offer({"pla", "red", "matte"})) is None


def test_a_new_color_joins_the_last_of_the_filaments_whose_names_it_has_the_most_words_of() -> None:
    filaments = [
        Filament("f-pla", "ofdb", ACME, "PLA", "PLA"),
        Filament("f-matte", "ofdb", ACME, "PLA Matte", "PLA"),
        Filament("f-matte-2", "ofdb", ACME, "Matte PLA", "PLA"),
    ]
    index = _Index(filaments, [ACME])
    assert index.add(filaments, "acme", offer({"pla", "matte", "red"})) == (2, 0)
    assert [color.name for color in filaments[2].colors] == ["Red"]


def test_a_new_color_that_fits_no_filament_gets_one_named_for_its_product_or_is_left_out() -> None:
    filaments = [Filament("f-petg", "ofdb", ACME, "PETG", "PETG")]
    assert merge(filaments, [offer({"pla", "red"})], [ACME]) == {"openprinttag"}
    assert [(each.name, each.brand) for each in filaments] == [("PETG", ACME), ("PLA", ACME)]
    nameless = offer({"red"}, material="", product="")
    assert merge(filaments, [nameless], [ACME]) == set()


def entry(name: str, *traits: str) -> Offer:
    """OpenPrintTag's black of a product, named in full."""
    words = frozenset(name.lower().split())
    return Offer(
        "openprinttag",
        name,
        name,
        "Acme",
        "ABS",
        "ABS",
        name,
        words,
        "#101010",
        Facts(),
        Shade(traits=list(traits)),
        [],
    )


def plain(*traits: str) -> Filament:
    """The Open Filament Database's ABS, in black."""
    return Filament(
        "f", "ofdb", ACME, "ABS", "ABS", colors=[Color("c", "ofdb", "Black", "#101010", traits=list(traits))]
    )


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("filler", ["cf", "gf15", "carbon fiber", "glass fiber", "wood", "glow"])
def test_a_filled_product_is_a_color_of_its_own_beside_the_plain_one_in_any_order(filler: str, turned: bool) -> None:
    filament = plain()
    entries = [entry(f"ABS {filler} Black", "abrasive"), entry("ABS Black", "recycled")]
    merge([filament], entries[::-1] if turned else entries, [ACME])
    assert [(color.id, color.traits) for color in filament.colors] == [
        ("c", ["recycled"]),
        (f"ABS {filler} Black", ["abrasive"]),
    ]
    assert set(filament.colors[0].aliases) == {"ABS Black"}


@pytest.mark.parametrize(
    ("color", "traits", "name", "tags", "alike"),
    [
        ({"abs", "cf", "black"}, [], "abs carbon fiber black", [], True),
        ({"abs", "black"}, ["carbon fiber"], "abs cf black", [], True),
        ({"abs", "glow", "green"}, [], "abs luminous green", ["glow_in_the_dark"], True),
        ({"abs", "glow", "green"}, [], "abs green", [], False),
        ({"abs", "cf", "black"}, [], "abs gf black", [], False),
        ({"abs", "black"}, [], "ppgf black", [], False),
        # "Carbon" alone can be the color.
        ({"abs", "black"}, [], "abs carbon black", [], True),
    ],
)
def test_a_filler_may_be_said_by_name_on_one_side_and_by_trait_on_the_other(
    color: set[str], traits: list[str], name: str, tags: list[str], alike: bool
) -> None:
    ours = _Known(0, 0, frozenset(color), None, frozenset(traits))
    assert _filled_alike(ours, entry(name, *tags)) is alike


def test_two_entries_one_source_names_differently_stay_two_colors() -> None:
    filaments: list[Filament] = []
    merge(filaments, [entry("ABS Black"), entry("ABS Matte Black"), entry("ABS Black")], [ACME])
    assert [color.name for filament in filaments for color in filament.colors] == ["Black", "Matte Black"]


def test_a_hex_one_entry_gives_a_color_lets_a_later_near_name_match() -> None:
    filament = Filament("f", "ofdb", ACME, "ABS", "ABS", colors=[Color("c", "ofdb", "Black")])
    merge([filament], [entry("ABS Black"), entry("ABS Jet Black")], [ACME])
    assert [color.id for color in filament.colors] == ["c"]
    assert set(filament.colors[0].aliases) == {"ABS Black", "ABS Jet Black"}
