"""Importeur en lecture seule des rapports JSON de la sonde SolidWorks."""

from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Any

from .iso286 import ISO286ResolutionError, resolve_iso286_fit
from .standards import resolve_general_tolerances

SUPPORTED_PROBE_SCHEMA_VERSION = "0.1.0"
SUPPORTED_PROBE_KIND = "solidworks_drawing_attachment_diagnostic"
SUPPORTED_ANGULAR_SIDE_INPUT_SCHEMA_VERSION = "0.1.0"
SUPPORTED_STANDARD_NOTE_INPUT_SCHEMA_VERSION = "0.1.0"
SUPPORTED_DIMENSION_INTERPRETATION_INPUT_SCHEMA_VERSION = "0.1.0"
SUPPORTED_DIMENSION_ROLE_INPUT_SCHEMA_VERSION = "0.1.0"
SYSTEM_VALUE_UNIT_NOTE = "Unités système SolidWorks : mètres pour les longueurs, radians pour les angles."

# IDimension.GetType returns swDimensionParamType_e. The supported values are
# swDimensionParamTypeDoubleLinear (0) and swDimensionParamTypeDoubleAngular (1);
# the archived native report's unit note confirms meters/radians as system units.
# See the SOLIDWORKS API enum and Get Dimension Values example:
# https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swDimensionParamType_e.html
# https://help.solidworks.com/2023/English/api/sldworksapi/Get_Dimension_Values_in_Drawing_Example_VB.htm
_PARAM_TYPE_UNITS = {
    0: ("mm", "m"),
    1: ("deg", "rad"),
}
_PROVIDED_MEASUREMENT_KINDS = {
    "linear",
    "diameter",
    "radius",
    "chamfer",
    "angle",
    "depth",
    "thread",
    "hole_callout",
    "other",
}

# swDimensionDrivenState_e: 1 = driven, 2 = driving. This is a CAD
# parametric state, not proof that the drawing annotation is an informational
# reference dimension. A drawing reference is identified only from explicit
# parenthesized display-text evidence; state 1 therefore remains unknown.
# https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swDimensionDrivenState_e.html
_DRIVING_STATE = 2

# swDimensionType_e values 2/3/5/6/14/15 are the verified linear, angular,
# radial, diameter, radial-linear and diametric-linear display types. For 14/15,
# IDisplayDimension.Diametric is the explicit single/doubled-distance state;
# when it is unavailable, use the enum's documented default rather than infer
# from the numeric dimension value.
# https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swDimensionType_e.html
# https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~AddSpecificDimension.html
# https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~Diametric.html

_THREAD_DESIGNATION = re.compile(r"(?<![A-Z0-9])M\s*\d+(?:[.,]\d+)?", re.IGNORECASE)
_FIT_HOLE_DESIGNATION = re.compile(r"(?<![A-Z0-9])(?:H\s*7|FIT)(?![A-Z0-9])", re.IGNORECASE)
_CHAMFER_WORDS = re.compile(r"\b(?:CHAMFER(?:ED)?|CHANFREIN(?:S)?)\b", re.IGNORECASE)
_CHAMFER_CALLOUT = re.compile(
    r"(?<![A-Z0-9])\d+(?:[.,]\d+)?\s*[x×]\s*\d+(?:[.,]\d+)?\s*(?:°|<MOD-DEG>|DEG(?:REES?)?)",
    re.IGNORECASE,
)

# One narrow user-confirmed interpretation for the exact swTolMIN case in the
# targeted batch. It is deliberately keyed to the drawing and annotation, not
# generalized to other MIN dimensions. The API's invalid zero bounds remain in
# source_evidence and are never used as the 7 mm limit.
_USER_CONFIRMED_MINIMUM_LIMITS = {
    (
        "24-019-4122.SLDDRW",
        "Feuille1/Vue en coupe G-G/RD2",
    ): {
        "limit_value_mm": 7.0,
        "confirmation": (
            "L'utilisateur confirme que le nominal 7 mm est la limite minimale applicable "
            "au cas swTolMIN observé."
        ),
    }
}


class SolidWorksProbeImportError(ValueError):
    """Raised when a native report cannot be normalized without guessing."""


