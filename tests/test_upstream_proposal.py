"""What the weekly upstream workflow sends with nobody reading the sheet, and what it leaves for a person."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.test_resolution_skills import script

SCRIPTS = "contribute-upstream/scripts"
clear = script(f"{SCRIPTS}/clear.py")
sources = script(f"{SCRIPTS}/sources.py")


#: The standard an entry has when a test gives none, by what its property's name starts with.
STANDARDS = {"flexural": "ISO 178", "impact": "ISO 180", "heat": "ISO 75", "vicat": "ISO 306"}


#: Bambu Lab's row of two results.
BOTH = "Impact Strength (X-Y) ISO 179, GB/T 1043 31.5 ± 2.2 kJ/m²; 6.2 ± 1.8 kJ/m² (notched)"


def entry(quote: str, value: float, unit: str = "MPa", **more: Any) -> dict[str, Any]:
    name = more.get("property", "tensile_strength")
    standard = STANDARDS.get(name.split("_")[0], "ISO 527")
    given = {"property": name, "direction": "XY", "value": value, "unit": unit, "standard": standard}
    return {**given, "source_quote": quote, **more}


def _notched(value: float, unit: str = "kJ/m2") -> dict[str, Any]:
    return entry(f"Izod Impact, Notched ISO 180 {value} {unit}", value, unit, property="impact_strength_notched")


def _modulus(value: float, unit: str = "MPa") -> dict[str, Any]:
    return entry(f"Flexural Modulus ISO 178 {value} {unit}", value, unit, property="flexural_modulus")


@pytest.mark.parametrize(
    "sent",
    [
        _notched(94),
        _notched(140, "J/m"),
        _modulus(15000),
        _modulus(10.2, "GPa"),
        entry("Tensile Strength (X-Y) ISO 527, GB/T 1040 38 ± 2.5 MPa", 38, plus_minus=2.5),
        entry("Tensile strength … 48 MPa ASTM D638 at break, 50 mm/min", 48),
        entry("Bending Strength (X-Y) ISO 178, GB/T 9341 3.20 ± 0.07 MPa", 3.2, plus_minus=0.07),
        entry("Deflection Temperature at 0.45 MPa (66psi) ISO 75 °C 76", 76, "°C", property="heat_deflection_045"),
        entry("Izod Impact Stregth ISO 180/A kJ/M2 8", 8, "kJ/m2", property="impact_strength_notched"),
        entry("Zugfestigkeit DIN EN ISO 527 MPa 12,5", 12.5),
        entry("Vicat Softening Temperature (VST) ISO 306, 10N ℃ 95", 95, "°C", property="vicat_softening"),
        entry("Charpy Notched @23° C (73° F) … Impact strength 18 KJ/m² ISO 179", 18, "kJ/m2"),
        entry(
            "(X-Y) Izod Impact Strength ISO 180 23℃ KJ/m2 10±3", 10, "kJ/m2", property="impact_strength", plus_minus=3
        ),
        entry("Vicat Softening Temp. ISO 306 5kg, 50℃/h ℃ 54", 54, "°C", property="vicat_softening"),
        entry("Tensile strength (23 ºC, 50mm/min) 50 MPa ISO 527-1/-2", 50),
        entry("HDT B (0.45mn/m2) 63°C ISO 75", 63, "°C", property="heat_deflection_045"),
        entry("Heat distortion temp. HDT A ISO 75 80x10x4mm °C 200", 200, "°C", property="heat_deflection_18"),
        entry("Charpy ISO 179 1eU 80x10x4mm kJ/m² 47", 47, "kJ/m2", property="impact_strength"),
        entry("Charpy 8.5 kJ/m2", 8.5, "kJ/m2", property="impact_strength", standard=None),
        entry(BOTH, 31.5, "kJ/m2", property="impact_strength", plus_minus=2.2),
        entry(BOTH, 6.2, "kJ/m2", property="impact_strength_notched", plus_minus=1.8),
    ],
    ids=lambda each: str(each["source_quote"]),
)
def test_a_row_with_no_number_but_its_own_is_clear(sent: dict[str, Any]) -> None:
    assert clear.unclear_entry(sent, "") is None


@pytest.mark.parametrize(
    ("name", "standard"),
    [
        ("tensile_strength", "iso 527-2, gb/t 1040"),
        ("elongation_at_break", "D 638"),
        ("flexural_modulus", "ISO178"),
        ("impact_strength", "ASTM D6110"),
        ("vicat_softening", "ASTM D1525 (ISO 306 GB/T 1633)"),
        ("flexural_strength", "ISO 14125"),
        ("melt_flow_rate", "ISO 1133"),
    ],
)
def test_a_standard_of_its_own_test_or_one_not_known_holds_nothing(name: str, standard: str) -> None:
    assert clear.unclear_entry(entry("Result 40", 40, property=name, standard=standard), "") is None


@pytest.mark.parametrize(
    ("held", "text", "why"),
    [
        (entry("Heat Distortion ISO 75 °C 100*", 100, "°C"), "* after 2 h", "its row has a footnote"),
        (entry("Tensile Strength ASTM D638 MPa 40", 40), "Annealed at 110°C", "the sheet speaks of annealing"),
        (entry("Tensile Strength, psi (MPa) 5,802 (40) 4,641 (32)", 40), "", "its row has another number"),
        (entry("Elongation at break 14 74 % ISO 527", 14, "%"), "", "its row has another number"),
        (
            entry(BOTH, 6.2, "kJ/m2", property="impact_strength", plus_minus=1.8),
            "",
            "its row has another number",
        ),
        (
            entry("Izod 16 J/m ASTM D256 23 °C", 16, "J/m", property="impact_strength", standard="ASTM D256 23 °C"),
            "",
            "a test condition",
        ),
        (entry("Tensile strength X-Z 40 MPa", 40), "", "on edge (XZ) or upright (Z)"),
        (entry("Tensile strength 40 MPa", 40, direction="unknown"), "Print direction: flat", "how its pieces lay"),
        (entry("HDT A ISO 75 molded sample °C 90", 90, "°C"), "", "the pieces were moulded"),
        (entry("Tensile strength (dry) 55 MPa ISO 527", 55), "", "dry or conditioned"),
        (entry("Tensile Strength 42 MPa", 42), "Mechanical properties (unfoamed)", "before it foams"),
        (_notched(140), "", "is it in J/m?"),
        (
            entry("Bending Strength (MPa) 68 ISO 179", 68, property="flexural_strength", standard="ISO 179"),
            "",
            "another kind of test's",
        ),
        (
            entry("Bending 64 MPa", 64, property="flexural_strength", standard="ISO 179, GB/T 9341"),
            "",
            "another kind of test's",
        ),
        (entry("Izod ISO 180 -20℃ KJ/m2 4", 4, "kJ/m2", property="impact_strength"), "", "another number"),
        (entry("Izod ISO 180 23℃ KJ/m2 10 4", 10, "kJ/m2", property="impact_strength"), "", "another number"),
        (_modulus(16596), "", "a modulus above 15000 MPa"),
        (_modulus(16.6, "GPa"), "", "a modulus above 15000 MPa"),
    ],
)
def test_what_a_person_caught_before_is_held(held: dict[str, Any], text: str, why: str) -> None:
    assert why in str(clear.unclear_entry(held, text))


def test_an_impact_result_says_when_its_test_is_not_named() -> None:
    row = "Impact Strength (unnotched, XY): 26 ± 5 kJ/m²"
    unnamed = entry(row, 26, "kJ/m2", property="impact_strength", standard=None)
    assert clear.noted(unnamed) == {**unnamed, "notes": clear.NO_IMPACT_TEST}
    for named in (
        {**unnamed, "source_quote": f"Charpy {row}"},
        {**unnamed, "standard": "ISO 180"},
        entry("Tensile Strength 42 MPa", 42, standard=None),
    ):
        assert clear.noted(named) == named


def test_a_heat_deflection_lower_under_the_lighter_load_is_held() -> None:
    def pair(light: float, heavy: float, **more: Any) -> list[dict[str, Any]]:
        loads = ("heat_deflection_045", light), ("heat_deflection_18", heavy)
        return [entry(f"HDT {value}", value, "°C", property=name, **more) for name, value in loads]

    # Of other pieces, one's lighter load is not compared with another's heavier.
    fine = [*pair(60, 55), *pair(76, 72, specimen={"process": "moulded"})]
    assert clear.swapped_loads([*fine, *pair(43, 53, direction="Z")]) == [4, 5]
    assert clear.swapped_loads(pair(80, 80)) == []


def test_a_moulded_or_dry_piece_the_entry_names_is_clear() -> None:
    moulded = entry("HDT A ISO 75 molded sample °C 90", 90, "°C", specimen={"process": "moulded"})
    assert clear.unclear_entry(moulded, "") is None
    assert clear.unclear_entry(entry("Tensile strength (dry) 55 MPa ISO 527", 55, condition="dry"), "") is None


@pytest.mark.parametrize("text", ["Print direction: flat", "Specimen Orientation: upright"])
def test_a_temperature_needs_no_direction(text: str) -> None:
    sent = entry("Vicat Softening Temperature ISO 306 °C 95", 95, "°C", property="vicat_softening", direction="unknown")
    assert clear.unclear_entry(sent, text) is None
    assert clear.unclear_entry({**sent, "source_quote": "Vicat ISO 306 °C 95*"}, text) == "its row has a footnote"


def test_a_direction_the_sheet_gives_all_its_printed_pieces_is_kept() -> None:
    flat = "Infill: 100%\nSpecimen Orientation:  XY Flat"
    printed = entry("Tensile strength 40 MPa", 40, direction="unknown", specimen={"process": "printed"})
    assert clear.laid(printed, flat)["direction"] == "XY"
    assert clear.unclear_entry(clear.laid(printed, flat), flat) is None
    moulded = {**printed, "specimen": {"process": "moulded"}}
    assert clear.laid(moulded, flat) == moulded
    assert clear.laid(printed, "Specimen Orientation: upright") == printed


def test_pieces_a_page_says_were_dried_and_not_annealed_say_so() -> None:
    dried = (
        "All mechanical properties were measured using specimens printed in the XY direction at 100% infill, "
        "with a 0.4mm nozzle, dried at 50°C for 6 hours prior to testing."
    )
    page = f"{dried} No annealing was applied."
    strength = entry("Tensile Strength: 48 MPa", 48, specimen={"process": "printed"})
    said = clear.conditioned(strength, page)
    assert said["specimen"] == {"process": "printed", "conditioning": "dried at 50 °C for 6 h, not annealed"}
    assert clear.unclear_entry(said, page) is None
    # A temperature is none of the results it speaks of, and no piece of the page was annealed.
    softening = entry("Vicat Softening Temperature: 62 °C", 62, "°C", property="vicat_softening", direction="unknown")
    assert clear.conditioned(softening, page) == softening
    assert clear.unclear_entry(softening, page) is None
    # A page that says more of annealing is still for a person.
    assert clear.unclear_entry(softening, f"{page} Annealed parts reach 90 °C.") == clear.ANNEALED
    assert clear.conditioned(strength, dried) == strength


def test_a_moulded_piece_needs_no_print_direction() -> None:
    # Siddament's older sheets, whose results are of moulded pieces, have an annex titled so.
    text = "ANNEX 1 — TEST SPECIMEN GEOMETRY & PRINT DIRECTION"
    printed = entry("Tensile strength ISO 527 MPa 42", 42, direction="unknown", specimen={"process": "printed"})
    assert clear.unclear_entry(printed, text) == clear.NO_DIRECTION
    assert clear.unclear_entry({**printed, "specimen": {"process": "moulded"}}, text) is None


SIDDAMENT = "P R O P E R T Y X Y Z U N I T M E T H O D … "


@pytest.mark.parametrize(
    ("row", "value", "plus_minus", "direction"),
    [
        ("Tensile strength 45.5 ± 2 21 ± 2 MPa GB/T 1040", 45.5, 2, "XY"),
        ("Tensile strength 45.5 ± 2 21 ± 2 MPa GB/T 1040", 21, 2, "Z"),
        ("Flexural strength 73 ± 2 46.5 ± 2 MPa GB/T 9341", 46.5, 2, "Z"),
        ("Tensile strength 5 ± 3 — MPa GB/T 1040", 5, 3, "XY"),
    ],
)
def test_a_result_in_the_column_of_its_own_direction_is_clear(
    row: str, value: float, plus_minus: float, direction: str
) -> None:
    sent = entry(SIDDAMENT + row, value, direction=direction, plus_minus=plus_minus)
    assert clear.unclear_entry(sent, "") is None
    # Without the heading nothing says which of the two it is.
    if "—" not in row:
        assert clear.unclear_entry({**sent, "source_quote": row}, "") == clear.OTHER_NUMBER


@pytest.mark.parametrize("wrong", [{"direction": "Z"}, {"direction": "unknown"}, {"value": 21}])
def test_a_result_in_the_other_column_is_held(wrong: dict[str, Any]) -> None:
    sent = entry(SIDDAMENT + "Tensile strength 45.5 ± 2 21 ± 2 MPa GB/T 1040", 45.5, plus_minus=2)
    assert clear.unclear_entry({**sent, **wrong}, "") == clear.OTHER_NUMBER


def test_a_setting_is_clear_when_its_label_and_numbers_stand_together() -> None:
    text = (
        "Density 1.24 g/cm3\nNozzle temperature 190~220℃\nBed temperature\n50 - 60 °C\nPrint speed 40-80mm/s\n"
        "Cooling fan 100%\nDrying setting 55˚C for 6h"
    )
    settings = {
        "density": 1.24,
        "min_print_temperature": 190,
        "max_print_temperature": 220,
        "min_bed_temperature": 50,
        "max_bed_temperature": 60,
        "min_print_speed": 40,
        "max_print_speed": 80,
        "min_fan_speed": 100,
        "max_fan_speed": 100,
        "dry_temperature": 55,
        "dry_time": 6,
        "min_nozzle_diameter": 0.4,
    }
    words, unclear = clear.settings_words(settings, text)
    assert words["min_print_temperature"] == words["max_print_temperature"] == "Nozzle temperature 190~220℃"
    assert words["min_bed_temperature"] == "Bed temperature 50 - 60 °C"
    assert words["dry_time"] == "Drying setting 55˚C for 6h"
    assert words["min_fan_speed"] == words["max_fan_speed"] == "Cooling fan 100%"
    assert set(unclear) == {"min_nozzle_diameter"}


@pytest.mark.parametrize(
    ("text", "settings"),
    [
        ("Printing Speed < 250 mm/s", {"max_print_speed": 250}),
        ("Printing Speed ＜250mm/s", {"max_print_speed": 250}),
        ("Printing speed ≤250 mm/s", {"max_print_speed": 250}),
        ("Print Speed Up to 250 mm/s", {"max_print_speed": 250}),
        ("Print Speed [mm/s] up to 250", {"max_print_speed": 250}),
        ("Printing Speed < 250 mm/s. Print test: Printing speed 40 mm/s", {"max_print_speed": 250}),
        ("Fan Speed max. 15%", {"max_fan_speed": 15}),
        ("Fan Speed: 100%", {"min_fan_speed": 100, "max_fan_speed": 100}),
        ("Cooling Fan Speed [%] 50", {"min_fan_speed": 50, "max_fan_speed": 50}),
        ("Fan Speed 100% Test conditions: Fan speed 100%", {"min_fan_speed": 100, "max_fan_speed": 100}),
    ],
)
def test_one_number_is_clear_as_an_upper_limit_or_as_the_whole_fan_speed(text: str, settings: dict[str, float]) -> None:
    words, unclear = clear.settings_words(settings, text)
    assert (set(words), unclear) == (set(settings), {})


@pytest.mark.parametrize(
    ("text", "settings"),
    [
        ("Print speed 25 mm/s", {"min_print_speed": 25, "max_print_speed": 25}),
        ("Print speed 25 mm/s", {"max_print_speed": 25}),
        ("Print speed > 25 mm/s", {"max_print_speed": 25}),
        ("Retraction speed < 40 mm/s", {"max_print_speed": 40}),
        ("Printing Speed < 250 mm/s, Printing Speed < 300 mm/s", {"max_print_speed": 250}),
        ("Fan Speed 100% Test conditions: Fan speed 50%", {"min_fan_speed": 100, "max_fan_speed": 100}),
        ("Fan Speed 30 (0–50*)", {"min_fan_speed": 30, "max_fan_speed": 30}),
        ("Fan Speed max. 15%", {"min_fan_speed": 15, "max_fan_speed": 15}),
        ("Fan Speed 100%", {"max_fan_speed": 100}),
        ("Fan Speed 0-100%", {"min_fan_speed": 100, "max_fan_speed": 100}),
        (
            "Test specimens were printed at a printing speed of 50-200 mm/s and 0.2 mm layers.",
            {"min_print_speed": 50, "max_print_speed": 200},
        ),
    ],
)
def test_one_number_that_could_mean_something_else_is_held(text: str, settings: dict[str, float]) -> None:
    words, unclear = clear.settings_words(settings, text)
    assert (words, set(unclear)) == ({}, set(settings))


@pytest.mark.parametrize(
    ("linked", "why"),
    [
        ("https://b.test/files/pla.pdf?v=2", None),
        ("https://a.test/petg.pdf", "read from another sheet than the database links"),
        (None, "the database links no sheet for this filament"),
        ("", "the database links no sheet for this filament"),
    ],
)
def test_a_missing_link_is_told_from_another_sheet(linked: str | None, why: str | None) -> None:
    assert clear.other_sheet(linked, "https://a.test/pla.pdf") == why


def test_a_maximum_below_the_databases_least_for_it_is_held() -> None:
    has = {"min_print_speed": 150, "min_fan_speed": 20}
    assert list(clear.below_least({"max_print_speed": 100, "max_fan_speed": 20}, has)) == ["max_print_speed"]


@pytest.mark.parametrize(
    "text",
    [
        "Nozzle temp. Bed temp. 190-220 50-60",
        "Nozzle 0.4 mm, 190-220",
        "Recommended 190-220",
        "Nozzle temperature 190-230",
        "Nozzle temperature" + " of the printer" * 10 + " 190-220",
    ],
    ids=["another label between", "another number between", "no label", "another range", "far apart"],
)
def test_a_setting_whose_words_could_be_anothers_is_held(text: str) -> None:
    words, unclear = clear.settings_words({"min_print_temperature": 190, "max_print_temperature": 220}, text)
    assert words == {}
    assert set(unclear) == {"min_print_temperature", "max_print_temperature"}


def test_a_setting_above_the_databases_most_for_it_is_held() -> None:
    has = {"max_dry_temperature": 45, "max_dry_time": 8}
    above = clear.above_most({"dry_temperature": 50, "dry_time": 8, "density": 1.24}, has)
    # Its time is for that temperature, so neither goes alone.
    assert list(above) == ["dry_temperature", "dry_time"]
    assert clear.above_most({"dry_temperature": 45, "dry_time": 8}, has) == {}


HOW = "*All the specimens were annealed and\ndried at 55 ° C for 8 {} before testing. Prints may be annealed."


@pytest.mark.parametrize(
    ("text", "how"),
    [
        (HOW.format("h"), "annealed and dried at 55 °C for 8 h"),
        (HOW.format("h") + HOW.format("hours"), "annealed and dried at 55 °C for 8 h"),
        (HOW.format("h") + HOW.format("h").replace("55", "65"), None),
        ("All the specimens were not annealed before testing.", None),
        ("It is recommended to anneal the printed part right after printing. Annealing settings: 90˚C for 2h", None),
    ],
    ids=["said", "said twice", "said two ways", "not annealed", "advice"],
)
def test_a_result_says_how_its_sheet_annealed_all_its_pieces(text: str, how: str | None) -> None:
    sent = entry("Tensile strength 40 MPa", 40, specimen={"process": "printed"})
    result = clear.conditioned(sent, text)
    assert result["specimen"].get("conditioning") == how
    assert (clear.unclear_entry(result, text) is None) == (how is not None)
    # A moulded piece is none of those the sheet printed and annealed.
    moulded = {**sent, "specimen": {"process": "moulded"}}
    assert clear.conditioned(moulded, text) == moulded


SOAKED = "All specimens were annealed at 100°C for 16h, and immerged in water at 60°C for 48h prior to testing."


@pytest.mark.parametrize(
    ("text", "given", "how"),
    [
        ("*All specimens were annealed at 125°C for 16h.", {}, "annealed at 125 °C for 16 h"),
        (SOAKED, {"condition": "dry"}, "annealed at 100 °C for 16 h"),
        (SOAKED, {}, None),
        ("81.6 (as printed) All specimens were annealed at 120°C for 16h.", {}, None),
        (
            "81.6 (as printed) All specimens were annealed at 120°C for 16h.",
            {"source_quote": "Tensile strength 40 MPa (annealed)"},
            "annealed at 120 °C for 16 h",
        ),
    ],
    ids=["all", "its condition said", "dry or soaked", "as printed or annealed", "its row says"],
)
def test_a_result_is_annealed_only_where_the_sheet_leaves_no_other(
    text: str, given: dict[str, Any], how: str | None
) -> None:
    sent = {**entry("Tensile strength 40 MPa", 40, specimen={"process": "printed"}), **given}
    result = clear.conditioned(sent, text)
    assert result["specimen"].get("conditioning") == how
    assert (clear.unclear_entry(result, text) is None) == (how is not None)


COLUMNS = (
    "Mechanical properties Measure\n(unannealed) Measure (annealed) Method Tensile Stress at Break (MPa) 95 98 ASTM"
    " D638 HDT @ 1.80 MPa (°C) 82 98 Other properties Value Method Vicat 150°C ISO 306"
)


@pytest.mark.parametrize(
    ("quote", "value", "found"),
    [
        ("tensile stress at break (mpa) 95 … astm d638", 95, True),
        ("astm d638 … tensile stress at break (mpa) 95", 95, True),
        ("hdt @ 1.80 mpa (°c) 82", 82, True),
        ("tensile stress at break (mpa) 95 98", 98, False),
        ("tensile stress at break (mpa) 98", 98, False),
        ("98 astm d638", 98, False),
        ("vicat 150°c iso 306", 150, False),
    ],
)
def test_a_result_of_the_first_column_is_not_annealed(quote: str, value: float, found: bool) -> None:
    result = clear.conditioned(entry(quote, value), COLUMNS)
    assert ((result.get("specimen") or {}).get("conditioning") == clear.NOT_ANNEALED) == found
    assert (clear.unclear_entry(result, COLUMNS) == clear.ANNEALED) == (not found)


@pytest.mark.parametrize(
    "text",
    [
        "It's not recommended to anneal prints of PETG Basic, because they may deform. If you do want to anneal them, "
        "the suggested temperature is 60 to 70 °C. When drying the filament and annealing the prints, it's required",
        "I f annealing treatment is reuired f or the printed parts, keep it between 60 and 70C. Models may w arp "
        "a f ter annealing. W hen drying consumables or annealing models, use an oven",
        "Drying temp. and time Annealing temp. and time NOTE Up to 350mm/s 90 °C/6H N/A",
    ],
    ids=["PETG Basic", "PETG Matte", "Fiberon"],
)
def test_advice_on_annealing_a_print_says_nothing_of_the_pieces(text: str) -> None:
    sent = entry("Tensile strength 40 MPa", 40)
    assert clear.unclear_entry(sent, text) is None
    assert clear.unclear_entry(sent, f"{text} Notched (annealed)") == clear.ANNEALED


def test_polymakers_pieces_are_annealed_only_where_it_says_so() -> None:
    advice = (
        "It is recommended to anneal the printed part right after\nthe printing process to release the stress."
        " Annealing settings: 90˚C for 2h Drying setting 75˚C for 6h Annealing setting 90˚C for 2h "
    )
    made = "HOW TO MAKE SPECIMENS Printing temperature 260 °C Infill 100% {}Cooling fan OFF"
    sent = entry("Tensile strength 40 MPa", 40, specimen={"process": "printed"})
    text = advice + made.format("")
    assert clear.unclear_entry(sent, text) is None
    assert clear.conditioned(sent, text) == sent
    for other in (advice, advice + made.format("Annealing 90 °C "), f"{text} *All specimens were annealed"):
        assert clear.unclear_entry(sent, other) == clear.ANNEALED


def test_a_time_to_anneal_for_may_be_the_pieces() -> None:
    text = "Drying temp. and time Annealing temp. and time 90 °C/6H 120 °C/10H"
    assert clear.unclear_entry(entry("Tensile strength 40 MPa", 40), text) == clear.ANNEALED


@pytest.mark.parametrize(
    "text",
    ["Build platform Tempered glass; PEI board", "Drying setting 55˚C for 6h\nAnnealing setting -\nTENSILE TESTING"],
)
def test_a_glass_bed_and_an_empty_annealing_setting_hold_nothing(text: str) -> None:
    sent = entry("Tensile strength 40 MPa", 40)
    assert clear.unclear_entry(sent, text) is None
    assert clear.unclear_entry(sent, f"{text} Notched (annealed)") is not None


@pytest.mark.parametrize(
    ("text", "settings"),
    [
        ("Speed\nmm/s\n250-270 50-100\n270-290 100-200\nPlate Temp. 80-100℃", {"min": 50, "max": 200}),
        ("Speed mm/s 240-260 ≤300 Plate Temp. 70-80℃", {"max": 300}),
        ("Printing Speed 240-250 °C at 50-100 mm/s 250-260 °C at 100-200 mm/s Bed 80 °C", {"min": 50, "max": 200}),
        ("Fan Speed Printing Speed 190- 230℃ 45-60°C 100% 40 - 100mm/s Based on 0.4 mm", {"min": 40, "max": 100}),
    ],
)
def test_print_speeds_by_temperature_are_clear_from_the_least_to_the_most(
    text: str, settings: dict[str, float]
) -> None:
    given = {f"{end}_print_speed": value for end, value in settings.items()}
    assert set(clear.settings_words(given, text)[0]) == set(given)
    assert not clear.settings_words({**given, "max_print_speed": 150}, text)[0]


@pytest.mark.parametrize(
    "text",
    [
        "Retraction Speed 250-270 50-100",
        "Speed mm/s 250-270 50-100 Speed mm/s 250-270 50-120",
        "Speed mm/s 390 30 420 60",
        "Printing Speed 230-250 80-100°C",
        "Test specimens were printed at a printing speed 230-250 50-100",
    ],
)
def test_other_speeds_by_temperature_are_held(text: str) -> None:
    assert not clear.settings_words({"min_print_speed": 50, "max_print_speed": 100}, text)[0]


@pytest.mark.parametrize(
    "text",
    [
        "Nozzle Size 0.4, 0.6 ( recommended ), 0.8 mm Nozzle Temperature 240 °C",
        "Nozzle: ≥ 0.4mm",
        "Nozzle .4 mm or larger",
        "nozzle diameter 0.4-1.0 mm Based on a 0.2 mm nozzle",
        "Nozzle\n \nSize\n \n0.4\n，\n0.6\n \nmm",
    ],
)
def test_the_smallest_nozzle_a_sheet_names_is_clear(text: str) -> None:
    assert "min_nozzle_diameter" in clear.settings_words({"min_nozzle_diameter": 0.4}, text)[0]
    assert "min_nozzle_diameter" in clear.settings_words({"min_nozzle_diameter": 0.6}, text)[1]


@pytest.mark.parametrize("text", ["Nozzle Size 0.4mm", "0.4 mm nozzle", "Nozzle Size 0.4, 0.6 mm Nozzle: ≥ 0.2"])
def test_one_nozzle_or_two_smallest_are_held(text: str) -> None:
    assert "min_nozzle_diameter" in clear.settings_words({"min_nozzle_diameter": 0.4}, text)[1]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Cooling Fan Speed Off Bed Type", True),
        ("cooling fan speed off print speed 30-120 mm/s", True),
        ("turn the fan off for the first few layers", False),
        ("fan speed off or run very low (10%)", False),
    ],
)
def test_a_fan_that_stays_off_has_no_speed(text: str, said: bool) -> None:
    assert bool(clear.settings_words({"min_fan_speed": 0, "max_fan_speed": 0}, text)[0]) is said


@pytest.mark.parametrize(
    ("text", "why"),
    [("menu account 0 vat 0% orders", "NO_TEXT"), ("", "NO_TEXT"), ("Temperatura stołu 60-80 °C", "NO_WORDS")],
)
def test_says_when_a_sheet_has_no_text_to_check(text: str, why: str) -> None:
    given = {"min_bed_temperature": 60, "max_bed_temperature": 80}
    assert set(clear.settings_words(given, text)[1].values()) == {getattr(clear, why)}


@pytest.fixture
def propose(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The script, with stand-ins for what needs the database's own code."""
    prepare: Any = ModuleType("prepare")
    prepare.Database, prepare.fill, prepare.written = object, None, lambda done: f"{len(done)} files\n"
    prepare.Unread = type("Unread", (Exception,), {})
    monkeypatch.setitem(sys.modules, "prepare", prepare)
    return script(f"{SCRIPTS}/propose.py")


