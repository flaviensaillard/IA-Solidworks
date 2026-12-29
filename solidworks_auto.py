"""Automatic SolidWorks 2023 dimensioning on a copy or an explicit test source.

Target: Windows + SOLIDWORKS 2023 SP5.0 + pywin32.  Copy mode never opens the
source for editing.  ``in_place=True`` is an explicit opt-in for a disposable
test document and may modify that source.  Drawings use
IDrawingDoc.AutoDimension and parts use IDimXpertPart.AutoDimensionScheme.
Copy mode discards the temporary copy after an API failure instead of saving a
partial result.  In-place mode never deletes the source; a failure after a save
is reported with the modified source path.

This module is a prototype, not a certification engine.  The independent checks
in dimension_quality.py can find useful warning cases, but cannot prove design
intent, full constraint, or the absence of every possible duplicate.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from dimension_quality import summarize_quality
from solidworks_probe import (
    _SLDWORKS_TLB,
    _SWCONST_TLB,
    _as_idispatch,
    _dimension_reference_evidence,
    _items,
    _persist_fingerprint,
    _typed_factory,
    extract_probe,
)

APP_VERSION = "0.1.6"
TARGET_SOLIDWORKS = "2023 SP5.0"
_MAX_ANNOTATIONS = 10_000
_MAX_VIEWS = 1_000

# These two values are stable swDocumentTypes_e/swOpenDocOptions_e values.  The
# AutoDimension enums are read from the installed 2023 swconst type library.
_SW_DOC_PART_FALLBACK = 1
_SW_DOC_DRAWING_FALLBACK = 3
_SW_OPEN_SILENT_FALLBACK = 1
# Official 2023 IDimXpertAutoDimSchemeOption.FeatureFilters documentation:
# "default is all features or 8191".
_SW_DIMXPERT_ALL_FEATURE_FILTERS = 8191

_SCHEME_CONSTANTS = {
    "baseline": "swAutodimSchemeBaseline",
    "ordinate": "swAutodimSchemeOrdinate",
    "chain": "swAutodimSchemeChain",
}


class SolidWorksAutoError(RuntimeError):
    """A user-facing error; ``report`` is populated when a run report exists."""

    def __init__(self, message: str, report: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.report = report


def _try_call(obj: Any, name: str, *args: Any) -> tuple[Any, str | None]:
    """Call a COM member while retaining the original failure for diagnostics."""
    if obj is None:
        return None, "objet COM absent"
    try:
        member = getattr(obj, name)
        if callable(member):
            return member(*args), None
        if args:
            raise TypeError(f"{name} n'est pas une méthode")
        return member, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:300]}"


def _call(obj: Any, name: str, *args: Any) -> Any:
    value, _error = _try_call(obj, name, *args)
    return value


def _text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        result = str(value)
    except Exception:
        return None
    return result if result else None


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or abs(number) == float("inf"):
        return None
    rounded = round(number)
    return int(rounded) if abs(number - rounded) <= 1e-9 else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _bool_result(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (-1, 0, 1):
        return bool(value)
    return None


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _same_path(left: Path, right: Path) -> bool:
    try:
        if left.samefile(right):
            return True
    except OSError:
        pass
    return os.path.normcase(str(left.resolve(strict=False))) == os.path.normcase(
        str(right.resolve(strict=False))
    )


def _default_output(input_path: Path) -> Path:
    candidate = input_path.with_name(f"{input_path.stem}_cote_auto{input_path.suffix}")
    if not candidate.exists():
        return candidate
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = input_path.with_name(f"{input_path.stem}_cote_auto_{stamp}{input_path.suffix}")
    counter = 2
    while candidate.exists():
        candidate = input_path.with_name(
            f"{input_path.stem}_cote_auto_{stamp}_{counter}{input_path.suffix}"
        )
        counter += 1
    return candidate


def _constant(session: "SolidWorksSession", name: str) -> int:
    value = getattr(session.constants, name, None)
    result = _integer(value)
    if result is None:
        raise SolidWorksAutoError(
            f"La constante SolidWorks 2023 {name} est indisponible. "
            "Vérifiez que la bibliothèque de types SolidWorks 2023 est installée."
        )
    return result


def _document_constant(session: "SolidWorksSession", name: str, fallback: int) -> int:
    value = getattr(session.constants, name, None)
    result = _integer(value)
    return fallback if result is None else result


def _stable_value(value: Any, depth: int = 0) -> Any:
    """Convert only scalar/array data suitable for a diagnostic fingerprint."""
    if depth > 4 or value is None:
        return None
    if isinstance(value, (str, bytes, bytearray)):
        return str(value)
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    number = _number(value)
    if number is not None:
        return round(number, 9)
    try:
        values = _items(value)
    except Exception:
        return None
    if not values or (len(values) == 1 and values[0] is value):
        return None
    return [_stable_value(item, depth + 1) for item in values]


def _point_value(value: Any) -> Any:
    if value is None:
        return None
    coordinates = []
    for axis in ("X", "Y", "Z"):
        number = _number(_call(value, axis))
        if number is None:
            number = _number(getattr(value, axis, None))
        if number is None:
            return _stable_value(value)
        coordinates.append(round(number, 9))
    return coordinates


def _entity_fingerprint(session: "SolidWorksSession", model: Any, entity: Any, type_code: int | None) -> tuple[str | None, str]:
    """Return a diagnostic fingerprint and its provenance.

    Persistent references are preferred.  Geometric fallbacks are needed for
    some drawing entities for which SolidWorks returns a constant placeholder.
    Neither kind of fingerprint proves design intent; quality checks therefore
    call the result a candidate rather than a certified identity.
    """
    if entity is None:
        return None, "null_entity"
    extension = _call(model, "Extension")
    reference = _call(extension, "GetPersistReference3", entity)
    fingerprint = _persist_fingerprint(reference)
    if fingerprint is not None:
        return fingerprint, "persistent_reference"

    keys: list[str] = [f"type:{type_code if type_code is not None else 'unknown'}"]
    for method in ("GetID", "GetName"):
        value = _stable_value(_call(entity, method))
        if value is not None:
            keys.append(f"{method}:{value}")
    for method in ("GetCurveParams2", "GetCurveParams", "CircleParams", "LineParams"):
        value = _stable_value(_call(entity, method))
        if value is not None:
            keys.append(f"{method}:{value}")
    for method in ("GetStartPoint2", "GetEndPoint2", "GetCenterPoint2", "GetPoint"):
        value = _point_value(_call(entity, method))
        if value is not None:
            keys.append(f"{method}:{value}")
    for method in ("GetStartVertex", "GetEndVertex"):
        vertex = _call(entity, method)
        if vertex is not None:
            try:
                vertex = session.typed(vertex, "IVertex")
            except Exception:
                pass
            value = _point_value(_call(vertex, "GetPoint"))
            if value is not None:
                keys.append(f"{method}:{value}")
    radius = _number(_call(entity, "GetRadius"))
    if radius is not None:
        keys.append(f"radius:{radius:.9f}")
    if len(keys) == 1:
        return None, "unresolved"
    fingerprint = hashlib.sha256(
        "|".join(keys).encode("utf-8", errors="replace")
    ).hexdigest()
    return fingerprint, "geometric_fallback"


class SolidWorksSession:
    """Own the COM initialization and the type-library connection."""

    def __init__(self) -> None:
        self.pythoncom: Any = None
        self.client: Any = None
        self.gencache: Any = None
        self.sw: Any = None
        self.api: Any = None
        self.typed: Callable[[Any, str], Any] | None = None
        self.constants: Any = None
        self.revision: str | None = None
        self.started_by_us = False
        self.com_initialized = False
        self.warnings: list[str] = []
        self._no_callout: Any = None

    def connect(self) -> None:
        if os.name != "nt":
            raise SolidWorksAutoError(
                "La cotation automatique nécessite Windows et SolidWorks 2023 SP5. "
                "Aucun fichier n’a été modifié."
            )
        try:
            import pythoncom
            import win32com.client
            from win32com.client import gencache
        except ImportError as exc:
            raise SolidWorksAutoError(
                "pywin32 est requis. Sur le PC SolidWorks, installez Python 64 bits "
                "puis exécutez : python -m pip install pywin32"
            ) from exc
        self.pythoncom = pythoncom
        self.client = win32com.client
        self.gencache = gencache
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            self.com_initialized = True
        except Exception as exc:
            raise SolidWorksAutoError(f"Initialisation COM impossible : {exc}") from exc
        try:
            try:
                self.sw = pythoncom.GetActiveObject("SldWorks.Application")
            except Exception:
                self.sw = win32com.client.DispatchEx("SldWorks.Application")
                self.started_by_us = True
            try:
                self.sw.Visible = True
            except Exception:
                pass
            # Load the installed 2023 type library (revision 31), rather than
            # guessing AutoDimension enum values from another SolidWorks release.
            module = gencache.EnsureModule(*_SLDWORKS_TLB)
            self.api = module.ISldWorks(_as_idispatch(self.sw, pythoncom))
            self.typed = _typed_factory(module, pythoncom)
            const_module = gencache.EnsureModule(*_SWCONST_TLB)
            self.constants = getattr(const_module, "constants", None)
            if self.constants is None:
                raise SolidWorksAutoError("La bibliothèque swconst 2023 ne fournit pas ses constantes.")
            self.revision = _text(_call(self.api, "RevisionNumber"))
            self._validate_revision()
        except SolidWorksAutoError:
            self.shutdown()
            raise
        except Exception as exc:
            self.shutdown()
            raise SolidWorksAutoError(
                "Impossible de charger l’API SolidWorks 2023. Vérifiez SolidWorks 2023 SP5, "
                f"pywin32 et l’enregistrement COM ({type(exc).__name__}: {exc})."
            ) from exc

    def _validate_revision(self) -> None:
        revision = (self.revision or "").strip()
        normalized = revision.lower()
        if not revision:
            raise SolidWorksAutoError(
                "SolidWorks n’a pas fourni son numéro de version ; impossible de confirmer la cible 2023 SP5."
            )
        parts = normalized.split(".")
        numeric_target = (
            len(parts) >= 3
            and all(part.isdigit() for part in parts[:3])
            and tuple(int(part) for part in parts[:3]) == (31, 5, 0)
        )
        textual_target = normalized.replace(" ", "") in {
            "2023sp5",
            "2023sp5.0",
            "2023sp05",
            "2023sp05.0",
        }
        if not numeric_target and not textual_target:
            raise SolidWorksAutoError(
                f"SolidWorks détecté ({revision}) au lieu de la cible {TARGET_SOLIDWORKS} "
                "(révision API 31.5.0). Aucune modification n’a été faite."
            )

    @property
    def no_callout(self) -> Any:
        if self._no_callout is None:
            from win32com.client import VARIANT

            variant_type = getattr(self.pythoncom, "VT_DISPATCH", 9)
            self._no_callout = VARIANT(variant_type, None)
        return self._no_callout

    def dynamic_dispatch(self, obj: Any) -> Any:
        """Force late binding for COM methods with version-sensitive signatures."""
        from win32com.client import dynamic

        return dynamic.Dispatch(obj)

    def _byref_int(self) -> Any:
        """Create the COM holder required by SolidWorks out-parameters."""
        from win32com.client import VARIANT

        return VARIANT(self.pythoncom.VT_BYREF | self.pythoncom.VT_I4, 0)

    def activate_document(self, document: Any, path: Path) -> Any:
        """Activate the requested document and verify the active document identity.

        ``pythoncom.GetActiveObject`` can return a ``PyIUnknown``.  Such an
        object cannot be late-bound directly; always query ``IDispatch`` or use
        the already generated ``ISldWorks`` wrapper.  In particular, never fall
        back to calling ``ActivateDoc*`` on the raw unknown object.
        """
        document_title = _text(_call(document, "GetTitle"))
        title = document_title or path.name
        # GetTitle() normally includes the sheet name (for example
        # "Drawing - Sheet1"), and is the form used by SolidWorks examples.
        # Keep the filename as a fallback for installations with a different
        # title convention.
        names = [title]
        if path.name not in names:
            names.append(path.name)

        targets: list[Any] = []
        if self.api is not None:
            targets.append(self.api)
        if self.sw is not None and all(self.sw is not target for target in targets):
            try:
                raw_dispatch = _as_idispatch(self.sw, self.pythoncom)
                late_target = self.dynamic_dispatch(raw_dispatch)
                if late_target is not None and all(
                    late_target is not target for target in targets
                ):
                    targets.append(late_target)
            except Exception:
                # The generated wrapper remains usable.  Do not use self.sw as
                # a fallback: it may be only a PyIUnknown.
                pass
        if not targets:
            raise SolidWorksAutoError("L’interface ISldWorks SolidWorks est indisponible.")

        rebuild_option = _document_constant(self, "swRebuildActiveDoc", 2)
        failures: list[str] = []
        identity_failure: str | None = None
        attempts = [
            (method, use_variant)
            for method in ("ActivateDoc3", "ActivateDoc2")
            for use_variant in (True, False)
        ]
        for method, use_variant in attempts:
            for target in targets:
                for name in names:
                    if use_variant:
                        try:
                            errors = self._byref_int()
                        except Exception as exc:
                            failures.append(f"VARIANT ByRef indisponible : {exc}")
                            continue
                    else:
                        # Generated early-bound wrappers commonly expose ByRef
                        # out-parameters as an integer placeholder (0).
                        errors = 0
                    if method == "ActivateDoc3":
                        activated, error = _try_call(
                            target, method, name, False, rebuild_option, errors
                        )
                    else:
                        # ActivateDoc2 is obsolete, but its documented signature
                        # is (Name, Silent, ByRef Errors).
                        activated, error = _try_call(target, method, name, True, errors)
                    if error:
                        failures.append(f"{method}({name!r}) : {error}")
                        continue
                    activated_document = (
                        activated[0]
                        if isinstance(activated, (tuple, list)) and activated
                        else activated
                    )
                    # ActiveDoc is checked independently of the return value.
                    active = _call(target, "ActiveDoc")
                    if active is None and target is not self.api:
                        active = _call(self.api, "ActiveDoc")
                    if active is None:
                        active = activated_document
                    if active is None:
                        identity_failure = (
                            f"SolidWorks n’a retourné aucun document actif pour {path.name}."
                        )
                        continue
                    active_path = _text(_call(active, "GetPathName"))
                    if active_path:
                        if _same_path(Path(active_path), path):
                            return active
                        identity_failure = (
                            f"Le document actif ({active_path}) n’est pas le document attendu ({path})."
                        )
                        continue
                    active_title = _text(_call(active, "GetTitle"))
                    if active_title in {path.name, path.stem, document_title}:
                        return active
                    identity_failure = (
                        f"Impossible de confirmer que {path.name} est le document actif "
                        f"(titre retourné={active_title!r})."
                    )

        detail = "; ".join(failures[-4:])
        if identity_failure:
            raise SolidWorksAutoError(
                identity_failure + (f" Détail des appels : {detail}." if detail else "")
            )
        raise SolidWorksAutoError(
            f"Impossible d’activer {path.name} : {detail or 'aucun appel COM valide'}"
        )

    def ensure_not_open(self, path: Path) -> None:
        existing, error = _try_call(self.api, "GetOpenDocumentByName", str(path))
        if error:
            raise SolidWorksAutoError(
                f"Impossible de vérifier les documents SolidWorks ouverts pour {path.name}: {error}"
            )
        if existing is not None:
            raise SolidWorksAutoError(
                f"Le fichier {path.name} est déjà ouvert dans SolidWorks. Fermez-le avant "
                "de lancer la cotation ; le prototype ne réutilise pas un document dont "
                "les sélections ou modifications sont indeterminées."
            )

    def open_document(self, path: Path, document_type: int) -> Any:
        self.ensure_not_open(path)
        # Keep the proven pywin32 call used by the existing extractor.  Some
        # generated wrappers accept 0 for these two out-parameters, while a
        # VARIANT can be rejected by the early-bound wrapper on 2023 SP5.
        opened, error = _try_call(
            self.api,
            "OpenDoc6",
            str(path),
            document_type,
            _document_constant(self, "swOpenDocOptions_Silent", _SW_OPEN_SILENT_FALLBACK),
            "",
            0,
            0,
        )
        if error:
            raise SolidWorksAutoError(f"SolidWorks n’a pas pu ouvrir {path.name}: {error}")
        document = opened[0] if isinstance(opened, (tuple, list)) and opened else opened
        if document is None:
            raise SolidWorksAutoError(f"SolidWorks a retourné aucun document pour {path.name}.")
        try:
            return self.activate_document(document, path)
        except Exception:
            self.discard_document(document)
            raise

    def close_document(self, document: Any) -> None:
        if document is None or self.api is None:
            return
        title = _text(_call(document, "GetTitle")) or _text(_call(document, "GetPathName"))
        path = _text(_call(document, "GetPathName"))
        if not title:
            return
        _result, error = _try_call(self.api, "CloseDoc", title)
        if error:
            raise SolidWorksAutoError(f"Impossible de fermer le document SolidWorks : {error}")
        if path:
            remaining, remaining_error = _try_call(self.api, "GetOpenDocumentByName", path)
            if remaining_error or remaining is not None:
                raise SolidWorksAutoError(
                    "La fermeture du document SolidWorks n’a pas pu être confirmée."
                )

    def discard_document(self, document: Any) -> list[str]:
        """Best-effort CloseDoc for cleanup; return any cleanup warnings."""
        if document is None or self.api is None:
            return []
        title = _text(_call(document, "GetTitle")) or _text(_call(document, "GetPathName"))
        if not title:
            return ["Le titre du document temporaire est indisponible ; fermeture non confirmée."]
        _result, error = _try_call(self.api, "CloseDoc", title)
        return [] if not error else [f"Fermeture du document temporaire impossible : {error}"]

    def shutdown(self) -> None:
        try:
            application = self.api if self.api is not None else self.sw
            if self.started_by_us and application is not None:
                _call(application, "ExitApp")
        except Exception:
            pass
        if self.com_initialized and self.pythoncom is not None:
            try:
                self.pythoncom.CoUninitialize()
            except Exception:
                pass
            self.com_initialized = False


def _snapshot_drawing(session: SolidWorksSession, model: Any, path: Path) -> dict[str, Any]:
    result = extract_probe(
        model,
        typed=session.typed,
        drawing_name=path.name,
        solidworks_revision=session.revision,
        include_view_lines=False,
        include_dimensions=True,
        compare_visible_edges=False,
        view_edge_visibility_only=False,
        include_model_geometry=False,
        constants=session.constants,
    )
    return {
        "dimensions": result.get("dimensions") or [],
        "features": [],
        "dimxpert_annotations": [],
        "warnings": list(result.get("warnings") or []),
        "extraction": result,
    }


def _dimxpert_part(session: SolidWorksSession, model: Any) -> tuple[Any, list[str]]:
    warnings: list[str] = []
    configuration_manager = _call(model, "ConfigurationManager")
    configuration = _call(configuration_manager, "ActiveConfiguration")
    if configuration is None:
        configuration = _call(configuration_manager, "GetActiveConfiguration")
    configuration_name = _text(_call(configuration, "Name"))
    if not configuration_name:
        configuration_name = "Default"
    extension = _call(model, "Extension")
    manager = _call(extension, "DimXpertManager", configuration_name, True)
    if manager is None:
        manager = _call(extension, "get_DimXpertManager", configuration_name, True)
    if manager is None:
        warnings.append("DimXpertManager indisponible ; vérifiez le module DimXpert/MBD de SolidWorks.")
        return None, warnings
    part = _call(manager, "DimXpertPart")
    if part is None:
        part = _call(manager, "get_DimXpertPart")
    if part is None:
        warnings.append("IDimXpertPart n’a pas pu être obtenu pour la configuration active.")
    return part, warnings


def _read_dimxpert_features(part: Any, warnings: list[str]) -> list[dict[str, Any]]:
    if part is None:
        return []
    raw_features, error = _try_call(part, "GetFeatures")
    if error or raw_features is None:
        warnings.append(f"La liste des features DimXpert n’a pas pu être lue : {error or 'retour vide'}.")
        return []
    result: list[dict[str, Any]] = []
    for feature in _items(raw_features)[:_MAX_ANNOTATIONS]:
        if feature is None:
            continue
        name = _text(_call(feature, "Name")) or _text(_call(feature, "GetName")) or "feature inconnue"
        feature_type = _integer(_call(feature, "Type"))
        if feature_type is None:
            feature_type = _integer(_call(feature, "GetType"))
        applied_count = _integer(_call(feature, "GetAppliedAnnotationCount"))
        applied = _items(_call(feature, "GetAppliedAnnotations"))
        result.append(
            {
                "name": name,
                "type": feature_type,
                "applied_annotation_count": applied_count,
                "applied_annotations": [
                    _text(_call(annotation, "Name")) or _text(_call(annotation, "GetName"))
                    for annotation in applied
                    if annotation is not None
                ],
                "suppressed": _bool_result(_call(feature, "IsSuppressed")),
            }
        )
    return result


def _read_dimxpert_annotations(part: Any, warnings: list[str]) -> list[dict[str, Any]]:
    if part is None:
        return []
    raw_annotations, error = _try_call(part, "GetAnnotations")
    if error or raw_annotations is None:
        warnings.append(f"Les annotations DimXpert n’ont pas pu être lues : {error or 'retour vide'}.")
        return []
    result: list[dict[str, Any]] = []
    for annotation in _items(raw_annotations)[:_MAX_ANNOTATIONS]:
        if annotation is None:
            continue
        name = _text(_call(annotation, "Name")) or _text(_call(annotation, "GetName")) or "annotation inconnue"
        display = _call(annotation, "GetDisplayEntity")
        nominal = _number(_call(annotation, "GetNominalValue"))
        result.append(
            {
                "name": name,
                "type": _integer(_call(annotation, "Type")),
                "display_entity_name": _text(_call(display, "GetName")),
                "nominal_system_value": nominal,
                "suppressed": _bool_result(_call(annotation, "IsSuppressed")),
            }
        )
    return result


def _read_native_dimension(
    session: SolidWorksSession,
    model: Any,
    annotation: Any,
    display: Any,
    dimension: Any,
    index: int,
) -> dict[str, Any]:
    annotation_name = _text(_call(annotation, "GetName"))
    dimension_name = _text(_call(dimension, "FullName"))
    annotation_id = f"modele/{annotation_name or dimension_name or index + 1}"
    raw_value = _call(dimension, "GetSystemValue2", "")
    if raw_value is None:
        raw_value = _call(dimension, "SystemValue")
    value = _number(raw_value)
    if value is None and isinstance(raw_value, (tuple, list)):
        value = next((_number(item) for item in raw_value if _number(item) is not None), None)
    display_type = _integer(_call(display, "GetType"))
    model_type = _integer(_call(dimension, "GetType")) if dimension is not None else None
    text_parts: dict[str, str | None] = {}
    for part, code in (("prefix", 1), ("suffix", 2), ("callout_above", 3), ("callout_below", 4)):
        text_parts[part] = _text(_call(display, "GetText", code))

    raw_types = _call(annotation, "GetAttachedEntityTypes")
    raw_entities, entities_error = _try_call(annotation, "GetAttachedEntities3")
    if entities_error:
        raw_entities, entities_error = _try_call(annotation, "GetAttachedEntities2")
    entity_types = _items(raw_types)
    entities_raw = _items(raw_entities)
    entities: list[dict[str, Any]] = []
    for entity_index, raw_entity in enumerate(entities_raw):
        type_code = _integer(entity_types[entity_index]) if entity_index < len(entity_types) else None
        fingerprint, fingerprint_source = _entity_fingerprint(session, model, raw_entity, type_code)
        entities.append(
            {
                "index": entity_index,
                "type_code": type_code,
                "persistent_reference_available": fingerprint_source == "persistent_reference",
                "fingerprint_source": fingerprint_source,
                "reference_fingerprint_sha256": fingerprint,
            }
        )
    if entities_error:
        attachment_status = "read_error"
    elif raw_entities is None:
        attachment_status = "null_return"
    elif not entities_raw:
        attachment_status = "empty"
    else:
        attachment_status = "entities_returned"
    record: dict[str, Any] = {
        "annotation_id": annotation_id,
        "annotation_name": annotation_name,
        "model_dimension_name": dimension_name,
        "sheet": "",
        "view": "modele",
        "view_context_id": "PART",
        "system_value": value,
        "dimension_type_code": display_type,
        "model_dimension_type_code": model_type,
        "diametric": _bool_result(_call(display, "Diametric")),
        "show_parenthesis": _bool_result(_call(display, "ShowParenthesis")),
        "driven_state": _bool_result(_call(dimension, "DrivenState")) if dimension is not None else None,
        "reference_dimension_evidence": _dimension_reference_evidence(display, dimension),
        "display_text_parts": text_parts,
        "attached_entities": entities,
        "attachment_status": attachment_status,
        "warnings": [],
    }
    if display_type == 1 or model_type == 1:
        record["angular_shorter_side_length"] = None
    if entities_error:
        record["warnings"].append(f"Lecture des entités attachées impossible : {entities_error}")
    elif raw_entities is None:
        record["warnings"].append("GetAttachedEntities3/2 a retourné None ; identité géométrique indéterminée.")
    return record


def _snapshot_part(session: SolidWorksSession, model: Any) -> dict[str, Any]:
    warnings: list[str] = []
    part, part_warnings = _dimxpert_part(session, model)
    warnings.extend(part_warnings)
    dimensions: list[dict[str, Any]] = []
    first, first_error = _try_call(model, "GetFirstAnnotation2")
    if first_error:
        first, first_error = _try_call(model, "GetFirstAnnotation")
    current = first
    # Keep the objects alive as well as their ids; otherwise Python can reuse an
    # id after a COM wrapper is garbage-collected and look like a false cycle.
    visited: dict[int, Any] = {}
    index = 0
    while current is not None and index < _MAX_ANNOTATIONS:
        if id(current) in visited:
            warnings.append("Cycle détecté dans les annotations du modèle ; parcours interrompu.")
            break
        visited[id(current)] = current
        try:
            annotation = session.typed(current, "IAnnotation")
        except Exception as exc:
            warnings.append(f"Annotation du modèle illisible : {type(exc).__name__}: {exc}")
            annotation = None
        if annotation is not None:
            annotation_type = _integer(_call(annotation, "GetType"))
            if annotation_type == 4:  # swDisplayDimension
                raw_display = _call(annotation, "GetSpecificAnnotation")
                try:
                    display = session.typed(raw_display, "IDisplayDimension")
                except Exception:
                    display = raw_display
                raw_dimension = _call(display, "GetDimension2", 0)
                try:
                    dimension = session.typed(raw_dimension, "IDimension") if raw_dimension is not None else None
                except Exception:
                    dimension = raw_dimension
                dimensions.append(
                    _read_native_dimension(session, model, annotation, display, dimension, index)
                )
        next_annotation, next_error = _try_call(annotation, "GetNext3") if annotation is not None else (None, "annotation unavailable")
        if next_error:
            next_annotation, next_error = _try_call(current, "GetNext3")
        if next_error:
            next_annotation, next_error = _try_call(current, "GetNext2")
        if next_error:
            next_annotation, next_error = _try_call(current, "GetNext")
        if next_error:
            warnings.append(f"Parcours des annotations interrompu : {next_error}")
            break
        current = next_annotation
        index += 1
    if index >= _MAX_ANNOTATIONS and current is not None:
        warnings.append("Limite de annotations atteinte ; extraction incomplète.")
    features = _read_dimxpert_features(part, warnings)
    dimxpert_annotations = _read_dimxpert_annotations(part, warnings)
    if dimxpert_annotations and not dimensions:
        warnings.append(
            "Des annotations DimXpert existent mais aucune display dimension native n’a été lue ; "
            "les contrôles de doublons sont incomplets."
        )
    return {
        "dimensions": dimensions,
        "features": features,
        "dimxpert_annotations": dimxpert_annotations,
        "warnings": warnings,
    }


def _snapshot(session: SolidWorksSession, model: Any, path: Path, kind: str) -> dict[str, Any]:
    if kind == "drawing":
        return _snapshot_drawing(session, model, path)
    return _snapshot_part(session, model)


def _drawing_views(session: SolidWorksSession, model: Any) -> list[dict[str, Any]]:
    drawing = session.typed(model, "IDrawingDoc")
    raw_groups, error = _try_call(drawing, "GetViews")
    if error or raw_groups is None:
        raise SolidWorksAutoError(f"Impossible de lire les vues du plan : {error or 'retour vide'}.")
    groups = _items(raw_groups)
    views: list[dict[str, Any]] = []
    for sheet_index, group in enumerate(groups, start=1):
        raw_views = _items(group)
        if not raw_views:
            continue
        try:
            sheet_view = session.typed(raw_views[0], "IView")
            sheet_name = _text(_call(sheet_view, "GetName2")) or f"Feuille {sheet_index}"
        except Exception:
            sheet_name = f"Feuille {sheet_index}"
        # GetViews returns the sheet view first, followed by model views.
        for view_index, raw_view in enumerate(raw_views[1:], start=1):
            try:
                view = session.typed(raw_view, "IView")
                name = _text(_call(view, "GetName2")) or _text(_call(view, "GetName"))
            except Exception as exc:
                raise SolidWorksAutoError(f"Vue illisible sur {sheet_name} : {exc}") from exc
            if not name:
                name = f"Vue {view_index}"
            views.append(
                {
                    "key": f"{sheet_name}/{name}/{sheet_index}/{view_index}",
                    "sheet": sheet_name,
                    "name": name,
                    "view": view,
                }
            )
            if len(views) > _MAX_VIEWS:
                raise SolidWorksAutoError("Trop de vues dans le plan ; opération interrompue.")
    if not views:
        raise SolidWorksAutoError("Aucune vue de modèle exploitable dans ce plan.")
    duplicate_names = {name for name, count in Counter(v["name"] for v in views).items() if count > 1}
    if duplicate_names:
        raise SolidWorksAutoError(
            "Des noms de vues sont dupliqués (" + ", ".join(sorted(duplicate_names)) +
            ") ; la sélection automatique serait ambiguë. Renommez-les dans SolidWorks."
        )
    return views


def _refresh_view_info(
    session: SolidWorksSession, model: Any, view_info: dict[str, Any]
) -> dict[str, Any]:
    """Get a fresh IView handle after a rebuild, when SolidWorks permits it."""
    try:
        for candidate in _drawing_views(session, model):
            if candidate["key"] == view_info["key"]:
                return candidate
    except Exception:
        # The original handle is still a useful fallback for the diagnostic.
        pass
    return view_info


def _dynamic_fallback(session: SolidWorksSession, obj: Any) -> Any | None:
    """Return a different late-bound wrapper when early-bound reads fail."""
    if getattr(session, "pythoncom", None) is None:
        return None
    try:
        raw = _as_idispatch(obj, session.pythoncom)
    except Exception:
        raw = obj
    try:
        dynamic_obj = session.dynamic_dispatch(raw)
    except Exception:
        if raw is obj:
            return None
        try:
            dynamic_obj = session.dynamic_dispatch(obj)
        except Exception:
            return None
    return dynamic_obj if dynamic_obj is not obj else None


def _selection_count(session: SolidWorksSession, model: Any) -> int | None:
    """Return the current selection count when the API exposes it.

    Some pywin32 type-library wrappers expose ``SelectionManager`` only as a
    getter, while late binding exposes it as a property.  Try both forms and
    both count methods; a missing diagnostic must not hide the actual error.
    """
    def read(target: Any) -> int | None:
        manager = None
        for member_name in ("SelectionManager", "get_SelectionManager"):
            candidate, _error = _try_call(target, member_name)
            if candidate is not None:
                manager = candidate
                break
        if manager is None:
            return None
        for method_name, args in (
            ("GetSelectedObjectCount2", (-1,)),
            ("GetSelectedObjectCount", ()),
        ):
            count, error = _try_call(manager, method_name, *args)
            if error:
                continue
            result = _integer(count)
            if result is not None:
                return result
        return None

    result = read(model)
    if result is not None:
        return result
    dynamic_model = _dynamic_fallback(session, model)
    if dynamic_model is not None:
        return read(dynamic_model)
    return None


def _view_dimension_count(session: SolidWorksSession, view_info: dict[str, Any]) -> int | None:
    """Read the target view's display-dimension count through early or late binding."""
    view = view_info.get("view")

    def read(target: Any) -> int | None:
        value, error = _try_call(target, "GetDisplayDimensionCount")
        if error:
            return None
        return _integer(value)

    result = read(view)
    if result is not None:
        return result
    try:
        dynamic_view = session.dynamic_dispatch(view)
        if dynamic_view is not view:
            return read(dynamic_view)
    except Exception:
        pass
    return None


