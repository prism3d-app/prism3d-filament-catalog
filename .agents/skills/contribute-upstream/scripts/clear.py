"""Which of a sheet's values are clear enough to send with nobody reading the sheet.

The database's own check finds that a number is on the sheet, not that it is the right one. What a person
caught when they read the sheets of what was sent until December 2026 is a rule here: a value one of them
meets waits for a person. They ask too often rather than too seldom.
"""

import itertools
import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

#: The two impact tests, whose results differ, and what an entry says when the sheet names neither.
_impact_test = re.compile(r"izod|charpy", re.IGNORECASE)
NO_IMPACT_TEST = "The source does not say whether the test was Izod or Charpy."
#: A mark that sends the reader to a footnote, which may say how the pieces were made or annealed.
_footnote = re.compile(r"[*†‡¹²³]")
_anneal = re.compile(r"anneal|temper(?:ed|n)|getempert|heat[- ]treat", re.IGNORECASE)
#: What speaks of no annealed piece: a glass print bed, Amolen's "No annealing was applied", Polymaker's "Annealing
#: setting -", which is none, and Bambu Lab's advice on annealing a print, whose sheets say so of the pieces where
#: they were annealed. The text of some of those has spaces and lost letters in its words: "I f annealing treatment
#: is reuired f or the printed parts".
_no_anneal = re.compile(
    r"\btempered glass|\bNo annealing was applied\b|\bannealing settings?\s*[:：]?\s*[-–](?!\s*\d)"
    r"|\bIt.?s not recommended to anneal prints of [^.]*\.(?:\s*If you do want to anneal them,[^.]*\.)?"
    r"|\bWhen drying the filament and annealing the prints\b"
    r"|\bI ?f annealing treatment is re\w*ired f ?or the printed parts,.{0,700}?\bor annealing models\b",
    re.IGNORECASE,
)
#: Fiberon's label for how to anneal a print, and the "N/A" after how to dry it, where it is not to be.
_anneal_label = re.compile(r"\bAnnealing temp\. and time\b", re.IGNORECASE)
_anneal_none = re.compile(r"\d\s*°\s*C\s*/\s*\d+\s*H\s+N/A\b", re.IGNORECASE)
#: Polymaker's list of how its pieces were made, and its advice on annealing a print. A sheet of its whose pieces
#: were annealed says so beside the results, so by the operator's decision a list without it leaves them as printed.
_making = re.compile(
    r"\bHOW TO MAKE SPECIMENS Printing temperature (?:(?!anneal).){0,200}?\bCooling fan\b", re.IGNORECASE
)
_anneal_advice = re.compile(
    r"\bIt is recommended to anneal the printed part right after the printing process\b"
    r"|\bAnnealing settings?:? \d+\s*[°˚]\s*C for \d+\s*h\b",
    re.IGNORECASE,
)
#: A sheet saying how all its pieces were annealed, as Bambu Lab's and Fiberon's do.
_all_annealed = re.compile(
    r"\bAll (?:the )?specimens were (annealed(?: and dried)?) at (\d+)\s*[°˚]\s*C for (\d+)\s*h(?:ours?)?\b"
)
#: Amolen's pages, of all their pieces: "measured using specimens printed in the XY direction at 100% infill, with a
#: 0.4mm nozzle, dried at 50°C for 6 hours prior to testing. No annealing was applied."
_dried_only = re.compile(
    r"\bAll mechanical properties were measured using specimens printed [^°]{0,100}"
    r"\bdried at (\d+)\s*°\s*C for (\d+) hours prior to testing\. No annealing was applied\b"
)
#: A sheet with pieces kept two ways, as Fiberon's "immerged in water at 60°C for 48h prior to testing".
_soaked = re.compile(r"\bimmer[gs]ed in water\b", re.IGNORECASE)
#: A sheet with results of pieces that were not annealed.
_as_printed = re.compile(r"\bas[- ]printed\b|\b(?:un|not )annealed\b", re.IGNORECASE)
#: Siraya Tech's table with a column for each, the first of pieces not annealed: "Measure (unannealed) Measure
#: (annealed) Method". It ends where the next begins.
_first_unannealed = re.compile(
    r"\bproperties (?:\(method\) )?(?:measure )?\(?unannealed\)? (?:(?:measure )?\(?annealed\)? )?method "
    r"(.*?)(?=\b(?:other|mechanical) properties\b|$)",
    re.IGNORECASE,
)
#: What a label may have a number in: its load.
_label_load = re.compile(r"\([^)]*\)|@\s*\d+(?:\.\d+)?\s*mp\s?a\b", re.IGNORECASE)
_number = re.compile(r"\d+(?:[.,]\d+)*")
#: The numbers of a row that are no result: a standard's, a load, a temperature, a rate, a thickness, a
#: test's own direction, and the unit's.
_NOT_RESULTS = (
    r"(?:\b|(?<=[A-Z]))(?:DIN|EN|ISO|ASTM|GB\s*/?\s*T|IEC|JIS|UL|BS|NF)\s*(?:EN\s*|ISO\s*)*[A-Z]?\s*\d+(?:[-/:.]\s*-?\w+)*(?:\s+1e[AU]\b)?",
    r"\b[DE]\s?\d{3,4}(?:-\w+)?\b",
    r"\bTy(?:pe?|p)\.?\s*\w+",
    r"\d+(?:[.,]\d+)?\s*(?:k?J/m\s?[2²]|N/mm\s?[2²]|g/cm\s?[3³]|mm/min|mm/s|kg/cm\s?[2²]|°\s*C?/h)",
    r"(?:k?J/m|N/mm|g/cm|kg/cm)\s?\^?[2²3³]",
    r"[@(]?\s*\d+(?:[.,]\d+)?\s*(?:MPa|psi|kgf?|N|mm)\b\)?",
    r"[@(,]\s*[-+]?\d+\s*[°º]\s*[CF]\)?",
    r"\b\d+\s*[x×]\s*\d+\s*[x×]\s*\d+(?:\s*mm)?",
    r"\d+\s*℃\s*/\s*h",
    r"\(\s*\d+\s*°\s*\)",
)
#: A load as FormFutura writes it: "HDT B (0.45mn/m2) 63°C".
_load = re.compile(r"[@(]?\s*\d+[.,]\d+\s*(?:MPa|MN/\s?m\s?[2²])\)?", re.IGNORECASE)
_HALVES = {"impact_strength": "whole", "impact_strength_notched": "notched"}
#: Bambu Lab's row of two results: "Impact Strength (X-Y) ISO 179 31.5 ± 2.2 kJ/m²; 6.2 ± 1.8 kJ/m² (notched)".
_whole_and_notched = re.compile(
    r"(?P<whole>\d+(?:\.\d+)?\s*±\s*\d+(?:\.\d+)?\s*kJ/\s?m²)\s*[;；]?\s*"
    r"(?P<notched>\d+(?:\.\d+)?\s*±\s*\d+(?:\.\d+)?\s*(?:kJ/\s?m²)?)\s*[(（]notched[)）]",
    re.IGNORECASE,
)
#: Siddament's table with a column for the pieces printed flat and one for those tested across their layers:
#: "P R O P E R T Y X Y Z U N I T M E T H O D Tensile strength 45.5 ± 2 21 ± 2 MPa GB/T 1040". A dash is no result.
_flat_and_upright = re.compile(r"\bX\s?Y\s+Z\s+U\s?N\s?I\s?T\b", re.IGNORECASE)
_two_results = re.compile(
    r"(?P<XY>\d+(?:\.\d+)?\s*±\s*\d+(?:\.\d+)?)\s+(?P<Z>\d+(?:\.\d+)?\s*±\s*\d+(?:\.\d+)?|[-–—])(?=\s)"
)
_not_results = re.compile("|".join(_NOT_RESULTS), re.IGNORECASE)
#: What the text of any sheet has: a temperature or a strength. One that is a picture has none, nor has the shop's
#: page that comes for some of ROSA3D's.
_measured = re.compile(r"\d\s*(?:°|º|˚|℃|MPa\b)", re.IGNORECASE)
#: The room's temperature, a condition in the row of a result that is none: "ISO 180 23℃ KJ/m2 10±3".
_room = re.compile(r"(?<![\d.,-])2[0-5]\s*(?:°\s*C|℃)")
_condition = re.compile(r"\d\s*(?:°|℃)|mm/min|mm/s", re.IGNORECASE)
#: A sheet saying how its pieces lay as they were printed.
_orientation = re.compile(r"orientation|print(?:ing)? direction|build direction", re.IGNORECASE)
#: One that says it for all of them, as 3DXTech's "Specimen Orientation: XY Flat".
_all_flat = re.compile(r"\bSpecimen Orientation:\s*X-?Y\b", re.IGNORECASE)
#: The units of a result that is a temperature: a softening or a heat deflection.
_DEGREES = ("°C", "°F")
#: A heat deflection temperature at each of its two loads.
_LOADS = {"heat_deflection_045", "heat_deflection_18"}
_edge = re.compile(r"\bX\s*[-‐–]?\s*Z\b|\bon[- ]edge\b", re.IGNORECASE)