ACCEPTED = "- [ ] I agree to the [contribution terms](https://example.com/docs/contribution-terms/v{}.md): it is mine."


def template(propose: ModuleType, version: str = "1.0") -> str:
    boxes = "\n".join(f"- [ ] {item}" for item in propose.DONE)
    return f"{boxes}\n- [ ] Tested data loads\n{propose.CHANGED}\n{ACCEPTED.format(version)}\n{propose.NOTES}"


def done(**more: Any) -> dict[str, Any]:
    sheet = {"sheet": "https://a.test/pla.pdf", "source": None}
    return {"name": "PLA", **sheet, "added": {}, "entries": [], "held": [], **more}


def test_fills_in_the_databases_template(propose: ModuleType) -> None:
    text = propose.body(template(propose), "Acme", [done(words={"density": "Density 1.24"})])
    assert "- [x] Updating existing data" in text
    assert "- [ ] Tested data loads" in text
    assert "Acme's own technical data sheets" in text
    assert '- PLA, `density`: "Density 1.24"' in text
    assert "- [x] I agree to the [contribution terms]" in text


LINKS = "already links as `data_sheet_url`"
ADDS = "the sheet's link is added"
PAGES = "is not added as `data_sheet_url`"


@pytest.mark.parametrize(
    ("read_from", "title", "says"),
    [
        ([None], "data sheets", {LINKS}),
        (["found"], "data sheets", {ADDS}),
        ([None, "found"], "data sheets", {LINKS, ADDS}),
        (["store"], "product pages", {PAGES}),
        ([None, "store"], "data sheets", {LINKS, PAGES}),
    ],
)
def test_says_where_the_values_are_from(
    propose: ModuleType, read_from: list[str | None], title: str, says: set[str]
) -> None:
    given = [done(source=each, added={"density": 1.24}) for each in read_from]
    # One with nothing to send says nothing of the pull request.
    given += [done(source=each) for each in (None, "found", "store")]
    assert propose.title("Acme", given) == f"Add Acme values from its {title}"
    text = propose.body(template(propose), "Acme", given)
    assert {each for each in (LINKS, ADDS, PAGES) if each in text} == says
    assert ("Acme's own product pages." in text) == (read_from == ["store"])
    pull = {"title": propose.title("Acme", given), "state": "OPEN", "files": [{"path": "a.json"}]}
    assert propose.under_way([pull]) == {"a.json"}