def _drawing_view_name(view: Any) -> str | None:
    """Read a drawing view name through the common COM binding shapes."""
    if view is None:
        return None
    for member_name in ("GetName2", "GetName", "Name"):
        value, error = _try_call(view, member_name)
        if not error:
            name = _text(value)
            if name:
                return name
    return None


def _active_view_info(
    session: SolidWorksSession, model: Any, view_info: dict[str, Any]
) -> dict[str, Any]:
    """Prefer the live active view handle when it matches the requested view."""
    drawing = session.typed(model, "IDrawingDoc")
    active_view, active_error = _try_call(drawing, "ActiveDrawingView")
    if (active_error or active_view is None) and getattr(session, "pythoncom", None) is not None:
        dynamic_drawing = _dynamic_fallback(session, drawing)
        if dynamic_drawing is not None:
            active_view, _active_error = _try_call(
                dynamic_drawing, "ActiveDrawingView"
            )
    if active_view is not None and _drawing_view_name(active_view) == view_info["name"]:
        refreshed = dict(view_info)
        refreshed["view"] = active_view
        return refreshed
    return view_info


def _verify_drawing_view_selection(
    model: Any,
    drawing: Any,
    view_info: dict[str, Any],
    session: SolidWorksSession | None = None,
) -> dict[str, Any]:
    """Return observed view identities and reject a wrong active selection."""
    expected = view_info["name"]
    observed: dict[str, Any] = {
        "active_view": None,
        "selected_view": None,
    }
    active_view, active_error = _try_call(drawing, "ActiveDrawingView")
    if (active_error or active_view is None) and session is not None:
        dynamic_drawing = _dynamic_fallback(session, drawing)
        if dynamic_drawing is not None:
            active_view, active_error = _try_call(
                dynamic_drawing, "ActiveDrawingView"
            )
    if active_error:
        observed["active_view_error"] = active_error
    if not active_error and active_view is not None:
        actual = _drawing_view_name(active_view)
        observed["active_view"] = actual
        if actual is not None and actual != expected:
            raise SolidWorksAutoError(
                f"La vue active est '{actual}' au lieu de '{expected}' après activation ; "
                "AutoDimension ne sera pas appelé."
            )

    manager = _call(model, "SelectionManager")
    if manager is None:
        manager, _manager_error = _try_call(model, "get_SelectionManager")
    dynamic_model = _dynamic_fallback(session, model) if session is not None else None
    if manager is None and dynamic_model is not None:
        manager = _call(dynamic_model, "SelectionManager")
        if manager is None:
            manager, _manager_error = _try_call(
                dynamic_model, "get_SelectionManager"
            )
    if manager is not None:
        selected, selected_error = _try_call(
            manager, "GetSelectedObjectsDrawingView2", 1, -1
        )
        if (selected_error or selected is None) and dynamic_model is not None:
            dynamic_manager = _call(dynamic_model, "SelectionManager")
            if dynamic_manager is not None and dynamic_manager is not manager:
                selected, selected_error = _try_call(
                    dynamic_manager, "GetSelectedObjectsDrawingView2", 1, -1
                )
        # GetSelectedObject6 is the documented general selection fallback.  It
        # also works when the drawing-view-specific convenience method is not
        # exposed by the generated wrapper.
        if selected_error or selected is None:
            selected, selected_error = _try_call(manager, "GetSelectedObject6", 1, -1)
        if isinstance(selected, (tuple, list)) and selected:
            selected = selected[0]
        if selected_error:
            observed["selected_view_error"] = selected_error
        if not selected_error and selected is not None:
            actual = _drawing_view_name(selected)
            observed["selected_view"] = actual
            if actual is not None and actual != expected:
                raise SolidWorksAutoError(
                    f"L’objet sélectionné est '{actual}' au lieu de la vue '{expected}' ; "
                    "AutoDimension ne sera pas appelé."
                )
    return observed


