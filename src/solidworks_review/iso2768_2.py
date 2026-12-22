"""ISO 2768-2:1989 class K table data and applicability rules.

The bundled CSV is the user-supplied transcription whose table references the
user confirmed. This module resolves the table rules and their reference
dimensions; it does not claim geometric conformity without a linked physical
feature and the measured geometry.
"""

from __future__ import annotations

import csv
import hashlib
from functools import lru_cache
from importlib.resources import files
import io
import math
from typing import Any

ISO_2768_2_1989 = "ISO 2768-2:1989"
SOURCE_ATTACHMENT_NAME = "iso2768_2_1989_classe_K (2).csv"
SOURCE_SHA256 = "609eccf1238f646a7baab4e2cbee0ecd839e35cb261fdb0571abd8d61be25c70"

_CHARACTERISTIC_RULES = {
    "straightness_and_flatness": ("ISO2768-2-1989-T4-STRAIGHTNESS-FLATNESS", "Table 4"),
    "perpendicularity": ("ISO2768-2-1989-T5-PERPENDICULARITY", "Table 5"),
    "symmetry": ("ISO2768-2-1989-T6-SYMMETRY", "Table 6"),
    "circular_run_out": ("ISO2768-2-1989-T7-CIRCULAR-RUN-OUT", "Table 7"),
    "roundness": ("ISO2768-2-1989-5.3-ROUNDNESS", "5.3"),
    "cylindricity": ("ISO2768-2-1989-5.4-CYLINDRICITY", "5.4"),
    "parallelism": ("ISO2768-2-1989-5.5-PARALLELISM", "5.5"),
    "coaxiality": ("ISO2768-2-1989-5.7-COAXIALITY", "5.7"),
    "total_run_out": ("ISO2768-2-1989-5.8-TOTAL-RUN-OUT", "5.8"),
}


class ISO27682DataError(RuntimeError):
    """Raised when the bundled, user-confirmed class K table is unavailable."""


def _optional_number(value: Any, *, field: str) -> float | None:
    if value is None or not str(value).strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ISO27682DataError(f"La colonne {field} de la table K n'est pas numérique.") from None
    if not math.isfinite(number):
        raise ISO27682DataError(f"La colonne {field} de la table K n'est pas finie.")
    return number


@lru_cache(maxsize=1)
def class_k_rules() -> tuple[dict[str, Any], ...]:
    """Load all supplied K rows, preserving their explicit applicability text."""
    resource = files("solidworks_review").joinpath("data", "iso2768_2_1989_class_k.csv")
    payload = resource.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SOURCE_SHA256:
        raise ISO27682DataError("La table K embarquée ne correspond pas au CSV utilisateur confirmé.")
    raw_rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline="")))
    if len(raw_rows) != 20:
        raise ISO27682DataError(f"La table K attend 20 lignes; {len(raw_rows)} ont été lues.")

    rules: list[dict[str, Any]] = []
    for row in raw_rows:
        characteristic = row.get("characteristic")
        if not isinstance(characteristic, str) or characteristic not in _CHARACTERISTIC_RULES:
            raise ISO27682DataError(f"Caractéristique K inconnue dans le CSV: {characteristic!r}.")
        rule_id, _table = _CHARACTERISTIC_RULES[characteristic]
        min_exclusive = _optional_number(row.get("min_exclusive_mm"), field="min_exclusive_mm")
        max_inclusive = _optional_number(row.get("max_inclusive_mm"), field="max_inclusive_mm")
        tolerance = _optional_number(row.get("tolerance_mm"), field="tolerance_mm")
        if (min_exclusive is None) != (max_inclusive is None):
            raise ISO27682DataError(f"Les bornes de plage K sont incomplètes pour {characteristic}.")
        if min_exclusive is not None and max_inclusive is not None and min_exclusive >= max_inclusive:
            raise ISO27682DataError(f"La plage K est invalide pour {characteristic}.")
        reference_dimension = row.get("reference_dimension", "")
        applicability_rule = row.get("applicability_rule", "")
        if not reference_dimension.strip() or not applicability_rule.strip():
            raise ISO27682DataError(f"Référence dimensionnelle/applicabilité absente pour {characteristic}.")
        if tolerance is not None:
            threshold_status = "numeric_threshold_resolved_from_confirmed_csv"
        elif characteristic == "coaxiality":
            threshold_status = "indirect_reference_to_circular_run_out_table_7"
        elif characteristic == "total_run_out":
            threshold_status = "not_specified_in_iso_2768_2_1989_source_table"
        else:
            threshold_status = "conditional_rule_resolved_inputs_required_for_numeric_threshold"
        rules.append(
            {
                "rule_id": rule_id,
                "standard": ISO_2768_2_1989,
                "geometric_class": "K",
                "table_ref": row["table_ref"],
                "characteristic": characteristic,
                "unit": row.get("unit"),
                "min_exclusive_mm": min_exclusive,
                "max_inclusive_mm": max_inclusive,
                "tolerance_mm": tolerance,
                "reference_dimension": reference_dimension,
                "applicability_rule": applicability_rule,
                "threshold_status": threshold_status,
            }
        )
    return tuple(rules)