_moulded = re.compile(r"\bmou?lded\b|\binjection\b", re.IGNORECASE)
_kept = re.compile(r"\bdry\b|\bconditioned\b", re.IGNORECASE)
#: The same of all results under a heading, as Spectrum's PA6 Low Warp has it.
_all_kept = re.compile(r"\bMechanical Properties \((?:dry|conditioned)\)", re.IGNORECASE)
#: Results of the plastic before it foams, as FormFutura's "Mechanical properties (unfoamed)": a print of it is weaker.
_unfoamed = re.compile(r"\bunfoamed\b", re.IGNORECASE)

#: The most a filament's notched impact is taken for, in kJ/m²: Inslogic's PEEK is given as 140, where others'
#: are 7 and 12, as if it were J/m.
MOST_NOTCHED = 100
#: The most a modulus is taken for, in MPa: Inslogic's PA6-GF25 is given as 16,596, more than any carbon fiber nylon.
MOST_MODULUS = 15_000
#: How an entry says its piece was not annealed, where the sheet has results of pieces that were.
NOT_ANNEALED = "not annealed"
#: What a unit of stiffness is in MPa.
_IN_MPA = {"MPa": 1.0, "GPa": 1000.0, "psi": 0.00689476, "ksi": 6.89476}

#: The numbers of each kind of test's standards: ISO's, ASTM's and GB/T's.
_TESTS = {
    "pull": r"527|37|1798|D\s?638|D\s?882|D\s?412|1040",
    "bend": r"178|D\s?790|9341",
    "impact": r"179|180|D\s?256|D\s?6110|D\s?4812|1043|1843",
    "deflection": r"75|D\s?648|1634",
    "softening": r"306|D\s?1525|1633",
}
_tests = {
    kind: re.compile(rf"(?:\bISO\s*|\bGB\s*/?\s*T\s*|\bASTM\s*|\b(?=D))(?:{numbers})(?!\d)", re.IGNORECASE)
    for kind, numbers in _TESTS.items()
}
#: The kind of test each property is measured in, by what its name starts with.
_TESTED_IN = {
    "tensile_": "pull",
    "elongation_": "pull",
    "flexural_": "bend",
    "impact_": "impact",
    "heat_deflection_": "deflection",
    "vicat_": "softening",
}

