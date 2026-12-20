"""Read-only SOLIDWORKS drawing attachment probe (Windows + SOLIDWORKS 2023).

This is a diagnostic tool, not the production extractor. It reports what the
SOLIDWORKS API returns for display dimensions, attached entities, and
cylindrical faces adjacent to attached edges. It never edits or saves a CAD
document. Persistent-reference IDs are compared through
IModelDocExtension.IsSamePersistentID; their byte representation is not used
as a feature key.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import ntpath
import os
import sys
from pathlib import Path
from typing import Any, Callable

# SOLIDWORKS 2023 exposes type-library revision 31.0. This is the COM type
# library version, not the service-pack number (2023 SP5.0 is the target).
_SLDWORKS_TLB = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_DOC_DRAWING = 3
_OPEN_SILENT_READONLY = 1 | 2
_SW_SEL_NOTHING = 0
_SW_SEL_EDGES = 1
_SW_SEL_FACES = 2
_SW_SEL_VERTICES = 3
_SW_SEL_SILHOUETTES = 46
_SW_OBJECT_NOT_SAME = 0
_SW_OBJECT_SAME = 1
_SW_OBJECT_UNSUPPORTED = 2
# GetText(swDimensionTextAll) is not a valid read operation; these are the
# four independently readable text fragments documented by SOLIDWORKS.
_TEXT_PARTS = {
    "prefix": 1,
    "suffix": 2,
    "callout_above": 3,
    "callout_below": 4,
}
_MAX_DISPLAY_DIMENSIONS_PER_VIEW = 10_000


class ProbeError(RuntimeError):
    """A clear, user-facing failure while connecting to or reading SOLIDWORKS."""


def _as_idispatch(obj: Any, pythoncom: Any) -> Any:
    """Return a PyIDispatch pointer, querying it when COM supplied PyIUnknown."""
    ole_object = getattr(obj, "_oleobj_", obj)
    if hasattr(ole_object, "InvokeTypes"):
        return ole_object

    query_interface = getattr(ole_object, "QueryInterface", None)
    if not callable(query_interface):
        raise ProbeError("L'objet SolidWorks ne fournit pas d'interface COM IDispatch.")
    try:
        return query_interface(pythoncom.IID_IDispatch)
    except Exception as exc:
        raise ProbeError(
            "Impossible d'obtenir l'interface COM IDispatch de l'objet SolidWorks : "
            f"{type(exc).__name__}: {str(exc)[:200]}"
        ) from exc


def _items(value: Any) -> list[Any]:
    """Normalize a COM SAFEARRAY/tuple/list without splitting scalar values."""
    if value is None:
        return []
    if isinstance(value, (tuple, list)):
        return list(value)
    if isinstance(value, (str, bytes, bytearray)):
        return [value]
    try:
        return list(value)
    except TypeError:
        return [value]


def _safe_method(obj: Any, name: str, *args: Any) -> Any:
    try:
        return getattr(obj, name)(*args)
    except Exception:
        return None


def _try_method(obj: Any, name: str, *args: Any) -> tuple[Any, str | None]:
    """Call a method while preserving failures for evidence-critical reads."""
    try:
        return getattr(obj, name)(*args), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"


def _safe_attribute(obj: Any, name: str) -> Any:
    try:
        return getattr(obj, name)
    except Exception:
        return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        result = str(value)
    except Exception:
        return None
    return result if result else None


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _first_number(value: Any) -> float | None:
    number = _finite_float(value)
    if number is not None:
        return number
    if isinstance(value, (tuple, list)):
        for item in value:
            number = _finite_float(item)
            if number is not None:
                return number
    return None


def _persist_fingerprint(reference: Any) -> str | None:
    """A diagnostic fingerprint only; never use it to decide identity."""
    if reference is None:
        return None
    try:
        raw = bytes(reference)
    except (TypeError, ValueError, OverflowError):
        return None
    if not raw:
        return None
    return hashlib.sha256(raw).hexdigest()


def _model_scope(path: str | None, configuration: str | None) -> str | None:
    """Opaque, extraction-local key: same model path and configuration only."""
    if not path or not configuration:
        return None
    normalized_path = ntpath.normcase(ntpath.normpath(path))
    material = f"{normalized_path}\0{configuration}".encode("utf-8", errors="replace")
    return hashlib.sha256(material).hexdigest()[:20]


def _entity_type_name(type_code: int | None) -> str:
    return {
        _SW_SEL_NOTHING: "unsupported_or_dangling",
        _SW_SEL_EDGES: "edge",
        _SW_SEL_FACES: "face",
        _SW_SEL_VERTICES: "vertex",
        _SW_SEL_SILHOUETTES: "silhouette_edge",
    }.get(type_code, "other_or_unknown")


def _referenced_model(view: Any, typed: Callable[[Any, str], Any]) -> tuple[Any, Any]:
    """Return (model document, view that supplied it), following section parents."""
    current = view
    for _ in range(8):
        raw_model = _safe_attribute(current, "ReferencedDocument")
        has_model = raw_model is not None and not (isinstance(raw_model, str) and not raw_model)
        if has_model:
            try:
                return typed(raw_model, "IModelDoc2"), current
            except Exception:
                return None, current
        raw_parent = _safe_method(current, "GetBaseView")
        if raw_parent is None:
            break
        try:
            current = typed(raw_parent, "IView")
        except Exception:
            break
    return None, view


def _cylinder_data(surface: Any) -> tuple[bool, dict[str, Any]]:
    """Read analytic cylinder facts in SOLIDWORKS system units (metres)."""
    is_cylinder = _safe_method(surface, "IsCylinder")
    if is_cylinder is None:
        is_cylinder = _safe_attribute(surface, "IsCylinder")
        if callable(is_cylinder):
            try:
                is_cylinder = is_cylinder()
            except Exception:
                is_cylinder = False
    if not bool(is_cylinder):
        return False, {}

    parameters = _safe_attribute(surface, "CylinderParams")
    if callable(parameters):
        try:
            parameters = parameters()
        except Exception:
            parameters = None
    values = [_finite_float(item) for item in _items(parameters)]
    if len(values) < 7 or any(item is None for item in values[:7]):
        return True, {"parameters_available": False}

    origin = [float(item) for item in values[0:3]]
    axis = [float(item) for item in values[3:6]]
    radius_m = float(values[6])
    axis_norm = math.sqrt(sum(component * component for component in axis))
    if axis_norm > 0:
        axis = [component / axis_norm for component in axis]
    return True, {
        "parameters_available": True,
        "axis_point_mm": [round(component * 1000, 6) for component in origin],
        "axis_direction": [round(component, 9) for component in axis],
        "radius_mm": round(radius_m * 1000, 6),
    }


def _read_face(
    raw_face: Any,
    *,
    typed: Callable[[Any, str], Any],
    model_extension: Any,
    candidate_id: str,
    annotation_id: str,
    sheet: str,
    view: str,
    model_scope: str | None,
    configuration: str | None,
    source_entity_index: int,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Return public face evidence and an internal comparison record."""
    evidence: dict[str, Any] = {
        "source_entity_index": source_entity_index,
        "is_cylindrical": False,
        "persistent_reference_available": False,
    }
    try:
        face = typed(raw_face, "IFace2")
        surface = typed(face.GetSurface(), "ISurface")
    except Exception as exc:
        evidence["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence, None

    raw_reference = None
    if model_extension is not None:
        raw_reference = _safe_method(model_extension, "GetPersistReference3", face)
    evidence["persistent_reference_available"] = raw_reference is not None
    fingerprint = _persist_fingerprint(raw_reference)
    if fingerprint is not None:
        evidence["reference_fingerprint_sha256"] = fingerprint

    is_cylindrical, cylinder = _cylinder_data(surface)
    evidence["is_cylindrical"] = is_cylindrical
    if cylinder:
        evidence.update(cylinder)
    if not is_cylindrical:
        return evidence, None

    evidence["candidate_id"] = candidate_id
    comparison_record = {
        "candidate_id": candidate_id,
        "annotation_id": annotation_id,
        "sheet": sheet,
        "view": view,
        "model_scope": model_scope,
        "configuration": configuration,
        "persist_reference": raw_reference,
        "model_extension": model_extension,
    }
    return evidence, comparison_record


def _dimension_value(dimension: Any) -> float | None:
    value = _safe_method(dimension, "GetSystemValue2", "")
    if value is None:
        value = _safe_attribute(dimension, "SystemValue")
    return _first_number(value)


def extract_probe(
    drawing_document: Any,
    *,
    typed: Callable[[Any, str], Any],
    drawing_name: str | None = None,
    solidworks_revision: str | None = None,
) -> dict[str, Any]:
    """Extract read-only dimension/attachment evidence from an open drawing.

    ``typed`` converts a COM object to a named SOLIDWORKS interface. It is
    injectable so the traversal and the conservative identity comparisons can
    be tested without Windows or SOLIDWORKS.
    """
    drawing = typed(drawing_document, "IDrawingDoc")
    warnings: list[str] = []
    dimensions: list[dict[str, Any]] = []
    face_records: list[dict[str, Any]] = []
    seen_annotation_ids: set[str] = set()
    display_counter = 0

    raw_sheet_groups = _safe_method(drawing, "GetViews")
    sheet_groups = _items(raw_sheet_groups)
    if not sheet_groups:
        warnings.append("SOLIDWORKS n'a retourné aucune feuille/vue via IDrawingDoc.GetViews.")

    for sheet_index, raw_group in enumerate(sheet_groups, start=1):
        raw_views = _items(raw_group)
        if not raw_views:
            warnings.append(f"Groupe de vues vide à l'index {sheet_index}.")
            continue
        try:
            sheet_view = typed(raw_views[0], "IView")
        except Exception as exc:
            warnings.append(f"Impossible de lire la vue feuille {sheet_index}: {type(exc).__name__}.")
            continue
        sheet_name = _text(_safe_method(sheet_view, "GetName2")) or f"sheet-{sheet_index}"

        # The first IView in each GetViews() group is the sheet view itself.
        # It can carry sheet-level dimensions, so it is included rather than
        # silently skipped. The remaining views are model drawing views.
        for view_index, raw_view in enumerate(raw_views):
            try:
                view = typed(raw_view, "IView")
            except Exception as exc:
                warnings.append(f"Vue illisible sur {sheet_name}: {type(exc).__name__}.")
                continue
            view_name = _text(_safe_method(view, "GetName2")) or f"view-{view_index}"
            view_kind = "sheet" if view_index == 0 else "model_view"

            model_document, config_view = _referenced_model(view, typed)
            model_path = None
            configuration = _text(_safe_attribute(config_view, "ReferencedConfiguration"))
            model_extension = None
            if model_document is not None:
                model_path = _text(_safe_method(model_document, "GetPathName"))
                raw_extension = _safe_attribute(model_document, "Extension")
                if raw_extension is not None:
                    try:
                        model_extension = typed(raw_extension, "IModelDocExtension")
                    except Exception:
                        model_extension = None
            model_scope = _model_scope(model_path, configuration)
            model_file_name = ntpath.basename(model_path) if model_path else None
            if view_kind == "model_view" and model_document is None:
                warnings.append(f"Modèle référencé indisponible pour la vue {sheet_name}/{view_name}.")
            elif view_kind == "model_view" and model_scope is None:
                warnings.append(f"Chemin/configuration non résolu pour la vue {sheet_name}/{view_name}; aucune comparaison inter-vue ne sera faite.")

            raw_display = _safe_method(view, "GetFirstDisplayDimension5")
            display = None
            if raw_display is not None:
                try:
                    display = typed(raw_display, "IDisplayDimension")
                except Exception as exc:
                    warnings.append(
                        f"DisplayDimension illisible sur {sheet_name}/{view_name}: "
                        f"{type(exc).__name__}: {str(exc)[:180]}"
                    )
            per_view_count = 0
            while display is not None and per_view_count < _MAX_DISPLAY_DIMENSIONS_PER_VIEW:
                per_view_count += 1
                display_counter += 1
                dimension_warnings: list[str] = []

                raw_annotation, annotation_error = _try_method(display, "GetAnnotation")
                annotation = None
                if raw_annotation is not None:
                    try:
                        annotation = typed(raw_annotation, "IAnnotation")
                    except Exception as exc:
                        annotation_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                if annotation_error:
                    dimension_warnings.append(f"Lecture de IDisplayDimension.GetAnnotation impossible: {annotation_error}")

                raw_dimension, dimension_error = _try_method(display, "GetDimension2", 0)
                dimension_object = None
                if raw_dimension is not None:
                    try:
                        dimension_object = typed(raw_dimension, "IDimension")
                    except Exception as exc:
                        dimension_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                if dimension_error:
                    dimension_warnings.append(f"Lecture de IDisplayDimension.GetDimension2 impossible: {dimension_error}")
                if annotation is None or dimension_object is None:
                    dimension_warnings.append("Annotation ou IDimension indisponible pour cette display dimension.")

                annotation_name = _text(_safe_method(annotation, "GetName")) if annotation is not None else None
                model_dimension_name = _text(_safe_attribute(dimension_object, "FullName")) if dimension_object is not None else None
                base_id = "/".join(part for part in (sheet_name, view_name, annotation_name or model_dimension_name) if part)
                annotation_id = base_id or f"display-dimension-{display_counter}"
                if annotation_id in seen_annotation_ids:
                    annotation_id = f"{annotation_id}#{display_counter}"
                seen_annotation_ids.add(annotation_id)

                raw_position = _safe_method(annotation, "GetPosition") if annotation is not None else None
                position_values = [_finite_float(item) for item in _items(raw_position)]
                position_mm = None
                if len(position_values) >= 2 and all(item is not None for item in position_values[:2]):
                    position_mm = [round(float(item) * 1000, 6) for item in position_values[:3] if item is not None]

                text_parts: dict[str, str | None] = {}
                for part_name, part_code in _TEXT_PARTS.items():
                    raw_text = _safe_method(display, "GetText", part_code)
                    text_parts[part_name] = _text(raw_text)

                dimension_record: dict[str, Any] = {
                    "annotation_id": annotation_id,
                    "annotation_name": annotation_name,
                    "model_dimension_name": model_dimension_name,
                    "sheet": sheet_name,
                    "view": view_name,
                    "view_kind": view_kind,
                    "model_file_name": model_file_name,
                    "model_scope": model_scope,
                    "configuration": configuration,
                    "position_mm": position_mm,
                    "system_value": _dimension_value(dimension_object) if dimension_object is not None else None,
                    "dimension_type_code": _safe_method(display, "GetType"),
                    "model_dimension_type_code": _safe_method(dimension_object, "GetType") if dimension_object is not None else None,
                    "diametric": _safe_attribute(display, "Diametric"),
                    "driven_state": _safe_attribute(dimension_object, "DrivenState") if dimension_object is not None else None,
                    "display_text_parts": text_parts,
                    "attached_entities": [],
                    "attachment_status": "annotation_unavailable" if annotation is None else "not_read",
                    "warnings": dimension_warnings,
                }

                if annotation is not None:
                    raw_types, types_error = _try_method(annotation, "GetAttachedEntityTypes")
                    raw_entities, entities_error = _try_method(annotation, "GetAttachedEntities3")
                    entity_types = _items(raw_types)
                    entities = _items(raw_entities)
                    if types_error:
                        dimension_warnings.append(f"Lecture de GetAttachedEntityTypes impossible: {types_error}")
                    if entities_error:
                        dimension_warnings.append(f"Lecture de GetAttachedEntities3 impossible: {entities_error}")
                    if types_error or entities_error:
                        dimension_record["attachment_status"] = "read_error"
                    elif raw_entities is None:
                        dimension_record["attachment_status"] = "null_return"
                        dimension_warnings.append(
                            "GetAttachedEntities3 a retourné None; l'état du lien géométrique reste indéterminé."
                        )
                    elif not entities:
                        dimension_record["attachment_status"] = "empty"
                        dimension_warnings.append(
                            "GetAttachedEntities3 a retourné un tableau vide; aucune entité géométrique n'est exposée pour cette annotation."
                        )
                    else:
                        dimension_record["attachment_status"] = "entities_returned"

                    if len(entity_types) != len(entities):
                        dimension_warnings.append(
                            "Le nombre de types retournés par GetAttachedEntityTypes ne correspond pas "
                            "au nombre d'entités retournées par GetAttachedEntities3."
                        )
                else:
                    entity_types = []
                    entities = []

                for entity_index, raw_entity in enumerate(entities):
                    type_code = None
                    if entity_index < len(entity_types):
                        try:
                            type_code = int(entity_types[entity_index])
                        except (TypeError, ValueError, OverflowError):
                            pass
                    entity_record: dict[str, Any] = {
                        "index": entity_index,
                        "type_code": type_code,
                        "type_name": _entity_type_name(type_code),
                        "is_null": raw_entity is None,
                        "persistent_reference_available": False,
                        "adjacent_faces": [],
                    }
                    raw_entity_ref = None
                    if raw_entity is not None and model_extension is not None:
                        raw_entity_ref = _safe_method(model_extension, "GetPersistReference3", raw_entity)
                    entity_record["persistent_reference_available"] = raw_entity_ref is not None
                    entity_fingerprint = _persist_fingerprint(raw_entity_ref)
                    if entity_fingerprint is not None:
                        entity_record["reference_fingerprint_sha256"] = entity_fingerprint

                    if raw_entity is None:
                        dimension_warnings.append(f"Entité attachée {entity_index} est nulle (détachée ou non prise en charge).")
                    elif type_code == _SW_SEL_EDGES:
                        try:
                            edge = typed(raw_entity, "IEdge")
                            raw_faces = _safe_method(edge, "GetTwoAdjacentFaces2")
                            adjacent_faces = _items(raw_faces)
                            if not adjacent_faces:
                                dimension_warnings.append(f"Aucune face adjacente lue pour l'arête attachée {entity_index}.")
                            for face_index, raw_face in enumerate(adjacent_faces):
                                if raw_face is None:
                                    continue
                                candidate_id = f"CF{len(face_records) + 1:05d}"
                                face_evidence, comparison_record = _read_face(
                                    raw_face,
                                    typed=typed,
                                    model_extension=model_extension,
                                    candidate_id=candidate_id,
                                    annotation_id=annotation_id,
                                    sheet=sheet_name,
                                    view=view_name,
                                    model_scope=model_scope,
                                    configuration=configuration,
                                    source_entity_index=entity_index,
                                )
                                face_evidence["adjacent_face_index"] = face_index
                                entity_record["adjacent_faces"].append(face_evidence)
                                if comparison_record is not None:
                                    face_records.append(comparison_record)
                        except Exception as exc:
                            dimension_warnings.append(
                                f"Impossible de résoudre l'arête attachée {entity_index}: "
                                f"{type(exc).__name__}: {str(exc)[:180]}"
                            )
                    elif type_code == _SW_SEL_FACES:
                        candidate_id = f"CF{len(face_records) + 1:05d}"
                        face_evidence, comparison_record = _read_face(
                            raw_entity,
                            typed=typed,
                            model_extension=model_extension,
                            candidate_id=candidate_id,
                            annotation_id=annotation_id,
                            sheet=sheet_name,
                            view=view_name,
                            model_scope=model_scope,
                            configuration=configuration,
                            source_entity_index=entity_index,
                        )
                        entity_record["adjacent_faces"].append(face_evidence)
                        if comparison_record is not None:
                            face_records.append(comparison_record)
                    elif type_code == _SW_SEL_NOTHING:
                        dimension_warnings.append(f"Type SolidWorks swSelNOTHING pour l'entité attachée {entity_index}.")
                    elif type_code == _SW_SEL_SILHOUETTES:
                        dimension_warnings.append(f"Arête silhouette {entity_index} non résolue vers une arête de modèle.")
                    elif type_code == _SW_SEL_VERTICES:
                        dimension_warnings.append(f"Sommet attaché {entity_index} non traité pour une comparaison de face.")
                    else:
                        dimension_warnings.append(
                            f"Type d'entité {type_code!r} non traité pour la résolution de faces; conservé comme preuve brute."
                        )
                    dimension_record["attached_entities"].append(entity_record)

                dimensions.append(dimension_record)
                raw_next_display = _safe_method(display, "GetNext5")
                if raw_next_display is None:
                    display = None
                else:
                    try:
                        display = typed(raw_next_display, "IDisplayDimension")
                    except Exception as exc:
                        warnings.append(
                            f"DisplayDimension suivant illisible sur {sheet_name}/{view_name}: "
                            f"{type(exc).__name__}: {str(exc)[:180]}"
                        )
                        display = None

            if per_view_count >= _MAX_DISPLAY_DIMENSIONS_PER_VIEW and display is not None:
                warnings.append(f"Limite de sécurité atteinte sur {sheet_name}/{view_name}.")

    comparisons: list[dict[str, Any]] = []
    for left_index, left in enumerate(face_records):
        left_reference = left["persist_reference"]
        if left_reference is None or left["model_scope"] is None:
            continue
        for right in face_records[left_index + 1 :]:
            right_reference = right["persist_reference"]
            if right_reference is None or right["model_scope"] != left["model_scope"]:
                continue
            if right["annotation_id"] == left["annotation_id"]:
                continue
            result = _safe_method(
                left["model_extension"],
                "IsSamePersistentID",
                left_reference,
                right_reference,
            )
            try:
                result_code = int(result)
            except (TypeError, ValueError, OverflowError):
                result_code = None
            if result_code == _SW_OBJECT_SAME:
                status = "same_persistent_face"
            elif result_code == _SW_OBJECT_NOT_SAME:
                status = "different_persistent_faces"
            elif result_code == _SW_OBJECT_UNSUPPORTED:
                status = "unsupported_comparison"
            else:
                status = "comparison_failed"
            comparisons.append(
                {
                    "left_candidate_id": left["candidate_id"],
                    "right_candidate_id": right["candidate_id"],
                    "left_annotation_id": left["annotation_id"],
                    "right_annotation_id": right["annotation_id"],
                    "left_sheet": left["sheet"],
                    "right_sheet": right["sheet"],
                    "left_view": left["view"],
                    "right_view": right["view"],
                    "status": status,
                    "api_result_code": result_code,
                }
            )

    return {
        "probe_schema_version": "0.1.0",
        "probe_kind": "solidworks_drawing_attachment_diagnostic",
        "read_only": True,
        "drawing_file_name": drawing_name,
        "solidworks_revision": solidworks_revision,
        "system_value_unit_note": "Unités système SolidWorks : mètres pour les longueurs, radians pour les angles.",
        "dimensions": dimensions,
        "cylindrical_face_comparisons": comparisons,
        "warnings": warnings,
        "limitations": [
            "Ce diagnostic ne conclut pas à lui seul qu'une annotation est un doublon.",
            "same_persistent_face prouve que les deux références visent la même face cylindrique persistante dans le même modèle/configuration; l'ingénieur doit confirmer que cette face représente bien la caractéristique fonctionnelle cotée.",
            "different_persistent_faces ne prouve pas que les annotations visent des caractéristiques physiques distinctes: une caractéristique peut être constituée de plusieurs faces.",
            "Les empreintes SHA-256 de références sont des traces de cette lecture, pas des identifiants stables ni des clés de rapprochement.",
            "Les vues d'assemblage, références manquantes, entités silhouette et comparaisons API non prises en charge restent non résolues.",
        ],
    }


def _typed_factory(module: Any, pythoncom: Any) -> Callable[[Any, str], Any]:
    def typed(obj: Any, interface: str) -> Any:
        if obj is None:
            return None
        interface_type = getattr(module, interface, None)
        if interface_type is None:
            raise ProbeError(f"Interface SolidWorks introuvable dans la bibliothèque de types: {interface}")
        return interface_type(_as_idispatch(obj, pythoncom))

    return typed


def run_probe(drawing_path: str | os.PathLike[str]) -> dict[str, Any]:
    """Open a drawing read-only in SOLIDWORKS 2023 and return diagnostic JSON data."""
    path = Path(drawing_path).expanduser().resolve()
    if not path.is_file():
        raise ProbeError(f"Fichier introuvable: {path}")
    if path.suffix.lower() != ".slddrw":
        raise ProbeError("Le fichier d'entrée doit être une mise en plan .SLDDRW.")
    if os.name != "nt":
        raise ProbeError("Cette sonde nécessite Windows et SOLIDWORKS 2023; l'environnement courant est Linux.")

    try:
        import pythoncom
        import win32com.client
        from win32com.client import gencache
    except ImportError as exc:
        raise ProbeError("pywin32 est requis sous Windows (installer le paquet pywin32 dans Python 64 bits).") from exc

    com_initialized = False
    started_by_probe = False
    opened_by_probe = False
    sw = None
    document = None
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        com_initialized = True
        try:
            raw_sw = pythoncom.GetActiveObject("SldWorks.Application")
        except Exception:
            raw_sw = win32com.client.DispatchEx("SldWorks.Application")
            started_by_probe = True

        try:
            module = gencache.EnsureModule(*_SLDWORKS_TLB)
            sw = module.ISldWorks(_as_idispatch(raw_sw, pythoncom))
            typed = _typed_factory(module, pythoncom)
        except ProbeError:
            raise
        except Exception as exc:
            raise ProbeError(
                "Impossible de charger la bibliothèque COM SolidWorks 2023 (type library 31.0). "
                "Vérifier l'installation de SolidWorks 2023 et de pywin32."
            ) from exc

        existing = _safe_method(sw, "GetOpenDocumentByName", str(path))
        if existing is not None:
            document = typed(existing, "IModelDoc2")
        else:
            opened_result = sw.OpenDoc6(str(path), _DOC_DRAWING, _OPEN_SILENT_READONLY, "", 0, 0)
            raw_document = opened_result[0] if isinstance(opened_result, tuple) else opened_result
            if raw_document is None:
                raise ProbeError("SOLIDWORKS n'a pas pu ouvrir la mise en plan en lecture seule.")
            document = typed(raw_document, "IModelDoc2")
            opened_by_probe = True

        revision = _text(_safe_method(sw, "RevisionNumber"))
        output = extract_probe(
            document,
            typed=typed,
            drawing_name=path.name,
            solidworks_revision=revision,
        )
        output["drawing_path_scope_sha256"] = hashlib.sha256(
            ntpath.normcase(ntpath.normpath(str(path))).encode("utf-8", errors="replace")
        ).hexdigest()
        output["opened_by_probe"] = opened_by_probe
        output["opened_readonly_by_probe"] = opened_by_probe
        return output
    except ProbeError:
        raise
    except Exception as exc:
        raise ProbeError(f"Échec de lecture SolidWorks: {type(exc).__name__}: {str(exc)[:300]}") from exc
    finally:
        if opened_by_probe and sw is not None and document is not None:
            title = _text(_safe_method(document, "GetTitle"))
            if title:
                _safe_method(sw, "CloseDoc", title)
        if started_by_probe and sw is not None:
            _safe_method(sw, "ExitApp")
        if com_initialized:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sonde en lecture seule des dimensions et entités attachées d'un plan SolidWorks 2023."
    )
    parser.add_argument("drawing", help="chemin du fichier .SLDDRW")
    parser.add_argument("--out", type=Path, help="écrire le diagnostic JSON dans ce fichier (sinon stdout)")
    args = parser.parse_args(argv)

    try:
        result = run_probe(args.drawing)
    except ProbeError as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 2

    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out is None:
        print(serialized, end="")
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(serialized, encoding="utf-8")
        print(f"Diagnostic écrit dans: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
