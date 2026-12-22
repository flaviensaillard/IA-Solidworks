"""ISO 286 fit-zone resolution from the user-supplied CSV evidence.

Only the designations present in the targeted 19-report corpus (E8, H7, g6)
are enabled. The numeric values are read from the bundled copies of the supplied
ISO 286-1:2010 tables; no invalid SolidWorks FIT limits are treated as numbers.
"""

from __future__ import annotations

import csv
from functools import lru_cache
import hashlib
from importlib.resources import files
import io
import math
from typing import Any

ISO_286_1_2010 = "ISO 286-1:2010"

# SHA-256 values are for the exact uploaded CSV byte streams. Keeping both the
# original attachment names and their hashes makes the source traceable after
# bundling/renaming the files for Python packaging.
_SOURCE_FILES = {
    "it_grades": {
        "resource_name": "iso286_it_grades_2010.csv",
        "attachment_name": "iso286_it_grades (1).csv",
        "sha256": "73b764239358fde99a518d023ad5da43fe7f7e63970ea950f857fe5d962153a7",
    },
    "fundamental_deviations": {
        "resource_name": "iso286_fundamental_deviations_2010.csv",
        "attachment_name": "iso286_1_fundamental_deviations_all.csv",
        "sha256": "327bed2a3d5b95c9511172f5a66e5225b6841c0ad91d3b30704545313a13d29e",
    },
}
_SUPPORTED_DESIGNATIONS = {
    ("hole", "E8"): ("E", 8, "EI"),
    ("hole", "H7"): ("H", 7, "EI"),
    ("shaft", "g6"): ("g", 6, "es"),
}


class ISO286ResolutionError(ValueError):
    """Raised when a FIT designation cannot be resolved from supported data."""


def _read_table(source_key: str) -> tuple[list[dict[str, str]], str]:
    source = _SOURCE_FILES[source_key]
    resource = files("solidworks_review").joinpath("data", source["resource_name"])
    payload = resource.read_bytes()
    actual_hash = hashlib.sha256(payload).hexdigest()
    if actual_hash != source["sha256"]:
        raise RuntimeError(
            f"La table embarquée {source['resource_name']} ne correspond pas à son empreinte source attendue"
        )
    text = payload.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    if not rows:
        raise RuntimeError(f"La table embarquée {source['resource_name']} est vide")
    return rows, actual_hash


@lru_cache(maxsize=1)
def _tables() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    return _read_table("it_grades")[0], _read_table("fundamental_deviations")[0]


def _finite_csv_number(value: Any, *, field: str) -> float:
    if not isinstance(value, str) or not value.strip():
        raise ISO286ResolutionError(f"La donnée ISO 286 {field} est absente.")
    try:
        number = float(value)
    except ValueError:
        raise ISO286ResolutionError(f"La donnée ISO 286 {field} n'est pas numérique.") from None
    if not math.isfinite(number):
        raise ISO286ResolutionError(f"La donnée ISO 286 {field} n'est pas finie.")
    return number


def _matching_size_row(
    rows: list[dict[str, str]], nominal_mm: float
) -> tuple[dict[str, str], float, float]:
    for row in rows:
        lower = _finite_csv_number(row.get("min_exclusive_mm"), field="min_exclusive_mm")
        upper = _finite_csv_number(row.get("max_inclusive_mm"), field="max_inclusive_mm")
        if nominal_mm > lower and nominal_mm <= upper:
            return row, lower, upper
    raise ISO286ResolutionError(
        f"Le nominal {nominal_mm:g} mm n'appartient à aucune plage de la table fournie."
    )