def _select_drawing_view(
    session: SolidWorksSession, model: Any, view_info: dict[str, Any]
) -> dict[str, Any]:
    drawing = session.typed(model, "IDrawingDoc")
    name = view_info["name"]
    sheet = view_info.get("sheet")
    activate_sheet = getattr(drawing, "ActivateSheet", None)
    if callable(activate_sheet) and sheet:
        sheet_activated, sheet_error = _try_call(drawing, "ActivateSheet", sheet)
        if sheet_error or not _bool_result(sheet_activated):
            raise SolidWorksAutoError(
                f"Impossible d’activer la feuille '{sheet}' pour la vue '{name}' : "
                f"{sheet_error or 'retour False/None'}."
            )
    activated, error = _try_call(drawing, "ActivateView", name)
    if error or activated is False or activated is None:
        raise SolidWorksAutoError(f"Impossible d’activer la vue '{name}' : {error or 'retour False/None'}.")
    _call(model, "ClearSelection2", True)
    extension = _call(model, "Extension")

    # The generated early-bound wrappers expect a null interface pointer for
    # Callout, whereas late-bound pywin32 commonly needs
    # VARIANT(VT_DISPATCH, None).  Try the official Nothing/None form first,
    # then the typed null only if the first call failed or refused the view.
    # Both attempts have the same Append=False semantics and are bounded to
    # two calls; no second AutoDimension call is made here.
    base_args = (
        name,
        "DRAWINGVIEW",
        0.0,
        0.0,
        0.0,
        False,
        0,
    )
    callout_values: list[tuple[str, Any]] = [("none", None)]
    try:
        callout_values.append(("vt_dispatch_null", session.no_callout))
    except Exception as exc:
        callout_values.append(("vt_dispatch_null_error", exc))

    selected: Any = None
    error: str | None = None
    selection_calls: list[dict[str, Any]] = []
    for label, callout in callout_values:
        if isinstance(callout, Exception):
            selection_calls.append({"callout": label, "error": str(callout)})
            continue
        args = base_args + (callout, 0)
        selected, error = _try_call(extension, "SelectByID2", *args)
        selection_calls.append(
            {
                "callout": label,
                "returned": _stable_value(selected),
                "error": error,
            }
        )
        if not error and _bool_result(selected) is True:
            break

    if error or _bool_result(selected) is not True:
        detail = "; ".join(
            f"{call['callout']}: {call.get('error') or call.get('returned') or 'refusé'}"
            for call in selection_calls
        )
        raise SolidWorksAutoError(
            f"Impossible de sélectionner la vue '{name}' : {detail or 'sélection refusée'}."
        )
    diagnostics = _verify_drawing_view_selection(
        model, drawing, view_info, session=session
    )
    diagnostics["selection_calls"] = selection_calls
    return diagnostics


