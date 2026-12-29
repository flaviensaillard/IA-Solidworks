"""Guided, no-save drawing dimensioning for SolidWorks 2023 SP5.

The automatic ``All=1`` drawing mode is deliberately not used here.  The
user selects one drawing view, the entities to dimension and the datums in
SolidWorks.  This module reads that selection, asks for the role of each
selected index, assigns the corresponding API marks, and runs one preview in
memory.  It never saves or closes the user's document.

The COM orchestration is deliberately conservative: if a view, an entity, a
mark or a selection association cannot be verified, no AutoDimension call is
made.  A Windows/SolidWorks test is still required; deterministic tests only
cover planning and safety logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from dimension_quality import summarize_quality
from solidworks_auto import (
    APP_VERSION,
    SolidWorksAutoError,
    SolidWorksSession,
    _SCHEME_CONSTANTS,
    _bool_result,
    _call,
    _constant,
    _drawing_view_name,
    _drawing_views,
    _dynamic_fallback,
    _hash_file,
    _integer,
    _persist_fingerprint,
    _public_snapshot,
    _refresh_view_info,
    _report_path,
    _rebuild,
    _snapshot_drawing,
    _same_path,
    _stable_value,
    _text,
    _try_call,
    _view_dimension_count,
    _write_report,
)

_ROLE_NAMES = ("entities", "horizontal_datum", "vertical_datum", "origin_datum")
_ROLE_MARK_CONSTANTS = {
    "entities": "swAutodimMarkEntities",
    "horizontal_datum": "swAutodimMarkHorizontalDatum",
    "vertical_datum": "swAutodimMarkVerticalDatum",
    "origin_datum": "swAutodimMarkOriginDatum",
}
_ROLE_LABELS = {
    "entities": "entités à coter",
    "horizontal_datum": "datum horizontal",
    "vertical_datum": "datum vertical",
    "origin_datum": "datum origine",
}

# These names are read from the installed 2023 swconst library.  Unknown
# selection types are never silently treated as dimensionable entities.
_SELECTION_TYPE_NAMES = (
    ("swSelDRAWINGVIEWS", "vue de mise en plan"),
    ("swSelEDGES", "arête"),
    ("swSelVERTICES", "sommet"),
    ("swSelFACES", "face"),
    ("swSelSKETCHSEGMENTS", "segment d’esquisse"),
    ("swSelSKETCHPOINTS", "point d’esquisse"),
    ("swSelCENTERLINES", "ligne de centre"),
    ("swSelCENTERMARKS", "marque de centre"),
    ("swSelCENTERMARKSSYMS", "symbole de marque de centre"),
)
_SELECTION_TYPE_LABELS = {label: name for name, label in _SELECTION_TYPE_NAMES}
_ENTITY_TYPES = {
    "swSelEDGES",
    "swSelVERTICES",
    "swSelFACES",
    "swSelSKETCHSEGMENTS",
    "swSelSKETCHPOINTS",
    "swSelCENTERLINES",
    "swSelCENTERMARKS",
    "swSelCENTERMARKSSYMS",
}
# Orientation is intentionally not guessed from geometry.  These are the
# broad API-supported datum categories; SolidWorks still validates the actual
# horizontal/vertical datum and returns a status if it is unsuitable.
_DATUM_TYPES = {
    "swSelEDGES",
    "swSelVERTICES",
    "swSelSKETCHSEGMENTS",
    "swSelSKETCHPOINTS",
}
_ORIGIN_TYPES = {"swSelVERTICES", "swSelSKETCHPOINTS"}


def parse_indices(value: str | None) -> list[int]:
    """Parse positive, unique, one-based selection indices."""
    if value is None or not value.strip():
        return []
    try:
        raw = value.replace(";", ",").replace(" ", ",").split(",")
        indices = [int(item.strip()) for item in raw if item.strip()]
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Les indices doivent être des nombres entiers séparés par des virgules."
        ) from exc
    if not indices or any(index < 1 for index in indices):
        raise ValueError("Les indices de sélection commencent à 1.")
    if len(set(indices)) != len(indices):
        raise ValueError("Un même indice ne peut pas être répété dans un rôle.")
    return indices


def _normalize_indices(value: Any, role: str) -> list[int]:
    if value is None:
        return []
    if isinstance(value, str):
        return parse_indices(value)
    try:
        indices = [int(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Indices invalides pour {role}.") from exc
    if not indices and value:
        raise ValueError(f"Indices invalides pour {role}.")
    if any(index < 1 for index in indices) or len(set(indices)) != len(indices):
        raise ValueError(f"Indices invalides ou dupliqués pour {role}.")
    return indices


def _unwrap(value: Any) -> Any:
    """Unwrap the one-element tuples produced by some pywin32 wrappers."""
    if isinstance(value, (tuple, list)) and len(value) == 1:
        return value[0]
    return value


def _optional_integer(constants: Any, name: str) -> int | None:
    try:
        return _integer(getattr(constants, name, None))
    except Exception:
        return None


def _constant_any(session: SolidWorksSession, names: tuple[str, ...]) -> int:
    for name in names:
        value = _optional_integer(session.constants, name)
        if value is not None:
            return value
    raise SolidWorksAutoError(
        "La constante SolidWorks " + " ou ".join(names) + " est indisponible ; "
        "vérifiez la bibliothèque swconst 2023."
    )


def _selection_type_constant(session: SolidWorksSession, code: int | None) -> str | None:
    if code is None:
        return None
    for constant_name, _label in _SELECTION_TYPE_NAMES:
        if _optional_integer(session.constants, constant_name) == code:
            return constant_name
    return None


def _selection_type_name(session: SolidWorksSession, code: int | None) -> str:
    if code is None:
        return "type illisible"
    constant_name = _selection_type_constant(session, code)
    if constant_name is not None:
        label = dict(_SELECTION_TYPE_NAMES)[constant_name]
        return label
    return f"type_{code}"


def _object_label(obj: Any) -> str | None:
    obj = _unwrap(obj)
    if obj is None:
        return None
    for member_name in ("GetName2", "GetName", "Name", "ModelName"):
        value, error = _try_call(obj, member_name)
        if not error:
            label = _text(_unwrap(value))
            if label:
                return label
    return None


def _selection_manager(session: SolidWorksSession, model: Any) -> Any:
    """Get a current SelectionManager, trying early and late binding."""
    targets = [model]
    dynamic_model = _dynamic_fallback(session, model)
    if dynamic_model is not None:
        targets.append(dynamic_model)
    errors: list[str] = []
    for target in targets:
        for member_name in ("SelectionManager", "get_SelectionManager"):
            manager, error = _try_call(target, member_name)
            if manager is not None:
                return manager
            if error:
                errors.append(error)
    raise SolidWorksAutoError(
        "Le gestionnaire de sélection SolidWorks est illisible ; "
        + ("; ".join(errors[-2:]) if errors else "aucun gestionnaire disponible")
    )


def _selection_count(manager: Any, mark: int = -1) -> int:
    value, error = _try_call(manager, "GetSelectedObjectCount2", mark)
    value = _unwrap(value)
    count = _integer(value) if not error else None
    if count is None and mark == -1:
        value, error = _try_call(manager, "GetSelectedObjectCount")
        value = _unwrap(value)
        count = _integer(value) if not error else None
    if count is None or count < 0:
        raise SolidWorksAutoError(
            f"Impossible de lire le nombre d’éléments sélectionnés (marque {mark}) : "
            f"{error or 'valeur invalide'}."
        )
    if count > 1000:
        raise SolidWorksAutoError("Sélection trop grande pour le mode guidé ; réduisez-la.")
    return count


def _read_selection_snapshot(
    session: SolidWorksSession, model: Any
) -> dict[str, Any]:
    """Read selection diagnostics and retain COM handles only in memory.

    The public records contain scalar diagnostics only.  The private handles
    and raw persistent references are used by ``ISldWorks.IsSame`` and
    ``IsSamePersistentID`` to make sure that marking one index did not select a
    different entity.  They are never written to the JSON report.
    """
    manager = _selection_manager(session, model)
    count = _selection_count(manager)
    view_type = _constant_any(session, ("swSelDRAWINGVIEWS", "swSelDRAWINGVIEW"))
    extension = _call(model, "Extension")
    records: list[dict[str, Any]] = []
    objects: dict[int, Any] = {}
    references: dict[int, Any] = {}

    for index in range(1, count + 1):
        type_value, type_error = _try_call(manager, "GetSelectedObjectType3", index, -1)
        type_code = _integer(_unwrap(type_value)) if not type_error else None
        if type_code is None:
            raise SolidWorksAutoError(
                f"Impossible de lire le type de la sélection {index} : "
                f"{type_error or 'valeur invalide'}."
            )
        obj, object_error = _try_call(manager, "GetSelectedObject6", index, -1)
        obj = _unwrap(obj)
        mark_value, mark_error = _try_call(manager, "GetSelectedObjectMark", index)
        mark = _integer(_unwrap(mark_value)) if not mark_error else None
        associated_view, view_error = _try_call(
            manager, "GetSelectedObjectsDrawingView2", index, -1
        )
        associated_view = _unwrap(associated_view)
        view_name = _drawing_view_name(associated_view)
        is_view = type_code == view_type
        if is_view and not view_name:
            view_name = _drawing_view_name(obj) or _object_label(obj)
        object_name = _object_label(obj)
        identity_object = obj if obj is not None else (associated_view if is_view else None)
        objects[index] = identity_object

        point_value, _point_error = _try_call(manager, "GetSelectionPoint2", index, -1)
        reference_value = None
        reference_error = None
        if obj is not None:
            reference_value, reference_error = _try_call(
                extension, "GetPersistReference3", obj
            )
            reference_value = _unwrap(reference_value)
        references[index] = reference_value
        reference = _persist_fingerprint(reference_value)

        errors: list[str] = []
        warnings: list[str] = []
        if object_error:
            errors.append(f"objet: {object_error}")
        if obj is None and not is_view:
            errors.append("objet: sélection non nulle attendue")
        if mark_error or mark is None:
            errors.append(f"marque: {mark_error or 'valeur invalide'}")
        if view_error and not is_view:
            errors.append(f"vue associée: {view_error}")
        if not is_view and not view_name:
            errors.append("vue associée illisible")
        if reference_error:
            warnings.append(f"référence persistante: {reference_error}")
        elif reference_value is None and obj is not None:
            warnings.append("référence persistante indisponible")
        records.append(
            {
                "index": index,
                "type_code": type_code,
                "selection_type": _selection_type_constant(session, type_code),
                "type": _selection_type_name(session, type_code),
                "is_view": is_view,
                "mark": mark,
                "view_name": view_name,
                "object_name": object_name,
                "point": _stable_value(_unwrap(point_value)),
                "reference": reference,
                "errors": errors,
                "warnings": warnings,
            }
        )
    return {"records": records, "objects": objects, "references": references}


def read_active_selection(session: SolidWorksSession, model: Any) -> list[dict[str, Any]]:
    """Read the current selection without changing it.

    The returned records contain only scalar diagnostics, never COM pointers.
    A missing view association or mark is retained as an error so the caller
    can refuse the operation instead of guessing.
    """
    return _read_selection_snapshot(session, model)["records"]


def _read_active_document(session: SolidWorksSession) -> Any:
    """Read ActiveDoc without choosing a document or hiding COM errors.

    Some pywin32 generated wrappers expose the getter as ``get_ActiveDoc`` or
    return None for the general COM object.  Try the early-bound wrapper first,
    then late-bound dispatches of both the API and the raw application object.
    """
    targets: list[tuple[str, Any]] = [("early", session.api)]
    for label, source in (
        ("api", session.api),
        ("application", getattr(session, "sw", None)),
    ):
        if source is None:
            continue
        dynamic = _dynamic_fallback(session, source)
        if dynamic is not None and all(dynamic is not target for _, target in targets):
            targets.append((f"late-{label}", dynamic))

    errors: list[str] = []
    for label, target in targets:
        for member in ("ActiveDoc", "get_ActiveDoc"):
            value, error = _try_call(target, member)
            if error:
                errors.append(f"{label}.{member}: {error}")
                continue
            if value is not None:
                return value
            errors.append(f"{label}.{member}: None")

    detail = "; ".join(errors[-4:])
    message = (
        "SolidWorks ne retourne aucun document actif. Ouvrez le plan .SLDDRW "
        "et activez sa fenêtre dans SolidWorks avant de relancer le guidage."
    )
    if detail:
        message += f" Détail COM : {detail}"
    raise SolidWorksAutoError(message)


def _active_drawing(session: SolidWorksSession) -> tuple[Any, Any, Path]:
    if session.api is None:
        raise SolidWorksAutoError("SolidWorks n’est pas connecté ; aucun document n’a été modifié.")
    active = _read_active_document(session)
    path_text = _text(_call(active, "GetPathName"))
    if not path_text:
        raise SolidWorksAutoError("Le chemin du document actif est indisponible.")
    path = Path(path_text).expanduser().resolve()
    if path.suffix.lower() != ".slddrw":
        raise SolidWorksAutoError(
            f"Le document actif n’est pas un plan .SLDDRW : {path.name}."
        )
    try:
        model = session.typed(active, "IModelDoc2")
        drawing = session.typed(model, "IDrawingDoc")
    except Exception as exc:
        raise SolidWorksAutoError(f"Interface de plan SolidWorks indisponible : {exc}") from exc
    if model is None or drawing is None:
        raise SolidWorksAutoError("Impossible d’obtenir les interfaces du plan actif.")
    return model, drawing, path


def _read_active_view_name(session: SolidWorksSession, drawing: Any) -> tuple[str | None, str | None]:
    active_view, error = _try_call(drawing, "ActiveDrawingView")
    if (error or active_view is None) and getattr(session, "pythoncom", None) is not None:
        dynamic_drawing = _dynamic_fallback(session, drawing)
        if dynamic_drawing is not None:
            active_view, error = _try_call(dynamic_drawing, "ActiveDrawingView")
    return _drawing_view_name(active_view), error


def _active_view_name(session: SolidWorksSession, drawing: Any) -> str:
    name, error = _read_active_view_name(session, drawing)
    if not name:
        raise SolidWorksAutoError(
            "La vue active est illisible. Activez la vue choisie dans SolidWorks "
            "avant de lancer le mode guidé ; AutoDimension ne sera pas appelé."
        )
    return name


def inspect_guided_selection(session: SolidWorksSession | None = None) -> dict[str, Any]:
    """Return a read-only description of the active drawing selection."""
    owns_session = session is None
    if owns_session:
        session = SolidWorksSession()
        session.connect(allow_start=False)
    try:
        model, drawing, path = _active_drawing(session)
        snapshot = _read_selection_snapshot(session, model)
        active_view, active_view_error = _read_active_view_name(session, drawing)
        return {
            "input": str(path),
            "active_view": active_view,
            "active_view_error": active_view_error,
            "selection": snapshot["records"],
            "instructions": (
                "Sélectionnez une vue, les entités à coter et les datums dans SolidWorks, "
                "puis relancez run. Aucun document n’a été modifié."
            ),
        }
    finally:
        if owns_session:
            session.shutdown()


def _record_type(record: dict[str, Any]) -> str | None:
    selection_type = record.get("selection_type")
    if selection_type:
        return selection_type
    # This fallback is useful for callers constructing diagnostic records by
    # hand.  Real COM reads always provide selection_type.
    return _SELECTION_TYPE_LABELS.get(record.get("type"))


def build_guided_plan(
    selection: list[dict[str, Any]], roles: dict[str, Any]
) -> dict[str, Any]:
    """Validate explicit roles for every selected non-view object.

    Exactly one drawing view must be selected.  Every other selected object
    must belong to that view and receive exactly one role.  One horizontal and
    one vertical datum, or one origin datum, are required; no default datums
    are guessed.  A role is never inferred from geometry or feature names.
    """
    if not selection:
        raise SolidWorksAutoError(
            "Aucune sélection lue. Sélectionnez la vue, les entités et les datums dans SolidWorks."
        )
    by_index: dict[int, dict[str, Any]] = {}
    for position, record in enumerate(selection, start=1):
        index = record.get("index", position)
        if not isinstance(index, int) or isinstance(index, bool) or index in by_index:
            raise SolidWorksAutoError("La sélection contient des indices invalides ou dupliqués.")
        if record.get("errors"):
            raise SolidWorksAutoError(
                f"La sélection {index} est illisible : " + "; ".join(record["errors"])
            )
        by_index[index] = record
    expected_indices = set(range(1, len(selection) + 1))
    if set(by_index) != expected_indices:
        raise SolidWorksAutoError("Les indices de sélection ne sont pas contigus à partir de 1.")

    views = [record for record in selection if record.get("is_view")]
    if len(views) != 1:
        raise SolidWorksAutoError(
            f"Sélectionnez exactement une vue de mise en plan ({len(views)} vue(s) lue(s))."
        )
    view = views[0]
    view_name = view.get("view_name") or view.get("object_name")
    if not view_name:
        raise SolidWorksAutoError("Le nom de la vue sélectionnée est illisible.")

    if not isinstance(roles, dict):
        raise ValueError("Les rôles doivent être fournis sous forme de dictionnaire.")
    unknown_roles = set(roles) - set(_ROLE_NAMES)
    if unknown_roles:
        raise ValueError("Rôles inconnus : " + ", ".join(sorted(unknown_roles)))
    normalized = {role: _normalize_indices(roles.get(role), role) for role in _ROLE_NAMES}
    assigned: dict[int, str] = {}
    role_by_index: dict[int, str] = {}
    for role in _ROLE_NAMES:
        if role != "entities" and len(normalized[role]) > 1:
            raise ValueError(f"Un seul indice peut être affecté au {role}.")
        for index in normalized[role]:
            if index not in by_index:
                raise ValueError(f"L’indice {index} du rôle {role} n’existe pas.")
            record = by_index[index]
            if record.get("is_view"):
                raise ValueError(
                    "La vue de mise en plan ne doit pas recevoir de rôle d’entité ou de datum."
                )
            if index in assigned:
                raise ValueError(
                    f"L’indice {index} a plusieurs rôles ({assigned[index]} et {role})."
                )
            selection_type = _record_type(record)
            if selection_type is None:
                raise ValueError(
                    f"Le type de la sélection {index} est indisponible ; impossible de valider son rôle."
                )
            if role == "entities" and selection_type not in _ENTITY_TYPES:
                raise ValueError(
                    f"La sélection {index} ({selection_type}) n’est pas un type d’entité cotable pris en charge."
                )
            if role in {"horizontal_datum", "vertical_datum"} and selection_type not in _DATUM_TYPES:
                raise ValueError(
                    f"La sélection {index} ({selection_type}) ne peut pas être un datum horizontal/vertical."
                )
            if role == "origin_datum" and selection_type not in _ORIGIN_TYPES:
                raise ValueError(
                    f"La sélection {index} ({selection_type}) ne peut pas être un datum origine."
                )
            assigned[index] = role
            role_by_index[index] = role

    if not normalized["entities"]:
        raise ValueError("Sélectionnez au moins une entité à coter.")
    has_origin = bool(normalized["origin_datum"])
    has_horizontal = bool(normalized["horizontal_datum"])
    has_vertical = bool(normalized["vertical_datum"])
    if has_origin and (has_horizontal or has_vertical):
        raise ValueError("Choisissez soit un datum origine, soit les datums horizontal et vertical.")
    if not has_origin and (not has_horizontal or not has_vertical):
        raise ValueError(
            "Fournissez un datum horizontal et un datum vertical, ou un datum origine."
        )

    non_view_indices = {
        record.get("index", position)
        for position, record in enumerate(selection, start=1)
        if not record.get("is_view")
    }
    missing = sorted(non_view_indices - set(assigned))
    if missing:
        raise ValueError(
            "Attribuez un rôle à chaque élément sélectionné ; indices non attribués : "
            + ", ".join(str(index) for index in missing)
        )
    for record in selection:
        if record.get("is_view"):
            continue
        associated_view = record.get("view_name")
        if not associated_view:
            raise SolidWorksAutoError(
                f"La vue associée à la sélection {record['index']} est illisible ; "
                "refaites la sélection dans SolidWorks."
            )
        if associated_view != view_name:
            raise SolidWorksAutoError(
                f"La sélection {record['index']} appartient à '{associated_view}' "
                f"au lieu de '{view_name}'."
            )

    return {
        "view_index": view["index"],
        "view_name": view_name,
        "entities": normalized["entities"],
        "horizontal_datum": normalized["horizontal_datum"],
        "vertical_datum": normalized["vertical_datum"],
        "origin_datum": normalized["origin_datum"],
        "role_by_index": role_by_index,
        "selection": [dict(record) for record in selection],
    }


def marks_for_plan(session: SolidWorksSession, plan: dict[str, Any]) -> dict[int, int]:
    """Return the exact mark expected for every selected index.

    The drawing view deliberately remains unmarked: the official API uses its
    selection to identify the view and does not require an AutoDimension mark.
    """
    role_marks = {
        role: _constant(session, constant_name)
        for role, constant_name in _ROLE_MARK_CONSTANTS.items()
        if plan.get(role)
    }
    if any(value <= 0 for value in role_marks.values()) or len(set(role_marks.values())) != len(role_marks):
        raise SolidWorksAutoError("Les marques AutoDimension lues sont ambiguës.")
    expected = {plan["view_index"]: 0}
    for role in _ROLE_NAMES:
        for index in plan.get(role) or []:
            expected[index] = role_marks[role]
    if set(expected) != {
        record.get("index", position)
        for position, record in enumerate(plan["selection"], start=1)
    }:
        raise SolidWorksAutoError("Tous les éléments sélectionnés doivent avoir un rôle vérifiable.")
    return expected


def _api_same(session: SolidWorksSession, left: Any, right: Any) -> bool | None:
    if left is None or right is None:
        return None
    if left is right:
        return True
    value, error = _try_call(getattr(session, "api", None), "IsSame", left, right)
    code = _integer(_unwrap(value)) if not error else None
    if code == 1:
        return True
    if code == 0:
        return False
    return None


def _persistent_same(session: SolidWorksSession, model: Any, left: Any, right: Any) -> bool | None:
    if left is None or right is None:
        return None
    value, error = _try_call(_call(model, "Extension"), "IsSamePersistentID", left, right)
    code = _integer(_unwrap(value)) if not error else None
    if code == 1:
        return True
    if code == 0:
        return False
    return None


def _identity_matches(
    session: SolidWorksSession,
    model: Any,
    snapshot: dict[str, Any],
    index: int,
    current_object: Any,
    current_reference: Any,
) -> bool | None:
    same = _api_same(session, snapshot["objects"].get(index), current_object)
    if same is not None:
        return same
    return _persistent_same(
        session, model, snapshot["references"].get(index), current_reference
    )


def _verify_snapshot(
    session: SolidWorksSession,
    model: Any,
    plan: dict[str, Any],
    snapshot: dict[str, Any],
    expected_marks: dict[int, int],
) -> dict[str, Any]:
    """Re-read every selection and verify identity, view and mark.

    A matching type alone is not sufficient: SolidWorks can reorder a selection
    list while marks are being changed.  If neither IsSame nor
    IsSamePersistentID can establish identity, the operation is refused.
    """
    current = _read_selection_snapshot(session, model)
    original_records = snapshot["records"]
    current_records = current["records"]
    if len(current_records) != len(original_records):
        raise SolidWorksAutoError("La sélection a changé pendant l’attribution des marques.")
    for original, observed in zip(original_records, current_records):
        index = original["index"]
        if observed.get("index") != index:
            raise SolidWorksAutoError("La sélection a changé d’ordre pendant le guidage.")
        if observed.get("errors"):
            raise SolidWorksAutoError(
                f"La sélection {index} est illisible après marquage : "
                + "; ".join(observed["errors"])
            )
        for field in ("type_code", "is_view", "view_name"):
            if observed.get(field) != original.get(field):
                raise SolidWorksAutoError(
                    f"La sélection {index} a changé ({field}) pendant le guidage."
                )
        if observed.get("mark") != expected_marks.get(index):
            raise SolidWorksAutoError(
                f"La marque de la sélection {index} n’a pas pu être vérifiée. "
                "AutoDimension ne sera pas appelé."
            )
        if original.get("is_view"):
            # A drawing component and its IView wrapper need not be the same
            # COM object.  The selected view name is checked against the unique
            # GetViews list by the caller, so requiring IsSame here would create
            # false negatives without adding safety.
            continue
        same = _identity_matches(
            session, model, snapshot, index,
            current["objects"].get(index), current["references"].get(index),
        )
        if same is not True:
            detail = "différente" if same is False else "invérifiable"
            raise SolidWorksAutoError(
                f"L’identité de la sélection {index} est {detail} après marquage ; "
                "AutoDimension ne sera pas appelé."
            )
    return current


def _verify_document_identity(
    session: SolidWorksSession, model: Any, path: Path
) -> None:
    """Reject a different active document before changing marks or dimensions."""
    active = _call(session.api, "ActiveDoc")
    if active is None:
        raise SolidWorksAutoError(
            "Aucun document actif ; AutoDimension ne sera pas appelé."
        )
    current_path_text = _text(_call(active, "GetPathName"))
    if not current_path_text:
        raise SolidWorksAutoError(
            "Le chemin du document actif est indisponible ; AutoDimension ne sera pas appelé."
        )
    current_path = Path(current_path_text).expanduser().resolve()
    if not _same_path(current_path, path):
        raise SolidWorksAutoError(
            f"Le document actif est '{current_path}' au lieu de '{path}' ; "
            "AutoDimension ne sera pas appelé."
        )
    # Also ensure the model captured at startup still denotes the same path.
    model_path_text = _text(_call(model, "GetPathName"))
    if model_path_text and not _same_path(Path(model_path_text).expanduser().resolve(), path):
        raise SolidWorksAutoError(
            "Le document capturé au début du guidage a changé de chemin."
        )


def _verify_mark_counts(
    session: SolidWorksSession, model: Any, expected_marks: dict[int, int]
) -> dict[int, int]:
    manager = _selection_manager(session, model)
    counts: dict[int, int] = {}
    for mark in sorted(set(expected_marks.values()) - {0}):
        expected_count = sum(value == mark for value in expected_marks.values())
        actual_count = _selection_count(manager, mark)
        if actual_count != expected_count:
            raise SolidWorksAutoError(
                f"Le nombre d’éléments marqués {mark} est {actual_count} au lieu de "
                f"{expected_count} ; AutoDimension ne sera pas appelé."
            )
        counts[mark] = actual_count
    return counts


def _restore_marks(
    session: SolidWorksSession,
    model: Any,
    snapshot: dict[str, Any],
    action: int,
) -> list[str]:
    """Best-effort rollback before AutoDimension, without risking a wrong index."""
    warnings: list[str] = []
    try:
        current = _read_selection_snapshot(session, model)
    except Exception as exc:
        return [f"Restauration des marques impossible : {exc}"]
    by_index = {record["index"]: record for record in current["records"]}
    for original in snapshot["records"]:
        if original.get("is_view"):
            continue
        index = original["index"]
        observed = by_index.get(index)
        if observed is None:
            warnings.append(f"La sélection {index} a disparu ; marque non restaurée.")
            continue
        same = _identity_matches(
            session, model, snapshot, index,
            current["objects"].get(index), current["references"].get(index),
        )
        if same is not True:
            warnings.append(f"La sélection {index} est invérifiable ; marque non restaurée.")
            continue
        mark = original.get("mark")
        if mark is None:
            mark = 0
        try:
            manager = _selection_manager(session, model)
            result, error = _try_call(manager, "SetSelectedObjectMark", index, mark, action)
            if error or _bool_result(_unwrap(result)) is not True:
                warnings.append(
                    f"La marque initiale de la sélection {index} n’a pas pu être restaurée: "
                    f"{error or 'retour False/None'}."
                )
        except Exception as exc:
            warnings.append(f"Restauration de la sélection {index} impossible : {exc}")
    return warnings


def _set_selection_marks(
    session: SolidWorksSession,
    model: Any,
    plan: dict[str, Any],
    snapshot: dict[str, Any],
    path: Path,
) -> dict[int, int]:
    expected = marks_for_plan(session, plan)
    action = _constant(session, "swSelectionMarkSet")
    original_marks = {record["index"]: record.get("mark") for record in snapshot["records"]}
    if any(mark is None for mark in original_marks.values()):
        raise SolidWorksAutoError("Les marques initiales ne sont pas toutes lisibles.")
    if original_marks.get(plan["view_index"]) != 0:
        raise SolidWorksAutoError(
            "La vue sélectionnée doit être sans marque ; refaites la sélection dans SolidWorks."
        )
    # Preflight all identities and associations before the first mutation.
    _verify_document_identity(session, model, path)
    _verify_snapshot(session, model, plan, snapshot, original_marks)
    current_expected = dict(original_marks)
    try:
        for index, mark in expected.items():
            if index == plan["view_index"]:
                continue
            _verify_document_identity(session, model, path)
            manager = _selection_manager(session, model)
            result, error = _try_call(
                manager, "SetSelectedObjectMark", index, mark, action
            )
            if error or _bool_result(_unwrap(result)) is not True:
                raise SolidWorksAutoError(
                    f"Impossible de marquer la sélection {index} : {error or 'retour False/None'}."
                )
            current_expected[index] = mark
            # SelectionManager objects are transient and marking can reorder
            # the selection list.  Re-read everything after every mutation.
            _verify_snapshot(session, model, plan, snapshot, current_expected)
        _verify_snapshot(session, model, plan, snapshot, expected)
        _verify_mark_counts(session, model, expected)
    except Exception:
        for warning in _restore_marks(session, model, snapshot, action):
            getattr(session, "warnings", []).append(warning)
        raise
    return expected


def _role_provider_result(
    roles: dict[str, Any] | None,
    role_provider: Callable[[list[dict[str, Any]]], dict[str, Any]] | None,
    selection: list[dict[str, Any]],
) -> dict[str, Any]:
    if roles is not None:
        return roles
    if role_provider is None:
        raise SolidWorksAutoError(
            "Fournissez les indices des entités et des datums, ou un role_provider."
        )
    return role_provider(selection)


def _validate_view_context(
    session: SolidWorksSession,
    drawing: Any,
    plan: dict[str, Any],
    view_info: dict[str, Any],
) -> dict[str, Any]:
    if view_info is None or view_info.get("name") != plan["view_name"]:
        raise SolidWorksAutoError(
            f"La vue '{plan['view_name']}' est introuvable dans les vues du plan ; "
            "AutoDimension ne sera pas appelé."
        )
    active_name, active_error = _read_active_view_name(session, drawing)
    # ActiveDrawingView can be null even with a valid selection.  The selected
    # view and every entity's associated view are authoritative here; a
    # readable but different active view is nevertheless a hard stop.
    if active_name is not None and active_name != plan["view_name"]:
        raise SolidWorksAutoError(
            f"La vue active est '{active_name}' au lieu de '{plan['view_name']}' ; "
            "AutoDimension ne sera pas appelé."
        )
    checks: dict[str, Any] = {
        "selected_view": plan["view_name"],
        "view_key": view_info.get("key"),
        "active_view": active_name,
        "active_view_error": active_error,
    }
    if active_name is None:
        checks["active_view_warning"] = (
            active_error
            or "ActiveDrawingView est indisponible ; la vue sélectionnée et les associations "
            "des entités sont utilisées comme référence."
        )
    return checks


def run_guided_dimensioning(
    scheme: str = "baseline",
    *,
    roles: dict[str, Any] | None = None,
    role_provider: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    confirm: Callable[[dict[str, Any]], bool] | None = None,
    assume_yes: bool = False,
    progress: Callable[[str, int], None] | None = None,
    session: SolidWorksSession | None = None,
) -> dict[str, Any]:
    """Run one guided preview in memory; never save or close the document.

    ``roles`` contains one-based selection indices under ``entities``,
    ``horizontal_datum``, ``vertical_datum`` and/or ``origin_datum``.  A
    role_provider can instead prompt after the selection has been read.  A
    confirmation callback, or explicit ``assume_yes=True``, is required before
    marks are changed or AutoDimension is called.
    """
    if scheme not in _SCHEME_CONSTANTS:
        raise ValueError(f"Schéma inconnu : {scheme}")
    notify = progress or (lambda _message, _percent: None)
    owns_session = session is None
    if owns_session:
        session = SolidWorksSession()
    path: Path | None = None
    model: Any = None
    report: dict[str, Any] | None = None
    report_path: Path | None = None
    document_may_be_modified = False
    autodimension_attempted = False
    marks_applied = False
    mark_snapshot: dict[str, Any] | None = None
    mark_action: int | None = None

    try:
        if owns_session:
            session.connect(allow_start=False)
        model, drawing, path = _active_drawing(session)
        source_hash_before = _hash_file(path)
        report_path = _report_path(path, "guidage")
        report = {
            "status": "en_cours",
            "application_version": APP_VERSION,
            "target_solidworks": "2023 SP5.0",
            "mode": "guided_preview",
            "preview": True,
            "save_performed": False,
            "output": None,
            "input": str(path),
            "scheme": scheme,
            "entities_mode": "swAutodimEntitiesSelected",
            "all_entities_mode_disabled": True,
            "based_on_preselect_used": False,
            "manual_validation_required": True,
            "certification": "non certifiée — inspection humaine obligatoire",
            "source_sha256_before": source_hash_before,
            "warnings": list(getattr(session, "warnings", []) or []),
            "document_may_be_modified": False,
            "message": "Aperçu guidé en mémoire ; aucune sauvegarde automatique.",
        }

        # Take the baseline before marking.  Probe reads must not be allowed to
        # invalidate the selection that was just marked for AutoDimension.
        notify("Lecture de l’état initial du plan…", 10)
        before = _snapshot_drawing(session, model, path)
        before_public = _public_snapshot(before)
        report["warnings"].extend(before.get("warnings") or [])
        views = _drawing_views(session, model)

        notify("Lecture de la sélection guidée…", 20)
        mark_snapshot = _read_selection_snapshot(session, model)
        selection = mark_snapshot["records"]
        selected_roles = _role_provider_result(roles, role_provider, selection)
        plan = build_guided_plan(selection, selected_roles)
        view_info = next((item for item in views if item["name"] == plan["view_name"]), None)
        if view_info is None:
            raise SolidWorksAutoError(
                f"La vue '{plan['view_name']}' est introuvable dans les vues du plan."
            )
        view_info = _refresh_view_info(session, model, view_info)
        dimensions_before = _view_dimension_count(session, view_info)
        view_checks = _validate_view_context(session, drawing, plan, view_info)
        if view_checks.get("active_view_warning"):
            report["warnings"].append(view_checks["active_view_warning"])
        report["selection"] = plan
        report["view"] = plan["view_name"]
        report["view_checks"] = view_checks
        report["view_dimensions_before"] = dimensions_before
        report["dimensions_before"] = len(before_public["dimensions"])
        report["quality_before"] = summarize_quality(
            before_public["dimensions"], features=before_public["features"]
        )
        if dimensions_before is None:
            report["warnings"].append(
                "Le nombre de cotes de la vue avant l’aperçu est indisponible ; "
                "le delta ne sera pas utilisé comme preuve de validité."
            )

        if confirm is not None:
            approved = bool(confirm(plan))
        elif assume_yes:
            approved = True
        else:
            raise SolidWorksAutoError(
                "Confirmation explicite requise avant de modifier le document en mémoire."
            )
        if not approved:
            report["status"] = "annule"
            report["message"] = "Annulé par l’utilisateur ; aucune marque ni cote modifiée."
            return report

        document_may_be_modified = True
        report["document_may_be_modified"] = True
        notify("Attribution des entités et des datums…", 30)
        mark_action = _constant(session, "swSelectionMarkSet")
        expected_marks = _set_selection_marks(session, model, plan, mark_snapshot, path)
        marks_applied = True
        report["selection_marks"] = expected_marks

        # No probe or other API call may silently invalidate the marked
        # selection.  Verify the complete state immediately before the one and
        # only AutoDimension call.
        view_checks = _validate_view_context(session, drawing, plan, view_info)
        report["view_checks"] = view_checks
        active_view_warning = view_checks.get("active_view_warning")
        if active_view_warning and active_view_warning not in report["warnings"]:
            report["warnings"].append(active_view_warning)
        _verify_snapshot(session, model, plan, mark_snapshot, expected_marks)
        report["mark_counts"] = _verify_mark_counts(session, model, expected_marks)
        _verify_document_identity(session, model, path)
        report["document_identity_verified"] = True

        entities_mode = _constant(session, "swAutodimEntitiesSelected")
        all_mode = _constant(session, "swAutodimEntitiesAll")
        preselect_mode = _constant(session, "swAutodimEntitiesBasedOnPreselect")
        if entities_mode in {all_mode, preselect_mode}:
            raise SolidWorksAutoError(
                "La constante swAutodimEntitiesSelected est ambiguë ; appel refusé."
            )
        scheme_value = _constant(session, _SCHEME_CONSTANTS[scheme])
        horizontal_above = _constant(session, "swAutodimHorizontalPlacementAbove")
        vertical_right = _constant(session, "swAutodimVerticalPlacementRight")
        success = _constant(session, "swAutodimStatusSuccess")
        # Official IDrawingDoc.AutoDimension signature:
        # entities, horizontal scheme, horizontal placement, vertical scheme,
        # vertical placement.  Never substitute All or BasedOnPreselect here.
        arguments = (
            entities_mode,
            scheme_value,
            horizontal_above,
            scheme_value,
            vertical_right,
        )
        target = session.dynamic_dispatch(drawing)
        try:
            target._FlagAsMethod("AutoDimension")
        except Exception:
            pass

        notify("Aperçu AutoDimension sur les entités explicitement choisies…", 55)
        document_may_be_modified = True
        report["document_may_be_modified"] = True
        report["api_arguments"] = {
            "entities": "swAutodimEntitiesSelected",
            "horizontal_scheme": _SCHEME_CONSTANTS[scheme],
            "horizontal_placement": "swAutodimHorizontalPlacementAbove",
            "vertical_scheme": _SCHEME_CONSTANTS[scheme],
            "vertical_placement": "swAutodimVerticalPlacementRight",
            "values": arguments,
        }
        autodimension_attempted = True
        status, error = _try_call(target, "AutoDimension", *arguments)
        if error:
            raise SolidWorksAutoError(f"AutoDimension a échoué : {error}")
        status_code = _integer(_unwrap(status))
        if status_code is None:
            raise SolidWorksAutoError("Statut AutoDimension illisible.")
        if not _rebuild(model):
            raise SolidWorksAutoError("Reconstruction SolidWorks impossible après AutoDimension.")

        after = _snapshot_drawing(session, model, path)
        after_public = _public_snapshot(after)
        report["warnings"].extend(after.get("warnings") or [])
        view_info = _refresh_view_info(session, model, view_info)
        dimensions_after = _view_dimension_count(session, view_info)
        dimensions_added = (
            dimensions_after - dimensions_before
            if dimensions_before is not None and dimensions_after is not None
            else None
        )
        quality = summarize_quality(
            after_public["dimensions"], features=after_public["features"]
        )
        report.update(
            {
                "dimensions_after": len(after_public["dimensions"]),
                "view_dimensions_after": dimensions_after,
                "view_dimensions_added": dimensions_added,
                "quality": quality,
                "views": [
                    {
                        "view": view_info["key"],
                        "status_code": status_code,
                        "arguments": arguments,
                        "entities_mode": "swAutodimEntitiesSelected",
                        "dimensions_before": dimensions_before,
                        "dimensions_after": dimensions_after,
                        "dimensions_added": dimensions_added,
                        "selection": plan,
                    }
                ],
            }
        )
        report["warnings"].extend(quality.get("warnings") or [])
        # Unlike the rejected v8, a nonzero status is never tolerated because
        # a positive dimension delta was observed.  Inspection is mandatory in
        # every case, and there is still no save operation.
        if status_code != success:
            raise SolidWorksAutoError(
                f"AutoDimension a retourné le statut {status_code} avec les arguments "
                f"{arguments}. Aucun enregistrement n’a été effectué ; le document "
                "reste ouvert en mémoire et ne doit pas être enregistré sans inspection."
            )
        if dimensions_added is not None and dimensions_added < 0:
            raise SolidWorksAutoError("Le nombre de cotes a diminué après AutoDimension.")
        if dimensions_added == 0:
            report["warnings"].append(
                "AutoDimension a retourné le statut 0 sans gain de cote mesuré ; "
                "inspection manuelle obligatoire."
            )
        elif dimensions_added is None:
            report["warnings"].append(
                "Le delta de cotes est indisponible ; inspection manuelle obligatoire."
            )
        if quality.get("blocking_findings"):
            report["status"] = "apercu_surcote_a_verifier"
            report["message"] = (
                "Aperçu en mémoire avec candidats de doublons. Aucune sauvegarde ; "
                "ne pas utiliser le document pour la fabrication."
            )
        else:
            report["status"] = "apercu_a_verifier"
            report["message"] = (
                "Aperçu en mémoire, aucune sauvegarde. Inspectez les cotes et les datums "
                "dans SolidWorks ; enregistrez manuellement uniquement après validation."
            )
        return report
    except Exception as exc:
        if marks_applied and not autodimension_attempted and mark_snapshot is not None:
            if mark_action is not None:
                for warning in _restore_marks(session, model, mark_snapshot, mark_action):
                    if report is not None:
                        report.setdefault("warnings", []).append(warning)
        if report is None:
            raise
        for warning in getattr(session, "warnings", []) or []:
            if warning not in report.setdefault("warnings", []):
                report["warnings"].append(warning)
        report["status"] = "erreur"
        report["message"] = str(exc)
        report["document_may_be_modified"] = document_may_be_modified
        if autodimension_attempted:
            report["message"] += (
                " Le document peut avoir été modifié en mémoire ; ne le fermez/enregistrez "
                "pas sans inspection manuelle."
            )
        if isinstance(exc, SolidWorksAutoError):
            exc.report = report
            raise
        raise SolidWorksAutoError(str(exc), report) from exc
    finally:
        if path is not None and report is not None:
            try:
                source_hash_after = _hash_file(path)
                report["source_sha256_after"] = source_hash_after
                report["source_unchanged"] = source_hash_after == report["source_sha256_before"]
                if not report["source_unchanged"]:
                    report.setdefault("warnings", []).append(
                        "L’empreinte du fichier source a changé pendant l’aperçu ; "
                        "ne pas enregistrer sans nouvelle inspection."
                    )
            except Exception as exc:
                report.setdefault("warnings", []).append(
                    f"Empreinte source finale indisponible : {exc}"
                )
            if report_path is not None:
                report["report"] = str(report_path)
                try:
                    _write_report(report_path, report)
                except Exception as exc:
                    report.setdefault("warnings", []).append(
                        f"Écriture du rapport impossible : {exc}"
                    )
        if owns_session:
            try:
                session.shutdown()
            except Exception:
                pass