def rule_for_characteristic(characteristic: str) -> dict[str, Any] | None:
    """Return a compact table-rule link for a mapped characteristic."""
    matches = [rule for rule in class_k_rules() if rule["characteristic"] == characteristic]
    return matches[0] if matches else None


def _finite_positive(value: Any, *, label: str, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} doit être une valeur numérique finie en mm.")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise ValueError(f"{label} doit être une valeur numérique finie en mm.") from None
    if not math.isfinite(number) or (number < 0 if allow_zero else number <= 0):
        comparator = "positive ou nulle" if allow_zero else "strictement positive"
        raise ValueError(f"{label} doit être finie et {comparator}.")
    return number


def _select_range_rule(characteristic: str, reference_dimension_mm: float) -> dict[str, Any] | None:
    for rule in class_k_rules():
        if rule["characteristic"] != characteristic:
            continue
        lower = rule["min_exclusive_mm"]
        upper = rule["max_inclusive_mm"]
        if lower is not None and upper is not None and reference_dimension_mm > lower and reference_dimension_mm <= upper:
            return rule
    return None


def resolve_class_k_threshold(
    characteristic: str,
    *,
    reference_dimension_mm: float | None = None,
    dimensional_tolerance_magnitude_mm: float | None = None,
    diameter_tolerance_magnitude_mm: float | None = None,
) -> dict[str, Any]:
    """Resolve an ISO 2768-2 K threshold where supplied data are sufficient.

    The caller must provide the table's stated reference dimension (line/surface
    length, shorter side, etc.). Conditional clauses remain explicit when the
    dimension or individual size-tolerance magnitude is not available.
    """
    if not isinstance(characteristic, str):
        return {"status": "unsupported_characteristic", "characteristic": characteristic}
    rule_id, table_ref = _CHARACTERISTIC_RULES.get(
        characteristic,
        (None, None),
    )
    if rule_id is None:
        return {"status": "unsupported_characteristic", "characteristic": characteristic}
    rules = [rule for rule in class_k_rules() if rule["characteristic"] == characteristic]

    if characteristic in {"straightness_and_flatness", "perpendicularity", "symmetry"}:
        if reference_dimension_mm is None:
            return {
                "status": "conditional_input_missing",
                "rule_id": rule_id,
                "table_ref": table_ref,
                "characteristic": characteristic,
                "required_reference_dimension": rules[0]["reference_dimension"],
                "threshold_mm": None,
            }
        reference_dimension_mm = _finite_positive(
            reference_dimension_mm,
            label="reference_dimension_mm",
        )
        selected = _select_range_rule(characteristic, reference_dimension_mm)
        if selected is None:
            return {
                "status": "outside_supplied_table_ranges",
                "rule_id": rule_id,
                "table_ref": table_ref,
                "characteristic": characteristic,
                "reference_dimension_mm": reference_dimension_mm,
                "threshold_mm": None,
            }
        return {
            "status": "resolved_numeric_threshold",
            "rule_id": selected["rule_id"],
            "table_ref": selected["table_ref"],
            "characteristic": characteristic,
            "reference_dimension_mm": reference_dimension_mm,
            "reference_dimension": selected["reference_dimension"],
            "threshold_mm": selected["tolerance_mm"],
            "applicability_rule": selected["applicability_rule"],
        }

    if characteristic == "circular_run_out":
        selected = rules[0]
        return {
            "status": "resolved_numeric_threshold",
            "rule_id": selected["rule_id"],
            "table_ref": selected["table_ref"],
            "characteristic": characteristic,
            "reference_dimension": selected["reference_dimension"],
            "threshold_mm": selected["tolerance_mm"],
            "applicability_rule": selected["applicability_rule"],
        }

    if characteristic == "roundness":
        selected = rules[0]
        if diameter_tolerance_magnitude_mm is None:
            return {
                "status": "conditional_input_missing",
                "rule_id": rule_id,
                "table_ref": table_ref,
                "characteristic": characteristic,
                "required_reference_dimension": selected["reference_dimension"],
                "required_input": "diameter_tolerance_magnitude_mm",
                "maximum_cap_mm": 0.2,
                "threshold_mm": None,
                "applicability_rule": selected["applicability_rule"],
            }
        diameter_tolerance_magnitude_mm = _finite_positive(
            diameter_tolerance_magnitude_mm,
            label="diameter_tolerance_magnitude_mm",
            allow_zero=True,
        )
        return {
            "status": "resolved_numeric_threshold",
            "rule_id": rule_id,
            "table_ref": table_ref,
            "characteristic": characteristic,
            "reference_dimension": selected["reference_dimension"],
            "threshold_mm": min(diameter_tolerance_magnitude_mm, 0.2),
            "diameter_tolerance_magnitude_mm": diameter_tolerance_magnitude_mm,
            "maximum_cap_mm": 0.2,
            "applicability_rule": selected["applicability_rule"],
        }

    if characteristic == "parallelism":
        selected = rules[0]
        if reference_dimension_mm is None or dimensional_tolerance_magnitude_mm is None:
            return {
                "status": "conditional_input_missing",
                "rule_id": rule_id,
                "table_ref": table_ref,
                "characteristic": characteristic,
                "required_reference_dimension": selected["reference_dimension"],
                "required_inputs": ["reference_dimension_mm", "dimensional_tolerance_magnitude_mm"],
                "threshold_mm": None,
                "applicability_rule": selected["applicability_rule"],
            }
        reference_dimension_mm = _finite_positive(
            reference_dimension_mm,
            label="reference_dimension_mm",
        )
        dimensional_tolerance_magnitude_mm = _finite_positive(
            dimensional_tolerance_magnitude_mm,
            label="dimensional_tolerance_magnitude_mm",
            allow_zero=True,
        )
        straightness = resolve_class_k_threshold(
            "straightness_and_flatness",
            reference_dimension_mm=reference_dimension_mm,
        )
        if straightness.get("status") != "resolved_numeric_threshold":
            return {**straightness, "characteristic": characteristic, "rule_id": rule_id, "table_ref": table_ref}
        return {
            "status": "resolved_numeric_threshold",
            "rule_id": rule_id,
            "table_ref": table_ref,
            "characteristic": characteristic,
            "reference_dimension_mm": reference_dimension_mm,
            "reference_dimension": selected["reference_dimension"],
            "dimensional_tolerance_magnitude_mm": dimensional_tolerance_magnitude_mm,
            "straightness_threshold_mm": straightness["threshold_mm"],
            "threshold_mm": max(dimensional_tolerance_magnitude_mm, straightness["threshold_mm"]),
            "applicability_rule": selected["applicability_rule"],
        }

    if characteristic == "coaxiality":
        selected = rules[0]
        run_out_rule = rule_for_characteristic("circular_run_out")
        run_out_threshold = run_out_rule.get("tolerance_mm") if isinstance(run_out_rule, dict) else None
        return {
            "status": "resolved_indirect_reference",
            "rule_id": rule_id,
            "table_ref": table_ref,
            "characteristic": characteristic,
            "reference_dimension": selected["reference_dimension"],
            "threshold_mm": run_out_threshold,
            "applicability_rule": selected["applicability_rule"],
            "threshold_basis": "indirect_reference_to_table_7_circular_run_out",
        }

    if characteristic == "cylindricity":
        selected = rules[0]
        return {
            "status": "conditional_rule_no_single_numeric_threshold",
            "rule_id": rule_id,
            "table_ref": table_ref,
            "characteristic": characteristic,
            "required_reference_dimensions": selected["reference_dimension"],
            "dependencies": ["roundness", "straightness", "parallelism"],
            "applicability_rule": selected["applicability_rule"],
            "threshold_mm": None,
        }

    if characteristic == "total_run_out":
        selected = rules[0]
        return {
            "status": "not_specified_in_source_table",
            "rule_id": rule_id,
            "table_ref": table_ref,
            "characteristic": characteristic,
            "reference_dimension": selected["reference_dimension"],
            "applicability_rule": selected["applicability_rule"],
            "threshold_mm": None,
        }

    return {"status": "unsupported_characteristic", "characteristic": characteristic}


def class_k_source_provenance() -> dict[str, Any]:
    return {
        "source_type": "user_supplied_csv",
        "file_name": SOURCE_ATTACHMENT_NAME,
        "sha256": SOURCE_SHA256,
        "verification_status": "user_confirmed_transcription_and_table_references",
        "independently_verified_by_software": False,
        "standard": ISO_2768_2_1989,
        "class": "K",
        "data_unit": "mm",
    }


__all__ = [
    "ISO_2768_2_1989",
    "ISO27682DataError",
    "class_k_rules",
    "class_k_source_provenance",
    "resolve_class_k_threshold",
    "rule_for_characteristic",
]