@pytest.mark.parametrize(
    ("brand", "url", "linked", "source"),
    [
        ("Acme", "https://a.test/pla.pdf", None, "found"),
        ("Acme", "https://a.test/pla.pdf", "", "found"),
        ("Acme", "https://a.test/pla.pdf", "https://a.test/pla.pdf", None),
        ("Acme", "https://a.test/other.pdf", None, None),
        ("ELEGOO", "https://eu.elegoo.com/products/pla", None, "store"),
        ("ELEGOO", "https://eu.elegoo.com/products/pla", "https://eu.elegoo.com/products/pla", None),
        ("ELEGOO", "https://notelegoo.com/products/pla", None, None),
        # A page of a store we list as its sheet is still no sheet to link.
        ("Amolen", "https://amolen.com/products/pla", None, "store"),
        ("Amolen", "https://a.test/pla.pdf", None, None),
    ],
)
def test_a_sheet_we_found_is_told_from_a_stores_page(
    brand: str, url: str, linked: str | None, source: str | None
) -> None:
    record = {"filament": "a", "brand": brand, "sheet": {"url": url}}
    assert sources.source_of(record, linked, {"a": "https://a.test/pla.pdf"}) == source


def test_reads_the_sheets_we_found() -> None:
    found = sources.found_sheets()
    assert found["aa3b9040-4cb0-57b1-a4a6-71608e09972d"].endswith("/Bambu_PLA_Silk_Technical_Data_Sheet.pdf")