def _rebuild(model: Any) -> bool:
    for name, args in (("EditRebuild3", ()), ("ForceRebuild3", (True,)), ("Rebuild", ())):
        result, error = _try_call(model, name, *args)
        if not error and result is not False:
            return True
    return False


def _autodimension_attempt(
    session: SolidWorksSession,
    model: Any,
    target: Any,
    view_info: dict[str, Any],
    mode: str,
    entities_mode: int,
    scheme_value: int,
    horizontal_above: int,
    vertical_right: int,
) -> dict[str, Any]:
    """Run one view operation and measure its observable effect."""
    current_view_info = _refresh_view_info(session, model, view_info)
    name = current_view_info["name"]
    # Activate and select the view before taking the baseline count.  Some
    # SolidWorks builds return a misleading zero for GetDisplayDimensionCount
    # while the sheet, rather than the model view, is active.  Reading the
    # count first can therefore turn an existing 15 dimensions into a false
    # 0 -> 15 delta after AutoDimension.
    selection_diagnostics = _select_drawing_view(session, model, current_view_info)
    selection_count = _selection_count(session, model)
    current_view_info = _refresh_view_info(session, model, current_view_info)
    current_view_info = _active_view_info(session, model, current_view_info)
    dimensions_before = _view_dimension_count(session, current_view_info)
    autodimension_args = (
        entities_mode,
        scheme_value,
        horizontal_above,
        scheme_value,
        vertical_right,
    )
    status, error = _try_call(target, "AutoDimension", *autodimension_args)
    if error:
        raise SolidWorksAutoError(f"AutoDimension a échoué sur '{name}' ({mode}) : {error}")
    status_code = _integer(status)
    if status_code is None:
        raise SolidWorksAutoError(f"Statut AutoDimension illisible sur '{name}' ({mode}).")

    # Some SolidWorks builds have returned 1 while still adding dimensions.
    # Rebuild and measure the target view rather than trusting that status.
    rebuilt = _rebuild(model)
    current_view_info = _refresh_view_info(session, model, current_view_info)
    current_view_info = _active_view_info(session, model, current_view_info)
    dimensions_after = _view_dimension_count(session, current_view_info)
    if not rebuilt:
        raise SolidWorksAutoError(f"Reconstruction SolidWorks impossible après '{name}' ({mode}).")
    dimensions_added = (
        dimensions_after - dimensions_before
        if dimensions_before is not None and dimensions_after is not None
        else None
    )
    return {
        "mode": mode,
        "view_key": current_view_info["key"],
        "sheet": current_view_info.get("sheet"),
        "status_code": status_code,
        "arguments": autodimension_args,
        "selection_count": selection_count,
        "selection_diagnostics": selection_diagnostics,
        "dimensions_before": dimensions_before,
        "dimensions_after": dimensions_after,
        "dimensions_added": dimensions_added,
    }


