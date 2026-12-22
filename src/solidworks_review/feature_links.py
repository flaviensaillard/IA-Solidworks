"""Manually confirmed links from drawing annotations to CAD model features.

The sidecar resolves identity only. It does not manufacture geometry evidence,
measure a part, or make a GD&T conformity claim.
"""

from __future__ import annotations

from copy import deepcopy
import ntpath
from typing import Any

FEATURE_LINK_SCHEMA_VERSION = "0.1.0"
_LOCATOR_FIELDS = (
    "sheet",
    "view",
    "view_kind",
    "view_evidence_index",
    "annotation_name",
    "annotation_index",
    "frame_index",
)


class FeatureLinkInputError(ValueError):
    """Raised when a manual feature-link sidecar cannot be applied safely."""


def _required_text(value: Any, *, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FeatureLinkInputError(f"{context} doit être une chaîne non vide")
    return value.strip()


def _locator_key(value: Any, *, context: str) -> tuple[Any, ...]:
    if not isinstance(value, dict):
        raise FeatureLinkInputError(f"{context} doit être un objet")
    if set(value) != set(_LOCATOR_FIELDS):
        raise FeatureLinkInputError(
            f"{context} doit contenir exactement: {', '.join(_LOCATOR_FIELDS)}"
        )
    for field in ("sheet", "view", "view_kind", "annotation_name"):
        _required_text(value.get(field), context=f"{context}.{field}")
    for field, minimum in (("view_evidence_index", 0), ("annotation_index", 0), ("frame_index", 1)):
        number = value.get(field)
        if isinstance(number, bool) or not isinstance(number, int) or number < minimum:
            raise FeatureLinkInputError(
                f"{context}.{field} doit être un entier >= {minimum}"
            )
    return tuple(value[field] for field in _LOCATOR_FIELDS)


def _source_locators(source_report: dict[str, Any]) -> tuple[set[tuple[Any, ...]], dict[tuple[Any, ...], dict[str, Any]]]:
    views = source_report.get("annotation_view_evidence")
    if not isinstance(views, list):
        return set(), {}
    locators: set[tuple[Any, ...]] = set()
    view_by_locator: dict[tuple[Any, ...], dict[str, Any]] = {}
    for view_index, view in enumerate(views):
        if not isinstance(view, dict):
            continue
        annotations = view.get("annotations")
        if not isinstance(annotations, list):
            continue
        for annotation_index, annotation in enumerate(annotations):
            if not isinstance(annotation, dict) or annotation.get("annotation_type_code") != 5:
                continue
            specific = annotation.get("specific_annotation_text_evidence")
            frame_evidence = specific.get("frame_evidence") if isinstance(specific, dict) else None
            frames = frame_evidence.get("frames") if isinstance(frame_evidence, dict) else None
            if not isinstance(frames, list):
                continue
            for frame_index, frame in enumerate(frames):
                if not isinstance(frame, dict):
                    continue
                locator = {
                    "sheet": view.get("sheet"),
                    "view": view.get("view"),
                    "view_kind": view.get("view_kind"),
                    "view_evidence_index": view_index,
                    "annotation_name": annotation.get("annotation_name"),
                    "annotation_index": annotation.get("index", annotation_index),
                    "frame_index": frame.get("index", frame_index + 1),
                }
                try:
                    key = _locator_key(locator, context="locator natif")
                except FeatureLinkInputError:
                    continue
                if key in locators:
                    raise FeatureLinkInputError(
                        "Le rapport contient des localisateurs GTol dupliqués; aucun sidecar ne peut les distinguer"
                    )
                locators.add(key)
                view_by_locator[key] = view
    return locators, view_by_locator


def _dimension_model_field(dimension: dict[str, Any], field: str) -> Any:
    value = dimension.get(field)
    if value is not None:
        return value
    evidence = dimension.get("source_evidence")
    return evidence.get(field) if isinstance(evidence, dict) else None


def _verify_model_scope(
    *,
    model_file_name: str,
    configuration: str,
    view: dict[str, Any] | None,
    dimensions: list[dict[str, Any]],
    sheet: str | None = None,
    view_name: str | None = None,
    context: str,
) -> str:
    """Compare sidecar scope to native evidence when the report exposes it."""
    native_file = view.get("model_file_name") if isinstance(view, dict) else None
    native_configuration = view.get("configuration") if isinstance(view, dict) else None
    native_scope = view.get("model_scope") if isinstance(view, dict) else None
    scope_records = [
        item
        for item in dimensions
        if (sheet is None or item.get("sheet") == sheet)
        and (view_name is None or item.get("view") == view_name)
        and isinstance(_dimension_model_field(item, "model_file_name"), str)
    ]
    if native_file is None and len(scope_records) == 1:
        native_file = _dimension_model_field(scope_records[0], "model_file_name")
        native_configuration = _dimension_model_field(scope_records[0], "configuration")
        native_scope = _dimension_model_field(scope_records[0], "model_scope")
    elif native_file is None and scope_records:
        distinct_scopes = {
            (
                _dimension_model_field(item, "model_file_name"),
                _dimension_model_field(item, "configuration"),
                _dimension_model_field(item, "model_scope"),
            )
            for item in scope_records
        }
        if len(distinct_scopes) == 1:
            native_file, native_configuration, native_scope = next(iter(distinct_scopes))
        elif len(distinct_scopes) > 1:
            raise FeatureLinkInputError(
                f"{context}: plusieurs modèles/configurations sont associés à cette vue"
            )

    if isinstance(native_file, str) and ntpath.basename(native_file).casefold() != model_file_name.casefold():
        raise FeatureLinkInputError(
            f"{context}: le modèle du sidecar ne correspond pas au modèle extrait ({native_file!r})"
        )
    if isinstance(native_configuration, str) and native_configuration != configuration:
        raise FeatureLinkInputError(
            f"{context}: la configuration du sidecar ne correspond pas à la configuration extraite"
        )
    if isinstance(native_scope, str) and not native_scope.strip():
        return "model_scope_unverified"
    if native_file is not None and native_configuration is not None:
        return "verified_against_native_view"
    if native_file is not None:
        return "model_file_verified_configuration_unverified"
    return "manual_model_scope_assertion"


def _validate_link_keys(link: dict[str, Any], *, target: str, context: str) -> None:
    common = {"target", "feature_id", "model_file_name", "configuration", "source"}
    target_keys = {"annotation_id"} if target == "dimension" else {"source_locator"}
    if set(link) != common | target_keys:
        raise FeatureLinkInputError(
            f"{context} contient des champs manquants ou non pris en charge"
        )


def apply_provided_feature_links(digest: Any, sidecar: Any) -> dict[str, Any]:
    """Apply human-confirmed dimension and GTol-frame-to-feature links.

    Links are matched by exact annotation id or exact native frame locator. A
    link may be used across several annotations by repeating it with the same
    feature id, but an annotation/frame can be linked only once. This function
    never infers a feature from nominal values, text, or geometric similarity.
    """
    if not isinstance(digest, dict):
        raise FeatureLinkInputError("Le digest doit être un objet")
    if not isinstance(sidecar, dict):
        raise FeatureLinkInputError("Le sidecar de liens de caractéristiques doit être un objet JSON")
    if sidecar.get("schema_version") != FEATURE_LINK_SCHEMA_VERSION:
        raise FeatureLinkInputError(
            f"schema_version du sidecar non pris en charge: {sidecar.get('schema_version')!r}; "
            f"attendu {FEATURE_LINK_SCHEMA_VERSION!r}"
        )
    if set(sidecar) != {"schema_version", "drawing_file_name", "links"}:
        raise FeatureLinkInputError(
            "Le sidecar doit contenir uniquement schema_version, drawing_file_name et links"
        )
    drawing_name = _required_text(sidecar.get("drawing_file_name"), context="drawing_file_name")
    drawing = digest.get("drawing")
    if not isinstance(drawing, dict) or drawing.get("file_name") != drawing_name:
        raise FeatureLinkInputError("Le sidecar de liens vise un autre dessin")
    links = sidecar.get("links")
    if not isinstance(links, list) or not links:
        raise FeatureLinkInputError("links doit être une liste non vide")

    result = deepcopy(digest)
    dimensions = result.get("dimensions")
    if not isinstance(dimensions, list) or any(not isinstance(item, dict) for item in dimensions):
        raise FeatureLinkInputError("Le digest doit contenir une liste dimensions valide")
    dimensions_by_id: dict[str, list[dict[str, Any]]] = {}
    for dimension in dimensions:
        annotation_id = dimension.get("annotation_id")
        if isinstance(annotation_id, str):
            dimensions_by_id.setdefault(annotation_id, []).append(dimension)

    source_report = result.get("source_report")
    if source_report is None:
        source_report = {}
        result["source_report"] = source_report
    if not isinstance(source_report, dict):
        raise FeatureLinkInputError("source_report du digest doit être un objet")
    native_locators, view_by_locator = _source_locators(source_report)
    existing_geometric_links = source_report.get("geometric_tolerance_feature_links", [])
    if not isinstance(existing_geometric_links, list):
        raise FeatureLinkInputError("source_report.geometric_tolerance_feature_links doit être une liste")
    geometric_links_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for entry in existing_geometric_links:
        if not isinstance(entry, dict):
            raise FeatureLinkInputError("Un lien géométrique existant doit être un objet")
        key = _locator_key(entry.get("source_locator"), context="lien géométrique existant.source_locator")
        if key in geometric_links_by_key:
            raise FeatureLinkInputError("Des liens géométriques existants ont le même localisateur")
        geometric_links_by_key[key] = entry

    seen_targets: set[tuple[Any, ...]] = set()
    for index, raw_link in enumerate(links):
        context = f"links[{index}]"
        if not isinstance(raw_link, dict):
            raise FeatureLinkInputError(f"{context} doit être un objet")
        target = raw_link.get("target")
        if not isinstance(target, str) or target not in {"dimension", "geometric_tolerance_frame"}:
            raise FeatureLinkInputError(
                f"{context}.target doit valoir 'dimension' ou 'geometric_tolerance_frame'"
            )
        _validate_link_keys(raw_link, target=target, context=context)
        model_file_name = _required_text(raw_link.get("model_file_name"), context=f"{context}.model_file_name")
        if ntpath.basename(model_file_name) != model_file_name:
            raise FeatureLinkInputError(f"{context}.model_file_name doit être un nom de fichier, sans chemin")
        configuration = _required_text(raw_link.get("configuration"), context=f"{context}.configuration")
        source = _required_text(raw_link.get("source"), context=f"{context}.source")

        if target == "dimension":
            annotation_id = _required_text(raw_link.get("annotation_id"), context=f"{context}.annotation_id")
            target_key: tuple[Any, ...] = ("dimension", annotation_id)
            if target_key in seen_targets:
                raise FeatureLinkInputError(f"{context}: cible dupliquée dans le sidecar")
            matches = dimensions_by_id.get(annotation_id, [])
            if len(matches) != 1:
                raise FeatureLinkInputError(
                    f"{context}: annotation_id absent ou non unique dans le digest: {annotation_id}"
                )
            dimension = matches[0]
            if dimension.get("physical_feature_ref") is not None:
                raise FeatureLinkInputError(
                    f"{context}: physical_feature_ref existe déjà pour {annotation_id}; le sidecar ne l'écrase pas"
                )
            model_status = _verify_model_scope(
                model_file_name=model_file_name,
                configuration=configuration,
                view=None,
                dimensions=dimensions,
                sheet=dimension.get("sheet"),
                view_name=dimension.get("view"),
                context=context,
            )
            ref = {
                "id": _required_text(raw_link.get("feature_id"), context=f"{context}.feature_id"),
                "confidence": "exact",
                "resolution_method": "external_sidecar",
                "model_file_name": model_file_name,
                "configuration": configuration,
                "source": source,
                "model_scope_verification": model_status,
            }
            dimension["physical_feature_ref"] = ref
            seen_targets.add(target_key)
        else:
            target_key = (
                "geometric_tolerance_frame",
                *_locator_key(raw_link.get("source_locator"), context=f"{context}.source_locator"),
            )
            if target_key in seen_targets:
                raise FeatureLinkInputError(f"{context}: cible dupliquée dans le sidecar")
            locator_values = raw_link["source_locator"]
            locator = dict(locator_values)
            key = target_key[1:]
            if key not in native_locators:
                raise FeatureLinkInputError(
                    f"{context}: le localisateur n'identifie aucun cadre GTol unique du rapport"
                )
            view = view_by_locator.get(key)
            model_status = _verify_model_scope(
                model_file_name=model_file_name,
                configuration=configuration,
                view=view,
                dimensions=dimensions,
                sheet=locator_values.get("sheet"),
                view_name=locator_values.get("view"),
                context=context,
            )
            ref = {
                "id": _required_text(raw_link.get("feature_id"), context=f"{context}.feature_id"),
                "confidence": "exact",
                "resolution_method": "external_sidecar",
                "model_file_name": model_file_name,
                "configuration": configuration,
                "source": source,
                "model_scope_verification": model_status,
            }
            if key in geometric_links_by_key:
                raise FeatureLinkInputError(f"{context}: le cadre GTol est déjà lié dans ce digest")
            entry = {"source_locator": locator, "physical_feature_ref": ref}
            existing_geometric_links.append(entry)
            geometric_links_by_key[key] = entry
            seen_targets.add(target_key)

    source_report["geometric_tolerance_feature_links"] = existing_geometric_links
    return result


__all__ = [
    "FEATURE_LINK_SCHEMA_VERSION",
    "FeatureLinkInputError",
    "apply_provided_feature_links",
]