def resolve_iso286_fit(
    designation: str,
    *,
    feature_type: str,
    nominal_mm: float,
) -> dict[str, Any]:
    """Return the ISO 286 deviations for a supported hole/shaft fit.

    ``feature_type`` must be established by the SolidWorks hole/shaft getter,
    not inferred from the letter's capitalization. The designation, grade, and
    feature kind must match one of the three explicitly scoped cases.
    """
    if not isinstance(designation, str) or not designation.strip():
        raise ISO286ResolutionError("La désignation FIT/METRIC n'est pas renseignée.")
    designation = designation.strip()
    if not isinstance(feature_type, str) or feature_type not in {"hole", "shaft"}:
        raise ISO286ResolutionError("Le getter SolidWorks n'établit ni un alésage ni un arbre.")
    if isinstance(nominal_mm, bool) or not isinstance(nominal_mm, (int, float)):
        raise ISO286ResolutionError("Le nominal FIT/METRIC doit être un nombre fini en mm.")
    try:
        nominal_mm = float(nominal_mm)
    except (OverflowError, ValueError):
        raise ISO286ResolutionError("Le nominal FIT/METRIC doit être un nombre fini en mm.") from None
    if not math.isfinite(nominal_mm) or nominal_mm <= 0:
        raise ISO286ResolutionError("Le nominal FIT/METRIC doit être strictement positif et fini.")

    key = (feature_type, designation)
    definition = _SUPPORTED_DESIGNATIONS.get(key)
    if definition is None:
        raise ISO286ResolutionError(
            f"La désignation {designation!r} pour {feature_type} n'est pas dans le périmètre "
            "des valeurs confirmées par les données des 19 plans (E8, H7, g6)."
        )
    position, grade, deviation_symbol = definition
    it_rows, deviation_rows = _tables()
    it_row, min_mm, max_mm = _matching_size_row(it_rows, nominal_mm)
    edition = it_row.get("edition")
    if edition != ISO_286_1_2010 or it_row.get("unit") != "um":
        raise ISO286ResolutionError("L'édition ou l'unité de la ligne IT ne correspond pas à ISO 286-1:2010.")
    grade_name = f"IT{grade}"
    it_width_um = _finite_csv_number(it_row.get(grade_name), field=grade_name)

    matching_deviations = [
        row
        for row in deviation_rows
        if row.get("edition") == ISO_286_1_2010
        and row.get("unit") == "um"
        and row.get("feature_type") == feature_type
        and row.get("position") == position
        and row.get("deviation_type") == deviation_symbol
        and _finite_csv_number(row.get("min_exclusive_mm"), field="min_exclusive_mm") == min_mm
        and _finite_csv_number(row.get("max_inclusive_mm"), field="max_inclusive_mm") == max_mm
    ]
    if len(matching_deviations) != 1:
        raise ISO286ResolutionError(
            f"La ligne de déviation fondamentale {feature_type}/{position}/{deviation_symbol} "
            f"pour {min_mm:g} < D ≤ {max_mm:g} mm n'est pas unique dans la table fournie."
        )
    deviation_row = matching_deviations[0]
    note = deviation_row.get("note", "")
    if any(marker in note.casefold() for marker in ("approx", "varies_with_it", "verify")):
        raise ISO286ResolutionError(
            f"La ligne de déviation fondamentale {position} contient une note qui interdit "
            "une résolution numérique automatique."
        )
    fundamental_um = _finite_csv_number(deviation_row.get("value_um"), field="value_um")

    if deviation_symbol in {"EI", "ei"}:
        lower_um = fundamental_um
        upper_um = fundamental_um + it_width_um
    elif deviation_symbol in {"ES", "es"}:
        upper_um = fundamental_um
        lower_um = fundamental_um - it_width_um
    else:  # Guard against accidentally enabling an unsupported table convention.
        raise ISO286ResolutionError(f"Le symbole de déviation {deviation_symbol!r} n'est pas pris en charge.")

    it_source = _SOURCE_FILES["it_grades"]
    deviation_source = _SOURCE_FILES["fundamental_deviations"]
    source_provenance = {
        "source_type": "user_supplied_csv",
        "verification_status": "values_resolved_from_user_supplied_tables_not_independently_verified_against_official_iso_text",
        "standard": ISO_286_1_2010,
        "sources": [
            {
                "file_name": it_source["attachment_name"],
                "sha256": it_source["sha256"],
                "row_key": {
                    "edition": edition,
                    "unit": "um",
                    "min_exclusive_mm": min_mm,
                    "max_inclusive_mm": max_mm,
                    "grade": grade_name,
                    "value_um": it_width_um,
                },
            },
            {
                "file_name": deviation_source["attachment_name"],
                "sha256": deviation_source["sha256"],
                "row_key": {
                    "edition": ISO_286_1_2010,
                    "unit": "um",
                    "min_exclusive_mm": min_mm,
                    "max_inclusive_mm": max_mm,
                    "feature_type": feature_type,
                    "position": position,
                    "deviation_type": deviation_symbol,
                    "value_um": fundamental_um,
                },
                "row_note": note,
            },
        ],
    }
    lower_mm = round(lower_um / 1000.0, 9)
    upper_mm = round(upper_um / 1000.0, 9)
    return {
        "lower_deviation": lower_mm,
        "upper_deviation": upper_mm,
        "unit": "mm",
        "standard": ISO_286_1_2010,
        "designation": designation,
        "feature_type": feature_type,
        "position": position,
        "IT_grade": grade_name,
        "fundamental_deviation_symbol": deviation_symbol,
        "fundamental_deviation_um": fundamental_um,
        "tolerance_width_um": it_width_um,
        "lower_deviation_um": lower_um,
        "upper_deviation_um": upper_um,
        "nominal_value": nominal_mm,
        "nominal_unit": "mm",
        "lower_limit_value": round(nominal_mm + lower_mm, 9),
        "upper_limit_value": round(nominal_mm + upper_mm, 9),
        "limit_values_unit": "mm",
        "size_range": {
            "min_exclusive_mm": min_mm,
            "max_inclusive_mm": max_mm,
            "notation": f"{min_mm:g} < D ≤ {max_mm:g} mm",
        },
        "tolerance_notation": (
            f"{designation}; {deviation_symbol}={fundamental_um:+g} µm; "
            f"{grade_name}={it_width_um:g} µm"
        ),
        "normalization_method": "iso286_designation_resolved",
        "rule_id": f"ISO286-1-2010-{feature_type}-{position}-{grade}-{min_mm:g}-{max_mm:g}",
        "rule_ref": (
            f"{ISO_286_1_2010}, tables supplied by the user: {designation}, "
            f"{deviation_symbol}={fundamental_um:+g} µm and {grade_name}={it_width_um:g} µm "
            f"for {min_mm:g} < D ≤ {max_mm:g} mm"
        ),
        "source_provenance": source_provenance,
    }


__all__ = ["ISO_286_1_2010", "ISO286ResolutionError", "resolve_iso286_fit"]