#: What a sheet calls each setting. One of another's words between a label and its number means the
#: number may be the other's.
WORDS = {
    "print_temperature": r"nozzle|extru\w*|hot[- ]?end|print(?:ing)?\s+temp\w*|düse\w*|drucktemperatur",
    "bed_temperature": r"\bbed\b|build\s*plate|platform|heated\s+plate|druckbett|heizbett",
    "chamber_temperature": r"chamber|enclosure|bauraum",
    "fan_speed": r"\bfans?\b(?:\s+speed)?|cooling|lüfter\w*",
    "print_speed": r"(?:print(?:ing)?|travel)\s*speed|\bspeed\b|geschwindigkeit",
    "dry": r"\bdry\w*|trockn\w*",
    "density": r"densit\w*|specific\s+gravity|dichte",
}
#: What a sheet calls a setting it may give one number for. Another speed, as of retraction, is not one.
_LABELS = {
    "fan_speed": r"(?:cooling\s+)?fan(?:\s+(?:speed|size|cooling))?",
    "print_speed": r"print(?:ing)?\s+speed",
}
#: A fan that stays off, which is no speed at all. "off for the first few layers" and "off or very low" say more.
_fan_off = re.compile(r"\bfan(?:\s+speed)?\s*[:：]?\s*off\b(?!\s+(?:or|for|in|during|at)\b)", re.IGNORECASE)
#: Speeds given for each range of the nozzle's temperature: SUNLU's "Speed mm/s 250-270 50-100 270-290 100-200" and
#: Inslogic's "Printing Speed 240-250 °C at 50-100 mm/s 250-260 °C at 100-200 mm/s".
_AT_HEAT = (
    r"[1-4]\d\d\s*[-–]\s*[1-4]\d\d\s*(?:°\s*C|℃)?\s*(?:at|[,，])?\s*"
    r"([≤≦<＜]\s*\d+|\d+\s*[-–]\s*\d+)(?![\d.,]*\d|\s*(?:°|℃|%))\s*(?:mm/s)?"
)
_speeds_by_heat = re.compile(
    rf"(?<!retraction )(?<!travel )\bspeed\s*(?:\(?mm/s\)?)?\s*((?:{_AT_HEAT}\s*)+)(?!\s*[≤≦<＜]?\d)", re.IGNORECASE
)
_at_heat = re.compile(_AT_HEAT, re.IGNORECASE)
#: eSUN's row of labels before a row of values, whose units tell them apart: "Fan Speed Printing Speed 190-230℃
#: 45-60°C 100% 40-100mm/s".
_speed_after_labels = re.compile(
    r"\bprinting speed\s+(?:\d+\s*-\s*\d+\s*(?:°\s*C|℃)\s*){2}(?:\d+\s*-\s*)?\d+\s*%\s*(\d+\s*-\s*\d+)\s*mm/s",
    re.IGNORECASE,
)
#: The nozzles a sheet names by size: "Nozzle Size 0.2, 0.4 (recommended), 0.6 mm", "Nozzle: ≥ 0.15mm",
#: "Nozzle .4 mm or larger" and "nozzle diameter 0.4-1.0 mm". "Based on a 0.4 mm nozzle" is about its settings.
_nozzles = re.compile(
    r"\bnozzle(?:\s+(?:size|diameter))?\s*[:：]?\s*"
    r"(?:≥\s*(?P<least>\d*\.?\d+)|(?P<larger>\d*\.\d+)\s*mm\s+or\s+larger"
    r"|(?<=[ezr:： ])(?P<sizes>\d*\.\d+(?:\s*mm)?(?:\s*\(\s*recommended\s*\))?"
    r"(?:\s*(?:[,，/–-]|to)\s*\d*\.\d+(?:\s*mm)?(?:\s*\(\s*recommended\s*\))?)+))",
    re.IGNORECASE,
)
#: What makes one number the most of a range.
_LIMIT = r"[<≤＜]|up\s+to|max(?:imum)?\b\.?"
#: The labels of Spectrum's table of print settings, and what the value of each has. Some of its sheets are read
#: without the spaces between words.
_ROWS = [
    (re.compile(rf"(?:{label})\W*$", re.IGNORECASE), re.compile(value, re.IGNORECASE))
    for label, value in (
        (r"(?:nozzle|bed) ?temperature(?: - (?:standard|high) speed)?", r"\d\s*°\s*C"),
        (r"active ?cooling ?fan", r"\d\s*%|^(?:yes|no|off)\b"),
        (r"(?:layer ?height|shell ?thickness|recommended ?nozzle)", r"\d\s*mm$"),
        (r"print ?speed", r"\d\s*mm/s"),
        (r"closed ?chamber|dry ?box|ruby ?or ?hardened ?nozzle|drying \(if wet\)|adhesive", r"^[^\d]+$"),
    )
]
_first_row = re.compile(r"nozzle ?temperature", re.IGNORECASE)
#: A footnote, and its mark after a value: "*** at least 4h at 60°C using a hot dry air oven", "recommended***".
_note = re.compile(r"(\*+)\s*(?=[^\s*])(.+)")
_marks = re.compile(r"\*+$")
#: How far a setting's numbers may be from its label, in characters.
MOST_APART = 120


