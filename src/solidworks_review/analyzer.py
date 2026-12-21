"""Pure, deterministic rules for a normalized DrawingDigest.

This module does not call SolidWorks or interpret the normative tables. The
extractor/standards resolver must supply physical feature references and an
edition-specific general-tolerance reference; unresolved inputs stay visible.
"""

from __future__ import annotations

from collections import defaultdict
from math import isclose, isfinite
from typing import Any

ANALYZER_VERSION = "0.1.0"
SUPPORTED_DIGEST_VERSION = "0.1.0"
_EPSILON = 1e-9
_UNITS = {"mm", "deg"}
_MEASUREMENT_KINDS = {
    "linear",
    "diameter",
    "radius",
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
    if "normalization_method" in tolerance and tolerance["normalization_method"] != "symmetric_maximum_mirrored":
        raise DigestValidationError(f"{context}.normalization_method n'est pas pris en charge")
    if require_provenance:
        for key in ("standard", "class", "rule_ref"):
            if not isinstance(tolerance.get(key), str) or not tolerance[key].strip():
                raise DigestValidationError(f"{context}.{key} doit être renseigné")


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

        role = dimension.get("role", "driving")
        if not isinstance(role, str) or role not in _ROLES:
            raise DigestValidationError(f"{context}.role n'est pas pris en charge")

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
        "physical_feature_ref": feature_ref.get("id") if isinstance(feature_ref, dict) else None,
    }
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
    evidence = {
        "dimension": _dimension_evidence(dimension),
        "individual_tolerance": {
            "lower_deviation": individual["lower_deviation"],
            "upper_deviation": individual["upper_deviation"],
            "unit": individual["unit"],
        },
        "general_tolerance_reference": {
            "lower_deviation": general["lower_deviation"],
            "upper_deviation": general["upper_deviation"],
            "unit": general["unit"],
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
    dimensions_with_displayed_text = sum(
        1
        for dimension in dimensions
        if isinstance(dimension.get("displayed_text"), str) and dimension["displayed_text"].strip()
    )
    dimensions_with_individual_tolerance = sum(
        1 for dimension in dimensions if isinstance(dimension.get("individual_tolerance"), dict)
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
    by_severity: dict[str, int] = defaultdict(int)
    for finding in findings:
        by_severity[finding["severity"]] += 1

    report: dict[str, Any] = {
        "analysis_version": ANALYZER_VERSION,
        "source_schema_version": digest["schema_version"],
        "origin": digest.get("origin"),
        "source_report": digest.get("source_report"),
        "drawing": digest["drawing"],
        "coverage": {
            "dimensions_total": len(dimensions),
            "dimensions_with_displayed_text": dimensions_with_displayed_text,
            "dimensions_with_individual_tolerance": dimensions_with_individual_tolerance,
            "dimensions_with_pattern_count": dimensions_with_pattern_count,
            "dimensions_without_pattern_count": len(dimensions) - dimensions_with_pattern_count,
            "dimensions_with_known_role": dimensions_with_known_role,
            "dimensions_with_exact_feature_ref": exact_refs,
            "dimensions_with_inferred_feature_ref": inferred_refs,
            "dimensions_without_exact_feature_ref": len(dimensions) - exact_refs,
            "dimensions_with_resolved_general_tolerance_reference": resolved_general,
            "dimensions_with_unresolved_general_tolerance_reference": unresolved_general,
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
            "The general-tolerance values are inputs from a standards resolver; this prototype does not compute ISO tables.",
            "No finding means only that no implemented rule fired on the available data; it is not proof that the drawing is defect-free.",
            "This report is a partial review, not a declaration that the drawing conforms to all standards.",
        ],
    }
    return report