def test_accepts_only_the_terms_the_operator_accepted(propose: ModuleType) -> None:
    assert "- [ ] I agree to the [contribution terms]" in propose.body(template(propose, "2.0"), "Acme", [done()])


def test_stops_when_the_template_changed(propose: ModuleType) -> None:
    with pytest.raises(SystemExit, match="All validation checks pass"):
        propose.body(template(propose).replace("All validation checks pass", "Validated"), "Acme", [done()])


def test_lists_what_a_person_should_look_at(propose: ModuleType) -> None:
    held = [("vicat_softening", 95, "its row has a footnote", "Vicat  95*"), ("min_fan_speed", 0, "is it?", "")]
    text = propose.held("Acme", [done(), done(held=held)])
    assert "- `vicat_softening` 95: its row has a footnote. `Vicat 95*`\n- `min_fan_speed` 0: is it?" in text
    assert propose.held("Acme", [done()]) == ""


def test_the_issue_gives_what_is_to_decide_in_full_and_counts_the_rest(propose: ModuleType) -> None:
    ask = ("vicat_softening", 95, "its row has a footnote", "Vicat 95*")
    wait = ("dry_time", 8, clear.NO_LINK, "")
    text = propose.waiting(
        {"Acme": [done(held=[ask, wait])], "Best": [done(name="ABS", held=[wait, wait])]}, Counter(Shut=2)
    )
    assert text.startswith("4 values of makers' data sheets")
    decide, rest = text.split("## Waiting for a rule or a link: 3")
    assert "## To decide: 1" in decide
    assert "**Acme PLA**" in decide
    assert "`vicat_softening` 95" in decide
    assert "dry_time" not in text
    assert "Best" not in decide
    assert f"| {clear.NO_LINK} | 3 | Best 2, Acme 1 |" in rest
    assert "nothing of them is counted: Shut 2." in rest
    assert propose.waiting({"Acme": [done()]}, Counter()) is None