def _values(text: str) -> list[float]:
    return [float(each.replace(",", ".")) for each in _number.findall(text) if len(re.findall(r"[.,]", each)) < 2]


#: Why a value waits when no person needs to decide on it: a link the database lacks, or a rule this file does.
NO_LINK = "the database links no sheet for this filament"
OTHER_SHEET = "read from another sheet than the database links"
NO_TEXT = "its sheet is a picture, or a page without it: there is no text to check it against"
ANNEALED = "the sheet speaks of annealing: were these pieces annealed?"
CONDITION = "a test condition is part of the standard's name"
NO_DIRECTION = "the sheet says how its pieces lay, and the value has no direction"
OTHER_NUMBER = "its row has another number"
NOT_LOOKED_FOR = "the sheet's words for it are not looked for"
ONE_NUMBER = "the sheet gives one number, not a range: is it a minimum, a maximum or neither?"
NO_WORDS = "no plain label and number for it in the sheet's text"
WAITING = (
    NO_LINK,
    OTHER_SHEET,
    NO_TEXT,
    ANNEALED,
    CONDITION,
    NO_DIRECTION,
    OTHER_NUMBER,
    NOT_LOOKED_FOR,
    ONE_NUMBER,
    NO_WORDS,
)


def other_sheet(linked: str | None, read: str) -> str | None:
    """Why nothing of the sheet ``read`` is clear: the database links none for the filament, or another file."""
    if not linked:
        return NO_LINK
    names = {PurePosixPath(urlsplit(url).path).name for url in (linked, read)}
    return None if len(names) == 1 else OTHER_SHEET


