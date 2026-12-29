"""Conservative, deterministic checks on SolidWorks dimension snapshots.

These checks do not certify a drawing or a part.  They only report explainable
warning cases from data read through the SolidWorks API.  In particular, a
missing persistent entity reference makes a geometric comparison inconclusive;
it must never be interpreted as proof that no duplicate exists.

The input format is the ``dimensions`` array produced by ``solidworks_probe.py``.
Lengths in ``system_value`` are SolidWorks system units (metres); callers may
instead provide an explicit ``value_mm`` field.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

TOL_MM = 0.05
_MAX_CHAIN_HOPS = 5
_MAX_CHAIN_STATES_PER_TARGET = 10_000
_MAX_CHAIN_STATES_TOTAL = 200_000
_MAX_CHAIN_DIMENSIONS = 250
_MAX_REPORTED_CHAINS = 250
_MAX_UNRESOLVED_RECORDS = 100


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _bool_value(value: Any) -> bool | None:
    """Read a COM boolean without turning an unknown value into False."""
    if isinstance(value, dict):
        if "value" in value:
            return _bool_value(value["value"])
        if value.get("read_status") not in (None, "returned"):
            return None
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (-1, 0, 1):
        return bool(value)
    return None


def _reference_state(dim: dict[str, Any]) -> str:
    """Return reference, non-reference, parenthesized, or unknown.

    ShowParenthesis is only a formatting flag in the SolidWorks API.  It is
    therefore kept separate from explicit IsReferenceDim/IsReference evidence.
    Parenthesized dimensions are excluded from controlling-dimension checks,
    but their ambiguous status is reported to the reviewer.
    """
    evidence = dim.get("reference_dimension_evidence")
    explicit: list[bool | None] = []
    if isinstance(evidence, dict):
        for key in (
            "is_reference",
            "display_dimension_is_reference",
            "dimension_is_reference",
        ):
            if key in evidence:
                explicit.append(_bool_value(evidence[key]))
    for key in ("is_reference", "is_reference_dimension"):
        if key in dim:
            explicit.append(_bool_value(dim[key]))
    if any(value is True for value in explicit):
        return "reference"

    parts = dim.get("display_text_parts") or {}
    prefix = _text(parts.get("prefix")).strip() if isinstance(parts, dict) else ""
    suffix = _text(parts.get("suffix")).strip() if isinstance(parts, dict) else ""
    display = _text(dim.get("display_text")).strip()
    if (prefix.startswith("(") and suffix.endswith(")")) or (
        display.startswith("(") and display.endswith(")")
    ):
        return "parenthesized"
    if dim.get("show_parenthesis") is True:
        return "parenthesized"
    if explicit and all(value is False for value in explicit):
        return "non_reference"
    return "unknown"


def _is_reference(dim: dict[str, Any]) -> bool:
    return _reference_state(dim) in {"reference", "parenthesized"}


def _value_mm(dim: dict[str, Any]) -> float | None:
    # The probe adds this key to angular dimensions with an unresolved value.
    # Check key presence as well as the type code, not just a non-None value.
    if "angular_shorter_side_length" in dim:
        return None
    try:
        if int(dim.get("dimension_type_code") or -1) == 1:
            return None
        if int(dim.get("model_dimension_type_code") or -1) == 1:
            return None
    except (TypeError, ValueError, OverflowError):
        pass
    raw = dim.get("value_mm") if dim.get("value_mm") is not None else dim.get("system_value")
    if not isinstance(raw, (int, float)) or isinstance(raw, bool):
        return None
    value = float(raw) if dim.get("value_mm") is not None else float(raw) * 1000.0
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _entity_ids(dim: dict[str, Any]) -> tuple[str, ...] | None:
    entities = dim.get("attached_entities") or []
    if not isinstance(entities, list) or len(entities) not in (1, 2):
        return None
    result: list[str] = []
    for entity in entities:
        if not isinstance(entity, dict):
            return None
        fingerprint = entity.get("reference_fingerprint_sha256")
        if not fingerprint:
            return None
        result.append(str(fingerprint))
    if len(result) == 2 and result[0] == result[1]:
        return None
    return tuple(result)


def _view_key(dim: dict[str, Any]) -> str:
    # view_context_id distinguishes same-named views on different sheets.
    context = _text(dim.get("view_context_id"))
    if context:
        return context
    return "/".join(
        _text(dim.get(key)) for key in ("sheet", "view") if dim.get(key) is not None
    )


def _dimension_label(dim: dict[str, Any]) -> str:
    return _text(dim.get("annotation_id") or dim.get("annotation_name") or "cote inconnue")


def _issue(
    rule: str,
    severity: str,
    message: str,
    dimensions: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    dims = list(dimensions)
    return {
        "rule": rule,
        "severity": severity,
        "message": message,
        "dimension_ids": [_dimension_label(d) for d in dims],
    }


def find_duplicate_dimensions(
    dimensions: list[dict[str, Any]],
    *,
    across_views: bool = False,
    tolerance_mm: float = TOL_MM,
) -> list[dict[str, Any]]:
    """Find exact duplicate candidates using geometry and value.

    Same-view duplicates are errors.  Cross-view repetitions are warnings since
    some drawing standards intentionally repeat a dimension in another view.
    A pair is reported only when both attached entity fingerprints are known,
    the entities differ, and the values are within ``tolerance_mm``.
    """
    if tolerance_mm < 0:
        raise ValueError("tolerance_mm must be non-negative")
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for dim in dimensions:
        if _is_reference(dim):
            continue
        value = _value_mm(dim)
        entities = _entity_ids(dim)
        if value is None or entities is None:
            continue
        # Do not quantise values: values within tolerance can fall on opposite
        # sides of a rounding bucket.  Group by geometry, then compare values.
        view = None if across_views else _view_key(dim)
        key = (view, tuple(sorted(entities)), bool(dim.get("diametric")))
        groups.setdefault(key, []).append(dim)

    issues: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for group in groups.values():
        for index, left in enumerate(group):
            left_value = _value_mm(left)
            if left_value is None:
                continue
            for right in group[index + 1 :]:
                right_value = _value_mm(right)
                if right_value is None or abs(left_value - right_value) > tolerance_mm:
                    continue
                if across_views and _view_key(left) == _view_key(right):
                    continue
                left_id, right_id = _dimension_label(left), _dimension_label(right)
                pair_key = tuple(sorted((left_id, right_id)))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                rule = "DUPLICATE_DIM_ACROSS_VIEWS" if across_views else "DUPLICATE_DIM"
                severity = "warning" if across_views else "error"
                where = (
                    f"{_view_key(left)} / {_view_key(right)}"
                    if across_views
                    else _view_key(left)
                )
                issues.append(
                    _issue(
                        rule,
                        severity,
                        f"Candidat de doublon ({left_value:.3f} mm) : {where}. "
                        "Les empreintes des entités attachées et la valeur coincident.",
                        [left, right],
                    )
                )
    return issues


def _chain_graph(
    dimensions: list[dict[str, Any]],
) -> dict[str, dict[str, list[tuple[str, float, str]]]]:
    by_view: dict[str, dict[str, list[tuple[str, float, str]]]] = {}
    for dim in dimensions:
        if _is_reference(dim) or dim.get("diametric"):
            continue
        value = _value_mm(dim)
        entities = _entity_ids(dim)
        if value is None or entities is None or len(entities) != 2:
            continue
        left, right = entities
        view = _view_key(dim)
        label = _dimension_label(dim)
        adjacency = by_view.setdefault(view, {})
        adjacency.setdefault(left, []).append((right, value, label))
        adjacency.setdefault(right, []).append((left, value, label))
    return by_view


def find_possible_overdimensioned_chains(
    dimensions: list[dict[str, Any]],
    *,
    tolerance_mm: float = TOL_MM,
    max_hops: int = _MAX_CHAIN_HOPS,
) -> list[dict[str, Any]]:
    """Find topological chains whose values add up to another dimension.

    This is intentionally only a *warning*, not a proof of over-dimensioning.
    Equal sums can be coincidental and a dimension can be valid in another
    direction.  The check is restricted to two-entity, non-reference linear
    dimensions in the same view; missing entity identities are ignored.
    """
    if tolerance_mm < 0:
        raise ValueError("tolerance_mm must be non-negative")
    if max_hops < 2:
        raise ValueError("max_hops must be at least 2")
    if len(dimensions) > _MAX_CHAIN_DIMENSIONS:
        return [
            {
                "rule": "CHAIN_CHECK_NOT_RUN",
                "severity": "warning",
                "message": (
                    f"Plus de {_MAX_CHAIN_DIMENSIONS} cotes : le contrôle des chaînes a été ignoré "
                    "pour éviter un traitement exponentiel ; inspection manuelle requise."
                ),
                "dimension_ids": [],
            }
        ]
    by_view = _chain_graph(dimensions)
    issues: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    states_total = 0
    truncated = False

    for view, adjacency in by_view.items():
        edges: list[tuple[str, str, float, str]] = []
        for left, neighbours in adjacency.items():
            for right, value, label in neighbours:
                if left < right:
                    edges.append((left, right, value, label))
        for target_left, target_right, target_value, target_label in edges:
            if len(issues) >= _MAX_REPORTED_CHAINS:
                truncated = True
                continue
            stack: list[tuple[str, float, set[str], list[tuple[str, float, str]]]] = [
                (target_left, 0.0, {target_left}, [])
            ]
            states = 0
            found: list[tuple[str, float, str]] | None = None
            while stack and states < _MAX_CHAIN_STATES_PER_TARGET:
                states += 1
                states_total += 1
                if states_total > _MAX_CHAIN_STATES_TOTAL:
                    truncated = True
                    stack = []
                    break
                node, total, visited, path = stack.pop()
                if node == target_right:
                    if len(path) >= 2 and abs(total - target_value) <= tolerance_mm:
                        found = path
                    # Do not pass through the target and later return to it.
                    continue
                if len(path) >= max_hops or total > target_value + tolerance_mm:
                    continue
                for next_node, value, label in adjacency.get(node, []):
                    if next_node in visited or label == target_label:
                        continue
                    next_total = total + value
                    if next_total > target_value + tolerance_mm:
                        continue
                    stack.append(
                        (
                            next_node,
                            next_total,
                            visited | {next_node},
                            path + [(next_node, value, label)],
                        )
                    )
            if states >= _MAX_CHAIN_STATES_PER_TARGET and stack:
                truncated = True
            if found is None:
                continue
            ids = tuple(sorted([target_label] + [item[2] for item in found]))
            if ids in seen:
                continue
            seen.add(ids)
            expression = " + ".join(f"{value:.3f}" for _, value, _ in found)
            issues.append(
                _issue(
                    "POSSIBLE_OVERDIMENSIONED_CHAIN",
                    "warning",
                    f"Vue '{view}' : la cote {target_value:.3f} mm ({target_label}) est égale à la somme "
                    f"d’une chaîne candidates ({expression} mm). Vérification humaine requise.",
                    [{"annotation_id": target_label}]
                    + [{"annotation_id": label} for _, _, label in found],
                )
            )
    if truncated:
        issues.append(
            {
                "rule": "CHAIN_CHECK_TRUNCATED",
                "severity": "warning",
                "message": "Le contrôle des chaînes a atteint sa limite ; il n’est pas exhaustif.",
                "dimension_ids": [],
            }
        )
    return issues


def features_without_annotations(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return recognized, non-suppressed DimXpert features with no annotations.

    This is a review candidate, not proof of under-dimensioning: some recognized
    features are surfaces or are intentionally controlled by another feature.
    Unknown counts remain unknown rather than becoming zero.
    """
    result: list[dict[str, Any]] = []
    for feature in features:
        if feature.get("suppressed") is True:
            continue
        raw_count = feature.get("applied_annotation_count")
        if raw_count is None:
            continue
        try:
            count = int(raw_count)
        except (TypeError, ValueError, OverflowError):
            continue
        if count == 0:
            result.append(
                {
                    "name": _text(feature.get("name") or feature.get("feature_name") or "feature inconnue"),
                    "type": feature.get("type"),
                    "reason": "Aucune annotation DimXpert appliquée détectée ; à vérifier manuellement.",
                }
            )
    return result