def _apply_drawing(
    session: SolidWorksSession,
    model: Any,
    scheme: str,
    progress: Callable[[str, int], None],
) -> list[dict[str, Any]]:
    views = _drawing_views(session, model)
    drawing = session.typed(model, "IDrawingDoc")
    scheme_value = _constant(session, _SCHEME_CONSTANTS[scheme])
    # With no explicitly marked entities, All=1 is the unambiguous documented
    # mode.  BasedOnPreselect is unnecessary for this automatic whole-view run.
    entities_mode = _constant(session, "swAutodimEntitiesAll")
    horizontal_above = _constant(session, "swAutodimHorizontalPlacementAbove")
    vertical_right = _constant(session, "swAutodimVerticalPlacementRight")
    success = _constant(session, "swAutodimStatusSuccess")
    autodimension_target = session.dynamic_dispatch(drawing)
    try:
        # SolidWorks exposes some methods as properties through IDispatch.
        autodimension_target._FlagAsMethod("AutoDimension")
    except Exception:
        pass

    def result_report(result: dict[str, Any], status: str, warning: str | None = None) -> dict[str, Any]:
        report = {
            "view": result["view_key"],
            "status": status,
            "status_code": result["status_code"],
            "dimensions_before": result["dimensions_before"],
            "dimensions_after": result["dimensions_after"],
            "dimensions_added": result["dimensions_added"],
        }
        if warning:
            report["warning"] = warning
        report["attempts"] = [
            {
                "mode": result["mode"],
                "arguments": result["arguments"],
                "status_code": result["status_code"],
                "selection_count": result["selection_count"],
                "selection_diagnostics": result["selection_diagnostics"],
                "dimensions_before": result["dimensions_before"],
                "dimensions_after": result["dimensions_after"],
                "dimensions_added": result["dimensions_added"],
            }
        ]
        return report

    def failure(name: str, result: dict[str, Any], reason: str) -> SolidWorksAutoError:
        status_label = "option invalide" if result["status_code"] == 1 else "statut SolidWorks"
        diagnostics = result["selection_diagnostics"]
        selection_calls = diagnostics.get("selection_calls") or []
        call_detail = "; ".join(
            f"{call.get('callout')}: {call.get('error') or call.get('returned') or 'refusé'}"
            for call in selection_calls
        )
        return SolidWorksAutoError(
            f"{reason} sur '{name}' ; All=1: statut {result['status_code']} "
            f"({status_label}), arguments {result['arguments']}, cotes avant/après="
            f"{result['dimensions_before']}/{result['dimensions_after']}, "
            f"sélection={result['selection_count'] if result['selection_count'] is not None else 'indisponible'}, "
            f"vue_active={diagnostics.get('active_view')}, "
            f"objet_sélectionné={diagnostics.get('selected_view')}"
            + (f", appels_sélection={call_detail}" if call_detail else "")
            + " ; l’enregistrement est interrompu."
        )

    reports: list[dict[str, Any]] = []
    for index, view_info in enumerate(views, start=1):
        name = view_info["name"]
        progress(f"Vue {index}/{len(views)} : {name}", 10 + int(65 * index / len(views)))
        try:
            result = _autodimension_attempt(
                session,
                model,
                autodimension_target,
                view_info,
                "All",
                entities_mode,
                scheme_value,
                horizontal_above,
                vertical_right,
            )
            status_code = result["status_code"]
            dimensions_added = result["dimensions_added"]
            dimensions_before = result["dimensions_before"]
            dimensions_after = result["dimensions_after"]
            if dimensions_added is not None and dimensions_added < 0:
                raise failure(name, result, "Le nombre de cotes a diminué")

            warning: str | None = None
            if status_code != success:
                # A nonzero status is not proof of failure, but a positive
                # delta alone is not proof of a valid dimension.  Accept status
                # 1 only when the target view has a measurable positive delta
                # after a rebuild and retain a mandatory manual-review warning.
                # Every other non-zero status remains blocking, as does status
                # 1 without a verified gain.
                if (
                    status_code == 1
                    and dimensions_added is not None
                    and dimensions_added > 0
                ):
                    warning = (
                        f"AutoDimension a retourné le statut 1 sur '{name}' avec "
                        f"{dimensions_added} cote(s) supplémentaire(s) mesurée(s) "
                        f"({dimensions_before}/{dimensions_after}). Le statut est conservé "
                        "dans le rapport ; contrôle manuel obligatoire avant utilisation."
                    )
                else:
                    raise failure(name, result, "AutoDimension a échoué")
            elif dimensions_added == 0:
                if dimensions_before == 0 and dimensions_after == 0:
                    raise failure(
                        name,
                        result,
                        "AutoDimension a retourné le statut 0 sans créer de cote",
                    )
                warning = (
                    f"AutoDimension a retourné le statut 0 sur '{name}' sans gain de cote "
                    "mesuré ; la vue était peut-être déjà cotée. Contrôle manuel obligatoire."
                )
            elif dimensions_added is None:
                warning = (
                    f"AutoDimension a retourné le statut 0 sur '{name}', mais le delta de cotes "
                    "est indisponible ; résultat non vérifié, contrôle manuel obligatoire."
                )
            accepted = result_report(
                result,
                "success_with_warning" if warning else "success",
                warning,
            )
            reports.append(accepted)
        finally:
            _call(model, "ClearSelection2", True)
    return reports