def annealed_as(text: str) -> str | None:
    """How the sheet says all its pieces were annealed, as the database has it of such sheets
    ("annealed and dried at 55 °C for 8 h"); ``None`` when it does not say, or says it two ways."""
    said = {f"{how} at {heat} °C for {hours} h" for how, heat, hours in _all_annealed.findall(" ".join(text.split()))}
    return said.pop() if len(said) == 1 else None


def dried_as(text: str) -> str | None:
    """How the sheet says all its printed pieces were dried, when it says none was annealed."""
    said = _dried_only.search(" ".join(text.split()))
    return f"dried at {said[1]} °C for {said[2]} h, {NOT_ANNEALED}" if said else None


def _not_annealed(entry: Mapping[str, Any], text: str) -> bool:
    """Whether the entry is the first number of its row, in a table whose first column is of pieces not annealed."""
    value, tables = float(entry["value"]), _first_unannealed.findall(" ".join(text.split()))
    for part in str(entry["source_quote"]).split("…"):
        row = " ".join(part.split())
        found = next((each for each in _number.finditer(_blank_loads(row)) if _values(each[0]) == [value]), None)
        if found is None or found.start() == 0 or _number.search(_blank_loads(row)[: found.start()]):
            continue
        return any(row[: found.end()].lower() in table.lower() for table in tables)
    return False


def _blank_loads(row: str) -> str:
    """A row without the numbers in its label, each other character where it was."""
    return _label_load.sub(lambda load: " " * len(load[0]), row)


def conditioned(entry: dict[str, Any], text: str) -> dict[str, Any]:
    """An entry with how the sheet says its piece was annealed: as all of them were, when it was printed, or not
    at all, when it is of that column. What the sheet leaves open stays so: of pieces kept two ways, one whose
    row says neither, and of a sheet with pieces as printed too, one it does not call annealed."""
    specimen = entry.get("specimen") or {}
    if _not_annealed(entry, text):
        return {**entry, "specimen": {**specimen, "conditioning": NOT_ANNEALED}}
    printed = specimen.get("process") == "printed"
    if printed and (dried := dried_as(text)):
        return {**entry, "specimen": {**specimen, "conditioning": dried}}
    how = annealed_as(text)
    kept = entry.get("condition") or not _soaked.search(text)
    annealed = not _as_printed.search(text) or "(annealed)" in str(entry["source_quote"])
    said = how and printed and kept and annealed
    return {**entry, "specimen": {**specimen, "conditioning": how}} if said else entry


def _speaks_of_annealing(text: str) -> bool:
    """Whether the sheet may say of its pieces that they were annealed."""
    text = _no_anneal.sub(" ", " ".join(text.split()))
    if _anneal_none.search(text):
        text = _anneal_label.sub(" ", text)
    if _making.search(text):
        text = _anneal_advice.sub(" ", text)
    return _anneal.search(text) is not None


def _own_half(entry: Mapping[str, Any]) -> str:
    """The entry's quote, with only its own result of a row that has two."""
    quote = str(entry["source_quote"])
    if entry["property"] in _HALVES:
        quote = _whole_and_notched.sub(lambda both: both[_HALVES[entry["property"]]], quote)
    if entry["direction"] in ("XY", "Z") and _flat_and_upright.search(quote):
        quote = _two_results.sub(lambda both: both[entry["direction"]], quote)
    return quote


def _undirected(entry: Mapping[str, Any], text: str) -> bool:
    """Whether the sheet says how its printed pieces lay and the entry does not. A moulded piece has no direction,
    and a temperature goes without one, as the database has nearly all of its own: sheets rarely give it."""
    if entry["direction"] != "unknown" or entry["unit"] in _DEGREES:
        return False
    return (entry.get("specimen") or {}).get("process") != "moulded" and _orientation.search(text) is not None