def test_a_long_issue_keeps_within_githubs_limit(propose: ModuleType) -> None:
    ask = ("vicat_softening", 95, "its row has a footnote", "Vicat 95* " * 20)
    text = propose.waiting({"Acme": [done(held=[ask] * 500)]}, Counter())
    assert len(text) < 65000
    assert text.endswith("And more.")


def test_what_waits_for_a_rule_is_a_reason_clear_gives() -> None:
    link = clear.other_sheet(None, "https://a.test/a.pdf")
    assert link in clear.WAITING
    assert clear.unclear_entry(entry("Tensile Strength ASTM D638 MPa 40", 40), "Annealed at 110°C") in clear.WAITING


def test_reads_what_the_operator_left_out(propose: ModuleType, tmp_path: Path) -> None:
    assert propose.left_out(propose.LEFT_OUT)["3b5f54e2-5091-5860-b385-733a5f5f3eed"] == {
        ("impact_strength_notched", 0.3)
    }
    file = tmp_path / "left-out.toml"
    file.write_text('[[left_out]]\nfilament = "a"\nname = "Acme PLA"\nproperty = "density"\nvalue = 1\n')
    with pytest.raises(SystemExit, match="an entry has no filament"):
        propose.left_out(file)


@pytest.mark.parametrize("most", [0, 1, 2, 9])
def test_takes_the_makers_with_the_most_clear(
    propose: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, most: int
) -> None:
    makers = {"a": "Broken", "b": "claimed", "c": "Dull", "d": "earlier", "e": "Fine", "f": "Later", "g": "Most"}
    makers["h"] = "Rejected"
    paths = {at: f"data/{maker.lower()}/PLA/pla/filament.json" for at, maker in makers.items()}
    for path in paths.values():
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_text("{}")
    (tmp_path / "ofd").mkdir()
    (tmp_path / "ofd/brand_claims.json").write_text(json.dumps({"claims": {"claimed": {}}}))
    database: Any = ModuleType("database")
    database.root, database.paths = tmp_path, paths
    asked = []

    def fill(
        _database: object, record: dict[str, Any], clear_only: bool, without: set[tuple[str, float]]
    ) -> dict[str, Any]:
        assert clear_only
        assert without == ({("density", 1.0)} if record["brand"] == "Fine" else ())
        asked.append(record["brand"])
        if record["brand"] == "Broken":
            raise propose.Unread("HTTP 503")
        clear = {"earlier": 3, "Fine": 1, "Later": 1, "Most": 2, "Rejected": 3}.get(record["brand"], 0)
        if clear:
            (tmp_path / paths[record["filament"]]).write_text("filled")
        return done(added=dict.fromkeys(("density", "dry_time")[:clear], 1))

    monkeypatch.setattr(propose, "fill", fill)
    records = [{"filament": at, "brand": maker, "name": "PLA"} for at, maker in makers.items()]
    pulls = [
        {"title": "Add earlier values from its data sheets", "state": "OPEN", "files": [{"path": paths["d"]}]},
        {"title": "Add Rejected values from its data sheets", "state": "CLOSED", "files": [{"path": paths["h"]}]},
        {"title": "Add Most values from its data sheets", "state": "MERGED", "files": [{"path": paths["g"]}]},
        {"title": "Add Fine data sheet links", "state": "OPEN", "files": [{"path": paths["e"]}]},
    ]
    without = {"e": {("density", 1.0)}}
    found, read, unread = propose.propose(database, records, propose.under_way(pulls), most, without)
    assert unread == {"Broken": 1}
    assert {maker: len(each) for maker, each in read.items()} == {maker: maker != "Broken" for maker in asked}
    assert [(maker, len(filled)) for maker, filled in found] == [("Most", 1), ("Fine", 1), ("Later", 1)][:most]
    assert asked == ["Broken", "Dull", "earlier", "Fine", "Later", "Most", "Rejected"]
    filled = {maker for at, maker in makers.items() if (tmp_path / paths[at]).read_text() == "filled"}
    assert filled == {maker for maker, _ in found}