def _unresolved_dimensions(dimensions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for dim in dimensions:
        if _is_reference(dim) or _value_mm(dim) is None:
            continue
        if _entity_ids(dim) is not None:
            continue
        result.append(
            {
                "annotation_id": _dimension_label(dim),
                "reason": "Identité des entités attachées indisponible ; doublon et chaîne non déterminés.",
            }
        )
        if len(result) >= _MAX_UNRESOLVED_RECORDS:
            result.append(
                {
                    "annotation_id": "...",
                    "reason": "Liste tronquée ; le contrôle géométrique n’est pas exhaustif.",
                }
            )
            break
    return result


def summarize_quality(
    dimensions: list[dict[str, Any]],
    *,
    features: list[dict[str, Any]] | None = None,
    check_across_views: bool = True,
) -> dict[str, Any]:
    """Build the JSON-friendly quality section included in the run report."""
    duplicates = find_duplicate_dimensions(dimensions)
    cross_view = find_duplicate_dimensions(dimensions, across_views=True) if check_across_views else []
    chains = find_possible_overdimensioned_chains(dimensions)
    unannotated = features_without_annotations(features or [])
    unresolved = _unresolved_dimensions(dimensions)
    parenthesized = [_dimension_label(d) for d in dimensions if _reference_state(d) == "parenthesized"]
    errors = [issue for issue in duplicates if issue.get("severity") == "error"]
    warnings = cross_view + chains
    return {
        "certification": "non certifiée — contrôle humain obligatoire",
        "automated_checks_exhaustive": False,
        "under_dimensioning_check": "non exhaustif ; vérifier les features sans annotation et le statut DimXpert",
        "duplicate_dimensions": duplicates,
        "duplicate_dimensions_across_views": cross_view,
        "possible_overdimensioned_chains": chains,
        "features_without_annotations": unannotated,
        "unresolved_dimensions": unresolved,
        "parenthesized_dimensions": parenthesized,
        "counts": {
            "dimensions": len(dimensions),
            "duplicate_errors": len(errors),
            "cross_view_warnings": len(cross_view),
            "possible_overdimensioned_chains": len(chains),
            "features_without_annotations": len(unannotated),
            "unresolved_dimensions": len(unresolved),
            "parenthesized_dimensions": len(parenthesized),
        },
        # Automatic API success is not a certification of design intent.  Keep
        # this true even when no heuristic warning was found.
        "manual_review_required": True,
        "blocking_findings": errors,
    }