def unclear_entry(entry: Mapping[str, Any], text: str) -> str | None:
    """Why a person should look at an entry before it is sent, or ``None``. ``text`` is the sheet's."""
    quote, standard = _own_half(entry), str(entry.get("standard") or "")
    if _footnote.search(re.sub(r"m\s?[²³]", "", quote)):
        return "its row has a footnote"
    if not (entry.get("specimen") or {}).get("conditioning") and _speaks_of_annealing(text):
        return ANNEALED
    if _unfoamed.search(text):
        return "the sheet's results are of the plastic before it foams"
    if (why := _unsaid(entry, quote)) is not None:
        return why
    if _all_kept.search(text) and entry["unit"] not in _DEGREES and not entry.get("condition"):
        return "the sheet says how its pieces were kept, dry or conditioned, and the entry does not"
    if _another_test(entry["property"], standard):
        return "its standard is another kind of test's"
    if _condition.search(standard):
        return CONDITION
    if _undirected(entry, text):
        return NO_DIRECTION
    if _edge.search(quote):
        return "its direction may be on edge (XZ) or upright (Z)"
    if entry["unit"] not in _DEGREES and not _plain(entry, _room.sub(" ", quote)):
        return OTHER_NUMBER
    if entry["unit"] in _DEGREES and not _plain(entry, _load.sub(" ", quote)):
        return OTHER_NUMBER
    return _too_much(entry)


def _another_test(name: str, standard: str) -> bool:
    """Whether the standard names another kind of test than the property's, as Siraya Tech's Fibreheart ABS HT HF gives
    its bending strength by ISO 179, an impact test, and Snapmaker's PLA Translucent by "ISO 179, GB/T 9341", of
    which only the second is right. One not known here is no reason to hold."""
    own = next((kind for start, kind in _TESTED_IN.items() if name.startswith(start)), None)
    named = {kind for kind, pattern in _tests.items() if pattern.search(standard)}
    return own is not None and bool(named - {own})


def _too_much(entry: Mapping[str, Any]) -> str | None:
    """Why the sheet's own number is more than a filament's is likely to be, or ``None``."""
    name, value, unit = entry["property"], float(entry["value"]), entry["unit"]
    if name == "impact_strength_notched" and unit == "kJ/m2" and value >= MOST_NOTCHED:
        return f"a notched impact of {MOST_NOTCHED} kJ/m² or more: is it in J/m?"
    if name.endswith("_modulus") and value * _IN_MPA.get(unit, 0) > MOST_MODULUS:
        return f"a modulus above {MOST_MODULUS} MPa, more than a filament's is likely to be"
    return None


def swapped_loads(entries: Sequence[Mapping[str, Any]]) -> list[int]:
    """Which entries say the plastic bends at a lower temperature under the lighter load, 0.45 MPa, than under
    1.8 MPa: one of the two is not what it says, as Polymaker's PolySupport for PA12's 43 and 53 °C are not."""
    pairs: dict[tuple[str, ...], dict[str, int]] = {}
    for at, each in enumerate(entries):
        pieces = tuple(str(each.get(name)) for name in ("direction", "condition", "specimen", "unit"))
        pairs.setdefault(pieces, {}).setdefault(each["property"], at)
    both = [(of["heat_deflection_045"], of["heat_deflection_18"]) for of in pairs.values() if of.keys() >= _LOADS]
    return [at for pair in both if entries[pair[0]]["value"] < entries[pair[1]]["value"] for at in pair]


def _unsaid(entry: Mapping[str, Any], quote: str) -> str | None:
    """What the row says of its test pieces and the entry does not, or ``None``."""
    if _moulded.search(quote) and (entry.get("specimen") or {}).get("process") != "moulded":
        return "its row says the pieces were moulded, and the entry does not"
    if _kept.search(quote) and not entry.get("condition"):
        return "its row says how the pieces were kept, dry or conditioned, and the entry does not"
    return None


def laid(entry: dict[str, Any], text: str) -> dict[str, Any]:
    """An entry with the direction the sheet gives all its printed pieces, when its row gives none."""
    printed = (entry.get("specimen") or {}).get("process") == "printed"
    return (
        {**entry, "direction": "XY"}
        if printed and entry["direction"] == "unknown" and _all_flat.search(text)
        else entry
    )