def test_sends_only_the_maker_named(propose: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = {maker: f"data/{maker.lower()}/PLA/pla/filament.json" for maker in ("Few", "Many")}
    for path in paths.values():
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_text("{}")
    (tmp_path / "ofd").mkdir()
    (tmp_path / "ofd/brand_claims.json").write_text('{"claims": {}}')
    database: Any = ModuleType("database")
    database.root, database.paths = tmp_path, paths

    def fill(_database: object, record: dict[str, Any], **_: object) -> dict[str, Any]:
        (tmp_path / paths[record["brand"]]).write_text("filled")
        return done(added={"density": 1} if record["brand"] == "Few" else {"density": 1, "dry_time": 8})

    monkeypatch.setattr(propose, "fill", fill)
    records = [{"filament": maker, "brand": maker, "name": "PLA"} for maker in paths]
    found, read, _ = propose.propose(database, records, set(), 1, only="Few")
    assert [maker for maker, _ in found] == ["Few"]
    assert set(read) == {"Few", "Many"}
    assert [(tmp_path / path).read_text() for path in paths.values()] == ["filled", "{}"]
    with pytest.raises(SystemExit, match="no maker 'Other' to send: name one of Few, Many"):
        propose.propose(database, records, set(), 1, only="Other")


@pytest.mark.parametrize(
    ("error", "raised"), [("Unread", SystemExit), ("KeyError", KeyError)], ids=["no sheet can be read", "a bug"]
)
def test_a_run_that_failed_is_no_quiet_week(
    propose: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: str, raised: type[BaseException]
) -> None:
    path = "data/acme/PLA/pla/filament.json"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("{}")
    (tmp_path / "ofd").mkdir()
    (tmp_path / "ofd/brand_claims.json").write_text('{"claims": {}}')
    database: Any = ModuleType("database")
    database.root, database.paths = tmp_path, {"a": path}

    def fill(*_: object, **__: object) -> None:
        raise (propose.Unread if error == "Unread" else KeyError)("density")

    monkeypatch.setattr(propose, "fill", fill)
    with pytest.raises(raised):
        propose.propose(database, [{"filament": "a", "brand": "Acme", "name": "PLA"}], set(), 10)


def test_a_step_that_can_fail_is_not_piped() -> None:
    """GitHub takes a pipe's last command for the step's outcome, so a failed validation would be sent."""
    lines = Path(".github/workflows/upstream.yml").read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if "ofd validate" in line and "|" in line] == []