def _finite_number(value: Any, *, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SolidWorksProbeImportError(f"{context} doit être un nombre fini")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise SolidWorksProbeImportError(f"{context} doit être un nombre fini") from None
    if not math.isfinite(number):
        raise SolidWorksProbeImportError(f"{context} doit être un nombre fini")
    return number


def _enum_integer(value: Any, *, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SolidWorksProbeImportError(f"{context} doit être un code entier lisible")
    return value


def _text_parts(record: dict[str, Any]) -> dict[str, str | None]:
    raw_parts = record.get("display_text_parts")
    if raw_parts is None:
        return {}
    if not isinstance(raw_parts, dict):
        raise SolidWorksProbeImportError(
            f"{record.get('annotation_id', '<sans identifiant>')}: display_text_parts doit être un objet"
        )
    result: dict[str, str | None] = {}
    for name, value in raw_parts.items():
        if value is not None and not isinstance(value, str):
            raise SolidWorksProbeImportError(
                f"{record.get('annotation_id', '<sans identifiant>')}: display_text_parts.{name} "
                "doit être une chaîne ou null"
            )
        result[str(name)] = value
    return result


def _optional_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    return None


def _callout_text_sources(record: dict[str, Any]) -> tuple[list[str], bool]:
    """Read only explicit text and GetHoleCallout availability from optional evidence."""
    evidence = record.get("callout_text_evidence")
    if evidence is None:
        return [], False
    context = record.get("annotation_id", "<sans identifiant>")
    if not isinstance(evidence, dict):
        raise SolidWorksProbeImportError(f"{context}: callout_text_evidence doit être un objet ou absent")
    characterization = evidence.get("text_characterization", {})
    if not isinstance(characterization, dict):
        raise SolidWorksProbeImportError(f"{context}: callout_text_evidence.text_characterization doit être un objet")
    raw_text_sources = characterization.get("text_sources", [])
    if not isinstance(raw_text_sources, list):
        raise SolidWorksProbeImportError(f"{context}: callout_text_evidence.text_sources doit être une liste")
    text_sources: list[str] = []
    for index, source in enumerate(raw_text_sources):
        if not isinstance(source, dict):
            raise SolidWorksProbeImportError(f"{context}: text_sources[{index}] doit être un objet")
        text = source.get("text")
        if text is not None and not isinstance(text, str):
            raise SolidWorksProbeImportError(f"{context}: text_sources[{index}].text doit être une chaîne ou null")
        if isinstance(text, str):
            text_sources.append(text)

    api_evidence = evidence.get("api_evidence", {})
    if not isinstance(api_evidence, dict):
        raise SolidWorksProbeImportError(f"{context}: callout_text_evidence.api_evidence doit être un objet")
    api_sources = api_evidence.get("sources", [])
    if not isinstance(api_sources, list) or any(not isinstance(item, dict) for item in api_sources):
        raise SolidWorksProbeImportError(f"{context}: callout_text_evidence.api_evidence.sources doit être une liste d'objets")
    has_hole_callout_object = any(
        item.get("source") == "IDisplayDimension.GetHoleCallout"
        and item.get("read_status") in {"returned_text", "returned_object"}
        for item in api_sources
    )
    return text_sources, has_hole_callout_object


def _measurement_kind(
    record: dict[str, Any],
    *,
    parameter_type: int,
    display_type: int | None,
    text_parts: dict[str, str | None],
) -> str:
    optional_callout_text, has_hole_callout_object = _callout_text_sources(record)
    combined_text = " ".join(
        [value for value in text_parts.values() if value]
        + [value for value in optional_callout_text if value]
    )
    has_callout = any(text_parts.get(part) for part in ("callout_above", "callout_below"))
    has_hole_marker = "<HOLE-" in combined_text.upper()
    tolerance_evidence = record.get("dimension_tolerance_evidence")
    tolerance_type_code = (
        tolerance_evidence.get("type_code") if isinstance(tolerance_evidence, dict) else None
    )
    has_fit_tolerance_type = (
        isinstance(tolerance_type_code, int)
        and not isinstance(tolerance_type_code, bool)
        and tolerance_type_code == 7
    )
    explicit_kind = record.get("measurement_kind")
    if isinstance(explicit_kind, str) and explicit_kind.strip().lower() == "chamfer":
        return "chamfer"
    if _CHAMFER_WORDS.search(combined_text) or _CHAMFER_CALLOUT.search(combined_text):
        # Recognize an explicit chamfer designation as a compound kind only;
        # this does not split its length and angle or assign tolerances.
        return "chamfer"
    # A standalone C/CH prefix is commonly used for a chamfer callout. Since
    # the importer does not reconstruct the full displayed string, exclude it
    # conservatively rather than assigning the ordinary linear table.
    prefix = text_parts.get("prefix")
    if parameter_type == 0 and isinstance(prefix, str) and prefix.strip().upper() in {"C", "CH"}:
        return "chamfer"
    if parameter_type == 1:
        return "angle"
    if _THREAD_DESIGNATION.search(combined_text):
        return "thread"
    if has_fit_tolerance_type:
        fit_evidence = (
            tolerance_evidence.get("fit_designation_evidence")
            if isinstance(tolerance_evidence, dict)
            else None
        )
        fit_getter_designations = []
        if isinstance(fit_evidence, dict):
            for getter in ("hole_fit", "shaft_fit"):
                item = fit_evidence.get(getter)
                designation = item.get("designation") if isinstance(item, dict) else None
                if isinstance(designation, str) and designation.strip():
                    fit_getter_designations.append(designation.strip())
        if len(fit_getter_designations) != 1:
            return "other"
    fit_text_present = _FIT_HOLE_DESIGNATION.search(combined_text) is not None
    if fit_text_present and not has_fit_tolerance_type:
        # A text fragment such as H7/FIT is not enough to infer a numeric zone;
        # keep it out of the general linear table unless the typed FIT getter
        # confirms the ISO 286 resolution path.
        return "other"
    is_fit_dimension = has_fit_tolerance_type or fit_text_present
    if (has_hole_marker or has_callout or has_hole_callout_object) and not is_fit_dimension:
        return "hole_callout"

    # A FIT designation describes the size tolerance, not the display kind.
    # Continue through the dimension-type/diameter-symbol evidence so a true
    # diameter remains a diameter; its individual ISO 286 tolerance still keeps
    # the ISO 2768 general rule from being applied to it.
    diametric = _optional_bool(record.get("diametric"))
    has_diameter_symbol = any(
        marker in combined_text for marker in ("<MOD-DIAM>", "Ø", "∅")
    )
    if display_type == 3:  # swAngularDimension; inconsistent with a linear model parameter.
        return "other"
    if display_type == 6:  # swDiameterDimension.
        return "diameter"
    if display_type in {5, 14, 15}:
        # swRadialDimension, swRadialLinearDimension, and swDiametricLinearDimension.
        # Diametric is the API's explicit single-distance vs doubled-distance state.
        if diametric is not None:
            return "diameter" if diametric else "radius"
        if has_diameter_symbol:
            return "diameter"
        if display_type == 15:
            return "diameter"
        return "radius"
    if display_type == 2:  # swLinearDimension; may also be a linear diameter display.
        if diametric is True or has_diameter_symbol:
            return "diameter"
        return "linear"
    return "other"


def _parenthesized_reference_evidence(
    record: dict[str, Any],
    text_parts: dict[str, str | None],
) -> dict[str, Any]:
    """Detect parenthesized display text as fallback reference evidence.

    SolidWorks' DrivenState describes whether a model dimension drives CAD
    geometry; it does not establish that the drawing shows an informational
    reference dimension. Direct IsReferenceDim/IsReference API results are
    evaluated separately in _role. Since GetText returns fragments, accept
    either a balanced pair within one fragment or an opening parenthesis in the
    prefix paired with a closing parenthesis in the suffix. Empty, null, or
    unavailable fragments cannot establish that parentheses are absent; do
    not infer a reference from a missing marker or from DrivenState alone.
    """
    prefix = text_parts.get("prefix") or ""
    suffix = text_parts.get("suffix") or ""
    fragments = [prefix, suffix]
    parenthesized_fragment = any(
        "(" in fragment and ")" in fragment
        for fragment in fragments
    )
    split_around_dimension = "(" in prefix and ")" in suffix
    detected = parenthesized_fragment or split_around_dimension
    if detected:
        marker_status = "detected"
    else:
        raw_evidence = record.get("display_text_part_evidence")
        if isinstance(raw_evidence, dict):
            prefix_evidence = raw_evidence.get("prefix")
            suffix_evidence = raw_evidence.get("suffix")
            fragments_returned = all(
                isinstance(evidence, dict) and evidence.get("read_status") == "returned"
                for evidence in (prefix_evidence, suffix_evidence)
            )
            # Empty or null-returned fragments are not evidence that no marker
            # exists elsewhere in the displayed dimension.
            fragments_read = fragments_returned and bool(prefix.strip()) and bool(suffix.strip())
        else:
            # Legacy reports have no per-call status. Treat only two non-empty
            # fragments as a readable negative observation; blanks stay unknown.
            fragments_read = bool(prefix.strip() and suffix.strip())
        marker_status = "not_detected" if fragments_read else "unavailable"
    return {
        "status": marker_status,
        "method": "parentheses_in_display_text_parts",
        "opening_parenthesis_in_prefix": "(" in prefix,
        "closing_parenthesis_in_suffix": ")" in suffix,
    }


def _reference_api_value(record: dict[str, Any], field: str) -> bool | None:
    evidence = record.get("reference_dimension_evidence")
    if not isinstance(evidence, dict):
        return None
    item = evidence.get(field)
    if not isinstance(item, dict) or item.get("read_status") != "returned":
        return None
    value = item.get("value")
    return value if isinstance(value, bool) else None


def _role(
    record: dict[str, Any],
    text_parts: dict[str, str | None],
) -> tuple[str, dict[str, Any]]:
    marker = _parenthesized_reference_evidence(record, text_parts)
    state = record.get("driven_state")
    state = state if isinstance(state, int) and not isinstance(state, bool) else None
    display_reference = _reference_api_value(record, "display_dimension_is_reference")
    dimension_reference = _reference_api_value(record, "dimension_is_reference")
    show_parenthesis = _reference_api_value(record, "show_parenthesis")
    semantic_signals = [
        ("idisplaydimension_is_reference_dim", display_reference),
        ("idimension_is_reference", dimension_reference),
    ]
    semantic_values = [value for _method, value in semantic_signals if value is not None]
    semantic_parenthesis_difference = (
        None
        if show_parenthesis is None
        else any(
            value is not None and value != show_parenthesis
            for value in (display_reference, dimension_reference)
        )
    )
    evidence_base = {
        "driven_state": state,
        "reference_marker_status": marker["status"],
        "display_dimension_is_reference": display_reference,
        "dimension_is_reference": dimension_reference,
        "show_parenthesis": show_parenthesis,
        "semantic_flags_differ_from_parenthesis_setting": semantic_parenthesis_difference,
    }

    def conflict_evidence() -> dict[str, Any]:
        return {
            **evidence_base,
            "status": "conflict",
            "method": "conflicting_reference_signals",
        }

    # Keep the independent reference APIs and formatting/text evidence
    # separate. A visual marker can corroborate a positive semantic API result,
    # but the APIs can agree on True even when the released drawing displays
    # ordinary, basic, or individually-toleranced dimensions. Therefore a
    # positive semantic consensus without a positive display marker is not
    # enough to classify a drawing reference. Empty/unavailable GetText
    # fragments are not negative evidence. Actual contradictions remain
    # unresolved: the semantic APIs disagree, a positive marker conflicts with
    # a semantic False, or returned parentheses conflict with ShowParenthesis.
    semantic_conflict = len(set(semantic_values)) > 1
    marker_setting_conflict = marker["status"] == "detected" and show_parenthesis is False
    positive_visual_marker = show_parenthesis is True or marker["status"] == "detected"
    semantic_non_reference_conflicts_with_visual = (
        any(value is False for value in semantic_values) and positive_visual_marker
    )
    if semantic_conflict or marker_setting_conflict or semantic_non_reference_conflicts_with_visual:
        return "unknown", conflict_evidence()

    if semantic_values:
        if all(value is False for value in semantic_values):
            method = "reference_api_consensus" if len(semantic_values) == 2 else next(
                method for method, value in semantic_signals if value is False
            )
            return "driving", {
                **evidence_base,
                "status": "explicit_non_reference",
                "method": method,
            }
        if positive_visual_marker:
            method = (
                "reference_api_consensus"
                if len(semantic_values) == 2
                else "idisplaydimension_show_parenthesis"
                if show_parenthesis is True
                else "parentheses_in_display_text_parts"
            )
            return "reference", {
                **evidence_base,
                "status": "detected",
                "method": method,
            }
        # The tested native drawings repeatedly return semantic True/True for
        # ordinary, unparenthesized dimensions. Across the user-validated PDFs,
        # ShowParenthesis=False matches the released display for this exact API
        # consensus pattern. Treat that combination as driving; an explicit
        # parenthesis marker above still takes precedence as a conflict.
        if len(semantic_values) == 2 and all(semantic_values) and show_parenthesis is False:
            return "driving", {
                **evidence_base,
                "status": "explicit_non_reference",
                "method": "reference_consensus_with_parentheses_disabled",
            }
        # A True result, including agreement of both semantic APIs, establishes
        # reference only when the drawing-level parenthesis marker is positive.
        # When that marker is unavailable, retain unknown rather than guessing.
        return "unknown", {
            **evidence_base,
            "status": "unresolved",
            "method": "no_explicit_drawing_reference_marker",
        }

    if show_parenthesis is True:
        return "reference", {
            **evidence_base,
            "status": "detected",
            "method": "idisplaydimension_show_parenthesis",
        }
    if marker["status"] == "detected":
        return "reference", {
            **evidence_base,
            "status": "detected",
            "method": "parentheses_in_display_text_parts",
        }
    if state == _DRIVING_STATE:
        return "driving", {
            **evidence_base,
            "status": "cad_state_only",
            "method": "solidworks_driven_state",
        }
    return "unknown", {
        **evidence_base,
        "status": "unresolved",
        "method": "no_explicit_drawing_reference_marker",
    }


def _individual_tolerance(
    record: dict[str, Any],
    *,
    parameter_type: int,
    context: str,
) -> tuple[dict[str, Any] | None, str | None]:
    evidence = record.get("dimension_tolerance_evidence")
    if evidence is None:
        return None, None
    if not isinstance(evidence, dict):
        raise SolidWorksProbeImportError(f"{context}.dimension_tolerance_evidence doit être un objet ou null")
    if evidence.get("status") in {"dimension_unavailable", "null_return"}:
        return None, None

    type_code = evidence.get("type_code")
    if isinstance(type_code, bool) or not isinstance(type_code, int):
        return None, f"{context}: type de tolérance individuel absent ou illisible; bornes conservées en preuve brute."
    # Verified swTolType_e values: 0 NONE, 1 BASIC, 2 BILAT, 3 LIMIT,
    # 4 SYMMETRIC, 5 MIN, 6 MAX, 7 FIT/METRIC, 8 FITWITHTOL, 9 FITTOLONLY,
    # 10 BLOCK, 11 General. Most supported types require two valid numeric
    # limits. Native SolidWorks 2023 SP5 validation confirmed that SYMMETRIC
    # returns its positive magnitude through GetMaxValue2 while GetMinValue2
    # returns invalid; only that exact validity pattern is mirrored here.
    if type_code not in {2, 3, 4, 5, 6, 7, 8, 9}:
        return None, None
    if evidence.get("bounds_value_semantics") != "signed_deviation_from_nominal":
        return None, f"{context}: la sémantique des valeurs de tolérance n'est pas confirmée; bornes conservées en preuve brute."

    minimum = evidence.get("minimum")
    maximum = evidence.get("maximum")
    if not isinstance(minimum, dict) or not isinstance(maximum, dict):
        return None, f"{context}: les deux bornes de tolérance ne sont pas disponibles."
    for label, bound in (("minimum", minimum), ("maximum", maximum)):
        if bound.get("value_semantics") != "signed_deviation_from_nominal":
            return None, f"{context}: la sémantique de la borne {label} n'est pas confirmée."

    unit, _system_unit = _PARAM_TYPE_UNITS[parameter_type]
    factor = 1000.0 if parameter_type == 0 else 180.0 / math.pi
    minimum_validity_code = minimum.get("validity_code")
    maximum_validity_code = maximum.get("validity_code")
    symmetric_minimum_unavailable = (
        type_code == 4
        and minimum.get("read_status") == "returned"
        and minimum.get("valid") is False
        and not isinstance(minimum_validity_code, bool)
        and minimum_validity_code == 1
    )
    symmetric_maximum_valid = (
        type_code == 4
        and maximum.get("read_status") == "returned"
        and maximum.get("valid") is True
        and not isinstance(maximum_validity_code, bool)
        and maximum_validity_code == 0
    )
    if symmetric_minimum_unavailable and symmetric_maximum_valid:
        if evidence.get("status") != "returned":
            return None, f"{context}: l'extraction de la tolérance symétrique n'est pas complète."
        try:
            magnitude = _finite_number(maximum.get("system_value"), context=f"{context}.maximum")
        except SolidWorksProbeImportError:
            return None, f"{context}: la magnitude de tolérance symétrique est illisible."
        if magnitude < 0:
            return None, f"{context}: la magnitude de tolérance symétrique ne peut pas être négative."
        upper_deviation = magnitude * factor
        if not math.isfinite(upper_deviation):
            return None, f"{context}: la magnitude de tolérance symétrique dépasse la plage normalisable."
        return {
            "lower_deviation": round(-upper_deviation, 9),
            "upper_deviation": round(upper_deviation, 9),
            "unit": unit,
            "normalization_method": "symmetric_maximum_mirrored",
        }, None

    bound_values: list[float] = []
    for label, bound in (("minimum", minimum), ("maximum", maximum)):
        validity_code = bound.get("validity_code")
        if (
            bound.get("read_status") != "returned"
            or bound.get("valid") is not True
            or isinstance(validity_code, bool)
            or validity_code != 0
        ):
            if type_code == 5:
                return None, (
                    f"{context}: swTolMIN est présent, mais SolidWorks ne valide pas la borne {label}; "
                    "la valeur brute (y compris 0.0 si retourné) n'est pas interprétée comme une tolérance nulle."
                )
            if type_code == 7:
                return None, (
                    f"{context}: les limites numériques du type swTolFIT/swTolMETRIC ne sont pas valides; "
                    "les désignations textuelles restent en preuve brute et aucune limite n'est déduite."
                )
            return None, f"{context}: SolidWorks ne confirme pas la validité de la borne {label}."
        try:
            bound_values.append(_finite_number(bound.get("system_value"), context=f"{context}.{label}"))
        except SolidWorksProbeImportError:
            return None, f"{context}: la valeur de la borne {label} est illisible."

    minimum_value, maximum_value = bound_values
    if minimum_value > maximum_value:
        return None, f"{context}: la borne minimale dépasse la borne maximale."
    lower_deviation = minimum_value * factor
    upper_deviation = maximum_value * factor
    if not math.isfinite(lower_deviation) or not math.isfinite(upper_deviation):
        return None, f"{context}: les écarts de tolérance dépassent la plage normalisable."
    return {
        "lower_deviation": round(lower_deviation, 9),
        "upper_deviation": round(upper_deviation, 9),
        "unit": unit,
    }, None


def _fit_designation_tolerance(
    record: dict[str, Any],
    *,
    nominal_value: float,
    parameter_type: int,
    context: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Resolve a returned FIT designation only when both API numeric limits are invalid."""
    evidence = record.get("dimension_tolerance_evidence")
    if not isinstance(evidence, dict) or evidence.get("type_code") != 7:
        return None, None
    if parameter_type != 0:
        return None, f"{context}: la résolution ISO 286 FIT/METRIC n'est prise en charge ici que pour une cote en mm."
    if evidence.get("status") != "returned" or evidence.get("type_read_status") != "returned":
        return None, f"{context}: la preuve du type FIT/METRIC n'est pas complète."
    if evidence.get("bounds_value_semantics") != "signed_deviation_from_nominal":
        return None, f"{context}: la sémantique des bornes FIT/METRIC n'est pas confirmée."

    minimum = evidence.get("minimum")
    maximum = evidence.get("maximum")
    if not isinstance(minimum, dict) or not isinstance(maximum, dict):
        return None, f"{context}: les bornes FIT/METRIC ne sont pas disponibles pour contrôler leur validité."
    both_invalid = all(
        bound.get("read_status") == "returned"
        and bound.get("valid") is False
        and not isinstance(bound.get("validity_code"), bool)
        and bound.get("validity_code") == 1
        and bound.get("value_semantics") == "signed_deviation_from_nominal"
        for bound in (minimum, maximum)
    )
    if not both_invalid:
        return None, (
            f"{context}: les bornes FIT/METRIC ne correspondent pas au motif natif validé "
            "de deux valeurs invalides; les désignations restent en preuve brute."
        )

    fit_evidence = evidence.get("fit_designation_evidence")
    if not isinstance(fit_evidence, dict) or fit_evidence.get("status") != "returned":
        return None, f"{context}: la lecture des désignations FIT côté trou/arbre est absente ou incomplète."
    candidates: list[tuple[str, str]] = []
    for getter, feature_type in (("hole_fit", "hole"), ("shaft_fit", "shaft")):
        item = fit_evidence.get(getter)
        if not isinstance(item, dict) or item.get("read_status") != "returned":
            return None, f"{context}: le getter SolidWorks {getter} n'a pas retourné une désignation."
        designation = item.get("designation")
        if not isinstance(designation, str):
            return None, f"{context}: la désignation retournée par {getter} n'est pas une chaîne."
        if designation.strip():
            candidates.append((designation.strip(), feature_type))
    if len(candidates) != 1:
        return None, f"{context}: il faut exactement une désignation FIT non vide côté trou ou arbre."

    designation, feature_type = candidates[0]
    try:
        return resolve_iso286_fit(
            designation,
            feature_type=feature_type,
            nominal_mm=nominal_value,
        ), None
    except ISO286ResolutionError as error:
        return None, f"{context}: résolution ISO 286 refusée — {error}"


def _user_confirmed_minimum_limit(
    record: dict[str, Any],
    *,
    drawing_file_name: str,
    annotation_id: str,
    nominal_value: float,
    parameter_type: int,
) -> dict[str, Any] | None:
    """Apply the one explicit user confirmation without generalizing swTolMIN."""
    if parameter_type != 0:
        return None
    confirmation_case = _USER_CONFIRMED_MINIMUM_LIMITS.get(
        (drawing_file_name, annotation_id)
    )
    if confirmation_case is None:
        return None
    limit_value = float(confirmation_case["limit_value_mm"])
    if not math.isclose(nominal_value, limit_value, rel_tol=0.0, abs_tol=1e-9):
        return None
    evidence = record.get("dimension_tolerance_evidence")
    if not isinstance(evidence, dict):
        return None
    type_names = evidence.get("type_names")
    if (
        evidence.get("status") != "returned"
        or evidence.get("type_read_status") != "returned"
        or evidence.get("type_code") != 5
        or type_names != ["swTolMIN"]
    ):
        return None
    bounds = (evidence.get("minimum"), evidence.get("maximum"))
    if not all(
        isinstance(bound, dict)
        and bound.get("read_status") == "returned"
        and bound.get("valid") is False
        and not isinstance(bound.get("validity_code"), bool)
        and bound.get("validity_code") == 1
        and bound.get("value_semantics") == "signed_deviation_from_nominal"
        for bound in bounds
    ):
        return None

    reference = record.get("reference_dimension_evidence")
    reference_flags = {}
    if isinstance(reference, dict):
        for key in ("display_dimension_is_reference", "dimension_is_reference", "show_parenthesis"):
            item = reference.get(key)
            if isinstance(item, dict) and item.get("read_status") == "returned":
                reference_flags[key] = item.get("value")
    return {
        "status": "resolved",
        "limit_type": "minimum",
        "limit_value": limit_value,
        "unit": "mm",
        "inclusive": True,
        "opposite_limit": None,
        "opposite_limit_status": "not_specified",
        "applies_to_dimension": True,
        "application_status": "user_confirmed_applicable",
        "standard": "SolidWorks swTolMIN",
        "normalization_method": "user_confirmed_swTolMIN_minimum",
        "rule_ref": (
            f"Confirmation utilisateur ciblée : {drawing_file_name}, {annotation_id}; "
            f"le nominal {limit_value:g} mm est la limite minimale applicable."
        ),
        "source_provenance": {
            "source_type": "explicit_user_confirmation",
            "confirmation": confirmation_case["confirmation"],
            "scope": "exact_drawing_and_annotation_only",
            "drawing_file_name": drawing_file_name,
            "annotation_id": annotation_id,
        },
        "source_role_flags_preserved": reference_flags,
    }


def _angular_shorter_side_length(
    record: dict[str, Any],
    *,
    context: str,
) -> dict[str, Any] | None:
    """Normalize an explicitly supplied shorter-side length; never infer one from angle geometry."""
    raw_length = record.get("angular_shorter_side_length")
    if raw_length is None:
        return None
    if not isinstance(raw_length, dict):
        raise SolidWorksProbeImportError(
            f"{context}.angular_shorter_side_length doit être un objet ou null"
        )
    value = _finite_number(
        raw_length.get("value"),
        context=f"{context}.angular_shorter_side_length.value",
    )
    if raw_length.get("unit") != "mm":
        raise SolidWorksProbeImportError(
            f"{context}.angular_shorter_side_length.unit doit valoir 'mm'"
        )
    result: dict[str, Any] = {"value": round(value, 9), "unit": "mm"}
    source = raw_length.get("source")
    if isinstance(source, str) and source.strip():
        result["source"] = source.strip()
    return result


def _import_notes(report: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    raw_notes = report.get("notes")
    if raw_notes is None:
        return [], ["Le rapport source ne contient pas de champ de notes; leur absence dans le digest ne confirme pas qu'il n'y en a pas."]
    if not isinstance(raw_notes, list):
        raise SolidWorksProbeImportError("notes doit être une liste")
    notes: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen_note_ids: set[str] = set()
    for index, raw in enumerate(raw_notes):
        context = f"notes[{index}]"
        if not isinstance(raw, dict):
            raise SolidWorksProbeImportError(f"{context} doit être un objet")
        note_id = raw.get("note_id")
        if not isinstance(note_id, str) or not note_id.strip():
            raise SolidWorksProbeImportError(f"{context}.note_id doit être renseigné")
        if note_id in seen_note_ids:
            raise SolidWorksProbeImportError(f"note_id dupliqué: {note_id}")
        seen_note_ids.add(note_id)
        text = raw.get("text")
        if text is not None and not isinstance(text, str):
            raise SolidWorksProbeImportError(f"{context}.text doit être une chaîne ou null")
        for key in ("sheet", "view", "view_kind", "name", "source_method", "status"):
            if raw.get(key) is not None and not isinstance(raw.get(key), str):
                raise SolidWorksProbeImportError(f"{context}.{key} doit être une chaîne ou null")
        note_warnings = raw.get("warnings", [])
        if not isinstance(note_warnings, list) or any(not isinstance(item, str) for item in note_warnings):
            raise SolidWorksProbeImportError(f"{context}.warnings doit être une liste de chaînes")
        if text is None:
            warnings.append(f"{note_id}: le texte de la note n'a pas été extrait.")
        warnings.extend(f"{note_id}: {warning}" for warning in note_warnings)
        notes.append(
            {
                "note_id": note_id,
                "sheet": raw.get("sheet"),
                "view": raw.get("view"),
                "view_kind": raw.get("view_kind"),
                "name": raw.get("name"),
                "text": text,
                "source_method": raw.get("source_method"),
                "status": raw.get("status"),
                "source_evidence": raw,
            }
        )
    return notes, warnings


def _source_evidence(
    record: dict[str, Any],
    *,
    system_value_unit: str,
) -> dict[str, Any]:
    """Keep the raw API values that justify normalization without promoting them to identity."""
    keys = (
        "annotation_name",
        "model_dimension_name",
        "model_file_name",
        "model_scope",
        "model_identity_id",
        "configuration",
        "view_kind",
        "view_context_id",
        "position_mm",
        "position_evidence",
        "system_value",
        "dimension_type_code",
        "model_dimension_type_code",
        "angular_shorter_side_length",
        "angular_shorter_side_measurement_evidence",
        "annotation_feature_link_ids",
        "diametric",
        "driven_state",
        "display_text_parts",
        "display_text_part_evidence",
        "callout_text_evidence",
        "dimension_tolerance_evidence",
        "reference_dimension_evidence",
        "attachment_status",
        "attached_entities",
        "warnings",
    )
    evidence = {key: record.get(key) for key in keys if key in record}
    evidence["system_value_unit"] = system_value_unit
    return evidence


def import_solidworks_probe_report(report: Any) -> dict[str, Any]:
    """Convert a supported read-only probe JSON report into DrawingDigest 0.1.0.

    The import is intentionally conservative: it normalizes numeric system
    values and tolerance deviations only when their type, semantics, and API
    validity evidence are supported. A symmetric tolerance may mirror its valid
    maximum magnitude to the lower side only for the native-validated
    swTolSYMMETRIC validity pattern. Notes and raw fragments are copied as
    evidence, not interpreted as a full display string; the standards resolver
    recognizes only its supported ISO 2768-mK:1989 profile and keeps incomplete
    cases unresolved. Supported FIT/METRIC designations are resolved from the
    bundled user-supplied ISO 286 tables only when the API returned one
    unambiguous hole/shaft designation and both numeric bounds are explicitly
    invalid. One exact swTolMIN case uses a separate, narrowly scoped user
    confirmation for its minimum limit. Document-unit and annotation evidence,
    including raw GTol XML, remain in source_report; the analyzer resolves the
    user-confirmed ISO 2768-2 class K table rules and applicability without
    inventing physical-feature identities or claiming measured conformity.
    """
    if not isinstance(report, dict):
        raise SolidWorksProbeImportError("Le rapport SolidWorks doit être un objet JSON")
    if report.get("probe_schema_version") != SUPPORTED_PROBE_SCHEMA_VERSION:
        raise SolidWorksProbeImportError(
            "probe_schema_version non pris en charge: "
            f"{report.get('probe_schema_version')!r}; attendu {SUPPORTED_PROBE_SCHEMA_VERSION!r}"
        )
    if report.get("probe_kind") != SUPPORTED_PROBE_KIND:
        raise SolidWorksProbeImportError(
            "probe_kind non pris en charge: "
            f"{report.get('probe_kind')!r}; attendu {SUPPORTED_PROBE_KIND!r}"
        )
    if report.get("read_only") is not True:
        raise SolidWorksProbeImportError("Le rapport source ne confirme pas read_only: true")
    extractor_version = report.get("extractor_version")
    if extractor_version is not None and (
        not isinstance(extractor_version, str) or not extractor_version.strip()
    ):
        raise SolidWorksProbeImportError("extractor_version doit être une chaîne non vide ou absent")
    if report.get("system_value_unit_note") != SYSTEM_VALUE_UNIT_NOTE:
        raise SolidWorksProbeImportError(
            "La convention des unités système est absente ou inconnue; conversion refusée"
        )

    file_name = report.get("drawing_file_name")
    if not isinstance(file_name, str) or not file_name.strip():
        raise SolidWorksProbeImportError("drawing_file_name doit être renseigné")
    raw_dimensions = report.get("dimensions")
    if not isinstance(raw_dimensions, list):
        raise SolidWorksProbeImportError("dimensions doit être une liste")

    source_warnings: list[str] = []
    root_warnings = report.get("warnings", [])
    if not isinstance(root_warnings, list) or any(not isinstance(item, str) for item in root_warnings):
        raise SolidWorksProbeImportError("warnings doit être une liste de chaînes")
    source_warnings.extend(root_warnings)
    source_limitations = report.get("limitations", [])
    if not isinstance(source_limitations, list) or any(not isinstance(item, str) for item in source_limitations):
        raise SolidWorksProbeImportError("limitations doit être une liste de chaînes")
    notes, note_warnings = _import_notes(report)
    source_warnings.extend(note_warnings)
    notes_requested = report.get("notes_requested")
    if notes_requested is not None and not isinstance(notes_requested, bool):
        raise SolidWorksProbeImportError("notes_requested doit être un booléen ou null")
    note_scan_status = report.get("note_scan_status")
    if note_scan_status is not None and (
        not isinstance(note_scan_status, str)
        or note_scan_status not in {"not_requested", "partial", "returned"}
    ):
        raise SolidWorksProbeImportError("note_scan_status n'est pas reconnu")
    note_view_evidence = report.get("note_view_evidence", [])
    if not isinstance(note_view_evidence, list) or any(not isinstance(item, dict) for item in note_view_evidence):
        raise SolidWorksProbeImportError("note_view_evidence doit être une liste d'objets")
    view_context_evidence = report.get("view_context_evidence", [])
    if not isinstance(view_context_evidence, list) or any(
        not isinstance(item, dict) for item in view_context_evidence
    ):
        raise SolidWorksProbeImportError("view_context_evidence doit être une liste d'objets")
    document_units_evidence = report.get("document_units_evidence")
    if document_units_evidence is not None and not isinstance(document_units_evidence, dict):
        raise SolidWorksProbeImportError("document_units_evidence doit être un objet ou absent")
    annotations_requested = report.get("annotations_requested")
    if annotations_requested is not None and not isinstance(annotations_requested, bool):
        raise SolidWorksProbeImportError("annotations_requested doit être un booléen ou null")
    annotation_scan_status = report.get("annotation_scan_status")
    if annotation_scan_status is not None and (
        not isinstance(annotation_scan_status, str)
        or annotation_scan_status not in {"not_requested", "unavailable", "partial", "returned"}
    ):
        raise SolidWorksProbeImportError("annotation_scan_status n'est pas reconnu")
    annotation_view_evidence = report.get("annotation_view_evidence", [])
    if not isinstance(annotation_view_evidence, list) or any(
        not isinstance(item, dict) for item in annotation_view_evidence
    ):
        raise SolidWorksProbeImportError("annotation_view_evidence doit être une liste d'objets")
    if annotations_requested is False or annotation_scan_status == "not_requested":
        source_warnings.append("Le parcours complémentaire des annotations n'a pas été demandé dans le rapport source.")
    elif annotation_scan_status == "unavailable":
        source_warnings.append(
            "Aucune collection complémentaire d'annotations n'a été exposée par les interfaces API essayées; vérifier annotation_view_evidence."
        )
    elif annotation_scan_status == "partial":
        source_warnings.append(
            "Le parcours complémentaire des annotations est partiel; vérifier annotation_view_evidence dans source_report."
        )
    if notes_requested is False or note_scan_status == "not_requested":
        source_warnings.append("Le parcours des notes n'a pas été demandé dans le rapport source.")
    elif note_scan_status == "partial":
        source_warnings.append("L'extraction des notes est partielle; vérifier note_view_evidence dans source_report.")

    dimensions: list[dict[str, Any]] = []
    seen_annotation_ids: set[str] = set()
    for index, raw in enumerate(raw_dimensions):
        context = f"dimensions[{index}]"
        if not isinstance(raw, dict):
            raise SolidWorksProbeImportError(f"{context} doit être un objet")
        annotation_id = raw.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"{context}.annotation_id doit être renseigné")
        if annotation_id in seen_annotation_ids:
            raise SolidWorksProbeImportError(f"annotation_id dupliqué: {annotation_id}")
        seen_annotation_ids.add(annotation_id)

        model_parameter_type = _enum_integer(
            raw.get("model_dimension_type_code"),
            context=f"{context}.model_dimension_type_code",
        )
        if model_parameter_type not in _PARAM_TYPE_UNITS:
            raise SolidWorksProbeImportError(
                f"{context}.model_dimension_type_code={model_parameter_type} "
                "n'a pas d'unité normalisée connue"
            )
        unit, system_unit = _PARAM_TYPE_UNITS[model_parameter_type]
        system_value = _finite_number(raw.get("system_value"), context=f"{context}.system_value")
        normalized_value = (
            system_value * 1000.0 if model_parameter_type == 0 else math.degrees(system_value)
        )
        if not math.isfinite(normalized_value):
            raise SolidWorksProbeImportError(f"{context}.system_value dépasse la plage normalisable")
        normalized_value = round(normalized_value, 9)

        display_type_raw = raw.get("dimension_type_code")
        if display_type_raw is None:
            display_type = None
        else:
            display_type = _enum_integer(display_type_raw, context=f"{context}.dimension_type_code")
        text_parts = _text_parts(raw)
        measurement_kind = _measurement_kind(
            raw,
            parameter_type=model_parameter_type,
            display_type=display_type,
            text_parts=text_parts,
        )
        shorter_side_length = _angular_shorter_side_length(raw, context=context)
        role, role_evidence = _role(raw, text_parts)

        for name in ("sheet", "view", "view_context_id"):
            if raw.get(name) is not None and not isinstance(raw.get(name), str):
                raise SolidWorksProbeImportError(f"{context}.{name} doit être une chaîne ou null")
        if raw.get("position_evidence") is not None and not isinstance(raw.get("position_evidence"), dict):
            raise SolidWorksProbeImportError(f"{context}.position_evidence doit être un objet ou absent")

        dimension_warnings = raw.get("warnings", [])
        if not isinstance(dimension_warnings, list) or any(not isinstance(item, str) for item in dimension_warnings):
            raise SolidWorksProbeImportError(f"{context}.warnings doit être une liste de chaînes")
        individual_tolerance, tolerance_warning = _individual_tolerance(
            raw,
            parameter_type=model_parameter_type,
            context=context,
        )
        if individual_tolerance is None:
            fit_tolerance, fit_warning = _fit_designation_tolerance(
                raw,
                nominal_value=normalized_value,
                parameter_type=model_parameter_type,
                context=context,
            )
            if fit_tolerance is not None:
                individual_tolerance = fit_tolerance
                tolerance_warning = None
            elif fit_warning is not None:
                tolerance_warning = fit_warning
        individual_limit = _user_confirmed_minimum_limit(
            raw,
            drawing_file_name=file_name,
            annotation_id=annotation_id,
            nominal_value=normalized_value,
            parameter_type=model_parameter_type,
        )
        normalized_method = (
            individual_tolerance.get("normalization_method")
            if isinstance(individual_tolerance, dict)
            else None
        )
        bounds_resolved_from_supported_source = normalized_method in {
            "symmetric_maximum_mirrored",
            "iso286_designation_resolved",
        }
        expected_invalid_bounds_warning = (
            "Type de tolérance présent, mais les deux bornes numériques ne sont pas déclarées valides par SolidWorks."
        )
        source_warnings.extend(
            f"{annotation_id}: {warning}"
            for warning in dimension_warnings
            if not (bounds_resolved_from_supported_source and warning == expected_invalid_bounds_warning)
        )
        if tolerance_warning:
            source_warnings.append(tolerance_warning)

        dimension = {
            "annotation_id": annotation_id,
            "sheet": raw.get("sheet"),
            "view": raw.get("view"),
            # GetText parts are fragments, not the complete formatted display string.
            "displayed_text": None,
            "measurement_kind": measurement_kind,
            "value": normalized_value,
            "unit": unit,
            "role": role,
            "role_evidence": role_evidence,
            "pattern_count": None,
            "physical_feature_ref": None,
            "individual_tolerance": individual_tolerance,
            "individual_limit": individual_limit,
            "general_tolerance_reference": {
                "status": "unresolved",
                "reason": (
                    "La référence générale sera résolue après détection du profil et "
                    "contrôle des données disponibles."
                ),
            },
            "source_evidence": _source_evidence(raw, system_value_unit=system_unit),
        }
        if shorter_side_length is not None:
            dimension["angular_shorter_side_length"] = shorter_side_length
        dimensions.append(dimension)

    source_report = {
        "format": "solidworks_probe_json",
        "probe_schema_version": report["probe_schema_version"],
        "probe_kind": report["probe_kind"],
        "read_only": True,
        "solidworks_revision": report.get("solidworks_revision"),
        "system_value_unit_note": report["system_value_unit_note"],
        "drawing_path_scope_sha256": report.get("drawing_path_scope_sha256"),
        "opened_by_probe": report.get("opened_by_probe"),
        "opened_readonly_by_probe": report.get("opened_readonly_by_probe"),
        "notes_requested": notes_requested,
        "note_scan_status": note_scan_status,
        "notes_field_present": isinstance(report.get("notes"), list),
        "note_view_evidence": note_view_evidence,
        "limitations": source_limitations,
    }
    for key in (
        "extraction_kind",
        "drawing_source_identity",
        "read_only_execution_evidence",
        "model_identity_evidence",
        "annotation_feature_link_scope",
        "annotation_feature_links",
    ):
        if key in report:
            source_report[key] = deepcopy(report[key])
    if document_units_evidence is not None:
        source_report["document_units_evidence"] = document_units_evidence
        if document_units_evidence.get("status") != "returned":
            source_warnings.append(
                "Les unités d'affichage du document n'ont pas été confirmées; les chaînes de valeurs GTol restent brutes."
            )
    if "annotations_requested" in report:
        source_report["annotations_requested"] = annotations_requested
    if "annotation_scan_status" in report:
        source_report["annotation_scan_status"] = annotation_scan_status
    if "annotation_view_evidence" in report:
        source_report["annotation_view_evidence"] = annotation_view_evidence
    if "view_context_evidence" in report:
        source_report["view_context_evidence"] = view_context_evidence
    if extractor_version is not None:
        source_report["extractor_version"] = extractor_version
    resolved_individual_count = sum(
        dimension.get("individual_tolerance") is not None
        or isinstance(dimension.get("individual_limit"), dict)
        and dimension["individual_limit"].get("status") == "resolved"
        for dimension in dimensions
    )
    extraction_warnings = [
        "Le rapport ne fournit pas le texte d'affichage complet; les fragments bruts sont "
        "conservés dans source_evidence.",
        "Le résolveur dimensionnel applique ISO 2768-1:1989 classe m dans son périmètre; "
        "les désignations FIT/METRIC prises en charge utilisent les tables ISO 286 fournies. "
        "Les règles ISO 2768-2 classe K sont examinées séparément avec leurs références et applicabilité.",
        "Les entités attachées et les liens API face->IFeature restent des éléments de preuve bruts; "
        "aucun physical_feature_ref fonctionnel n'est inféré.",
        "Les éventuels nombres de motif ne sont pas extraits; ils ne sont pas inférés "
        "des noms d'annotations.",
    ]
    if resolved_individual_count < len(dimensions):
        extraction_warnings.append(
            f"Tolérances/limites individuelles résolues avec preuves suffisantes: "
            f"{resolved_individual_count}/{len(dimensions)}; les autres restent visibles comme non résolues "
            "ou hors périmètre, sans déduction à partir des seuls zéros invalides."
        )
    if notes_requested is False or note_scan_status == "not_requested":
        extraction_warnings.append("Les notes n'ont pas été demandées à l'extracteur.")
    elif report.get("notes") is None:
        extraction_warnings.append("Le rapport source ne contient pas d'extraction de notes; leur absence n'est pas confirmée.")
    else:
        extraction_warnings.append(
            f"{len(notes)} note(s) conservée(s) en texte brut; seules les désignations ISO 2768-mK:1989 "
            "non ambiguës sont reconnues; les règles K sont évaluées séparément des notes brutes."
        )
    if source_warnings:
        extraction_warnings.extend(dict.fromkeys(source_warnings))

    digest = {
        "schema_version": "0.1.0",
        "origin": "solidworks_extractor",
        "source_report": source_report,
        "notes": notes,
        "drawing": {
            "file_name": file_name,
            "solidworks_version": report.get("solidworks_revision"),
            "standard_note": None,
            "units": None,
        },
        "dimensions": dimensions,
        "extraction_errors": [],
        "extraction_warnings": extraction_warnings,
    }
    digest = resolve_general_tolerances(digest, use_project_default=False)
    profile = digest["drawing"].get("general_tolerance_profile", {})
    if profile.get("status") != "resolved" and isinstance(profile.get("reason"), str):
        digest["extraction_warnings"].append(profile["reason"])
    return digest


def apply_angular_shorter_side_inputs(digest: Any, sidecar: Any) -> dict[str, Any]:
    """Copy a digest and merge explicitly sourced angular lengths by annotation ID.

    The sidecar is an external, auditable input. It never changes the original
    native probe file, and it cannot overwrite an existing angular length or a
    previously resolved general-tolerance reference.
    """
    if not isinstance(digest, dict):
        raise SolidWorksProbeImportError("Le digest doit être un objet avant l'application du sidecar")
    if not isinstance(sidecar, dict):
        raise SolidWorksProbeImportError("Le sidecar de longueurs angulaires doit être un objet JSON")
    if sidecar.get("schema_version") != SUPPORTED_ANGULAR_SIDE_INPUT_SCHEMA_VERSION:
        raise SolidWorksProbeImportError(
            "schema_version du sidecar non pris en charge: "
            f"{sidecar.get('schema_version')!r}; attendu {SUPPORTED_ANGULAR_SIDE_INPUT_SCHEMA_VERSION!r}"
        )
    if set(sidecar) != {"schema_version", "angular_shorter_side_lengths"}:
        raise SolidWorksProbeImportError(
            "Le sidecar doit contenir uniquement schema_version et angular_shorter_side_lengths"
        )
    records = sidecar.get("angular_shorter_side_lengths")
    if not isinstance(records, list):
        raise SolidWorksProbeImportError("angular_shorter_side_lengths doit être une liste")

    result = deepcopy(digest)
    dimensions = result.get("dimensions")
    if not isinstance(dimensions, list):
        raise SolidWorksProbeImportError("Le digest doit contenir une liste dimensions pour le sidecar")
    dimensions_by_id: dict[str, dict[str, Any]] = {}
    for index, dimension in enumerate(dimensions):
        if not isinstance(dimension, dict):
            raise SolidWorksProbeImportError(f"dimensions[{index}] doit être un objet")
        annotation_id = dimension.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"dimensions[{index}].annotation_id doit être renseigné")
        if annotation_id in dimensions_by_id:
            raise SolidWorksProbeImportError(
                f"annotation_id non unique dans le digest; entrée sidecar ambiguë: {annotation_id}"
            )
        dimensions_by_id[annotation_id] = dimension

    seen_annotation_ids: set[str] = set()
    for index, record in enumerate(records):
        context = f"angular_shorter_side_lengths[{index}]"
        if not isinstance(record, dict):
            raise SolidWorksProbeImportError(f"{context} doit être un objet")
        if set(record) != {"annotation_id", "value", "unit", "source"}:
            raise SolidWorksProbeImportError(
                f"{context} doit contenir uniquement annotation_id, value, unit et source"
            )
        annotation_id = record.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"{context}.annotation_id doit être une chaîne non vide")
        if annotation_id in seen_annotation_ids:
            raise SolidWorksProbeImportError(f"annotation_id dupliqué dans le sidecar: {annotation_id}")
        seen_annotation_ids.add(annotation_id)

        dimension = dimensions_by_id.get(annotation_id)
        if dimension is None:
            raise SolidWorksProbeImportError(
                f"{context}: annotation_id absent du digest: {annotation_id}"
            )
        if dimension.get("measurement_kind") != "angle" or dimension.get("unit") != "deg":
            raise SolidWorksProbeImportError(
                f"{context}: {annotation_id} ne désigne pas une cote angulaire en degrés"
            )
        if dimension.get("angular_shorter_side_length") is not None:
            raise SolidWorksProbeImportError(
                f"{context}: une longueur du côté court existe déjà pour {annotation_id}; aucun remplacement n'est fait"
            )
        existing_reference = dimension.get("general_tolerance_reference")
        if isinstance(existing_reference, dict) and existing_reference.get("status") == "resolved":
            raise SolidWorksProbeImportError(
                f"{context}: la référence générale de {annotation_id} est déjà résolue; aucun remplacement n'est fait"
            )

        value = _finite_number(record.get("value"), context=f"{context}.value")
        if value <= 0:
            raise SolidWorksProbeImportError(f"{context}.value doit être strictement positif")
        if record.get("unit") != "mm":
            raise SolidWorksProbeImportError(f"{context}.unit doit valoir 'mm'")
        source = record.get("source")
        if not isinstance(source, str) or not source.strip():
            raise SolidWorksProbeImportError(f"{context}.source doit décrire une provenance non vide")

        normalized = {"value": round(value, 9), "unit": "mm", "source": source.strip()}
        dimension["angular_shorter_side_length"] = deepcopy(normalized)
        source_evidence = dimension.get("source_evidence")
        if source_evidence is None:
            source_evidence = {}
        elif not isinstance(source_evidence, dict):
            raise SolidWorksProbeImportError(
                f"dimensions[{annotation_id}].source_evidence doit être un objet pour recevoir la provenance"
            )
        source_evidence["angular_shorter_side_length"] = deepcopy(normalized)
        source_evidence["angular_shorter_side_length_input_method"] = "external_sidecar"
        dimension["source_evidence"] = source_evidence
    return result


def apply_provided_dimension_interpretations(digest: Any, sidecar: Any) -> dict[str, Any]:
    """Apply explicitly sourced measurement corrections by exact annotation ID.

    SolidWorks' raw values and type codes remain in source_evidence. The
    sidecar changes only the normalized kind/value/unit and records both the
    original interpretation and its provenance; it never changes role or
    tolerance evidence.
    """
    if not isinstance(digest, dict):
        raise SolidWorksProbeImportError(
            "Le digest doit être un objet avant l'application des interprétations de cotes"
        )
    if not isinstance(sidecar, dict):
        raise SolidWorksProbeImportError("Le sidecar d'interprétation des cotes doit être un objet JSON")
    if sidecar.get("schema_version") != SUPPORTED_DIMENSION_INTERPRETATION_INPUT_SCHEMA_VERSION:
        raise SolidWorksProbeImportError(
            "schema_version du sidecar d'interprétation non pris en charge: "
            f"{sidecar.get('schema_version')!r}; attendu "
            f"{SUPPORTED_DIMENSION_INTERPRETATION_INPUT_SCHEMA_VERSION!r}"
        )
    if set(sidecar) != {"schema_version", "drawing_file_name", "dimension_interpretations"}:
        raise SolidWorksProbeImportError(
            "Le sidecar doit contenir uniquement schema_version, drawing_file_name et dimension_interpretations"
        )
    drawing_file_name = sidecar.get("drawing_file_name")
    if not isinstance(drawing_file_name, str) or not drawing_file_name.strip():
        raise SolidWorksProbeImportError("drawing_file_name du sidecar doit être renseigné")
    drawing = digest.get("drawing")
    if not isinstance(drawing, dict):
        raise SolidWorksProbeImportError("Le digest doit contenir un objet drawing pour le sidecar")
    if drawing.get("file_name") != drawing_file_name:
        raise SolidWorksProbeImportError(
            "Le sidecar vise un autre dessin: "
            f"{drawing_file_name!r} != {drawing.get('file_name')!r}"
        )
    records = sidecar.get("dimension_interpretations")
    if not isinstance(records, list):
        raise SolidWorksProbeImportError("dimension_interpretations doit être une liste")

    result = deepcopy(digest)
    dimensions = result.get("dimensions")
    if not isinstance(dimensions, list):
        raise SolidWorksProbeImportError(
            "Le digest doit contenir une liste dimensions pour le sidecar d'interprétation"
        )
    dimensions_by_id: dict[str, dict[str, Any]] = {}
    for index, dimension in enumerate(dimensions):
        if not isinstance(dimension, dict):
            raise SolidWorksProbeImportError(f"dimensions[{index}] doit être un objet")
        annotation_id = dimension.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"dimensions[{index}].annotation_id doit être renseigné")
        if annotation_id in dimensions_by_id:
            raise SolidWorksProbeImportError(
                f"annotation_id non unique dans le digest; entrée sidecar ambiguë: {annotation_id}"
            )
        dimensions_by_id[annotation_id] = dimension

    seen_annotation_ids: set[str] = set()
    for index, record in enumerate(records):
        context = f"dimension_interpretations[{index}]"
        if not isinstance(record, dict):
            raise SolidWorksProbeImportError(f"{context} doit être un objet")
        expected_keys = {"annotation_id", "measurement_kind", "value", "unit", "source"}
        if set(record) != expected_keys:
            raise SolidWorksProbeImportError(
                f"{context} doit contenir uniquement annotation_id, measurement_kind, value, unit et source"
            )
        annotation_id = record.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"{context}.annotation_id doit être une chaîne non vide")
        if annotation_id in seen_annotation_ids:
            raise SolidWorksProbeImportError(f"annotation_id dupliqué dans le sidecar: {annotation_id}")
        seen_annotation_ids.add(annotation_id)
        dimension = dimensions_by_id.get(annotation_id)
        if dimension is None:
            raise SolidWorksProbeImportError(f"{context}: annotation_id absent du digest: {annotation_id}")
        if dimension.get("measurement_interpretation_evidence") is not None:
            raise SolidWorksProbeImportError(
                f"{context}: une interprétation fournie existe déjà pour {annotation_id}; aucun remplacement n'est fait"
            )
        existing_reference = dimension.get("general_tolerance_reference")
        if isinstance(existing_reference, dict) and existing_reference.get("status") in {
            "resolved",
            "not_applicable",
        }:
            raise SolidWorksProbeImportError(
                f"{context}: la référence générale de {annotation_id} est déjà traitée; aucun remplacement n'est fait"
            )
        if dimension.get("individual_tolerance") is not None:
            raise SolidWorksProbeImportError(
                f"{context}: une tolérance individuelle existe pour {annotation_id}; son unité ne serait pas re-normalisée"
            )

        measurement_kind = record.get("measurement_kind")
        if not isinstance(measurement_kind, str) or measurement_kind not in _PROVIDED_MEASUREMENT_KINDS:
            raise SolidWorksProbeImportError(f"{context}.measurement_kind n'est pas pris en charge")
        unit = record.get("unit")
        if not isinstance(unit, str) or unit not in {"mm", "deg"}:
            raise SolidWorksProbeImportError(f"{context}.unit doit valoir 'mm' ou 'deg'")
        if measurement_kind == "angle" and unit != "deg":
            raise SolidWorksProbeImportError(f"{context}: une cote angle doit être en degrés")
        if measurement_kind not in {"angle", "other"} and unit != "mm":
            raise SolidWorksProbeImportError(f"{context}: une cote non angulaire doit être en millimètres")
        if dimension.get("angular_shorter_side_length") is not None and (
            measurement_kind != "angle" or unit != "deg"
        ):
            raise SolidWorksProbeImportError(
                f"{context}: la mesure n'est plus angulaire mais une longueur de côté court est déjà attachée"
            )
        value = round(_finite_number(record.get("value"), context=f"{context}.value"), 9)
        source = record.get("source")
        if not isinstance(source, str) or not source.strip():
            raise SolidWorksProbeImportError(f"{context}.source doit décrire une provenance non vide")

        original = {
            "measurement_kind": dimension.get("measurement_kind"),
            "value": dimension.get("value"),
            "unit": dimension.get("unit"),
        }
        provided = {
            "measurement_kind": measurement_kind,
            "value": value,
            "unit": unit,
        }
        evidence = {
            "status": "provided",
            "method": "external_sidecar",
            "original": original,
            "provided": provided,
            "source": source.strip(),
        }
        dimension.update(provided)
        dimension["measurement_interpretation_evidence"] = evidence
        source_evidence = dimension.get("source_evidence")
        if source_evidence is None:
            source_evidence = {}
        elif not isinstance(source_evidence, dict):
            raise SolidWorksProbeImportError(
                f"dimensions[{annotation_id}].source_evidence doit être un objet pour recevoir la provenance"
            )
        source_evidence["measurement_interpretation_input"] = deepcopy(evidence)
        dimension["source_evidence"] = source_evidence
    return result


def apply_provided_dimension_role_interpretations(digest: Any, sidecar: Any) -> dict[str, Any]:
    """Apply PDF-backed role interpretations by exact annotation ID and source.

    The normalized role is added alongside the untouched SolidWorks API evidence.
    This sidecar is accepted only for dimensions whose extracted role is unknown;
    it cannot silently replace an existing driving/reference classification.
    """
    if not isinstance(digest, dict):
        raise SolidWorksProbeImportError(
            "Le digest doit être un objet avant l'application des interprétations de rôle"
        )
    if not isinstance(sidecar, dict):
        raise SolidWorksProbeImportError("Le sidecar d'interprétation de rôle doit être un objet JSON")
    if sidecar.get("schema_version") != SUPPORTED_DIMENSION_ROLE_INPUT_SCHEMA_VERSION:
        raise SolidWorksProbeImportError(
            "schema_version du sidecar de rôle non pris en charge: "
            f"{sidecar.get('schema_version')!r}; attendu "
            f"{SUPPORTED_DIMENSION_ROLE_INPUT_SCHEMA_VERSION!r}"
        )
    if set(sidecar) != {"schema_version", "drawing_file_name", "role_interpretations"}:
        raise SolidWorksProbeImportError(
            "Le sidecar de rôle doit contenir uniquement schema_version, drawing_file_name et role_interpretations"
        )
    drawing_file_name = sidecar.get("drawing_file_name")
    if not isinstance(drawing_file_name, str) or not drawing_file_name.strip():
        raise SolidWorksProbeImportError("drawing_file_name du sidecar de rôle doit être renseigné")
    drawing = digest.get("drawing")
    if not isinstance(drawing, dict):
        raise SolidWorksProbeImportError("Le digest doit contenir un objet drawing pour le sidecar de rôle")
    if drawing.get("file_name") != drawing_file_name:
        raise SolidWorksProbeImportError(
            "Le sidecar de rôle vise un autre dessin: "
            f"{drawing_file_name!r} != {drawing.get('file_name')!r}"
        )
    records = sidecar.get("role_interpretations")
    if not isinstance(records, list):
        raise SolidWorksProbeImportError("role_interpretations doit être une liste")

    result = deepcopy(digest)
    dimensions = result.get("dimensions")
    if not isinstance(dimensions, list):
        raise SolidWorksProbeImportError(
            "Le digest doit contenir une liste dimensions pour le sidecar de rôle"
        )
    dimensions_by_id: dict[str, dict[str, Any]] = {}
    for index, dimension in enumerate(dimensions):
        if not isinstance(dimension, dict):
            raise SolidWorksProbeImportError(f"dimensions[{index}] doit être un objet")
        annotation_id = dimension.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"dimensions[{index}].annotation_id doit être renseigné")
        if annotation_id in dimensions_by_id:
            raise SolidWorksProbeImportError(
                f"annotation_id non unique dans le digest; entrée sidecar ambiguë: {annotation_id}"
            )
        dimensions_by_id[annotation_id] = dimension

    seen_annotation_ids: set[str] = set()
    for index, record in enumerate(records):
        context = f"role_interpretations[{index}]"
        if not isinstance(record, dict):
            raise SolidWorksProbeImportError(f"{context} doit être un objet")
        if set(record) != {"annotation_id", "role", "source"}:
            raise SolidWorksProbeImportError(
                f"{context} doit contenir uniquement annotation_id, role et source"
            )
        annotation_id = record.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise SolidWorksProbeImportError(f"{context}.annotation_id doit être une chaîne non vide")
        if annotation_id in seen_annotation_ids:
            raise SolidWorksProbeImportError(f"annotation_id dupliqué dans le sidecar: {annotation_id}")
        seen_annotation_ids.add(annotation_id)
        dimension = dimensions_by_id.get(annotation_id)
        if dimension is None:
            raise SolidWorksProbeImportError(f"{context}: annotation_id absent du digest: {annotation_id}")
        if dimension.get("role") != "unknown":
            raise SolidWorksProbeImportError(
                f"{context}: le rôle de {annotation_id} n'est pas unknown; aucun remplacement n'est fait"
            )
        if dimension.get("role_interpretation_evidence") is not None:
            raise SolidWorksProbeImportError(
                f"{context}: une interprétation de rôle existe déjà pour {annotation_id}; aucun remplacement n'est fait"
            )
        role = record.get("role")
        if not isinstance(role, str) or role not in {"driving", "reference"}:
            raise SolidWorksProbeImportError(f"{context}.role doit valoir 'driving' ou 'reference'")
        source = record.get("source")
        if not isinstance(source, str) or not source.strip():
            raise SolidWorksProbeImportError(f"{context}.source doit décrire une provenance non vide")

        evidence = {
            "status": "provided",
            "method": "external_sidecar",
            "original_role": "unknown",
            "provided_role": role,
            "source": source.strip(),
        }
        dimension["role"] = role
        dimension["role_interpretation_evidence"] = evidence

    warnings = result.get("extraction_warnings")
    if isinstance(warnings, list) and records:
        warning = (
            "Un sidecar externe fournit une interprétation visuelle de rôle pour "
            f"{len(records)} annotation(s); les preuves API SolidWorks originales restent conservées séparément."
        )
        if warning not in warnings:
            warnings.append(warning)
    return result


def apply_provided_standard_note(digest: Any, sidecar: Any) -> dict[str, Any]:
    """Copy a digest and attach a user-provided standard note with provenance."""
    if not isinstance(digest, dict):
        raise SolidWorksProbeImportError("Le digest doit être un objet avant l'application de la note fournie")
    if not isinstance(sidecar, dict):
        raise SolidWorksProbeImportError("Le sidecar de note générale doit être un objet JSON")
    if sidecar.get("schema_version") != SUPPORTED_STANDARD_NOTE_INPUT_SCHEMA_VERSION:
        raise SolidWorksProbeImportError(
            "schema_version du sidecar de note non pris en charge: "
            f"{sidecar.get('schema_version')!r}; attendu {SUPPORTED_STANDARD_NOTE_INPUT_SCHEMA_VERSION!r}"
        )
    if set(sidecar) != {"schema_version", "standard_note", "source"}:
        raise SolidWorksProbeImportError(
            "Le sidecar de note doit contenir uniquement schema_version, standard_note et source"
        )
    standard_note = sidecar.get("standard_note")
    if not isinstance(standard_note, str) or not standard_note.strip():
        raise SolidWorksProbeImportError("standard_note doit être une chaîne non vide")
    source = sidecar.get("source")
    if not isinstance(source, str) or not source.strip():
        raise SolidWorksProbeImportError("source doit décrire la provenance de la note fournie")

    result = deepcopy(digest)
    drawing = result.get("drawing")
    if not isinstance(drawing, dict):
        raise SolidWorksProbeImportError("Le digest doit contenir un objet drawing pour la note fournie")
    existing_note = drawing.get("standard_note")
    if isinstance(existing_note, str) and existing_note.strip():
        raise SolidWorksProbeImportError(
            "drawing.standard_note est déjà renseigné; le sidecar ne le remplace pas"
        )
    dimensions = result.get("dimensions")
    if isinstance(dimensions, list) and any(
        isinstance(dimension, dict)
        and isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "resolved"
        for dimension in dimensions
    ):
        raise SolidWorksProbeImportError(
            "Au moins une référence générale est déjà résolue; le sidecar ne remplace pas le profil existant"
        )

    drawing["standard_note"] = standard_note.strip()
    drawing["standard_note_source"] = "provided"
    drawing["standard_note_provenance"] = source.strip()

    previous_profile = drawing.get("general_tolerance_profile")
    previous_reason = previous_profile.get("reason") if isinstance(previous_profile, dict) else None
    warnings = result.get("extraction_warnings")
    if isinstance(warnings, list):
        result["extraction_warnings"] = [
            warning for warning in warnings if not isinstance(previous_reason, str) or warning != previous_reason
        ]
        result["extraction_warnings"].append(
            "La désignation de tolérance générale a été fournie explicitement; "
            "elle n'a pas été lue dans les notes par l'API SolidWorks."
        )
    return result