def noted(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry with a note when neither its row nor a standard says which impact test it was, as on Amolen's pages.
    The database takes a result without a standard, and Izod and Charpy results are not to be compared."""
    said = entry.get("standard") or _impact_test.search(entry["source_quote"])
    return entry if said or not entry["property"].startswith("impact_strength") else {**entry, "notes": NO_IMPACT_TEST}


def _plain(entry: Mapping[str, Any], quote: str) -> bool:
    """Whether the row's only numbers are the entry's own."""
    own = [float(entry[name]) for name in ("value", "plus_minus") if entry.get(name) is not None]
    # The result first, as a rule below may take it for a load or a temperature.
    rest = quote
    for value in own:
        found = next((each for each in reversed(list(_number.finditer(rest))) if _values(each[0]) == [value]), None)
        if found is None:
            return False
        rest = f"{rest[: found.start()]} {rest[found.end() :]}"
    return not _number.search(_not_results.sub(" ", rest))


#: How a sheet's test pieces were printed, as SUNLU's "Test specimens were printed at a printing speed of 50-200
#: mm/s": no setting it recommends.
_pieces = re.compile(r"\bspecimens?\b[^.\n]{0,40}\bprinted\b(?:[^.]|\.(?=\d))*", re.IGNORECASE)


def words_of(name: str, values: list[float], text: str) -> str | None:
    """Where the sheet gives a setting its ``values``: from its label to the last of them, when no other
    number and no other setting's label is between; ``None`` when it is nowhere so plain."""
    text = _pieces.sub(". ", text)
    others = [words for each, words in WORDS.items() if each != name]
    for label in re.finditer(WORDS[name], text, re.IGNORECASE):
        after = text[label.end() : label.end() + MOST_APART]
        found = list(_number.finditer(after))[: len(values)]
        if [value for each in found for value in _values(each[0])] != values:
            continue
        # "50 °C for 8–12 h" gives no one time to dry it for.
        if name == "dry" and re.match(
            r"\s*(?:h(?:ours?)?|°\s*C|℃)?\s*(?:[-‐–—~～]|to\b)\s*\d", after[found[-1].end() :]
        ):
            continue
        between = after[: found[-1].end()]
        if not any(re.search(words, between, re.IGNORECASE) for words in others):
            tail = re.match(r"\s*(?:°\s*[CF]?|℃|%|mm/s|h\w*|g/cm\s?[3³])?", after[found[-1].end() :])
            return " ".join((label[0] + between + (tail[0] if tail else "")).split())
    return None


def one_number(field: str, value: float, text: str, limit: bool) -> str | None:
    """Where the sheet gives a setting one number, right after its label: the most of it when ``limit``
    ("Printing Speed < 250 mm/s"), or all of it ("Fan Speed 100%"). ``None`` when nowhere, and when it gives
    the setting another number too, as for how its test pieces were printed."""
    lead = rf"[\s:：|]*(?:\[[^\]]*\]\s*)?(?:yes\s*\(\s*)?({_LIMIT})?\s*"
    given = re.compile(
        rf"(?<![\w-])(?:{_LABELS[field]}){lead}(\d+(?:[.,]\d+)?)(?:\s*(?:%|\(?mm/s\)?))?(\s*[-‐–—−~(*](?!\s?based\b)|\d)?",
        re.IGNORECASE,
    )
    found = [each for each in given.finditer(text) if bool(each[1]) or not limit]
    same = all(_values(each[2]) == [value] and bool(each[1]) == limit and not each[3] for each in found)
    return " ".join(found[0][0].split()) if found and same else None


def fan_off(text: str) -> str | None:
    """Where the sheet says the fan stays off."""
    found = _fan_off.search(" ".join(text.split()))
    return found[0] if found else None


def speeds(ends: Mapping[str, float], text: str) -> str | None:
    """Where the sheet gives the print speeds by the nozzle's temperature, or after its other settings, when the
    least and the most of them are ``ends``, a ``min`` and a ``max``. ``None`` when nowhere, and when it gives two."""
    text = " ".join(_pieces.sub(". ", text).split())
    given: dict[str, list[str]] = {}
    for table in _speeds_by_heat.finditer(text):
        given[table[0].strip()] = _at_heat.findall(table[1])
    for row in _speed_after_labels.finditer(text):
        given[row[0]] = [row[1]]
    if not given:
        return None
    for ranges in given.values():
        lows = [_values(each)[0] for each in ranges if len(_values(each)) == 2]
        said = {"max": max(_values(each)[-1] for each in ranges)}
        if len(lows) == len(ranges):
            said["min"] = min(lows)
        if said != dict(ends):
            return None
    return next(iter(given))


def least_nozzle(value: float, text: str) -> str | None:
    """Where the sheet names the nozzles to print with, when the smallest of them is ``value``."""
    found = list(_nozzles.finditer(" ".join(text.split())))
    least = [min(float(each) for each in re.findall(r"\d*\.?\d+", one[1] or one[2] or one[3])) for one in found]
    return found[0][0].strip() if found and set(least) == {value} else None


def _kind(line: str) -> re.Pattern[str] | None:
    """What the value of the row with this label has, when the line is one of the labels and nothing more."""
    return next((kind for label, kind in _ROWS if label.match(line)), None)


def _blocks(lines: list[str]) -> tuple[list[str], list[str]]:
    """The labels of a table of print settings that stand in one block, and the lines after them."""
    start = next((at for at, line in enumerate(lines) if _first_row.match(line) and _kind(line)), len(lines))
    labels = list(itertools.takewhile(_kind, lines[start:]))
    return labels, lines[start + len(labels) :]


def _fits(label: str, value: str) -> bool:
    kind = _kind(label)
    return kind is not None and kind.search(value) is not None


def rejoined(text: str) -> str:
    """The text with the rows of a table whose labels it gives in one block and whose values in another, as it
    gives those of Spectrum's print settings. A value stands beside its label in the table, so the first is the
    first's. When one is not of its label's kind, a line is missing and no row is added."""
    labels, rest = _blocks([each for line in text.splitlines() if (each := " ".join(line.split()))])
    notes = {each[1]: each[2] for line in rest if (each := _note.match(line))}
    rows = list(zip(labels, (line for line in rest if not line.startswith("*")), strict=False))
    if len(rows) < len(labels) or not all(_fits(*row) for row in rows):
        return text
    told = [f"{label} {_marks.sub(lambda mark: ' ' + notes.get(mark[0], ''), value)}" for label, value in rows]
    return "\n".join([text, *told])


def _ends(field: str, settings: Mapping[str, float]) -> dict[str, float]:
    return {end: settings[name] for end in ("min", "max") if (name := f"{end}_{field}") in settings}


def settings_words(settings: Mapping[str, float], text: str) -> tuple[dict[str, str], dict[str, str]]:
    """For each setting, the sheet's words that give it, and for each other why a person should look."""
    # Siraya Tech writes a range with a minus sign, "0.4mm−0.8mm".
    text = rejoined(text.replace("−", "-"))
    clear: dict[str, str] = {}
    unclear: dict[str, str] = {}
    for name in settings:
        field = re.sub(r"^(?:min|max)_", "", name)
        ends = [settings[each] for each in (f"min_{field}", f"max_{field}") if each in settings]
        if field in ("dry_temperature", "dry_time"):
            both = [settings[each] for each in ("dry_temperature", "dry_time") if each in settings]
            words = words_of("dry", both, text) or words_of("dry", both[::-1], text)
        elif name == "min_nozzle_diameter":
            words = least_nozzle(settings[name], text)
        elif field not in WORDS:
            unclear[name] = NOT_LOOKED_FOR
            continue
        elif field == "print_speed" and (table := speeds(_ends(field, settings), text)) is not None:
            words = table
        elif field in _LABELS and len(ends) == 1 and name.startswith("max_"):
            words = one_number(field, ends[0], text, limit=True)
        elif field == "fan_speed" and len(ends) == 2 and ends[0] == ends[1]:
            words = one_number(field, ends[0], text, limit=False) or (fan_off(text) if ends[0] == 0 else None)
        elif field != "density" and (len(ends) < 2 or ends[0] == ends[1]):
            unclear[name] = ONE_NUMBER if _measured.search(text) else NO_TEXT
            continue
        else:
            words = words_of(field, ends or [settings[name]], text)
        if words is None:
            unclear[name] = NO_WORDS if _measured.search(text) else NO_TEXT
        else:
            clear[name] = words
    return clear, unclear


def above_most(settings: Mapping[str, float], has: Mapping[str, Any]) -> dict[str, str]:
    """Each setting above the most the database has for it, as a drying temperature above its
    ``max_dry_temperature``, which its validation refuses: one of the two is wrong. The time to dry it for goes
    with its temperature, so it is not sent without."""
    above = {
        name: f"the database's `max_{name}` is {most}, which is less"
        for name, value in settings.items()
        if (most := has.get(f"max_{name}")) is not None and value > most
    }
    if "dry_temperature" in above and "dry_time" in settings:
        above.setdefault("dry_time", "it is the time for a `dry_temperature` that is not sent")
    return above


def below_least(settings: Mapping[str, float], has: Mapping[str, Any]) -> dict[str, str]:
    """Each maximum below the least the database has for it, as a sheet's "Printing Speed < 100 mm/s" where
    the database's least is 150: one of the two is wrong."""
    return {
        name: f"the database's `{least}` is {has[least]}, which is more"
        for name, value in settings.items()
        if name.startswith("max_")
        and has.get(least := name.replace("max_", "min_", 1)) is not None
        and value < has[least]
    }