def test_a_run_of_no_most_still_rewrites_the_issue() -> None:
    """What is sent depends on ``most`` and the week's limit, and what is listed does not."""
    text = Path(".github/workflows/upstream.yml").read_text(encoding="utf-8")
    assert "left != '0'" not in text
    listed = text[text.index("\n  list:\n") :]
    assert "needs: prepare" in listed
    assert "UPSTREAM_TOKEN" not in listed


@pytest.mark.parametrize(
    ("event", "most", "count", "left"),
    [("schedule", 4, 9, 1), ("schedule", 4, 12, 0), ("schedule", 2, 3, 2), ("workflow_dispatch", 4, 12, 4)],
)
def test_the_weeks_limit_is_for_scheduled_runs(event: str, most: int, count: int, left: int) -> None:
    text = Path(".github/workflows/upstream.yml").read_text(encoding="utf-8")
    lines = text[text.index("          left=$MOST") : text.index('          echo "left=')]
    env = {"GITHUB_EVENT_NAME": event, "MOST": str(most), "WEEKLY": "10", "count": str(count)}
    ran = subprocess.run(
        ["/bin/bash", "-c", f"{lines}\necho $left"], env=env, capture_output=True, text=True, check=True
    )
    assert ran.stdout.strip() == str(left)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Drying Guidance 50 °C for 8–12 h", False),
        ("Drying 50 °C, 8 h - 12 h", False),
        ("Drying 50℃ 8~12h", False),
        ("Drying Guidance 50 °C for 8 h. Print Speed 40-300 mm/s", True),
    ],
)
def test_a_range_of_drying_times_is_held(text: str, said: bool) -> None:
    given = {"dry_temperature": 50, "dry_time": 8}
    assert (set(clear.settings_words(given, text)[0]) == set(given)) is said


