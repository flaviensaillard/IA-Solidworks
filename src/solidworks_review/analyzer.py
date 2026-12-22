"""Pure, deterministic rules for a normalized DrawingDigest.

This module does not call SolidWorks. Physical feature references remain
extractor-supplied, while ISO general-tolerance references are delegated to the
versioned standards resolver; unresolved inputs stay visible.
"""

from __future__ import annotations

from collections import defaultdict
from math import isclose, isfinite
from typing import Any

from .geometric_tolerances import build_geometric_tolerance_review
from .standards import resolve_general_tolerances

ANALYZER_VERSION = "0.1.0"
SUPPORTED_DIGEST_VERSION = "0.1.0"
_EPSILON = 1e-9
_UNITS = {"mm", "deg"}
_MEASUREMENT_KINDS = {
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
_ROLES = {"driving", "reference", "unknown"}


class DigestValidationError(ValueError):
    """Raised when a digest does not meet the minimum v0.1 contract."""


def _is_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _require_number(mapping: dict[str, Any], key: str, context: str) -> float:
    value = mapping.get(key)
    if not _is_number(value):
        raise DigestValidationError(f"{context}.{key} doit être un nombre fini")
    return float(value)


def _validate_tolerance_bounds(
    tolerance: Any,
    *,
    context: str,
    expected_unit: str,
    require_provenance: bool = False,
) -> None:
    if not isinstance(tolerance, dict):
        raise DigestValidationError(f"{context} doit être un objet de tolérance")
    lower = _require_number(tolerance, "lower_deviation", context)
    upper = _require_number(tolerance, "upper_deviation", context)
    if lower > upper:
        raise DigestValidationError(f"{context}: lower_deviation doit être <= upper_deviation")
    if tolerance.get("unit") != expected_unit:
        raise DigestValidationError(f"{context}.unit doit valoir {expected_unit!r}")
    normalization_method = tolerance.get("normalization_method")
    if "normalization_method" in tolerance and normalization_method not in {
        "symmetric_maximum_mirrored",
        "iso286_designation_resolved",
    }:
        raise DigestValidationError(f"{context}.normalization_method n'est pas pris en charge")
    if normalization_method == "iso286_designation_resolved":
        for key in ("standard", "designation", "feature_type", "position", "IT_grade", "rule_ref"):
            if not isinstance(tolerance.get(key), str) or not tolerance[key].strip():
                raise DigestValidationError(f"{context}.{key} doit être renseigné pour une résolution ISO 286")
        provenance = tolerance.get("source_provenance")
        if not isinstance(provenance, dict) or provenance.get("source_type") != "user_supplied_csv":
            raise DigestValidationError(f"{context}.source_provenance doit identifier les tables CSV fournies")
        sources = provenance.get("sources")
        if not isinstance(sources, list) or len(sources) != 2 or any(not isinstance(source, dict) for source in sources):
            raise DigestValidationError(f"{context}.source_provenance.sources doit contenir les deux tables ISO 286")
    if require_provenance:
        for key in ("standard", "class", "rule_ref"):
            if not isinstance(tolerance.get(key), str) or not tolerance[key].strip():
                raise DigestValidationError(f"{context}.{key} doit être renseigné")


def _validate_individual_limit(
    limit: Any,
    *,
    context: str,
    expected_unit: str,
    drawing_file_name: str,
    annotation_id: str,
) -> None:
    if not isinstance(limit, dict):
        raise DigestValidationError(f"{context} doit être un objet de limite individuelle")
    if limit.get("status") != "resolved" or limit.get("limit_type") != "minimum":
        raise DigestValidationError(f"{context} doit être une limite minimale explicitement résolue")
    _require_number(limit, "limit_value", context)
    if limit.get("unit") != expected_unit:
        raise DigestValidationError(f"{context}.unit doit valoir {expected_unit!r}")
    if limit.get("inclusive") is not True:
        raise DigestValidationError(f"{context}.inclusive doit confirmer une borne minimale inclusive")
    if limit.get("opposite_limit") is not None or limit.get("opposite_limit_status") != "not_specified":
        raise DigestValidationError(f"{context} ne doit pas inventer la borne opposée absente")
    if limit.get("applies_to_dimension") is not True or limit.get("application_status") != "user_confirmed_applicable":
        raise DigestValidationError(f"{context} doit conserver la confirmation d'applicabilité utilisateur")
    if limit.get("standard") != "SolidWorks swTolMIN":
        raise DigestValidationError(f"{context}.standard doit identifier swTolMIN")
    if limit.get("normalization_method") != "user_confirmed_swTolMIN_minimum":
        raise DigestValidationError(f"{context}.normalization_method n'est pas pris en charge")
    if not isinstance(limit.get("rule_ref"), str) or not limit["rule_ref"].strip():
        raise DigestValidationError(f"{context}.rule_ref doit être renseigné")
    provenance = limit.get("source_provenance")
    if not isinstance(provenance, dict) or provenance.get("source_type") != "explicit_user_confirmation":
        raise DigestValidationError(f"{context}.source_provenance doit préserver la confirmation utilisateur")
    for key in ("confirmation", "scope", "drawing_file_name", "annotation_id"):
        if not isinstance(provenance.get(key), str) or not provenance[key].strip():
            raise DigestValidationError(f"{context}.source_provenance.{key} doit être renseigné")
    if provenance.get("scope") != "exact_drawing_and_annotation_only":
        raise DigestValidationError(f"{context}.source_provenance.scope doit limiter la confirmation au cas exact")
    if provenance.get("drawing_file_name") != drawing_file_name:
        raise DigestValidationError(f"{context}.source_provenance.drawing_file_name ne correspond pas au dessin")
    if provenance.get("annotation_id") != annotation_id:
        raise DigestValidationError(f"{context}.source_provenance.annotation_id ne correspond pas à la cote")


def validate_digest(digest: Any) -> None:
    """Validate the minimum contract needed by the prototype rules."""
    if not isinstance(digest, dict):
        raise DigestValidationError("Le digest doit être un objet JSON")
    if digest.get("schema_version") != SUPPORTED_DIGEST_VERSION:
        raise DigestValidationError(
            f"schema_version doit être {SUPPORTED_DIGEST_VERSION!r}; reçu {digest.get('schema_version')!r}"
        )

    drawing = digest.get("drawing")
    if not isinstance(drawing, dict) or not isinstance(drawing.get("file_name"), str) or not drawing["file_name"].strip():
        raise DigestValidationError("drawing.file_name doit être renseigné")
    standard_note = drawing.get("standard_note")
    if standard_note is not None and not isinstance(standard_note, str):
        raise DigestValidationError("drawing.standard_note doit être une chaîne ou null")
    standard_note_source = drawing.get("standard_note_source")
    if standard_note_source is not None and standard_note_source not in {
        "detected_notes",
        "provided",
        "project_default",
    }:
        raise DigestValidationError("drawing.standard_note_source n'est pas pris en charge")
    standard_note_provenance = drawing.get("standard_note_provenance")
    if standard_note_provenance is not None and (
        not isinstance(standard_note_provenance, str) or not standard_note_provenance.strip()
    ):
        raise DigestValidationError("drawing.standard_note_provenance doit être une chaîne non vide")
    if standard_note_source in {"provided", "project_default"}:
        if not isinstance(standard_note, str) or not standard_note.strip():
            raise DigestValidationError(
                "drawing.standard_note doit être renseignée pour une note fournie ou par défaut"
            )
        if not isinstance(standard_note_provenance, str) or not standard_note_provenance.strip():
            raise DigestValidationError(
                "drawing.standard_note_provenance doit être renseignée pour une note fournie ou par défaut"
            )
    profile = drawing.get("general_tolerance_profile")
    if profile is not None:
        if not isinstance(profile, dict):
            raise DigestValidationError("drawing.general_tolerance_profile doit être un objet")
        if profile.get("status") not in {"resolved", "unresolved", "not_found"}:
            raise DigestValidationError("drawing.general_tolerance_profile.status invalide")

    dimensions = digest.get("dimensions")
    if not isinstance(dimensions, list):
        raise DigestValidationError("dimensions doit être une liste")

    ids: set[str] = set()
    for index, dimension in enumerate(dimensions):
        context = f"dimensions[{index}]"
        if not isinstance(dimension, dict):
            raise DigestValidationError(f"{context} doit être un objet")
        annotation_id = dimension.get("annotation_id")
        if not isinstance(annotation_id, str) or not annotation_id.strip():
            raise DigestValidationError(f"{context}.annotation_id doit être renseigné")
        if annotation_id in ids:
            raise DigestValidationError(f"annotation_id dupliqué dans le digest: {annotation_id}")
        ids.add(annotation_id)

        measurement_kind = dimension.get("measurement_kind")
        if not isinstance(measurement_kind, str) or measurement_kind not in _MEASUREMENT_KINDS:
            raise DigestValidationError(f"{context}.measurement_kind n'est pas pris en charge")
        _require_number(dimension, "value", context)
        unit = dimension.get("unit")
        if not isinstance(unit, str) or unit not in _UNITS:
            raise DigestValidationError(f"{context}.unit doit valoir 'mm' ou 'deg'")
        shorter_side = dimension.get("angular_shorter_side_length")
        if shorter_side is not None:
            if not isinstance(shorter_side, dict):
                raise DigestValidationError(f"{context}.angular_shorter_side_length doit être un objet ou null")
            _require_number(shorter_side, "value", f"{context}.angular_shorter_side_length")
            if shorter_side.get("unit") != "mm":
                raise DigestValidationError(f"{context}.angular_shorter_side_length.unit doit valoir 'mm'")
            source = shorter_side.get("source")
            if source is not None and (not isinstance(source, str) or not source.strip()):
                raise DigestValidationError(
                    f"{context}.angular_shorter_side_length.source doit être une chaîne non vide ou absente"
                )

        role = dimension.get("role", "driving")
        if not isinstance(role, str) or role not in _ROLES:
            raise DigestValidationError(f"{context}.role n'est pas pris en charge")

        role_evidence = dimension.get("role_evidence")
        if role_evidence is not None:
            if not isinstance(role_evidence, dict):
                raise DigestValidationError(f"{context}.role_evidence doit être un objet")
            role_status = role_evidence.get("status")
            if not isinstance(role_status, str) or role_status not in {
                "detected",
                "explicit_non_reference",
                "cad_state_only",
                "unresolved",
                "conflict",
            }:
                raise DigestValidationError(f"{context}.role_evidence.status invalide")
            role_method = role_evidence.get("method")
            if not isinstance(role_method, str) or role_method not in {
                "idisplaydimension_is_reference_dim",
                "idimension_is_reference",
                "reference_api_consensus",
                "reference_consensus_with_parentheses_disabled",
                "idisplaydimension_show_parenthesis",
                "parentheses_in_display_text_parts",
                "solidworks_driven_state",
                "no_explicit_drawing_reference_marker",
                "conflicting_reference_signals",
            }:
                raise DigestValidationError(f"{context}.role_evidence.method invalide")
            reference_marker_status = role_evidence.get("reference_marker_status")
            if reference_marker_status is not None and (
                not isinstance(reference_marker_status, str)
                or reference_marker_status not in {"detected", "not_detected", "unavailable"}
            ):
                raise DigestValidationError(f"{context}.role_evidence.reference_marker_status invalide")
            for field in (
                "opening_parenthesis_in_prefix",
                "closing_parenthesis_in_suffix",
            ):
                if field in role_evidence and not isinstance(role_evidence[field], bool):
                    raise DigestValidationError(f"{context}.role_evidence.{field} doit être booléen")
            for field in (
                "display_dimension_is_reference",
                "dimension_is_reference",
                "show_parenthesis",
                "semantic_flags_differ_from_parenthesis_setting",
            ):
                if field in role_evidence and role_evidence[field] is not None and not isinstance(
                    role_evidence[field], bool
                ):
                    raise DigestValidationError(f"{context}.role_evidence.{field} doit être booléen ou null")
            driven_state = role_evidence.get("driven_state")
            if driven_state is not None and (
                isinstance(driven_state, bool) or not isinstance(driven_state, int)
            ):
                raise DigestValidationError(f"{context}.role_evidence.driven_state doit être entier ou null")

        role_interpretation = dimension.get("role_interpretation_evidence")
        if role_interpretation is not None:
            if not isinstance(role_interpretation, dict):
                raise DigestValidationError(f"{context}.role_interpretation_evidence doit être un objet")
            if role_interpretation.get("status") != "provided":
                raise DigestValidationError(f"{context}.role_interpretation_evidence.status doit valoir 'provided'")
            if role_interpretation.get("method") != "external_sidecar":
                raise DigestValidationError(
                    f"{context}.role_interpretation_evidence.method doit valoir 'external_sidecar'"
                )
            if role_interpretation.get("original_role") != "unknown":
                raise DigestValidationError(
                    f"{context}.role_interpretation_evidence.original_role doit valoir 'unknown'"
                )
            provided_role = role_interpretation.get("provided_role")
            if (
                not isinstance(provided_role, str)
                or provided_role not in {"driving", "reference"}
                or role != provided_role
            ):
                raise DigestValidationError(
                    f"{context}.role_interpretation_evidence.provided_role doit correspondre au rôle fourni"
                )
            role_source = role_interpretation.get("source")
            if not isinstance(role_source, str) or not role_source.strip():
                raise DigestValidationError(
                    f"{context}.role_interpretation_evidence.source doit être une chaîne non vide"
                )
            if set(role_interpretation) != {
                "status",
                "method",
                "original_role",
                "provided_role",
                "source",
            }:
                raise DigestValidationError(
                    f"{context}.role_interpretation_evidence contient des champs non pris en charge"
                )

        pattern_count = dimension.get("pattern_count", 1)
        if pattern_count is not None and (
            isinstance(pattern_count, bool) or not isinstance(pattern_count, int) or pattern_count < 1
        ):
            raise DigestValidationError(f"{context}.pattern_count doit être un entier >= 1 ou null")

        feature_ref = dimension.get("physical_feature_ref")
        if feature_ref is not None:
            if not isinstance(feature_ref, dict):
                raise DigestValidationError(f"{context}.physical_feature_ref doit être un objet ou null")
            if not isinstance(feature_ref.get("id"), str) or not feature_ref["id"].strip():
                raise DigestValidationError(f"{context}.physical_feature_ref.id doit être renseigné")
            confidence = feature_ref.get("confidence")
            if not isinstance(confidence, str) or confidence not in {"exact", "inferred"}:
                raise DigestValidationError(f"{context}.physical_feature_ref.confidence invalide")

        individual = dimension.get("individual_tolerance")
        if individual is not None:
            _validate_tolerance_bounds(
                individual,
                context=f"{context}.individual_tolerance",
                expected_unit=unit,
            )
        individual_limit = dimension.get("individual_limit")
        if individual_limit is not None:
            _validate_individual_limit(
                individual_limit,
                context=f"{context}.individual_limit",
                expected_unit=unit,
                drawing_file_name=drawing["file_name"],
                annotation_id=annotation_id,
            )

        general = dimension.get("general_tolerance_reference")
        if general is not None:
            if not isinstance(general, dict):
                raise DigestValidationError(f"{context}.general_tolerance_reference doit être un objet")
            status = general.get("status")
            if not isinstance(status, str) or status not in {"resolved", "not_applicable", "unresolved"}:
                raise DigestValidationError(f"{context}.general_tolerance_reference.status invalide")
            if status == "resolved":
                _validate_tolerance_bounds(
                    general,
                    context=f"{context}.general_tolerance_reference",
                    expected_unit=unit,
                    require_provenance=True,
                )
                if "applies_to_dimension" in general and not isinstance(general["applies_to_dimension"], bool):
                    raise DigestValidationError(
                        f"{context}.general_tolerance_reference.applies_to_dimension doit être booléen"
                    )
                application_status = general.get("application_status")
                if application_status is not None and application_status not in {
                    "applies",
                    "overridden_by_individual",
                }:
                    raise DigestValidationError(f"{context}.general_tolerance_reference.application_status invalide")
                if "angular_shorter_side_length" in general:
                    shorter_side_value = _require_number(
                        general,
                        "angular_shorter_side_length",
                        f"{context}.general_tolerance_reference",
                    )
                    if shorter_side_value <= 0 or general.get("angular_shorter_side_length_unit") != "mm":
                        raise DigestValidationError(
                            f"{context}.general_tolerance_reference doit garder une longueur de côté court positive en mm"
                        )
                    shorter_side_source = general.get("angular_shorter_side_length_source")
                    if not isinstance(shorter_side_source, str) or not shorter_side_source.strip():
                        raise DigestValidationError(
                            f"{context}.general_tolerance_reference.angular_shorter_side_length_source doit être renseignée"
                        )
                    input_method = general.get("angular_shorter_side_length_input_method")
                    if input_method is not None and input_method != "external_sidecar":
                        raise DigestValidationError(
                            f"{context}.general_tolerance_reference.angular_shorter_side_length_input_method invalide"
                        )

    notes = digest.get("notes", [])
    if not isinstance(notes, list):
        raise DigestValidationError("notes doit être une liste")
    note_ids: set[str] = set()
    for index, note in enumerate(notes):
        context = f"notes[{index}]"
        if not isinstance(note, dict):
            raise DigestValidationError(f"{context} doit être un objet")
        note_id = note.get("note_id")
        if not isinstance(note_id, str) or not note_id.strip():
            raise DigestValidationError(f"{context}.note_id doit être renseigné")
        if note_id in note_ids:
            raise DigestValidationError(f"note_id dupliqué dans le digest: {note_id}")
        note_ids.add(note_id)
        if "text" not in note:
            raise DigestValidationError(f"{context}.text doit être présent, sous forme de chaîne ou null")
        if note.get("text") is not None and not isinstance(note.get("text"), str):
            raise DigestValidationError(f"{context}.text doit être une chaîne ou null")
        for key in ("sheet", "view", "view_kind", "name", "source_method", "status"):
            if note.get(key) is not None and not isinstance(note.get(key), str):
                raise DigestValidationError(f"{context}.{key} doit être une chaîne ou null")
        if "source_evidence" in note and not isinstance(note["source_evidence"], dict):
            raise DigestValidationError(f"{context}.source_evidence doit être un objet")

    errors = digest.get("extraction_errors", [])
    if not isinstance(errors, list) or any(not isinstance(error, str) for error in errors):
        raise DigestValidationError("extraction_errors doit être une liste de chaînes")
    warnings = digest.get("extraction_warnings", [])
    if not isinstance(warnings, list) or any(not isinstance(warning, str) for warning in warnings):
        raise DigestValidationError("extraction_warnings doit être une liste de chaînes")
    for index, dimension in enumerate(dimensions):
        source_evidence = dimension.get("source_evidence")
        if source_evidence is not None and not isinstance(source_evidence, dict):
            raise DigestValidationError(f"dimensions[{index}].source_evidence doit être un objet")
        interpretation = dimension.get("measurement_interpretation_evidence")
        if interpretation is None:
            continue
        context = f"dimensions[{index}].measurement_interpretation_evidence"
        if not isinstance(interpretation, dict):
            raise DigestValidationError(f"{context} doit être un objet")
        if interpretation.get("status") != "provided":
            raise DigestValidationError(f"{context}.status invalide")
        if interpretation.get("method") != "external_sidecar":
            raise DigestValidationError(f"{context}.method invalide")
        source = interpretation.get("source")
        if not isinstance(source, str) or not source.strip():
            raise DigestValidationError(f"{context}.source doit être renseigné")
        for label in ("original", "provided"):
            item = interpretation.get(label)
            item_context = f"{context}.{label}"
            if not isinstance(item, dict):
                raise DigestValidationError(f"{item_context} doit être un objet")
            kind = item.get("measurement_kind")
            if not isinstance(kind, str) or kind not in _MEASUREMENT_KINDS:
                raise DigestValidationError(f"{item_context}.measurement_kind invalide")
            _require_number(item, "value", item_context)
            item_unit = item.get("unit")
            if not isinstance(item_unit, str) or item_unit not in _UNITS:
                raise DigestValidationError(f"{item_context}.unit doit valoir 'mm' ou 'deg'")
        provided = interpretation["provided"]
        if (
            provided["measurement_kind"] != dimension.get("measurement_kind")
            or provided["value"] != dimension.get("value")
            or provided["unit"] != dimension.get("unit")
        ):
            raise DigestValidationError(
                f"{context}.provided doit correspondre à l'interprétation normalisée de la cote"
            )


def _close(left: float, right: float) -> bool:
    return isclose(float(left), float(right), rel_tol=0.0, abs_tol=_EPSILON)


def _effective_tolerance(dimension: dict[str, Any]) -> dict[str, Any] | None:
    individual = dimension.get("individual_tolerance")
    if individual is not None:
        return individual
    general = dimension.get("general_tolerance_reference")
    if isinstance(general, dict) and general.get("status") == "resolved":
        return general
    return None


def _same_tolerance(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (
        left.get("unit") == right.get("unit")
        and _close(left["lower_deviation"], right["lower_deviation"])
        and _close(left["upper_deviation"], right["upper_deviation"])
    )


def _tolerance_evidence(dimension: dict[str, Any]) -> dict[str, Any] | None:
    tolerance = _effective_tolerance(dimension)
    if tolerance is None:
        return None
    evidence = {
        "lower_deviation": tolerance["lower_deviation"],
        "upper_deviation": tolerance["upper_deviation"],
        "unit": tolerance["unit"],
        "source": tolerance.get("standard", "individual_tolerance"),
    }
    if "normalization_method" in tolerance:
        evidence["normalization_method"] = tolerance["normalization_method"]
    for key in (
        "rule_id",
        "rule_ref",
        "designation",
        "feature_type",
        "position",
        "IT_grade",
        "fundamental_deviation_symbol",
        "fundamental_deviation_um",
        "tolerance_width_um",
        "lower_deviation_um",
        "upper_deviation_um",
        "nominal_value",
        "nominal_unit",
        "lower_limit_value",
        "upper_limit_value",
        "limit_values_unit",
        "size_range",
        "tolerance_notation",
        "source_provenance",
        "applies_to_dimension",
        "application_status",
        "range",
        "tolerance_notation",
        "profile_id",
        "profile_note_ids",
        "source_provenance",
        "angular_shorter_side_length",
        "angular_shorter_side_length_unit",
        "angular_shorter_side_length_source",
        "angular_shorter_side_length_input_method",
    ):
        if key in tolerance:
            evidence[key] = tolerance[key]
    return evidence


def _dimension_evidence(dimension: dict[str, Any]) -> dict[str, Any]:
    feature_ref = dimension.get("physical_feature_ref")
    evidence = {
        "annotation_id": dimension["annotation_id"],
        "sheet": dimension.get("sheet"),
        "view": dimension.get("view"),
        "displayed_text": dimension.get("displayed_text"),
        "measurement_kind": dimension["measurement_kind"],
        "value": dimension["value"],
        "unit": dimension["unit"],
        "pattern_count": dimension.get("pattern_count"),
        "effective_tolerance": _tolerance_evidence(dimension),
        "individual_limit": dimension.get("individual_limit"),
        "physical_feature_ref": feature_ref.get("id") if isinstance(feature_ref, dict) else None,
    }
    if isinstance(dimension.get("measurement_interpretation_evidence"), dict):
        evidence["measurement_interpretation_evidence"] = dimension["measurement_interpretation_evidence"]
    if isinstance(dimension.get("source_evidence"), dict):
        evidence["source_evidence"] = dimension["source_evidence"]
    return evidence


def _finding(
    *,
    rule_id: str,
    annotation_ids: list[str],
    severity: str,
    title: str,
    message: str,
    suggestion: str,
    evidence: dict[str, Any],
    norm_reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "finding_id": f"{rule_id}:{','.join(annotation_ids)}",
        "rule_id": rule_id,
        "status": "review_required",
        "severity": severity,
        "title": title,
        "message": message,
        "suggestion": suggestion,
        "evidence": evidence,
        "norm_reference": norm_reference,
    }


def _detect_same_feature_dimensions(dimensions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for dimension in dimensions:
        if dimension.get("role", "driving") != "driving":
            continue
        feature_ref = dimension.get("physical_feature_ref")
        pattern_count = dimension.get("pattern_count", 1)
        # Inferred or absent links and unknown pattern counts must never create
        # a definitive duplicate finding.
        if not isinstance(feature_ref, dict) or feature_ref.get("confidence") != "exact" or pattern_count is None:
            continue
        key = (
            feature_ref["id"],
            dimension["measurement_kind"],
            pattern_count,
        )
        groups[key].append(dimension)

    findings: list[dict[str, Any]] = []
    for (feature_id, measurement_kind, pattern_count), group in sorted(groups.items()):
        if len(group) < 2:
            continue
        group = sorted(group, key=lambda item: item["annotation_id"])
        annotation_ids = [item["annotation_id"] for item in group]
        values_equal = all(_close(group[0]["value"], item["value"]) for item in group[1:])
        evidence = {
            "physical_feature_ref": feature_id,
            "feature_ref_confidence": "exact",
            "measurement_kind": measurement_kind,
            "pattern_count": pattern_count,
            "dimensions": [_dimension_evidence(item) for item in group],
        }

        if not values_equal:
            findings.append(
                _finding(
                    rule_id="DIM-SAME-FEATURE-VALUE-CONFLICT",
                    annotation_ids=annotation_ids,
                    severity="high",
                    title="Valeurs différentes pour le même repère",
                    message="Des cotes du même type et du même repère physique indiquent des valeurs nominales différentes.",
                    suggestion="Vérifier la géométrie référencée, les valeurs affichées et l'intention de conception.",
                    evidence=evidence,
                )
            )
            continue

        tolerances = [_effective_tolerance(item) for item in group]
        known_tolerances = [tolerance for tolerance in tolerances if tolerance is not None]
        tolerances_conflict = bool(known_tolerances) and any(
            not _same_tolerance(known_tolerances[0], tolerance)
            for tolerance in known_tolerances[1:]
        )
        if tolerances_conflict:
            findings.append(
                _finding(
                    rule_id="DIM-SAME-FEATURE-TOLERANCE-CONFLICT",
                    annotation_ids=annotation_ids,
                    severity="high",
                    title="Tolérances différentes pour la même caractéristique",
                    message="Les annotations ont la même valeur nominale et le même repère physique, mais leurs plages de tolérance diffèrent.",
                    suggestion="Vérifier quelle exigence doit s'appliquer et supprimer ou clarifier l'annotation contradictoire.",
                    evidence=evidence,
                )
            )
            continue

        tolerance_coverage = "complete" if len(known_tolerances) == len(group) else "incomplete"
        findings.append(
            _finding(
                rule_id="DIM-SAME-FEATURE-DUPLICATE",
                annotation_ids=annotation_ids,
                severity="warning",
                title="Même cote répétée sur le même repère physique",
                message="Plusieurs annotations de cote pilotantes décrivent la même caractéristique physique avec la même valeur nominale.",
                suggestion="Vérifier si une seule annotation suffit ; conserver la répétition seulement si elle est volontaire et conforme aux pratiques du bureau d'études.",
                evidence={**evidence, "tolerance_comparison": tolerance_coverage},
            )
        )
    return findings


def _compare_tolerance_intervals(individual: dict[str, Any], general: dict[str, Any]) -> str:
    individual_lower = float(individual["lower_deviation"])
    individual_upper = float(individual["upper_deviation"])
    general_lower = float(general["lower_deviation"])
    general_upper = float(general["upper_deviation"])

    if _close(individual_lower, general_lower) and _close(individual_upper, general_upper):
        return "equal"
    if individual_lower <= general_lower + _EPSILON and individual_upper >= general_upper - _EPSILON:
        return "wider"
    if individual_lower >= general_lower - _EPSILON and individual_upper <= general_upper + _EPSILON:
        return "tighter"
    return "different"


def _compare_individual_to_general(dimension: dict[str, Any]) -> dict[str, Any] | None:
    individual = dimension.get("individual_tolerance")
    general = dimension.get("general_tolerance_reference")
    if individual is None or not isinstance(general, dict) or general.get("status") != "resolved":
        return None

    relation = _compare_tolerance_intervals(individual, general)
    norm_reference = {
        "standard": general["standard"],
        "class": general["class"],
        "rule_ref": general["rule_ref"],
    }
    for key in (
        "rule_id",
        "profile_id",
        "range",
        "applies_to_dimension",
        "application_status",
        "profile_note_ids",
        "source_provenance",
    ):
        if key in general:
            norm_reference[key] = general[key]
    evidence = {
        "dimension": _dimension_evidence(dimension),
        "individual_tolerance": _tolerance_evidence(dimension),
        "general_tolerance_reference": {
            "lower_deviation": general["lower_deviation"],
            "upper_deviation": general["upper_deviation"],
            "unit": general["unit"],
            **{
                key: general[key]
                for key in (
                    "rule_id",
                    "rule_ref",
                    "range",
                    "applies_to_dimension",
                    "application_status",
                    "profile_note_ids",
                    "source_provenance",
                )
                if key in general
            },
        },
    }
    annotation_ids = [dimension["annotation_id"]]

    if relation == "wider":
        return _finding(
            rule_id="TOL-INDIVIDUAL-WIDER-THAN-GENERAL",
            annotation_ids=annotation_ids,
            severity="warning",
            title="Tolérance individuelle plus permissive que la générale",
            message="La tolérance individuelle englobe la plage de référence générale et autorise une variation plus large. Elle remplace normalement la tolérance générale pour cette cote.",
            suggestion="Si l'élargissement n'était pas voulu, retirer l'indication individuelle pour laisser s'appliquer la tolérance générale ; sinon confirmer qu'il s'agit d'une dérogation intentionnelle.",
            evidence=evidence,
            norm_reference=norm_reference,
        )
    if relation == "equal":
        return _finding(
            rule_id="TOL-INDIVIDUAL-EQUAL-TO-GENERAL",
            annotation_ids=annotation_ids,
            severity="info",
            title="Tolérance individuelle égale à la référence générale",
            message="L'indication individuelle reproduit la plage de la tolérance générale pour cette cote.",
            suggestion="Vérifier si l'indication explicite est nécessaire ou si la tolérance générale peut suffire.",
            evidence=evidence,
            norm_reference=norm_reference,
        )
    if relation == "tighter":
        return _finding(
            rule_id="TOL-INDIVIDUAL-TIGHTER-THAN-GENERAL",
            annotation_ids=annotation_ids,
            severity="info",
            title="Tolérance individuelle plus serrée que la générale",
            message="L'indication individuelle impose une plage plus étroite que la référence générale ; ce constat seul ne permet pas de la qualifier d'inutile.",
            suggestion="Conserver cette exigence si elle est intentionnelle ; vérifier sa justification fonctionnelle et sa fabricabilité selon les règles internes.",
            evidence=evidence,
            norm_reference=norm_reference,
        )
    return _finding(
        rule_id="TOL-INDIVIDUAL-DIFFERS-FROM-GENERAL",
        annotation_ids=annotation_ids,
        severity="warning",
        title="Tolérance individuelle différente de la générale",
        message="La plage individuelle ne correspond pas à une plage simplement plus large ou plus étroite que la référence générale.",
        suggestion="Vérifier l'asymétrie, la position de la zone de tolérance et l'intention de conception.",
        evidence=evidence,
        norm_reference=norm_reference,
    )


def analyze_digest(digest: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic prototype checks and return a JSON-serializable report."""
    validate_digest(digest)
    digest = resolve_general_tolerances(digest)
    validate_digest(digest)
    dimensions = digest["dimensions"]
    notes = digest.get("notes", [])

    findings = _detect_same_feature_dimensions(dimensions)
    for dimension in dimensions:
        tolerance_finding = _compare_individual_to_general(dimension)
        if tolerance_finding is not None:
            findings.append(tolerance_finding)

    findings.sort(key=lambda item: (item["rule_id"], item["finding_id"]))
    exact_refs = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("physical_feature_ref"), dict)
        and dimension["physical_feature_ref"].get("confidence") == "exact"
    )
    inferred_refs = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("physical_feature_ref"), dict)
        and dimension["physical_feature_ref"].get("confidence") == "inferred"
    )
    resolved_general = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "resolved"
    )
    unresolved_general = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "unresolved"
    )
    not_applicable_general = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "not_applicable"
    )
    general_applied = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "resolved"
        and dimension["general_tolerance_reference"].get(
            "applies_to_dimension", dimension.get("individual_tolerance") is None
        ) is True
    )
    general_overridden_by_individual = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("general_tolerance_reference"), dict)
        and dimension["general_tolerance_reference"].get("status") == "resolved"
        and dimension["general_tolerance_reference"].get("application_status") == "overridden_by_individual"
    )
    dimensions_with_displayed_text = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("displayed_text"), str) and dimension["displayed_text"].strip()
    )
    dimensions_with_individual_tolerance = sum(
        1 for dimension in dimensions if isinstance(dimension.get("individual_tolerance"), dict)
    )
    dimensions_with_resolved_individual_limit = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("individual_limit"), dict)
        and dimension["individual_limit"].get("status") == "resolved"
    )
    dimensions_with_iso286_fit_resolution = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("individual_tolerance"), dict)
        and dimension["individual_tolerance"].get("normalization_method") == "iso286_designation_resolved"
    )
    dimensions_with_known_role = sum(
        1 for dimension in dimensions if dimension.get("role", "driving") in {"driving", "reference"}
    )
    dimensions_with_pattern_count = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("pattern_count"), int)
        and not isinstance(dimension.get("pattern_count"), bool)
    )
    notes_with_text = sum(
        1 for note in notes if isinstance(note.get("text"), str) and note["text"].strip()
    )
    extraction_errors = digest.get("extraction_errors", [])
    extraction_warnings = digest.get("extraction_warnings", [])
    source_report = digest.get("source_report")
    notes_scan_status = (
        source_report.get("note_scan_status")
        if isinstance(source_report, dict)
        else None
    )
    if not isinstance(notes_scan_status, str) or not notes_scan_status:
        notes_scan_status = "not_available"
    general_tolerance_profile = digest["drawing"].get("general_tolerance_profile")
    general_tolerance_profile_status = (
        general_tolerance_profile.get("status")
        if isinstance(general_tolerance_profile, dict)
        else "not_available"
    )
    geometric_tolerance_review = build_geometric_tolerance_review(digest)
    by_severity: dict[str, int] = defaultdict(int)
    for finding in findings:
        by_severity[finding["severity"]] += 1

    report: dict[str, Any] = {
        "analysis_version": ANALYZER_VERSION,
        "source_schema_version": digest["schema_version"],
        "origin": digest.get("origin"),
        "source_report": digest.get("source_report"),
        "drawing": digest["drawing"],
        "geometric_tolerance_review": geometric_tolerance_review,
        "individual_tolerances": [
            {
                "annotation_id": dimension["annotation_id"],
                "value": dimension["value"],
                "nominal_unit": dimension["unit"],
                **dimension["individual_tolerance"],
            }
            for dimension in dimensions
            if isinstance(dimension.get("individual_tolerance"), dict)
        ],
        "individual_limits": [
            {
                "annotation_id": dimension["annotation_id"],
                "value": dimension["value"],
                "unit": dimension["unit"],
                **dimension["individual_limit"],
            }
            for dimension in dimensions
            if isinstance(dimension.get("individual_limit"), dict)
            and dimension["individual_limit"].get("status") == "resolved"
        ],
        "general_tolerance_references": [
            {
                "annotation_id": dimension["annotation_id"],
                "measurement_kind": dimension.get("measurement_kind"),
                "value": dimension.get("value"),
                "unit": dimension.get("unit"),
                "role": dimension.get("role", "unknown"),
                "role_evidence": dimension.get("role_evidence"),
                **(
                    {"role_interpretation_evidence": dimension["role_interpretation_evidence"]}
                    if isinstance(dimension.get("role_interpretation_evidence"), dict)
                    else {}
                ),
                **(
                    {"measurement_interpretation_evidence": dimension["measurement_interpretation_evidence"]}
                    if isinstance(dimension.get("measurement_interpretation_evidence"), dict)
                    else {}
                ),
                **dimension["general_tolerance_reference"],
            }
            for dimension in dimensions
            if isinstance(dimension.get("general_tolerance_reference"), dict)
        ],
        "coverage": {
            "dimensions_total": len(dimensions),
            "dimensions_with_displayed_text": dimensions_with_displayed_text,
            "dimensions_with_individual_tolerance": dimensions_with_individual_tolerance,
            "dimensions_with_resolved_individual_limit": dimensions_with_resolved_individual_limit,
            "dimensions_with_iso286_fit_resolution": dimensions_with_iso286_fit_resolution,
            "dimensions_with_pattern_count": dimensions_with_pattern_count,
            "dimensions_without_pattern_count": len(dimensions) - dimensions_with_pattern_count,
            "dimensions_with_known_role": dimensions_with_known_role,
            "dimensions_with_exact_feature_ref": exact_refs,
            "dimensions_with_inferred_feature_ref": inferred_refs,
            "dimensions_without_exact_feature_ref": len(dimensions) - exact_refs,
            "dimensions_with_resolved_general_tolerance_reference": resolved_general,
            "dimensions_with_general_tolerance_applied": general_applied,
            "dimensions_with_general_tolerance_overridden_by_individual": general_overridden_by_individual,
            "dimensions_with_unresolved_general_tolerance_reference": unresolved_general,
            "dimensions_with_not_applicable_general_tolerance_reference": not_applicable_general,
            "general_tolerance_profile_status": general_tolerance_profile_status,
            "geometric_tolerance_review_status": geometric_tolerance_review["status"],
            "geometric_tolerance_raw_evidence_status": geometric_tolerance_review["raw_evidence_status"],
            "geometric_tolerance_annotations_total": geometric_tolerance_review["coverage"]["gtol_annotations_total"],
            "geometric_tolerance_frames_total": geometric_tolerance_review["coverage"]["extracted_frames_total"],
            "notes_total": len(notes),
            "notes_with_text": notes_with_text,
            "notes_without_text": len(notes) - notes_with_text,
            "notes_scan_status": notes_scan_status,
            "extraction_errors": extraction_errors,
            "extraction_warnings": extraction_warnings,
        },
        "findings": findings,
        "summary": {
            "finding_count": len(findings),
            "by_severity": dict(sorted(by_severity.items())),
        },
        "limitations": [
            "A same-feature duplicate is reported only when the extractor supplies an exact physical_feature_ref.",
            (
                "General dimensional tolerances are resolved only for ISO 2768-1:1989 class m "
                "dimensions in the implemented scope; radii and chamfers remain outside that "
                "dimensional resolver. ISO 2768-2 class K is handled separately."
            ),
            (
                "ISO 2768-2:1989 class K table rules are resolved from the user-supplied CSV, "
                "and applicability is evaluated only to the extent supported by the available "
                "GTol-frame evidence. This does not identify every physical feature or establish "
                "geometric conformity: exact feature links, required dimensions/units, and "
                "measured geometry remain necessary; conditional cases remain conditional. "
                "The CSV values have not been independently verified against an official copy "
                "of the standard."
            ),
            (
                "Angular ranges require an explicitly supplied shorter-side length; the nominal "
                "angle is not used to infer that length."
            ),
            (
                "The implemented ISO values were cross-checked between user-selected secondary "
                "sources, not verified against an official copy of the standard."
            ),
            (
                "No finding means only that no implemented rule fired on the available data; "
                "it is not proof that the drawing is defect-free."
            ),
            "This report is a partial review, not a declaration that the drawing conforms to all standards.",
        ],
    }
    return report
