# Mechanical type references

A filament with no strength result of its own can be shown what other makers' products of its type
were measured at. The `type_references` table holds that range, and `type_reference_evidence` the
products behind it. The evidence, and the decision to accept makers' differing print settings, are in
[#232](https://github.com/prism3d-app/prism3d-filament-catalog/issues/232).

There are four references: printed tensile strength for plain PLA and plain PETG, X-Y and Z apart.

Neither table is in `catalog.sqlite` yet. Publishing them is a new artifact version, made with the
matching change to Prism3D (see [Publishing](../README.md#publishing)).

## What a reference is

An observed range: the lowest and highest result of the products listed, and how many makers they are
from. It is not a default, a limit or a specification. The makers' nozzle temperature, speed and raster
differ, and some sheets leave them out.

- It is for the type alone. PLA's says nothing of PLA-CF or Silk PLA.
- It is shown only where a filament has no comparable result, as "not measured on this filament".
- It never grades, replaces or holds back a measured result.

## Which products count

[type-references.toml](../type-references.toml) lists them, by hand. The type is not enough to go by:
the catalog's PLA also holds wood-filled, matte and foaming products. List one after reading its sheet,
when all of this holds:

1. It is the type's plain product: not silk, matte, translucent, filled, foaming or toughened.
2. The sheet says its pieces were printed with 100% infill, and nothing says they were annealed.
3. Its tensile strength names its direction, or the sheet gives it for the whole test. An X-Y result
   is by ISO 527 or GB/T 1040. A Z row may leave the standard out, as Polymaker's do.
4. The test is the maker's own. A second brand of one maker, or a sheet with another maker's exact
   numbers, is no further maker.

The file holds no numbers. Each collect run takes them from the catalog's measurements, so a corrected
sheet corrects the range. A product stops counting, and the run says so, when no source lists it, its
type changes, or its sheet no longer has the words it was listed for.

**At least five independent makers** are needed. With fewer, there is no reference.

## Left unknown

- **Shore hardness.** For TPU, hardness is what tells products apart: the plain ones run from 60A to
  100A, which says nothing of one of them. The catalog keeps no standard, dwell time or specimen for
  it, and few makers state it for PLA or PETG.
- **Flexural strength.** Plain PLA and PETG have nearly as many makers as for tensile strength. It could
  follow once each sheet is read for it.
- **Impact strength.** Charpy and Izod, notched and unnotched, are different tests, each with fewer
  makers. J/m is not converted to kJ/m² without the specimen's width.
- **Other types.** Reinforced, silk and matte types have too few makers, or vary too much in what they
  are filled with.