def test_a_range_with_a_minus_sign_is_read() -> None:
    said = "Recommended Nozzle Diameter 0.4mm−0.8mm 0.4mm standard nozzle works well."
    clear_of, unclear = clear.settings_words({"min_nozzle_diameter": 0.4}, said)
    assert (list(clear_of), unclear) == (["min_nozzle_diameter"], {})


def test_a_sheets_dry_results_are_not_sent_without_saying_so() -> None:
    text = "Mechanical Properties (dry) Tensile strength (23°C, 50mm/min) 50 MPa ISO 527-1/-2"
    sent = entry("Tensile strength (23°C, 50mm/min) 50 MPa ISO 527-1/-2", 50)
    assert "dry or conditioned" in clear.unclear_entry(sent, text)
    assert clear.unclear_entry({**sent, "condition": "dry"}, text) is None
    assert clear.unclear_entry(sent, text.replace(" (dry)", "")) is None


#: Spectrum's print settings as the database reads them: a block of labels, its footnotes, then a block of values.
LABELS = """GUIDELINE FOR PRINT SETTINGS*
Nozzle temperature
Bed temperature
Active cooling fan
Layer height**
Shell thickness**
Print speed**
Closed chamber
Dry box
Ruby or hardened nozzle
Recommended nozzle
Drying (if wet)
* settings are based on a 0,4 mm nozzle.
** depending on the geometrical complexity
*** at least 12h at 80 using a hot dry air oven
"""
VALUES = """265-290°C
60-80°C
YES (up to 100%)
0.05 - 0.30 mm
0.40 – 2.70 mm
30-70 mm/s
not necessary
recommended
recommended
≥ 0.5 mm
necessary***
"""
TABLE = {
    "min_print_temperature": 265,
    "max_print_temperature": 290,
    "min_bed_temperature": 60,
    "max_bed_temperature": 80,
    "max_fan_speed": 100,
    "min_print_speed": 30,
    "max_print_speed": 70,
    "min_nozzle_diameter": 0.5,
    "dry_temperature": 80,
    "dry_time": 12,
}


def test_a_value_is_paired_with_its_label_across_the_blocks_of_a_table() -> None:
    words, unclear = clear.settings_words(TABLE, LABELS + VALUES + "SUPPORT")
    assert unclear == {}
    assert words["max_print_speed"] == "Print speed** 30-70 mm/s"
    assert words["max_fan_speed"] == "cooling fan YES (up to 100%"
    assert words["dry_time"] == "Drying (if wet) necessary at least 12h at 80"


@pytest.mark.parametrize(
    "text",
    [
        LABELS + VALUES.replace("0.40 – 2.70 mm\n", ""),
        LABELS.replace("Shell thickness**\n", "") + VALUES,
        LABELS + VALUES.replace("30-70 mm/s", "30-70 mm"),
        LABELS + "265-290°C",
    ],
    ids=["a value missing", "a label missing", "another unit", "cut short"],
)
def test_no_row_is_made_of_a_table_that_does_not_fit(text: str) -> None:
    assert clear.rejoined(text) == text
    assert "max_print_speed" in clear.settings_words(TABLE, text)[1]


def test_a_table_in_rows_is_left_as_it_is() -> None:
    text = "Nozzle temperature 230-255°C\nBed temperature 60-80°C\nPrint speed** 30-70 mm/s"
    assert clear.rejoined(text) == text