def _dimxpert_options_report(options: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in ("ScopeAllFeature", "FeatureFilters", "PartType", "PatternType", "PolarPatternHoleCount", "ToleranceType"):
        value = _call(options, name)
        result[name] = value if isinstance(value, (str, int, float, bool)) or value is None else repr(value)
    return result


def _apply_part(
    session: SolidWorksSession,
    model: Any,
    progress: Callable[[str, int], None],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    progress("Initialisation du schéma DimXpert…", 15)
    part, warnings = _dimxpert_part(session, model)
    if part is None:
        raise SolidWorksAutoError(
            "DimXpert n’est pas disponible pour cette pièce. Vérifiez le module DimXpert/MBD "
            "de SolidWorks 2023 SP5."
        )
    options, error = _try_call(part, "GetAutoDimSchemeOption")
    if error or options is None:
        raise SolidWorksAutoError(f"GetAutoDimSchemeOption a échoué : {error or 'retour vide'}.")
    try:
        options.ScopeAllFeature = True
    except Exception as exc:
        raise SolidWorksAutoError(f"Impossible d’activer ScopeAllFeature : {exc}") from exc
    try:
        options.FeatureFilters = _SW_DIMXPERT_ALL_FEATURE_FILTERS
    except Exception as exc:
        raise SolidWorksAutoError(f"Impossible d’activer tous les filtres DimXpert : {exc}") from exc
    options_report = _dimxpert_options_report(options)
    options_report["FeatureFilters_source"] = "Documentation API 2023 : all features = 8191"
    progress("Application du schéma DimXpert à tous les features…", 35)
    _call(model, "ClearSelection2", True)
    result, error = _try_call(part, "AutoDimensionScheme", options)
    _call(model, "ClearSelection2", True)
    if error:
        raise SolidWorksAutoError(
            "AutoDimensionScheme a échoué. Pour une pièce avec des datums personnalisés, "
            "le schéma doit être adapté ; aucune copie partielle n’est enregistrée. "
            f"Détail : {error}"
        )
    if _bool_result(result) is not True:
        raise SolidWorksAutoError(
            "DimXpert a refusé ou n’a pas confirmé le schéma automatique. Vérifiez les références, "
            "les datums et les options DimXpert ; aucune copie partielle n’est enregistrée."
        )
    try:
        part.ShowToleranceStatus = True
    except Exception as exc:
        warnings.append(f"ShowToleranceStatus n’a pas pu être activé : {exc}")
    if not _rebuild(model):
        raise SolidWorksAutoError("Reconstruction SolidWorks impossible après AutoDimensionScheme.")
    return warnings, options_report


def _save_document(model: Any) -> list[str]:
    warnings: list[str] = []
    result, error = _try_call(model, "Save")
    if error or result is False:
        result, error = _try_call(model, "Save2", True)
        if error or result is False:
            raise SolidWorksAutoError(f"Échec de sauvegarde SolidWorks : {error or 'retour False'}.")
    save_flag = _call(model, "GetSaveFlag")
    if _bool_result(save_flag) is True:
        raise SolidWorksAutoError("Le document reste marqué modifié après sauvegarde ; enregistrement interrompu.")
    if save_flag is None:
        warnings.append("GetSaveFlag n’a pas pu confirmer l’état de sauvegarde.")
    return warnings


def _write_report(path: Path, report: dict[str, Any]) -> Path:
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return path


def _report_path(destination: Path, suffix: str) -> Path:
    candidate = destination.with_name(f"{destination.stem}_{suffix}.json")
    if not candidate.exists():
        return candidate
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    counter = 2
    while True:
        candidate = destination.with_name(f"{destination.stem}_{suffix}_{stamp}_{counter}.json")
        if not candidate.exists():
            return candidate
        counter += 1


def _public_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    # Keep the run report useful without duplicating the very large raw probe.
    return {
        "dimensions": snapshot.get("dimensions") or [],
        "features": snapshot.get("features") or [],
        "dimxpert_annotations": snapshot.get("dimxpert_annotations") or [],
        "warnings": snapshot.get("warnings") or [],
    }


def run_automatic_dimensioning(
    input_file: str | os.PathLike[str],
    output_file: str | os.PathLike[str] | None = None,
    *,
    scheme: str = "baseline",
    strict_duplicates: bool = True,
    progress: Callable[[str, int], None] | None = None,
    in_place: bool = False,
) -> dict[str, Any]:
    """Run automatic dimensioning on a copy, or directly in place on request.

    Copy mode never opens the input for editing.  In-place mode is an explicit
    opt-in for disposable test documents: it does not create a backup and the
    source may be modified after a successful save.  A duplicate candidate in
    the same view blocks saving when ``strict_duplicates`` is true.
    """
    if scheme not in _SCHEME_CONSTANTS:
        raise ValueError(f"Schéma inconnu : {scheme}")
    notify = progress or (lambda _message, _percent: None)
    source = Path(input_file).expanduser().resolve()
    if not source.is_file():
        raise SolidWorksAutoError(f"Fichier introuvable : {source}")
    suffix = source.suffix.lower()
    if suffix not in (".slddrw", ".sldprt"):
        raise SolidWorksAutoError("Formats acceptés : .SLDDRW (plan) et .SLDPRT (pièce).")
    kind = "drawing" if suffix == ".slddrw" else "part"
    if in_place:
        if output_file is not None:
            raise SolidWorksAutoError(
                "Le mode direct ne prend pas de fichier de sortie : le document source est modifié."
            )
        destination = source
    else:
        destination = Path(output_file).expanduser().resolve() if output_file else _default_output(source)
        if _same_path(source, destination):
            raise SolidWorksAutoError("La sortie doit être une nouvelle copie ; le fichier source ne peut pas être la destination.")
        if destination.exists():
            raise SolidWorksAutoError(f"La sortie existe déjà : {destination}. Choisissez un autre nom.")
        destination.parent.mkdir(parents=True, exist_ok=True)
    source_hash_before = _hash_file(source)
    report: dict[str, Any] = {
        "status": "en_cours",
        "application_version": APP_VERSION,
        "target_solidworks": TARGET_SOLIDWORKS,
        "mode": "in_place" if in_place else "copy",
        "input": str(source),
        "output_candidate": str(destination),
        "document_type": kind,
        "scheme": scheme if kind == "drawing" else "dimxpert_defaults",
        "strict_duplicates": strict_duplicates,
        "certification": "non certifiée — contrôle humain obligatoire",
        "source_sha256_before": source_hash_before,
        "warnings": [],
    }
    if in_place:
        report["warnings"].append(
            "Mode direct activé : aucune copie de secours sera créée et le fichier source peut être modifié."
        )
    session = SolidWorksSession()
    model: Any = None
    copied = False
    saved = False
    report_path: Path | None = None
    try:
        notify("Connexion à SolidWorks 2023…", 5)
        session.connect()
        report["solidworks_revision"] = session.revision
        report["warnings"].extend(session.warnings)
        session.ensure_not_open(source)
        if in_place:
            notify("Ouverture du document source en mode direct…", 8)
        else:
            session.ensure_not_open(destination)
            notify("Copie du fichier source…", 8)
            shutil.copy2(source, destination)
            copied = True
        document_type = _document_constant(
            session,
            "swDocDRAWING" if kind == "drawing" else "swDocPART",
            _SW_DOC_DRAWING_FALLBACK if kind == "drawing" else _SW_DOC_PART_FALLBACK,
        )
        opened_model = session.open_document(destination, document_type)
        try:
            model = session.typed(opened_model, "IModelDoc2")
        except Exception as exc:
            session.discard_document(opened_model)
            raise SolidWorksAutoError(f"Interface IModelDoc2 indisponible après ouverture : {exc}") from exc
        notify("Lecture de l’état initial…", 10)
        before = _snapshot(session, model, destination, kind)
        report["warnings"].extend(before.get("warnings") or [])
        if kind == "drawing":
            view_reports = _apply_drawing(session, model, scheme, notify)
            report["method"] = "IDrawingDoc.AutoDimension"
            report["views"] = view_reports
            report["warnings"].extend(
                view_report["warning"]
                for view_report in view_reports
                if view_report.get("warning")
            )
            report["datums"] = "défaut SolidWorks : entités les plus à gauche et en bas ; aucune face choisie"
        else:
            part_warnings, options_report = _apply_part(session, model, notify)
            report["method"] = "IDimXpertPart.AutoDimensionScheme"
            report["dimxpert_options"] = options_report
            report["warnings"].extend(part_warnings)
        notify("Contrôle indépendant des cotes…", 80)
        after = _snapshot(session, model, destination, kind)
        report["warnings"].extend(after.get("warnings") or [])
        before_public = _public_snapshot(before)
        after_public = _public_snapshot(after)
        quality = summarize_quality(after_public["dimensions"], features=after_public["features"])
        report["dimensions_before"] = len(before_public["dimensions"])
        report["dimensions_after"] = len(after_public["dimensions"])
        report["features_before"] = len(before_public["features"])
        report["features_after"] = len(after_public["features"])
        report["dimensions"] = after_public["dimensions"]
        report["features"] = after_public["features"]
        report["dimxpert_annotations"] = after_public["dimxpert_annotations"]
        report["quality"] = quality
        report["quality_before"] = summarize_quality(
            before_public["dimensions"], features=before_public["features"]
        )
        if strict_duplicates and quality["blocking_findings"]:
            report["status"] = "bloque_doublons"
            report["output"] = None
            report["message"] = (
                f"Enregistrement bloqué : {len(quality['blocking_findings'])} candidat(s) de doublon "
                "dans la même vue. "
                + (
                    "Le document source n’a pas été enregistré."
                    if in_place
                    else "Le fichier source est intact."
                )
            )
            report["warnings"].extend(session.discard_document(model))
            model = None
            report["source_sha256_after"] = _hash_file(source)
            report["source_unchanged"] = source_hash_before == report["source_sha256_after"]
            if not report["source_unchanged"]:
                raise SolidWorksAutoError("L’empreinte du fichier source a changé pendant le contrôle.")
            if not in_place and destination.exists():
                destination.unlink()
            report_path = _report_path(destination, "rapport_refuse")
            report["report"] = str(report_path)
            _write_report(report_path, report)
            notify(report["message"], 90)
            return report
        notify(
            "Enregistrement du document source…" if in_place else "Enregistrement de la copie cotée…",
            90,
        )
        report["warnings"].extend(_save_document(model))
        saved = True
        session.close_document(model)
        model = None
        if not destination.is_file() or destination.stat().st_size == 0:
            raise SolidWorksAutoError(
                "Le document source est absent ou vide après enregistrement."
                if in_place
                else "La copie cotée est absente ou vide après enregistrement."
            )
        source_hash_after = _hash_file(source)
        report["source_sha256_after"] = source_hash_after
        report["source_unchanged"] = source_hash_before == source_hash_after
        if not in_place and not report["source_unchanged"]:
            raise SolidWorksAutoError("L’empreinte du fichier source a changé ; opération annulée.")
        report["output"] = str(destination)
        report["output_sha256"] = _hash_file(destination)
        report["status"] = "document_modifie_a_verifier" if in_place else "copie_creee_a_verifier"
        report["message"] = (
            "Document source modifié directement. Aucune copie de secours n’a été créée ; "
            "le rapport signale les points à vérifier."
            if in_place
            else "Copie cotée créée. Le rapport signale les points à vérifier ; "
            "la cotation automatique ne certifie pas l’intention de fabrication."
        )
        report_path = _report_path(destination, "rapport")
        report["report"] = str(report_path)
        _write_report(report_path, report)
        notify(report["message"], 100)
        return report
    except Exception as exc:
        if model is not None:
            report["warnings"].extend(session.discard_document(model))
            model = None
        if copied and not saved and not in_place and destination.exists():
            try:
                destination.unlink()
            except OSError as cleanup_error:
                report["warnings"].append(f"Suppression de la copie temporaire impossible : {cleanup_error}")
        try:
            report["source_sha256_after"] = _hash_file(source)
            report["source_unchanged"] = source_hash_before == report["source_sha256_after"]
            if in_place and not report["source_unchanged"]:
                report["warnings"].append(
                    "Le fichier source a été modifié malgré l’erreur ; aucune copie de secours n’a été créée."
                )
        except Exception as hash_error:
            report["warnings"].append(f"Empreinte source finale indisponible : {hash_error}")
        report["status"] = "erreur"
        if in_place:
            source_may_have_been_saved = saved or report.get("source_unchanged") is False
            report["output"] = (
                str(destination)
                if source_may_have_been_saved and destination.exists()
                else None
            )
        else:
            report["output"] = str(destination) if saved and destination.exists() else None
        report["message"] = str(exc)
        if report_path is None:
            report_path = _report_path(destination, "erreur")
            report["report"] = str(report_path)
            try:
                _write_report(report_path, report)
            except Exception:
                pass
        if isinstance(exc, SolidWorksAutoError):
            exc.report = report
            raise
        error = SolidWorksAutoError(str(exc), report)
        raise error from exc
    finally:
        if model is not None:
            session.discard_document(model)
        session.shutdown()
