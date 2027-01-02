"""Read-only native SOLIDWORKS drawing extractor (Windows + SOLIDWORKS 2023).

The extractor records drawing/model/configuration identity, annotations,
dimensions, attached entities, and getter-level provenance. Direct annotation
links to an owning feature are emitted only when the API returns an attached
face and ``IFace2.GetFeature`` resolves it; this does not claim that the owner
feature is the functional feature intended by the designer. Unsupported or
ambiguous relationships remain unresolved. The legacy module name is retained
for API compatibility; ``solidworks_extractor.py`` is the supported entrypoint.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import ntpath
import os
import re
import statistics
import struct
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# SOLIDWORKS 2023 exposes type-library revision 31.0. This is the COM type
# library version, not the service-pack number (2023 SP5.0 is the target).
EXTRACTOR_VERSION = "1.0.0"
# Compatibility alias for callers that imported the former probe constant.
PROBE_VERSION = EXTRACTOR_VERSION
_SLDWORKS_TLB = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_SWCONST_TLB = ("{4687F359-55D0-4CD3-B6CF-2EB42C11F989}", 0, 31, 0)
_DOC_DRAWING = 3
_DOCUMENT_LENGTH_UNITS = {
    0: {"name": "swMM", "symbol": "mm"},
    1: {"name": "swCM", "symbol": "cm"},
    2: {"name": "swMETER", "symbol": "m"},
    3: {"name": "swINCHES", "symbol": "in"},
    4: {"name": "swFEET", "symbol": "ft"},
    5: {"name": "swFEETINCHES", "symbol": "ft-in"},
    6: {"name": "swANGSTROM", "symbol": "Å"},
    7: {"name": "swNANOMETER", "symbol": "nm"},
    8: {"name": "swMICRON", "symbol": "µm"},
    9: {"name": "swMIL", "symbol": "mil"},
    10: {"name": "swUIN", "symbol": "µin"},
}
_OPEN_SILENT_READONLY = 1 | 2
_SW_SEL_NOTHING = 0
_SW_SEL_EDGES = 1
_SW_SEL_FACES = 2
_SW_SEL_VERTICES = 3
_SW_SEL_SKETCH_SEGS = 10
_SW_SEL_EXT_SKETCH_SEGS = 24
_SW_SEL_CTHREADS = 39
_SW_SEL_SILHOUETTES = 46
_SW_SEL_CENTERLINES = 103
# Names and candidate interfaces follow swSelectType_e and the documented
# selection return types. The type code is still positional evidence from
# IAnnotation.GetAttachedEntityTypes; it is not itself a feature identity.
_ATTACHED_ENTITY_TYPE_METADATA: dict[int, dict[str, Any]] = {
    _SW_SEL_NOTHING: {"name": "nothing", "selection_enum_name": "swSelNOTHING", "interfaces": []},
    _SW_SEL_EDGES: {"name": "edge", "selection_enum_name": "swSelEDGES", "interfaces": ["IEdge"]},
    _SW_SEL_FACES: {"name": "face", "selection_enum_name": "swSelFACES", "interfaces": ["IFace2"]},
    _SW_SEL_VERTICES: {"name": "vertex", "selection_enum_name": "swSelVERTICES", "interfaces": ["IVertex"]},
    _SW_SEL_SKETCH_SEGS: {
        "name": "sketch_segment",
        "selection_enum_name": "swSelSKETCHSEGS",
        "interfaces": ["ISketchSegment"],
    },
    _SW_SEL_EXT_SKETCH_SEGS: {
        "name": "external_sketch_segment",
        "selection_enum_name": "swSelEXTSKETCHSEGS",
        "interfaces": ["ISketchSegment"],
    },
    _SW_SEL_CTHREADS: {
        "name": "cosmetic_thread",
        "selection_enum_name": "swSelCTHREADS",
        "interfaces": ["ICThread", "IFeature"],
    },
    _SW_SEL_SILHOUETTES: {
        "name": "silhouette_edge",
        "selection_enum_name": "swSelSILHOUETTES",
        "interfaces": ["ISilhouetteEdge"],
    },
    _SW_SEL_CENTERLINES: {
        "name": "centerline",
        "selection_enum_name": "swSelCENTERLINES",
        "interfaces": ["ICenterLine"],
    },
}
_SW_OBJECT_NOT_SAME = 0
_SW_OBJECT_SAME = 1
_SW_OBJECT_UNSUPPORTED = 2
# IDisplayDimension.GetText does not accept swDimensionTextAll; that enum member
# is valid for SetText only. Preserve the four readable fragments without
# reconstructing a complete display string.
_TEXT_PARTS = {
    "text": 0,  # §315 : valeur formatée complète (« 0,62×45° » des chanfreins)
    "prefix": 1,
    "suffix": 2,
    "callout_above": 3,
    "callout_below": 4,
}
_SPECIFIC_ANNOTATION_INTERFACES = {
    4: "IDisplayDimension",
    5: "IGtol",
    7: "ISFSymbol",
}
_DIMENSION_SPECIFIC_TEXT_PARTS = (
    (1, "swDimensionTextPrefix"),
    (2, "swDimensionTextSuffix"),
    (3, "swDimensionTextCalloutAbove"),
    (4, "swDimensionTextCalloutBelow"),
    (5, "swDimensionTextPrefixDefinition"),
    (6, "swDimensionTextSuffixDefinition"),
    (7, "swDimensionTextCalloutAboveDefinition"),
    (8, "swDimensionTextCalloutBelowDefinition"),
)
_GTOL_SPECIFIC_TEXT_PARTS = (
    (1, "swGTolTextPrefix"),
    (2, "swGTolTextSuffix"),
    (3, "swGTolTextCalloutAbove"),
    (4, "swGTolTextCalloutBelow"),
)
_SURFACE_FINISH_SPECIFIC_TEXT_PARTS = (
    (1, "swSFSymbolMaterialRemovalAllowance"),
    (2, "swSFSymbolProductionMethod"),
    (3, "swSFSymbolSamplingLength"),
    (4, "swSFSymbolOtherRoughnessValue"),
    (5, "swSFSymbolMaximumRoughness"),
    (6, "swSFSymbolMinimumRoughness"),
    (7, "swSFSymbolRoughnessSpacing"),
    (8, "swSFSymbolRoughnessValue1"),
    (9, "swSFSymbolRoughnessValue2"),
    (10, "swSFSymbolRoughnessValue3"),
)
_MAX_SPECIFIC_ANNOTATION_TEXT_ITEMS = 10_000
_MAX_SPECIFIC_ANNOTATION_FRAMES = 64
# These patterns only identify literal evidence already returned by SolidWorks;
# they do not parse nominal values, tolerance limits, or feature identities.
_THREAD_CALLOUT_PATTERN = re.compile(r"(?<![A-Z0-9])M\s*\d+(?:[.,]\d+)?", re.IGNORECASE)
_H7_CALLOUT_PATTERN = re.compile(r"(?<![A-Z0-9])H\s*7(?![A-Z0-9])", re.IGNORECASE)
_FIT_CALLOUT_PATTERN = re.compile(r"(?<![A-Z0-9])FIT(?![A-Z0-9])", re.IGNORECASE)
_DEPTH_CALLOUT_PATTERN = re.compile(r"<HOLE-DEPTH>|\b(?:DEPTH|PROFONDEUR)\b", re.IGNORECASE)
_MULTIPLICITY_CALLOUT_PATTERN = re.compile(
    r"(?<![A-Z0-9])(?:"
    r"\d+\s*(?:x|×)(?=\s|$|<MOD-DIAM>|<HOLE-|[Ø∅]|\d|M)|"
    r"(?:x|×)\s*\d+(?![A-Z0-9])"
    r")",
    re.IGNORECASE,
)
_HOLE_MARKUP_PATTERN = re.compile(r"<(?:HOLE-[A-Z0-9-]+|MOD-DIAM)>", re.IGNORECASE)
_CALLOUT_TEXT_METHODS = (
    "GetCalloutString",
    "GetHoleCalloutString",
    "GetText",
)
_CALLOUT_TEXT_PROPERTIES = ("CalloutString", "HoleCalloutString")
# swTolType_e includes the alias code 7 for both FIT and METRIC; retain every
# matching generated constant rather than choosing one by declaration order.
# https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swTolType_e.html?format=P&value=
_TOLERANCE_TYPE_CONSTANT_NAMES = (
    "swTolNONE",
    "swTolBASIC",
    "swTolBILAT",
    "swTolLIMIT",
    "swTolSYMMETRIC",
    "swTolMIN",
    "swTolMAX",
    "swTolFIT",
    "swTolMETRIC",
    "swTolFITWITHTOL",
    "swTolFITTOLONLY",
    "swTolBLOCK",
    "swTolGeneral",
)
_MAX_DISPLAY_DIMENSIONS_PER_VIEW = 10_000
_MAX_NOTES_PER_VIEW = 5_000
_MAX_ANNOTATIONS_PER_VIEW = 10_000
_MAX_VIEW_POLYLINES_PER_VIEW = 50_000
_MAX_VIEW_SKETCH_ENTITIES_PER_VIEW = 50_000
_MAX_VIEW_COMPONENTS_PER_VIEW = 10_000
_MAX_VISIBLE_EDGES_PER_VIEW = 50_000
_MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW = 250_000
_MAX_SILHOUETTE_FACE_BOUNDARY_EDGES = 256
_MAX_VIEW_TRANSFORM_CALIBRATION_EDGES_PER_VIEW = 64
_SILHOUETTE_CURVE_MATCH_SAMPLE_COUNT = 9
_MAX_SILHOUETTE_BODY_EDGE_SCAN = 5_000
_MAX_SILHOUETTE_BODY_EDGE_CANDIDATE_DETAILS = 20
_MAX_SILHOUETTE_BODY_EDGE_NEAR_MISSES = 3
_TRANSFORM_POINT_APPLICATION_METHOD = (
    "IMathTransform.ArrayData direct affine application; IMathPoint.MultiplyTransform fallback if unavailable or unusable"
)
_SILHOUETTE_CURVE_MATCH_TOLERANCE_M = 1e-6
_MAX_VIEW_CENTER_ANNOTATIONS = 50_000
_MAX_DISPLAYDATA_LINES_PER_ANNOTATION = 10_000
_SW_VIEW_ENTITY_EDGE = 1
_SW_DISPLAY_MODE_HLV = 1
_SW_LINE_STYLE_NAMES = {
    0: "swLineCONTINUOUS",
    1: "swLineHIDDEN",
    2: "swLinePHANTOM",
    3: "swLineCHAIN",
    4: "swLineCENTER",
    5: "swLineSTITCH",
    6: "swLineCHAINTHICK",
    7: "swLineDEFAULT",
}
_SW_LINE_STYLE_CONSTANT_NAMES = {
    code: name for code, name in _SW_LINE_STYLE_NAMES.items()
}
_SW_LINE_WEIGHT_NAMES = {
    -1: "swLW_NONE",
    0: "swLW_THIN",
    1: "swLW_NORMAL",
    2: "swLW_THICK",
    3: "swLW_THICK2",
    4: "swLW_THICK3",
    5: "swLW_THICK4",
    6: "swLW_THICK5",
    7: "swLW_THICK6",
    8: "swLW_NUMBER",
    9: "swLW_LAYER",
    10: "swLW_CUSTOM",
}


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


def _try_attribute(obj: Any, name: str) -> tuple[Any, str | None]:
    """Read a COM property while preserving getter failures for the report."""
    try:
        return getattr(obj, name), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"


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


def _file_identity(path: str | os.PathLike[str] | None) -> dict[str, Any]:
    """Return content and path fingerprints without exposing an absolute path."""
    if path is None or not str(path).strip():
        return {
            "status": "path_unavailable",
            "file_name": None,
            "file_size_bytes": None,
            "sha256": None,
            "path_scope_sha256": None,
        }
    raw_path = str(path)
    normalized_path = ntpath.normcase(ntpath.normpath(raw_path))
    identity: dict[str, Any] = {
        "status": "not_read",
        "file_name": ntpath.basename(raw_path),
        "file_size_bytes": None,
        "sha256": None,
        "path_scope_sha256": hashlib.sha256(
            normalized_path.encode("utf-8", errors="replace")
        ).hexdigest(),
    }
    try:
        source = Path(path)
        if not source.is_file():
            identity["status"] = "file_unavailable"
            return identity
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        identity.update({"status": "hashed", "file_size_bytes": size, "sha256": digest.hexdigest()})
    except OSError as exc:
        identity["status"] = "read_error"
        identity["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
    return identity


def _document_save_state(document: Any) -> dict[str, Any]:
    """Read the document dirty flag when available; never clear or change it."""
    value, error = _try_method(document, "GetSaveFlag")
    if error:
        status = "method_unavailable" if _api_member_missing(error) else "error"
        result: dict[str, Any] = {"method": "IModelDoc2.GetSaveFlag", "status": status, "value": None}
        if status == "error":
            result["error"] = error
        return result
    if isinstance(value, bool):
        return {
            "method": "IModelDoc2.GetSaveFlag",
            "status": "returned",
            "value": value,
            "meaning": "true indicates the document reports unsaved changes",
        }
    return {
        "method": "IModelDoc2.GetSaveFlag",
        "status": "invalid_return",
        "value": None,
        "raw_value": _text(value),
    }


def _entity_type_name(type_code: int | None) -> str:
    metadata = _ATTACHED_ENTITY_TYPE_METADATA.get(type_code) if type_code is not None else None
    return metadata["name"] if metadata is not None else "other_or_unknown"


def _entity_selection_enum_name(type_code: int | None) -> str | None:
    metadata = _ATTACHED_ENTITY_TYPE_METADATA.get(type_code) if type_code is not None else None
    name = metadata.get("selection_enum_name") if metadata is not None else None
    return name if isinstance(name, str) else None


def _entity_documented_interfaces(type_code: int | None) -> list[str]:
    metadata = _ATTACHED_ENTITY_TYPE_METADATA.get(type_code) if type_code is not None else None
    return list(metadata["interfaces"]) if metadata is not None else []


def _dispatch_type_info_evidence(obj: Any) -> dict[str, Any]:
    """Read IDispatch type-info metadata without invoking entity-specific methods."""
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "type_info_count": None,
        "name": None,
    }
    ole_object = _safe_attribute(obj, "_oleobj_")
    if ole_object is None:
        evidence["status"] = "dispatch_unavailable"
        evidence["error"] = "L'objet typé n'expose pas _oleobj_."
        return evidence

    count, count_error = _try_method(ole_object, "GetTypeInfoCount")
    if count_error:
        evidence["status"] = "count_error"
        evidence["error"] = count_error
        return evidence
    count = _integer_code(count)
    evidence["type_info_count"] = count
    if count is None:
        evidence["status"] = "invalid_count"
        evidence["error"] = "GetTypeInfoCount n'a pas retourné un entier."
        return evidence
    if count <= 0:
        evidence["status"] = "no_type_info"
        return evidence

    # PyIDispatch.GetTypeInfo defaults to the user locale and type-info index 0.
    type_info, type_info_error = _try_method(ole_object, "GetTypeInfo")
    if type_info_error or type_info is None:
        evidence["status"] = "type_info_error"
        evidence["error"] = type_info_error or "GetTypeInfo a retourné None."
        return evidence
    documentation, documentation_error = _try_method(type_info, "GetDocumentation", -1)
    if documentation_error or documentation is None:
        evidence["status"] = "documentation_error"
        evidence["error"] = documentation_error or "GetDocumentation a retourné None."
        return evidence

    if isinstance(documentation, (tuple, list)) and documentation:
        name = _text(documentation[0])
    else:
        name = _text(documentation)
    if name is None:
        evidence["status"] = "name_unavailable"
        return evidence
    evidence["status"] = "read"
    evidence["name"] = name[:120]
    return evidence


def _silhouette_view_evidence(source_entity: Any, source_view: Any, typed: Callable[[Any, str], Any]) -> dict[str, Any]:
    """Read ISilhouetteEdge.GetView and compare its view name with the source view."""
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "view_name": None,
        "view_name_matches_source": None,
    }
    try:
        silhouette_edge = typed(source_entity, "ISilhouetteEdge")
    except Exception as exc:
        evidence["status"] = "interface_error"
        evidence["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence

    raw_owner_view, owner_view_error = _try_method(silhouette_edge, "GetView")
    if owner_view_error:
        evidence["status"] = "get_view_error"
        evidence["error"] = owner_view_error
        return evidence
    if raw_owner_view is None:
        evidence["status"] = "get_view_none"
        return evidence

    try:
        owner_view = typed(raw_owner_view, "IView")
    except Exception as exc:
        evidence["status"] = "view_interface_error"
        evidence["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence

    raw_owner_name, name_error = _try_method(owner_view, "GetName2")
    if name_error:
        evidence["status"] = "view_name_error"
        evidence["error"] = name_error
        return evidence
    owner_name = _text(raw_owner_name)
    source_name = _text(_safe_method(source_view, "GetName2"))
    evidence["view_name"] = owner_name
    if owner_name is None or source_name is None:
        evidence["status"] = "view_name_unavailable"
        return evidence
    evidence["view_name_matches_source"] = owner_name == source_name
    evidence["status"] = "view_name_matches_source" if owner_name == source_name else "view_name_differs_from_source"
    return evidence


def _point_coordinates(value: Any, typed: Callable[[Any, str], Any]) -> tuple[tuple[float, float, float] | None, str | None]:
    """Read XYZ from an IMathPoint or an already numeric three-item array."""
    if value is None:
        return None, "point is None"
    if isinstance(value, (tuple, list)):
        raw_coordinates = value
    else:
        try:
            point = typed(value, "IMathPoint")
        except Exception as exc:
            return None, f"{type(exc).__name__}: {str(exc)[:180]}"
        raw_coordinates, error = _try_attribute(point, "ArrayData")
        if error:
            return None, error
        if raw_coordinates is None:
            return None, "IMathPoint.ArrayData returned None"
        if callable(raw_coordinates):
            try:
                raw_coordinates = raw_coordinates()
            except Exception as exc:
                return None, f"{type(exc).__name__}: {str(exc)[:180]}"

    values = [_finite_float(item) for item in _items(raw_coordinates)]
    if len(values) < 3 or any(item is None for item in values[:3]):
        return None, "XYZ point does not contain three finite coordinates"
    return (float(values[0]), float(values[1]), float(values[2])), None


def _curve_closest_point(curve: Any, point: tuple[float, float, float]) -> tuple[tuple[float, float, float] | None, float | None, str | None]:
    """Return (nearest XYZ, curve parameter, error) for one ICurve point query."""
    raw_result, error = _try_method(curve, "GetClosestPointOn", *point)
    if error:
        return None, None, error
    values = [_finite_float(item) for item in _items(raw_result)]
    if len(values) < 4 or any(item is None for item in values[:4]):
        return None, None, "GetClosestPointOn returned fewer than four finite values"
    return (
        (float(values[0]), float(values[1]), float(values[2])),
        float(values[3]),
        None,
    )


def _curve_end_parameter_interval(curve: Any) -> tuple[tuple[float, float] | None, str | None]:
    """Read the curve parameter interval from ICurve.GetEndParams."""
    raw_result, error = _try_method(curve, "GetEndParams")
    if error:
        return None, error
    values = _items(raw_result)
    if len(values) >= 5:
        succeeded = bool(values[0])
        start_value, end_value, is_closed, is_periodic = values[1:5]
    elif len(values) >= 4:
        succeeded = True
        start_value, end_value, is_closed, is_periodic = values[:4]
    else:
        return None, "GetEndParams returned an unexpected result"
    if not succeeded:
        return None, "GetEndParams returned False"
    start = _finite_float(start_value)
    end = _finite_float(end_value)
    if start is None or end is None or not (bool(is_closed) or bool(is_periodic)):
        return None, "GetEndParams did not provide a finite closed/periodic interval"
    low, high = sorted((start, end))
    if high - low <= 1e-12:
        return None, "GetEndParams returned a degenerate interval"
    return (low, high), None


def _silhouette_curve_parameter_interval(
    curve: Any,
    start_point: tuple[float, float, float],
    end_point: tuple[float, float, float],
) -> tuple[tuple[float, float] | None, str | None]:
    """Get a finite parameter interval from silhouette endpoints, falling back for loops."""
    start_on_curve, start_parameter, start_error = _curve_closest_point(curve, start_point)
    if start_error or start_on_curve is None or start_parameter is None:
        return None, start_error or "Could not locate silhouette start point on its curve"
    end_on_curve, end_parameter, end_error = _curve_closest_point(curve, end_point)
    if end_error or end_on_curve is None or end_parameter is None:
        return None, end_error or "Could not locate silhouette end point on its curve"

    start_deviation = math.sqrt(sum((a - b) ** 2 for a, b in zip(start_point, start_on_curve)))
    end_deviation = math.sqrt(sum((a - b) ** 2 for a, b in zip(end_point, end_on_curve)))
    if max(start_deviation, end_deviation) > _SILHOUETTE_CURVE_MATCH_TOLERANCE_M:
        return None, "Silhouette endpoints do not lie on the returned ICurve within tolerance"

    parameter_width = abs(end_parameter - start_parameter)
    if parameter_width <= 1e-12:
        return _curve_end_parameter_interval(curve)
    low, high = sorted((start_parameter, end_parameter))
    return (low, high), None


def _edge_curve_parameter_interval(
    edge: Any,
    typed: Callable[[Any, str], Any],
) -> tuple[tuple[float, float] | None, str | None]:
    """Read a model edge's trimmed U range through IEdge.GetCurveParams3."""
    raw_parameters, error = _try_method(edge, "GetCurveParams3")
    if error:
        return None, error
    if raw_parameters is None:
        return None, "GetCurveParams3 returned None"
    try:
        parameters = typed(raw_parameters, "ICurveParamData")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"
    raw_start, start_error = _try_attribute(parameters, "UMinValue")
    raw_end, end_error = _try_attribute(parameters, "UMaxValue")
    if start_error or end_error:
        return None, start_error or end_error
    start = _finite_float(raw_start)
    end = _finite_float(raw_end)
    if start is None or end is None:
        return None, "ICurveParamData did not provide finite UMinValue/UMaxValue"
    low, high = sorted((start, end))
    if high - low <= 1e-12:
        return None, "ICurveParamData returned a degenerate edge interval"
    return (low, high), None


def _evaluate_curve_sample(
    curve: Any,
    parameter: float,
) -> tuple[tuple[float, float, float] | None, str | None]:
    """Evaluate ICurve at U and validate the packed status code from Evaluate2."""
    raw_result, error = _try_method(curve, "Evaluate2", parameter, 0)
    if error:
        return None, error
    values = [_finite_float(item) for item in _items(raw_result)]
    if len(values) < 4 or any(item is None for item in values[:4]):
        return None, "Evaluate2 returned an unexpected result"
    try:
        packed = struct.pack("<d", float(values[3]))
        status_code = struct.unpack("<i", packed[:4])[0]
    except (OverflowError, struct.error, TypeError, ValueError) as exc:
        return None, f"Could not decode Evaluate2 status: {type(exc).__name__}: {str(exc)[:180]}"
    if status_code != 1:
        return None, f"Evaluate2 status code {status_code}"
    return (float(values[0]), float(values[1]), float(values[2])), None


def _sample_curve_interval(
    curve: Any,
    interval: tuple[float, float],
) -> tuple[list[tuple[float, float, float]] | None, str | None]:
    """Sample a finite curve interval at fixed normalized parameters."""
    low, high = interval
    points: list[tuple[float, float, float]] = []
    for sample_index in range(_SILHOUETTE_CURVE_MATCH_SAMPLE_COUNT):
        fraction = sample_index / (_SILHOUETTE_CURVE_MATCH_SAMPLE_COUNT - 1)
        parameter = low + (high - low) * fraction
        point, error = _evaluate_curve_sample(curve, parameter)
        if error or point is None:
            return None, error or "Curve sample unavailable"
        points.append(point)
    return points, None


def _face_point_proximity_evidence(
    model_face: Any,
    points: list[tuple[float, float, float]],
) -> dict[str, Any]:
    """Measure sample-to-face distance using IFace2.GetClosestPointOn, without classifying."""
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "method": "IFace2.GetClosestPointOn",
        "sample_count": len(points),
        "compared_sample_count": 0,
        "coordinate_units": "meters",
        "distance_summary_m": None,
        "distance_summary_mm": None,
        "details": [],
        "accepted": False,
        "classification_effect": "none",
    }
    if not points:
        evidence["status"] = "empty_samples"
        return evidence

    distances: list[float] = []
    errors: list[dict[str, Any]] = []
    for sample_index, point in enumerate(points):
        raw_result, query_error = _try_method(model_face, "GetClosestPointOn", *point)
        if query_error or raw_result is None:
            errors.append(
                {
                    "sample_index": sample_index,
                    "error": query_error or "IFace2.GetClosestPointOn returned None",
                }
            )
            continue
        values = [_finite_float(value) for value in _items(raw_result)]
        if len(values) < 5 or any(value is None for value in values[:5]):
            errors.append(
                {
                    "sample_index": sample_index,
                    "error": "IFace2.GetClosestPointOn did not return five finite XYZUV values",
                    "returned_value_count": len(values),
                }
            )
            continue
        closest_point = (float(values[0]), float(values[1]), float(values[2]))
        distance = math.dist(point, closest_point)
        if not math.isfinite(distance):
            errors.append({"sample_index": sample_index, "error": "Face distance was non-finite"})
            continue
        distances.append(distance)
        evidence["details"].append(
            {
                "sample_index": sample_index,
                "sample_point_m": [round(value, 12) for value in point],
                "closest_face_point_m": [round(value, 12) for value in closest_point],
                "face_uv": [round(float(values[3]), 12), round(float(values[4]), 12)],
                "distance_m": round(distance, 12),
            }
        )

    evidence["compared_sample_count"] = len(distances)
    if distances:
        summary_m = {
            "minimum": round(min(distances), 12),
            "median": round(statistics.median(distances), 12),
            "maximum": round(max(distances), 12),
        }
        evidence["distance_summary_m"] = summary_m
        evidence["distance_summary_mm"] = {
            key: round(value * 1000, 9) for key, value in summary_m.items()
        }
    if errors:
        evidence["errors"] = errors
    if len(distances) == len(points):
        evidence["status"] = "returned"
    elif distances:
        evidence["status"] = "partial"
    else:
        evidence["status"] = "error"
    return evidence


def _silhouette_curve_model_face_proximity_evidence(
    model_face: Any,
    curve_samples: list[tuple[float, float, float]],
    *,
    view_to_model: Any,
    math_utility: Any,
    typed: Callable[[Any, str], Any],
    view_to_sheet_transform: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare curve samples to their mapped face under explicit, unaccepted frame hypotheses."""
    evidence: dict[str, Any] = {
        "status": "diagnostic_only",
        "method": "IFace2.GetClosestPointOn on uniformly sampled ISilhouetteEdge.GetCurve points",
        "coordinate_units": "meters",
        "sample_count": len(curve_samples),
        "coordinate_frame_status": "unverified_hypotheses",
        "accepted": False,
        "classification_effect": "none",
        "topological_identity_established": False,
        "variants": {},
        "limitations": [
            "Proximity to the mapped face does not identify a model edge or establish a topological link.",
            "Each result is based on sampled points and does not validate a continuous curve or drawing render.",
            "No distance threshold is used to accept a frame or change a source classification.",
        ],
    }
    variants = evidence["variants"]
    raw_variant = _face_point_proximity_evidence(model_face, curve_samples)
    raw_variant["coordinate_frame_hypothesis"] = "raw_GetCurve_values_are_model_coordinates"
    raw_variant["transform_pipeline"] = []
    variants["raw_GetCurve_as_model_space"] = raw_variant

    if view_to_model is None or math_utility is None:
        transform_error = "Inverse ModelToViewTransform or IMathUtility unavailable"
        for variant_name, hypothesis, pipeline in (
            (
                "inverse_ModelToViewTransform",
                "raw_GetCurve_values_are_view_coordinates",
                ["inverse_ModelToViewTransform"],
            ),
            (
                "inverse_GetXform_then_inverse_ModelToViewTransform",
                "raw_GetCurve_values_are_drawing_sheet_coordinates",
                ["inverse_GetXform", "inverse_ModelToViewTransform"],
            ),
        ):
            variants[variant_name] = {
                "status": "not_comparable_transform_unavailable",
                "coordinate_frame_hypothesis": hypothesis,
                "transform_pipeline": pipeline,
                "error": transform_error,
                "accepted": False,
                "classification_effect": "none",
            }
        return evidence

    model_samples, transform_error = _transform_sample_points(
        curve_samples,
        view_to_model,
        math_utility,
        typed,
    )
    if transform_error or model_samples is None:
        variants["inverse_ModelToViewTransform"] = {
            "status": "transform_error",
            "coordinate_frame_hypothesis": "raw_GetCurve_values_are_view_coordinates",
            "transform_pipeline": ["inverse_ModelToViewTransform"],
            "error": transform_error or "Could not transform samples to model coordinates",
            "accepted": False,
            "classification_effect": "none",
        }
    else:
        inverse_variant = _face_point_proximity_evidence(model_face, model_samples)
        inverse_variant["coordinate_frame_hypothesis"] = "raw_GetCurve_values_are_view_coordinates"
        inverse_variant["transform_pipeline"] = ["inverse_ModelToViewTransform"]
        variants["inverse_ModelToViewTransform"] = inverse_variant

    drawing_view_samples: list[tuple[float, float, float]] = []
    localization_error = None
    for point in curve_samples:
        view_point, localization_error = _drawing_space_point_to_view_space(
            point,
            view_to_sheet_transform,
        )
        if localization_error or view_point is None:
            break
        drawing_view_samples.append(view_point)
    if localization_error or len(drawing_view_samples) != len(curve_samples):
        variants["inverse_GetXform_then_inverse_ModelToViewTransform"] = {
            "status": "transform_error",
            "coordinate_frame_hypothesis": "raw_GetCurve_values_are_drawing_sheet_coordinates",
            "transform_pipeline": ["inverse_GetXform", "inverse_ModelToViewTransform"],
            "error": localization_error or "Could not normalize all sheet-space samples",
            "accepted": False,
            "classification_effect": "none",
        }
    else:
        sheet_model_samples, sheet_transform_error = _transform_sample_points(
            drawing_view_samples,
            view_to_model,
            math_utility,
            typed,
        )
        if sheet_transform_error or sheet_model_samples is None:
            variants["inverse_GetXform_then_inverse_ModelToViewTransform"] = {
                "status": "transform_error",
                "coordinate_frame_hypothesis": "raw_GetCurve_values_are_drawing_sheet_coordinates",
                "transform_pipeline": ["inverse_GetXform", "inverse_ModelToViewTransform"],
                "error": sheet_transform_error or "Could not transform normalized samples to model coordinates",
                "accepted": False,
                "classification_effect": "none",
            }
        else:
            sheet_variant = _face_point_proximity_evidence(model_face, sheet_model_samples)
            sheet_variant["coordinate_frame_hypothesis"] = "raw_GetCurve_values_are_drawing_sheet_coordinates"
            sheet_variant["transform_pipeline"] = ["inverse_GetXform", "inverse_ModelToViewTransform"]
            variants["inverse_GetXform_then_inverse_ModelToViewTransform"] = sheet_variant
    return evidence


def _silhouette_curve_sampling_repeatability_evidence(
    silhouette_edge: Any,
    typed: Callable[[Any, str], Any],
    *,
    initial_start_point: tuple[float, float, float],
    initial_end_point: tuple[float, float, float],
    initial_interval: tuple[float, float],
    initial_samples: list[tuple[float, float, float]],
) -> dict[str, Any]:
    """Repeat the silhouette getters and sampling to expose within-run variability."""
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "method": "repeat ISilhouetteEdge.GetCurve, GetStartPoint, GetEndPoint and uniform Evaluate2 sampling",
        "coordinate_units": "meters",
        "coordinate_frame_status": "unverified",
        "initial_parameter_interval": [round(value, 12) for value in initial_interval],
        "initial_sample_count": len(initial_samples),
        "accepted": False,
        "classification_effect": "none",
    }
    raw_curve, curve_error = _try_method(silhouette_edge, "GetCurve")
    if curve_error or raw_curve is None:
        evidence["status"] = "repeat_curve_error"
        evidence["error"] = curve_error or "Repeated GetCurve returned None"
        return evidence
    try:
        repeat_curve = typed(raw_curve, "ICurve")
    except Exception as exc:
        evidence["status"] = "repeat_curve_interface_error"
        evidence["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence

    raw_start, start_error = _try_method(silhouette_edge, "GetStartPoint")
    raw_end, end_error = _try_method(silhouette_edge, "GetEndPoint")
    if start_error or end_error or raw_start is None or raw_end is None:
        evidence["status"] = "repeat_endpoint_error"
        evidence["error"] = start_error or end_error or "Repeated silhouette endpoint returned None"
        return evidence
    repeat_start, repeat_start_error = _point_coordinates(raw_start, typed)
    repeat_end, repeat_end_error = _point_coordinates(raw_end, typed)
    if repeat_start_error or repeat_end_error or repeat_start is None or repeat_end is None:
        evidence["status"] = "repeat_endpoint_coordinate_error"
        evidence["error"] = repeat_start_error or repeat_end_error or "Repeated silhouette endpoint XYZ unavailable"
        return evidence

    repeat_interval, interval_error = _silhouette_curve_parameter_interval(
        repeat_curve,
        repeat_start,
        repeat_end,
    )
    if interval_error or repeat_interval is None:
        evidence["status"] = "repeat_parameter_interval_error"
        evidence["error"] = interval_error or "Repeated silhouette curve interval unavailable"
        return evidence
    repeat_samples, sample_error = _sample_curve_interval(repeat_curve, repeat_interval)
    if sample_error or repeat_samples is None:
        evidence["status"] = "repeat_sample_error"
        evidence["error"] = sample_error or "Repeated silhouette samples unavailable"
        return evidence
    if len(initial_samples) != len(repeat_samples):
        evidence["status"] = "sample_count_mismatch"
        evidence["repeat_parameter_interval"] = [round(value, 12) for value in repeat_interval]
        evidence["repeat_sample_count"] = len(repeat_samples)
        return evidence

    same_order_deltas = [math.dist(left, right) for left, right in zip(initial_samples, repeat_samples)]
    reversed_order_deltas = [
        math.dist(left, right) for left, right in zip(initial_samples, reversed(repeat_samples))
    ]
    evidence.update(
        {
            "status": "compared",
            "repeat_start_point_m": [round(value, 12) for value in repeat_start],
            "repeat_end_point_m": [round(value, 12) for value in repeat_end],
            "repeat_parameter_interval": [round(value, 12) for value in repeat_interval],
            "repeat_sample_count": len(repeat_samples),
            "start_endpoint_delta_m": round(math.dist(initial_start_point, repeat_start), 12),
            "end_endpoint_delta_m": round(math.dist(initial_end_point, repeat_end), 12),
            "same_order_max_sample_delta_m": round(max(same_order_deltas), 12),
            "same_order_median_sample_delta_m": round(statistics.median(same_order_deltas), 12),
            "reversed_order_max_sample_delta_m": round(max(reversed_order_deltas), 12),
            "reversed_order_median_sample_delta_m": round(statistics.median(reversed_order_deltas), 12),
        }
    )
    return evidence


def _within_parameter_interval(parameter: float, interval: tuple[float, float]) -> bool:
    low, high = interval
    margin = max(1e-9, abs(high - low) * 1e-9)
    return low - margin <= parameter <= high + margin


def _curve_interval_match_deviation(
    source_curve: Any,
    source_interval: tuple[float, float],
    source_samples: list[tuple[float, float, float]],
    candidate_curve: Any,
    candidate_interval: tuple[float, float],
    candidate_samples: list[tuple[float, float, float]],
) -> tuple[float | None, bool, str | None]:
    """Compare two trimmed curve segments bidirectionally in raw coordinates."""
    maximum_deviation = 0.0
    closest_points_within_trim = True
    for samples, target_curve, target_interval in (
        (source_samples, candidate_curve, candidate_interval),
        (candidate_samples, source_curve, source_interval),
    ):
        for point in samples:
            nearest, parameter, error = _curve_closest_point(target_curve, point)
            if error or nearest is None or parameter is None:
                return None, False, error or "Closest-point query unavailable"
            deviation = math.sqrt(sum((a - b) ** 2 for a, b in zip(point, nearest)))
            maximum_deviation = max(maximum_deviation, deviation)
            if not _within_parameter_interval(parameter, target_interval):
                closest_points_within_trim = False
    return maximum_deviation, closest_points_within_trim, None


def _view_model_transforms(
    view: Any,
    typed: Callable[[Any, str], Any],
) -> tuple[Any, Any, str | None]:
    """Read the documented model-to-view transform and its inverse."""
    raw_transform, transform_error = _try_attribute(view, "ModelToViewTransform")
    if transform_error:
        return None, None, transform_error
    if callable(raw_transform):
        try:
            raw_transform = raw_transform()
        except Exception as exc:
            return None, None, f"{type(exc).__name__}: {str(exc)[:180]}"
    if raw_transform is None:
        return None, None, "IView.ModelToViewTransform returned None"
    try:
        transform = typed(raw_transform, "IMathTransform")
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {str(exc)[:180]}"
    raw_inverse, inverse_error = _try_method(transform, "Inverse")
    if inverse_error or raw_inverse is None:
        return None, None, inverse_error or "IMathTransform.Inverse returned None"
    try:
        inverse = typed(raw_inverse, "IMathTransform")
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {str(exc)[:180]}"
    return transform, inverse, None


def _math_transform_array_data(transform: Any) -> tuple[list[float] | None, str | None]:
    """Read finite IMathTransform.ArrayData for a coordinate-frame audit."""
    raw_data, data_error = _try_attribute(transform, "ArrayData")
    if data_error:
        return None, data_error
    if callable(raw_data):
        try:
            raw_data = raw_data()
        except Exception as exc:
            return None, f"{type(exc).__name__}: {str(exc)[:180]}"
    values = [_finite_float(value) for value in _items(raw_data)]
    if not values or any(value is None for value in values):
        return None, "IMathTransform.ArrayData was empty or contained non-finite values"
    return [float(value) for value in values if value is not None], None


def _coordinate_sample_points_m(points: list[tuple[float, float, float]]) -> list[list[float]]:
    """Return sampled XYZ points as rounded JSON-safe rows in meters."""
    return [[round(component, 12) for component in point] for point in points]


def _polyline_points_m(polyline: dict[str, Any] | None) -> tuple[list[tuple[float, float, float]] | None, str | None]:
    """Read the reported GetPolylines7 points as XYZ tuples in meters."""
    if polyline is None:
        return None, "Source polyline unavailable"
    raw_points = polyline.get("points_view_mm")
    if not isinstance(raw_points, (tuple, list)) or not raw_points:
        return None, "Polyline contained no view points"
    points: list[tuple[float, float, float]] = []
    for index, raw_point in enumerate(raw_points):
        values = [_finite_float(value) for value in _items(raw_point)]
        if len(values) < 3 or any(value is None for value in values[:3]):
            return None, f"Polyline point {index} did not contain three finite coordinates"
        points.append((float(values[0]) / 1000, float(values[1]) / 1000, float(values[2]) / 1000))
    return points, None


def _point_to_polyline_distance(
    point: tuple[float, float, float],
    polyline_points: list[tuple[float, float, float]],
) -> float:
    """Return point-to-polyline distance using clamped 3D segment projections."""
    if len(polyline_points) == 1:
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(point, polyline_points[0])))
    distances: list[float] = []
    for start, end in zip(polyline_points, polyline_points[1:]):
        direction = tuple(b - a for a, b in zip(start, end))
        denominator = sum(component * component for component in direction)
        if denominator <= 1e-30:
            nearest = start
        else:
            fraction = sum((value - a) * delta for value, a, delta in zip(point, start, direction)) / denominator
            fraction = min(1.0, max(0.0, fraction))
            nearest = tuple(a + fraction * delta for a, delta in zip(start, direction))
        distances.append(math.sqrt(sum((a - b) ** 2 for a, b in zip(point, nearest))))
    return min(distances)


def _sampled_geometry_pair_deviation_components(
    left_points: list[tuple[float, float, float]],
    right_points: list[tuple[float, float, float]],
) -> tuple[float | None, float | None, float | None]:
    """Return both directed sampled distances and their symmetric maximum."""
    if not left_points or not right_points:
        return None, None, None
    left_to_right = max(_point_to_polyline_distance(point, right_points) for point in left_points)
    right_to_left = max(_point_to_polyline_distance(point, left_points) for point in right_points)
    return left_to_right, right_to_left, max(left_to_right, right_to_left)


def _sampled_geometry_pair_deviation(
    left_points: list[tuple[float, float, float]],
    right_points: list[tuple[float, float, float]],
) -> float | None:
    """Approximate symmetric Hausdorff deviation between two sampled polylines."""
    return _sampled_geometry_pair_deviation_components(left_points, right_points)[2]


def _curve_polyline_directional_deviation_record(
    curve_to_polyline: float | None,
    polyline_to_curve: float | None,
) -> dict[str, float | None]:
    """Name the two directions of the sampled curve/polyline comparison."""
    return {
        "curve_samples_to_polyline_max_deviation_m": (
            None if curve_to_polyline is None else round(curve_to_polyline, 12)
        ),
        "polyline_points_to_curve_samples_max_deviation_m": (
            None if polyline_to_curve is None else round(polyline_to_curve, 12)
        ),
    }


def _drawing_space_point_to_view_space(
    point: tuple[float, float, float],
    view_to_sheet_transform: dict[str, Any] | None,
) -> tuple[tuple[float, float, float] | None, str | None]:
    """Undo IView.GetXform's documented sheet origin and scale in XY."""
    if view_to_sheet_transform is None:
        return None, "IView.GetXform transform unavailable"
    origin = view_to_sheet_transform.get("origin_sheet_mm")
    scale = _finite_float(view_to_sheet_transform.get("scale"))
    if not isinstance(origin, (tuple, list)) or len(origin) < 2 or scale is None or abs(scale) <= 1e-15:
        return None, "IView.GetXform origin or scale unavailable"
    origin_x = _finite_float(origin[0])
    origin_y = _finite_float(origin[1])
    if origin_x is None or origin_y is None:
        return None, "IView.GetXform origin was non-finite"
    return (
        (
            (point[0] * 1000 - origin_x) / (scale * 1000),
            (point[1] * 1000 - origin_y) / (scale * 1000),
            point[2],
        ),
        None,
    )


def _transform_sample_points(
    points: list[tuple[float, float, float]],
    transform: Any,
    math_utility: Any,
    typed: Callable[[Any, str], Any],
) -> tuple[list[tuple[float, float, float]] | None, str | None]:
    """Transform a sequence of points, stopping at the first COM error."""
    transformed_points: list[tuple[float, float, float]] = []
    for point in points:
        transformed, error = _transform_point_coordinates(point, transform, math_utility, typed)
        if error or transformed is None:
            return None, error or "Transformed point unavailable"
        transformed_points.append(transformed)
    return transformed_points, None


def _apply_transform_array_data(
    point: tuple[float, float, float],
    array_data: list[float],
) -> tuple[tuple[float, float, float] | None, str | None]:
    """Apply SOLIDWORKS ArrayData as scale * row-major rotation * point + translation."""
    if len(array_data) < 13:
        return None, "IMathTransform.ArrayData contained fewer than 13 values"
    rotation = array_data[:9]
    translation = array_data[9:12]
    scale = array_data[12]
    transformed = tuple(
        scale * sum(rotation[row * 3 + column] * point[column] for column in range(3))
        + translation[row]
        for row in range(3)
    )
    if not all(math.isfinite(value) for value in transformed):
        return None, "IMathTransform.ArrayData produced a non-finite point"
    return transformed, None


def _transform_point_coordinates(
    point: tuple[float, float, float],
    transform: Any,
    math_utility: Any,
    typed: Callable[[Any, str], Any],
) -> tuple[tuple[float, float, float] | None, str | None]:
    """Apply IMathTransform.ArrayData directly, falling back to IMathPoint COM."""
    array_data, array_data_error = _math_transform_array_data(transform)
    array_application_error = (
        None
        if array_data_error is None and array_data is None
        else array_data_error
    )
    if array_data_error is None and array_data is not None:
        transformed, array_application_error = _apply_transform_array_data(point, array_data)
        if array_application_error is None and transformed is not None:
            return transformed, None

    if array_application_error and array_application_error.startswith("AttributeError:"):
        array_application_error = None

    def fallback_error(message: str) -> str:
        if array_application_error:
            return f"{message}; ArrayData: {array_application_error}"[:360]
        return message

    raw_point, point_error = _try_method(math_utility, "CreatePoint", point)
    if point_error or raw_point is None:
        return None, fallback_error(point_error or "IMathUtility.CreatePoint returned None")
    try:
        math_point = typed(raw_point, "IMathPoint")
    except Exception as exc:
        return None, fallback_error(f"{type(exc).__name__}: {str(exc)[:180]}")
    raw_transformed_point, transform_error = _try_method(math_point, "MultiplyTransform", transform)
    if transform_error or raw_transformed_point is None:
        return None, fallback_error(transform_error or "IMathPoint.MultiplyTransform returned None")
    transformed_point, point_error = _point_coordinates(raw_transformed_point, typed)
    if point_error:
        return None, fallback_error(point_error)
    return transformed_point, None


def _curve_interval_match_in_view_space(
    source_curve: Any,
    source_interval: tuple[float, float],
    source_samples: list[tuple[float, float, float]],
    candidate_curve: Any,
    candidate_interval: tuple[float, float],
    candidate_samples: list[tuple[float, float, float]],
    model_to_view: Any,
    view_to_model: Any,
    math_utility: Any,
    typed: Callable[[Any, str], Any],
) -> tuple[float | None, bool, str | None]:
    """Compare model-edge samples to a silhouette under the view-space hypothesis."""
    maximum_deviation = 0.0
    closest_points_within_trim = True

    for source_point in source_samples:
        model_query, transform_error = _transform_point_coordinates(
            source_point,
            view_to_model,
            math_utility,
            typed,
        )
        if transform_error or model_query is None:
            return None, False, transform_error or "Could not transform silhouette sample to model space"
        nearest_model, candidate_parameter, query_error = _curve_closest_point(candidate_curve, model_query)
        if query_error or nearest_model is None or candidate_parameter is None:
            return None, False, query_error or "Candidate curve closest-point query unavailable"
        nearest_view, transform_error = _transform_point_coordinates(
            nearest_model,
            model_to_view,
            math_utility,
            typed,
        )
        if transform_error or nearest_view is None:
            return None, False, transform_error or "Could not transform candidate closest point to view space"
        deviation = math.sqrt(sum((a - b) ** 2 for a, b in zip(source_point, nearest_view)))
        maximum_deviation = max(maximum_deviation, deviation)
        if not _within_parameter_interval(candidate_parameter, candidate_interval):
            closest_points_within_trim = False

    for candidate_point in candidate_samples:
        view_query, transform_error = _transform_point_coordinates(
            candidate_point,
            model_to_view,
            math_utility,
            typed,
        )
        if transform_error or view_query is None:
            return None, False, transform_error or "Could not transform candidate sample to view space"
        nearest_view, source_parameter, query_error = _curve_closest_point(source_curve, view_query)
        if query_error or nearest_view is None or source_parameter is None:
            return None, False, query_error or "Silhouette curve closest-point query unavailable"
        deviation = math.sqrt(sum((a - b) ** 2 for a, b in zip(view_query, nearest_view)))
        maximum_deviation = max(maximum_deviation, deviation)
        if not _within_parameter_interval(source_parameter, source_interval):
            closest_points_within_trim = False

    return maximum_deviation, closest_points_within_trim, None


def _model_to_view_polyline_calibration(
    view: Any,
    *,
    model_edges_by_polyline_index: dict[int, Any],
    polylines: list[dict[str, Any]],
    math_utility: Any,
    typed: Callable[[Any, str], Any],
    view_to_sheet_transform: dict[str, Any] | None,
) -> dict[str, Any]:
    """Audit transform frames against mapped visible edges and their own polylines."""
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "method": "mapped_visible_model_edge_curve_vs_own_GetPolylines7_polyline",
        "coordinate_units": "meters",
        "coordinate_transform_application_method": _TRANSFORM_POINT_APPLICATION_METHOD,
        "maximum_control_edges": _MAX_VIEW_TRANSFORM_CALIBRATION_EDGES_PER_VIEW,
        "control_edge_count": 0,
        "model_to_view_transform_array_data": None,
        "model_to_view_transform_array_data_status": "not_attempted",
        "view_to_sheet_transform": view_to_sheet_transform,
        "variant_summary": {},
        "details": [],
    }
    if math_utility is None:
        evidence["status"] = "math_utility_unavailable"
        return evidence
    model_to_view, _view_to_model, transform_error = _view_model_transforms(view, typed)
    if transform_error or model_to_view is None:
        evidence["status"] = "transform_error"
        evidence["error"] = transform_error or "IView.ModelToViewTransform unavailable"
        evidence["model_to_view_transform_array_data_status"] = "not_available"
        return evidence

    transform_array_data, array_data_error = _math_transform_array_data(model_to_view)
    if array_data_error:
        evidence["model_to_view_transform_array_data_status"] = "error"
        evidence["model_to_view_transform_array_data_error"] = array_data_error
    else:
        evidence["model_to_view_transform_array_data_status"] = "returned"
        evidence["model_to_view_transform_array_data"] = [round(value, 12) for value in transform_array_data or []]

    sorted_controls = sorted(model_edges_by_polyline_index.items())
    selected_controls = sorted_controls[:_MAX_VIEW_TRANSFORM_CALIBRATION_EDGES_PER_VIEW]
    evidence["control_edge_count"] = len(selected_controls)
    evidence["control_edges_truncated"] = len(sorted_controls) > len(selected_controls)
    details: list[dict[str, Any]] = []
    for polyline_index, model_edge in selected_controls:
        detail: dict[str, Any] = {"polyline_index": polyline_index, "status": "not_comparable"}
        if polyline_index >= len(polylines):
            detail["status"] = "polyline_index_out_of_range"
            details.append(detail)
            continue
        polyline_points, polyline_error = _polyline_points_m(polylines[polyline_index])
        if polyline_error or polyline_points is None:
            detail["status"] = "polyline_error"
            detail["error"] = polyline_error or "Polyline points unavailable"
            details.append(detail)
            continue
        raw_curve, curve_error = _try_method(model_edge, "GetCurve")
        if curve_error or raw_curve is None:
            detail["status"] = "curve_error" if curve_error else "curve_none"
            if curve_error:
                detail["error"] = curve_error
            details.append(detail)
            continue
        try:
            curve = typed(raw_curve, "ICurve")
        except Exception as exc:
            detail["status"] = "curve_interface_error"
            detail["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            details.append(detail)
            continue
        interval, interval_error = _edge_curve_parameter_interval(model_edge, typed)
        if interval_error or interval is None:
            detail["status"] = "curve_parameter_error"
            detail["error"] = interval_error or "Model edge curve interval unavailable"
            details.append(detail)
            continue
        samples, sample_error = _sample_curve_interval(curve, interval)
        if sample_error or samples is None:
            detail["status"] = "curve_sample_error"
            detail["error"] = sample_error or "Model edge curve samples unavailable"
            details.append(detail)
            continue

        curve_to_polyline, polyline_to_curve, raw_deviation = _sampled_geometry_pair_deviation_components(
            samples,
            polyline_points,
        )
        detail["curve_sample_count"] = len(samples)
        detail["polyline_point_count"] = len(polyline_points)
        detail["curve_sample_points_by_frame_m"] = {
            "raw_GetCurve": _coordinate_sample_points_m(samples)
        }
        detail["raw_model_curve_vs_getpolylines7_max_deviation_m"] = (
            None if raw_deviation is None else round(raw_deviation, 12)
        )
        detail["directional_max_deviations_m"] = {
            "raw_model_curve_vs_getpolylines7": _curve_polyline_directional_deviation_record(
                curve_to_polyline,
                polyline_to_curve,
            )
        }
        transformed_samples, sample_transform_error = _transform_sample_points(
            samples,
            model_to_view,
            math_utility,
            typed,
        )
        if sample_transform_error or transformed_samples is None:
            detail["status"] = "model_to_view_transform_error"
            detail["error"] = sample_transform_error or "Model-to-view samples unavailable"
            details.append(detail)
            continue
        detail["curve_sample_points_by_frame_m"]["ModelToViewTransform"] = _coordinate_sample_points_m(
            transformed_samples
        )
        curve_to_polyline, polyline_to_curve, full_deviation = _sampled_geometry_pair_deviation_components(
            transformed_samples,
            polyline_points,
        )
        detail["model_to_view_vs_getpolylines7_max_deviation_m"] = (
            None if full_deviation is None else round(full_deviation, 12)
        )
        detail["directional_max_deviations_m"]["model_to_view_vs_getpolylines7"] = (
            _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
        )
        localized_samples: list[tuple[float, float, float]] = []
        localization_error = None
        for point in transformed_samples:
            localized, localization_error = _drawing_space_point_to_view_space(point, view_to_sheet_transform)
            if localization_error or localized is None:
                break
            localized_samples.append(localized)
        if localization_error:
            detail["model_to_view_then_inverse_getxform_status"] = "not_available"
            detail["model_to_view_then_inverse_getxform_error"] = localization_error
        else:
            detail["curve_sample_points_by_frame_m"][
                "ModelToViewTransform_then_inverse_GetXform"
            ] = _coordinate_sample_points_m(localized_samples)
            curve_to_polyline, polyline_to_curve, local_deviation = _sampled_geometry_pair_deviation_components(
                localized_samples,
                polyline_points,
            )
            detail["model_to_view_then_inverse_getxform_status"] = "compared"
            detail["model_to_view_then_inverse_getxform_vs_getpolylines7_max_deviation_m"] = (
                None if local_deviation is None else round(local_deviation, 12)
            )
            detail["directional_max_deviations_m"][
                "model_to_view_then_inverse_getxform_vs_getpolylines7"
            ] = _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
        detail["status"] = "compared"
        details.append(detail)

    evidence["details"] = details
    variant_fields = {
        "raw_model_curve_vs_getpolylines7": "raw_model_curve_vs_getpolylines7_max_deviation_m",
        "model_to_view_vs_getpolylines7": "model_to_view_vs_getpolylines7_max_deviation_m",
        "model_to_view_then_inverse_getxform_vs_getpolylines7": (
            "model_to_view_then_inverse_getxform_vs_getpolylines7_max_deviation_m"
        ),
    }
    for variant, field in variant_fields.items():
        values = [detail[field] for detail in details if detail.get(field) is not None]
        evidence["variant_summary"][variant] = {
            "valid_control_count": len(values),
            "minimum_control_max_deviation_m": min(values) if values else None,
            "maximum_control_max_deviation_m": max(values) if values else None,
        }
    if not details:
        evidence["status"] = "no_mapped_visible_model_edges"
    elif all(detail["status"] == "compared" for detail in details):
        evidence["status"] = "returned"
    else:
        evidence["status"] = "partial"
    return evidence


def _silhouette_body_edge_candidate_evidence(
    model_face: Any,
    silhouette_curve: Any,
    silhouette_interval: tuple[float, float],
    silhouette_samples: list[tuple[float, float, float]],
    *,
    typed: Callable[[Any, str], Any],
    model_extension: Any,
    face_boundary_edge_items: list[tuple[int, Any]] | None,
) -> dict[str, Any]:
    """Scan every edge in the mapped face's owning body for sampled curve candidates.

    This is a bounded, read-only geometric search. Even a unique match is only a
    candidate: it does not establish that the view-dependent silhouette is the
    same topological entity as that model edge, and it never changes a source
    classification.
    """
    evidence: dict[str, Any] = {
        "status": "not_attempted",
        "method": "IFace2.GetBody -> IBody2.GetEdges -> IEdge.GetCurve",
        "scope": "all edges in the body owning the mapped model face",
        "coordinate_frame_status": "unverified_raw_GetCurve_as_model_coordinates",
        "comparison_method": "bidirectional_trimmed_curve_sampling_with_ICurve.GetClosestPointOn",
        "sample_count": len(silhouette_samples),
        "tolerance_m": _SILHOUETTE_CURVE_MATCH_TOLERANCE_M,
        "tolerance_status": "provisional_not_validated_by_native_probe",
        "source_curve_identity_code": None,
        "body_edge_count": None,
        "processed_body_edge_count": 0,
        "null_body_edge_count": 0,
        "curve_identity_code_counts": {},
        "comparable_edge_count": 0,
        "geometric_candidate_count": 0,
        "candidate_details": [],
        "candidate_details_truncated": False,
        "nearest_edge_details": [],
        "supporting_face_boundary_edge_scan_status": "returned" if face_boundary_edge_items is not None else "unavailable",
        "supporting_face_boundary_edge_count": None if face_boundary_edge_items is None else len(face_boundary_edge_items),
        "supporting_face_boundary_identity_method": "IModelDocExtension.GetPersistReference3 + IsSamePersistentID",
        "supporting_face_boundary_identity_scope": "candidate body edge versus each mapped face-boundary edge in the same model extension",
        "supporting_face_boundary_null_count": (
            None if face_boundary_edge_items is None else sum(edge is None for _, edge in face_boundary_edge_items)
        ),
        "supporting_face_boundary_reference_count": 0,
        "supporting_face_boundary_reference_error_count": 0 if face_boundary_edge_items is not None else None,
        "supporting_face_boundary_identity_comparison_count": 0,
        "supporting_face_boundary_edge_identity_match_count": 0,
        "supporting_face_boundary_edge_identity_different_count": 0,
        "supporting_face_boundary_edge_identity_unresolved_count": 0,
        "comparison_error_count": 0,
        "enumeration_truncated": False,
        "source_to_candidate_topological_identity_established": False,
        "classification_effect": "none",
        "limitations": [
            "A match is a sampled geometric candidate under the unverified raw-coordinate hypothesis, not a topological identity.",
            "IsSamePersistentID only relates a candidate to the mapped face's boundary edges; it does not link the candidate to the view silhouette.",
            "ICurve.Identity is a curve type code, not a unique topological edge identity.",
            "Candidate edge indices and persistent-reference SHA-256 values are extraction-local traces, not stable edge identifiers.",
            "No classification, visibility state, line style, or rendered appearance is inferred or changed.",
        ],
        "warnings": [],
    }

    raw_source_identity, source_identity_error = _try_method(silhouette_curve, "Identity")
    if source_identity_error:
        evidence["source_curve_identity_error"] = source_identity_error
    else:
        evidence["source_curve_identity_code"] = _integer_code(raw_source_identity)

    raw_body, body_error = _try_method(model_face, "GetBody")
    if body_error:
        evidence["status"] = "body_read_error"
        evidence["warnings"].append(f"IFace2.GetBody impossible: {body_error}")
        return evidence
    if raw_body is None:
        evidence["status"] = "body_null_return"
        evidence["warnings"].append("IFace2.GetBody a retourné None.")
        return evidence
    try:
        body = typed(raw_body, "IBody2")
    except Exception as exc:
        evidence["status"] = "body_interface_error"
        evidence["warnings"].append(f"IBody2 illisible: {type(exc).__name__}: {str(exc)[:180]}")
        return evidence

    raw_edges, edge_error = _try_method(body, "GetEdges")
    if edge_error:
        evidence["status"] = "edge_enumeration_error"
        evidence["warnings"].append(f"IBody2.GetEdges impossible: {edge_error}")
        return evidence
    if raw_edges is None:
        evidence["status"] = "edge_array_null_return"
        evidence["warnings"].append("IBody2.GetEdges a retourné None.")
        return evidence

    raw_edge_items = _items(raw_edges)
    evidence["body_edge_count"] = len(raw_edge_items)
    if not raw_edge_items:
        evidence["status"] = "empty_body_edge_array"
        return evidence
    edge_items = raw_edge_items[:_MAX_SILHOUETTE_BODY_EDGE_SCAN]
    evidence["enumeration_truncated"] = len(raw_edge_items) > len(edge_items)
    if evidence["enumeration_truncated"]:
        evidence["warnings"].append(
            f"Limite de {_MAX_SILHOUETTE_BODY_EDGE_SCAN} arêtes du corps atteinte; les suivantes n'ont pas été comparées."
        )

    face_boundary_references: list[tuple[int, Any]] = []
    if model_extension is not None and face_boundary_edge_items is not None:
        for face_edge_index, raw_face_edge in face_boundary_edge_items:
            if raw_face_edge is None:
                continue
            try:
                face_edge = typed(raw_face_edge, "IEdge")
            except Exception:
                evidence["supporting_face_boundary_reference_error_count"] += 1
                continue
            raw_face_reference, face_reference_error = _try_method(
                model_extension,
                "GetPersistReference3",
                face_edge,
            )
            if face_reference_error or raw_face_reference is None:
                evidence["supporting_face_boundary_reference_error_count"] += 1
                continue
            face_boundary_references.append((face_edge_index, raw_face_reference))
    elif model_extension is None and face_boundary_edge_items is not None:
        evidence["supporting_face_boundary_reference_error_count"] = sum(
            edge is not None for _, edge in face_boundary_edge_items
        )
    evidence["supporting_face_boundary_reference_count"] = len(face_boundary_references)

    type_counts: dict[str, int] = {}
    candidates: list[dict[str, Any]] = []
    near_misses: list[dict[str, Any]] = []
    null_count = 0
    error_count = 0
    comparable_count = 0
    for edge_index, raw_edge in enumerate(edge_items):
        evidence["processed_body_edge_count"] += 1
        if raw_edge is None:
            null_count += 1
            continue
        try:
            edge = typed(raw_edge, "IEdge")
        except Exception as exc:
            error_count += 1
            continue

        raw_curve, curve_error = _try_method(edge, "GetCurve")
        if curve_error or raw_curve is None:
            error_count += 1
            continue
        try:
            curve = typed(raw_curve, "ICurve")
        except Exception:
            error_count += 1
            continue

        raw_identity, identity_error = _try_method(curve, "Identity")
        curve_identity = None if identity_error else _integer_code(raw_identity)
        type_key = str(curve_identity) if curve_identity is not None else "unavailable"
        type_counts[type_key] = type_counts.get(type_key, 0) + 1

        interval, interval_error = _edge_curve_parameter_interval(edge, typed)
        if interval_error or interval is None:
            error_count += 1
            continue
        samples, sample_error = _sample_curve_interval(curve, interval)
        if sample_error or samples is None:
            error_count += 1
            continue
        maximum_deviation, within_trim, comparison_error = _curve_interval_match_deviation(
            silhouette_curve,
            silhouette_interval,
            silhouette_samples,
            curve,
            interval,
            samples,
        )
        if comparison_error or maximum_deviation is None:
            error_count += 1
            continue

        comparable_count += 1
        detail = {
            "body_edge_index": edge_index,
            "curve_identity_code": curve_identity,
            "source_curve_identity_code_matches": (
                evidence["source_curve_identity_code"] is not None
                and curve_identity == evidence["source_curve_identity_code"]
            ),
            "maximum_bidirectional_sample_deviation_m": round(maximum_deviation, 12),
            "closest_points_within_trim": within_trim,
        }
        if within_trim and maximum_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M:
            detail["candidate_parameter_interval"] = [round(value, 12) for value in interval]
            detail["candidate_sample_points_m"] = _coordinate_sample_points_m(samples)
            raw_reference, reference_error = _try_method(
                model_extension,
                "GetPersistReference3",
                edge,
            ) if model_extension is not None else (None, None)
            reference_fingerprint = _persist_fingerprint(raw_reference)
            if model_extension is None:
                detail["model_edge_persistent_reference_status"] = "model_extension_unavailable"
            elif reference_error:
                detail["model_edge_persistent_reference_status"] = "read_error"
                detail["model_edge_persistent_reference_error"] = reference_error
            elif reference_fingerprint is None:
                detail["model_edge_persistent_reference_status"] = "unavailable"
            else:
                detail["model_edge_persistent_reference_status"] = "returned"
                detail["model_edge_persistent_reference_sha256"] = reference_fingerprint

            face_boundary_identity_results: list[dict[str, Any]] = []
            if model_extension is None:
                detail["supporting_face_boundary_identity_status"] = "model_extension_unavailable"
            elif face_boundary_edge_items is None:
                detail["supporting_face_boundary_identity_status"] = "supporting_face_boundary_edges_unavailable"
            elif not face_boundary_edge_items:
                detail["supporting_face_boundary_identity_status"] = "empty_supporting_face_boundary_edge_list"
            elif reference_error or raw_reference is None:
                detail["supporting_face_boundary_identity_status"] = "candidate_reference_unavailable"
            else:
                for face_edge_index, face_reference in face_boundary_references:
                    evidence["supporting_face_boundary_identity_comparison_count"] += 1
                    raw_same, same_error = _try_method(
                        model_extension,
                        "IsSamePersistentID",
                        raw_reference,
                        face_reference,
                    )
                    if same_error:
                        face_boundary_identity_results.append(
                            {"face_edge_index": face_edge_index, "status": "comparison_error", "error": same_error}
                        )
                        continue
                    result_code = _integer_code(raw_same)
                    if result_code == _SW_OBJECT_SAME:
                        status = "same_persistent_edge"
                        evidence["supporting_face_boundary_edge_identity_match_count"] += 1
                    elif result_code == _SW_OBJECT_NOT_SAME:
                        status = "different_persistent_edge"
                        evidence["supporting_face_boundary_edge_identity_different_count"] += 1
                    else:
                        status = "unsupported_or_unexpected_result"
                    face_boundary_identity_results.append(
                        {
                            "face_edge_index": face_edge_index,
                            "status": status,
                            "api_result_code": result_code,
                        }
                    )

                detail["supporting_face_boundary_identity_results"] = face_boundary_identity_results
                matched_face_edge_indices = [
                    item["face_edge_index"]
                    for item in face_boundary_identity_results
                    if item["status"] == "same_persistent_edge"
                ]
                detail["supporting_face_boundary_match_indices"] = matched_face_edge_indices
                if matched_face_edge_indices:
                    detail["supporting_face_boundary_identity_status"] = "same_as_supporting_face_boundary_edge"
                elif (
                    face_boundary_edge_items
                    and len(face_boundary_references) == len(face_boundary_edge_items)
                    and len(face_boundary_identity_results) == len(face_boundary_edge_items)
                    and all(item["status"] == "different_persistent_edge" for item in face_boundary_identity_results)
                ):
                    detail["supporting_face_boundary_identity_status"] = "different_from_all_supporting_face_boundary_edges"
                else:
                    detail["supporting_face_boundary_identity_status"] = "inconclusive"
            if detail.get("supporting_face_boundary_identity_status") not in (
                "same_as_supporting_face_boundary_edge",
                "different_from_all_supporting_face_boundary_edges",
            ):
                evidence["supporting_face_boundary_edge_identity_unresolved_count"] += 1
            candidates.append(detail)
        else:
            near_misses.append(detail)

    near_misses.sort(key=lambda item: item["maximum_bidirectional_sample_deviation_m"])
    evidence["null_body_edge_count"] = null_count
    evidence["curve_identity_code_counts"] = type_counts
    evidence["comparable_edge_count"] = comparable_count
    evidence["geometric_candidate_count"] = len(candidates)
    evidence["candidate_details"] = candidates[:_MAX_SILHOUETTE_BODY_EDGE_CANDIDATE_DETAILS]
    evidence["candidate_details_truncated"] = len(candidates) > len(evidence["candidate_details"])
    evidence["nearest_edge_details"] = near_misses[:_MAX_SILHOUETTE_BODY_EDGE_NEAR_MISSES]
    evidence["comparison_error_count"] = error_count

    incomplete = evidence["enumeration_truncated"] or error_count > 0 or null_count > 0
    if incomplete:
        evidence["status"] = "partial_with_candidates" if candidates else "partial"
    elif candidates:
        evidence["status"] = "sampled_geometric_candidates_found"
    else:
        evidence["status"] = "no_sampled_geometric_candidate"
    return evidence


def _silhouette_body_edge_candidate_scan(
    model_face: Any,
    silhouette_edge: Any,
    silhouette_curve: Any,
    *,
    typed: Callable[[Any, str], Any],
    model_extension: Any,
) -> dict[str, Any]:
    """Prepare silhouette samples and run the independent, read-only body-edge scan."""
    base_evidence: dict[str, Any] = {
        "status": "not_attempted",
        "method": "IFace2.GetBody -> IBody2.GetEdges -> IEdge.GetCurve",
        "scope": "all edges in the body owning the mapped model face",
        "coordinate_frame_status": "unverified_raw_GetCurve_as_model_coordinates",
        "tolerance_m": _SILHOUETTE_CURVE_MATCH_TOLERANCE_M,
        "tolerance_status": "provisional_not_validated_by_native_probe",
        "source_to_candidate_topological_identity_established": False,
        "classification_effect": "none",
        "warnings": [],
    }

    raw_start, start_error = _try_method(silhouette_edge, "GetStartPoint")
    raw_end, end_error = _try_method(silhouette_edge, "GetEndPoint")
    if start_error or end_error:
        base_evidence["status"] = "silhouette_endpoint_read_error"
        base_evidence["warnings"].append(start_error or end_error)
        return base_evidence
    start_point, start_coordinates_error = _point_coordinates(raw_start, typed)
    end_point, end_coordinates_error = _point_coordinates(raw_end, typed)
    if start_coordinates_error or end_coordinates_error or start_point is None or end_point is None:
        base_evidence["status"] = "silhouette_endpoint_unavailable"
        base_evidence["warnings"].append(start_coordinates_error or end_coordinates_error or "Endpoint unavailable")
        return base_evidence

    interval, interval_error = _silhouette_curve_parameter_interval(silhouette_curve, start_point, end_point)
    if interval_error or interval is None:
        base_evidence["status"] = "silhouette_curve_interval_unavailable"
        base_evidence["warnings"].append(interval_error or "Silhouette curve interval unavailable")
        return base_evidence
    samples, sample_error = _sample_curve_interval(silhouette_curve, interval)
    if sample_error or samples is None:
        base_evidence["status"] = "silhouette_curve_samples_unavailable"
        base_evidence["warnings"].append(sample_error or "Silhouette curve samples unavailable")
        return base_evidence

    raw_face_edges, face_edge_error = _try_method(model_face, "GetEdges")
    if face_edge_error or raw_face_edges is None:
        face_boundary_edge_items = None
        face_edge_warning = face_edge_error or "IFace2.GetEdges returned None"
    else:
        face_boundary_edge_items = list(enumerate(_items(raw_face_edges)))
        face_edge_warning = None
        if len(face_boundary_edge_items) > _MAX_SILHOUETTE_FACE_BOUNDARY_EDGES:
            face_boundary_edge_items = None
            face_edge_warning = (
                f"IFace2.GetEdges exceeded the {_MAX_SILHOUETTE_FACE_BOUNDARY_EDGES}-edge identity comparison limit"
            )

    evidence = _silhouette_body_edge_candidate_evidence(
        model_face,
        silhouette_curve,
        interval,
        samples,
        typed=typed,
        model_extension=model_extension,
        face_boundary_edge_items=face_boundary_edge_items,
    )
    if face_edge_warning:
        evidence["warnings"].append(face_edge_warning)
    return evidence


def _silhouette_curve_face_edge_evidence(
    model_face: Any,
    silhouette_edge: Any,
    silhouette_curve: Any,
    typed: Callable[[Any, str], Any],
    model_view: Any = None,
    math_utility: Any = None,
    source_polyline: dict[str, Any] | None = None,
    view_to_sheet_transform: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect face-edge, polyline-frame, model-face-proximity, and repeatability diagnostics.

    Every geometric comparison is diagnostic only; none changes the source-edge
    classification or accepts a topological link automatically.
    """
    evidence: dict[str, Any] = {
        "face_edge_probe_status": "not_attempted",
        "face_edge_count": None,
        "curve_face_edge_match_status": "not_attempted",
        "curve_face_edge_match_count": 0,
        "curve_face_edge_match_indices": [],
        "curve_face_edge_match_details": [],
        "curve_face_edge_match_tolerance_m": _SILHOUETTE_CURVE_MATCH_TOLERANCE_M,
        "curve_face_edge_match_sample_count": _SILHOUETTE_CURVE_MATCH_SAMPLE_COUNT,
        "curve_face_edge_match_method": "bidirectional_uniform_parameter_sampling",
        "curve_coordinate_frame_status": "unverified_raw_coordinates",
        "curve_face_edge_match_tolerance_status": "provisional_not_validated_by_native_probe",
        "curve_face_edge_match_accepted": False,
        "curve_face_edge_view_transform_probe_status": "not_attempted",
        "curve_face_edge_view_transform_match_status": "not_attempted",
        "curve_face_edge_view_transform_match_count": 0,
        "curve_face_edge_view_transform_match_indices": [],
        "curve_face_edge_view_transform_match_details": [],
        "curve_face_edge_view_transform_frame_status": "not_attempted",
        "curve_face_edge_view_transform_tolerance_m": _SILHOUETTE_CURVE_MATCH_TOLERANCE_M,
        "curve_face_edge_view_transform_tolerance_status": "provisional_not_validated_by_native_probe",
        "curve_face_edge_view_transform_match_accepted": False,
        "source_curve_polyline_frame_status": "not_attempted",
        "source_curve_polyline_frame_details": {},
        "curve_model_face_proximity": {"status": "not_attempted"},
        "curve_sampling_repeatability": {"status": "not_attempted"},
        "body_edge_candidate_scan": {"status": "not_requested"},
        "curve_face_edge_polyline_match_status": "not_attempted",
        "curve_face_edge_polyline_match_tolerance_m": _SILHOUETTE_CURVE_MATCH_TOLERANCE_M,
        "curve_face_edge_polyline_match_method": "bidirectional_sampled_curve_vs_GetPolylines7_source_polyline",
        "curve_face_edge_polyline_match_variants": {},
        "curve_face_edge_polyline_match_accepted": False,
        "face_edge_null_count": 0,
    }
    raw_edges, enumeration_error = _try_method(model_face, "GetEdges")
    if enumeration_error:
        evidence["face_edge_probe_status"] = "error"
        evidence["face_edge_probe_error"] = enumeration_error
        evidence["curve_face_edge_match_status"] = "face_edge_enumeration_error"
        return evidence

    raw_edge_items = _items(raw_edges)
    edges = [(index, edge) for index, edge in enumerate(raw_edge_items) if edge is not None]
    null_edge_count = len(raw_edge_items) - len(edges)
    evidence["face_edge_count"] = len(raw_edge_items)
    evidence["face_edge_null_count"] = null_edge_count
    if len(raw_edge_items) > _MAX_SILHOUETTE_FACE_BOUNDARY_EDGES:
        evidence["face_edge_probe_status"] = "limit_exceeded"
        evidence["curve_face_edge_match_status"] = "face_edge_limit_exceeded"
        return evidence
    if not edges:
        evidence["face_edge_probe_status"] = "empty" if not raw_edge_items else "returned_with_null_entries"
        evidence["curve_face_edge_match_status"] = "no_usable_face_edges"
        return evidence
    evidence["face_edge_probe_status"] = "returned_with_null_entries" if null_edge_count else "returned"

    raw_start_point, start_point_error = _try_method(silhouette_edge, "GetStartPoint")
    raw_end_point, end_point_error = _try_method(silhouette_edge, "GetEndPoint")
    if start_point_error or end_point_error:
        evidence["curve_face_edge_match_status"] = "not_comparable_endpoint_error"
        evidence["curve_face_edge_match_error"] = start_point_error or end_point_error
        return evidence
    start_point, start_coordinates_error = _point_coordinates(raw_start_point, typed)
    end_point, end_coordinates_error = _point_coordinates(raw_end_point, typed)
    if start_coordinates_error or end_coordinates_error or start_point is None or end_point is None:
        evidence["curve_face_edge_match_status"] = "not_comparable_endpoint_error"
        evidence["curve_face_edge_match_error"] = start_coordinates_error or end_coordinates_error or "Silhouette endpoint unavailable"
        return evidence

    silhouette_interval, interval_error = _silhouette_curve_parameter_interval(
        silhouette_curve,
        start_point,
        end_point,
    )
    if interval_error or silhouette_interval is None:
        evidence["curve_face_edge_match_status"] = "not_comparable_silhouette_curve_interval"
        evidence["curve_face_edge_match_error"] = interval_error or "Silhouette curve interval unavailable"
        return evidence
    silhouette_samples, sample_error = _sample_curve_interval(silhouette_curve, silhouette_interval)
    if sample_error or silhouette_samples is None:
        evidence["curve_face_edge_match_status"] = "not_comparable_silhouette_curve_samples"
        evidence["curve_face_edge_match_error"] = sample_error or "Silhouette curve samples unavailable"
        return evidence

    evidence["curve_sampling_repeatability"] = _silhouette_curve_sampling_repeatability_evidence(
        silhouette_edge,
        typed,
        initial_start_point=start_point,
        initial_end_point=end_point,
        initial_interval=silhouette_interval,
        initial_samples=silhouette_samples,
    )

    model_to_view = None
    view_to_model = None
    view_transform_error = None
    if math_utility is None:
        evidence["curve_face_edge_view_transform_probe_status"] = "math_utility_unavailable"
        evidence["curve_face_edge_view_transform_match_status"] = "not_comparable_math_utility_unavailable"
    elif model_view is None:
        evidence["curve_face_edge_view_transform_probe_status"] = "view_unavailable"
        evidence["curve_face_edge_view_transform_match_status"] = "not_comparable_view_unavailable"
    else:
        model_to_view, view_to_model, view_transform_error = _view_model_transforms(model_view, typed)
        if view_transform_error:
            evidence["curve_face_edge_view_transform_probe_status"] = "transform_error"
            evidence["curve_face_edge_view_transform_match_status"] = "not_comparable_transform_error"
            evidence["curve_face_edge_view_transform_error"] = view_transform_error
        else:
            evidence["curve_face_edge_view_transform_probe_status"] = "available"
            evidence["curve_face_edge_view_transform_match_status"] = "not_attempted"
            evidence["curve_face_edge_view_transform_frame_status"] = "unverified_view_space_hypothesis"

    view_transform_ready = model_to_view is not None and view_to_model is not None and math_utility is not None
    evidence["curve_model_face_proximity"] = _silhouette_curve_model_face_proximity_evidence(
        model_face,
        silhouette_samples,
        view_to_model=view_to_model if view_transform_ready else None,
        math_utility=math_utility if view_transform_ready else None,
        typed=typed,
        view_to_sheet_transform=view_to_sheet_transform,
    )
    source_polyline_points, source_polyline_error = _polyline_points_m(source_polyline)
    if source_polyline_error or source_polyline_points is None:
        evidence["source_curve_polyline_frame_status"] = "polyline_unavailable"
        evidence["source_curve_polyline_frame_details"] = {
            "error": source_polyline_error or "Source polyline points unavailable"
        }
        evidence["curve_face_edge_polyline_match_status"] = "not_comparable_source_polyline_unavailable"
    else:
        curve_to_polyline, polyline_to_curve, raw_source_deviation = _sampled_geometry_pair_deviation_components(
            silhouette_samples,
            source_polyline_points,
        )
        frame_details: dict[str, Any] = {
            "method": "symmetric_sampled_curve_vs_own_GetPolylines7_polyline",
            "coordinate_units": "meters",
            "coordinate_transform_application_method": _TRANSFORM_POINT_APPLICATION_METHOD,
            "polyline_point_count": len(source_polyline_points),
            "curve_sample_count": len(silhouette_samples),
            "curve_sample_points_by_frame_m": {
                "raw_GetCurve": _coordinate_sample_points_m(silhouette_samples)
            },
            "raw_GetCurve_vs_GetPolylines7_max_deviation_m": (
                None if raw_source_deviation is None else round(raw_source_deviation, 12)
            ),
            "directional_max_deviations_m": {
                "raw_GetCurve_vs_GetPolylines7": _curve_polyline_directional_deviation_record(
                    curve_to_polyline,
                    polyline_to_curve,
                )
            },
        }
        if view_transform_ready:
            transformed_source_samples, source_transform_error = _transform_sample_points(
                silhouette_samples,
                model_to_view,
                math_utility,
                typed,
            )
            if source_transform_error or transformed_source_samples is None:
                frame_details["ModelToViewTransform_status"] = "error"
                frame_details["ModelToViewTransform_error"] = source_transform_error
            else:
                frame_details["curve_sample_points_by_frame_m"]["ModelToViewTransform"] = (
                    _coordinate_sample_points_m(transformed_source_samples)
                )
                curve_to_polyline, polyline_to_curve, transformed_source_deviation = (
                    _sampled_geometry_pair_deviation_components(
                        transformed_source_samples,
                        source_polyline_points,
                    )
                )
                frame_details["ModelToViewTransform_vs_GetPolylines7_max_deviation_m"] = (
                    None if transformed_source_deviation is None else round(transformed_source_deviation, 12)
                )
                frame_details["directional_max_deviations_m"][
                    "ModelToViewTransform_vs_GetPolylines7"
                ] = _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
                localized_source_samples: list[tuple[float, float, float]] = []
                localization_error = None
                for point in transformed_source_samples:
                    localized, localization_error = _drawing_space_point_to_view_space(
                        point,
                        view_to_sheet_transform,
                    )
                    if localization_error or localized is None:
                        break
                    localized_source_samples.append(localized)
                if localization_error:
                    frame_details["ModelToViewTransform_then_inverse_GetXform_status"] = "not_available"
                    frame_details["ModelToViewTransform_then_inverse_GetXform_error"] = localization_error
                else:
                    frame_details["curve_sample_points_by_frame_m"][
                        "ModelToViewTransform_then_inverse_GetXform"
                    ] = _coordinate_sample_points_m(localized_source_samples)
                    curve_to_polyline, polyline_to_curve, localized_source_deviation = (
                        _sampled_geometry_pair_deviation_components(
                            localized_source_samples,
                            source_polyline_points,
                        )
                    )
                    frame_details["ModelToViewTransform_then_inverse_GetXform_vs_GetPolylines7_max_deviation_m"] = (
                        None if localized_source_deviation is None else round(localized_source_deviation, 12)
                    )
                    frame_details["directional_max_deviations_m"][
                        "ModelToViewTransform_then_inverse_GetXform_vs_GetPolylines7"
                    ] = _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
        evidence["source_curve_polyline_frame_status"] = (
            "reported_frame_hypotheses" if view_transform_ready else "raw_only_transform_unavailable"
        )
        evidence["source_curve_polyline_frame_details"] = frame_details

    details: list[dict[str, Any]] = []
    matches: list[int] = []
    candidate_data: list[tuple[int, Any, tuple[float, float], list[tuple[float, float, float]]]] = []
    failed_edge_count = 0
    for edge_index, raw_edge in edges:
        edge_detail: dict[str, Any] = {"face_edge_index": edge_index, "status": "not_comparable"}
        try:
            model_edge = typed(raw_edge, "IEdge")
        except Exception as exc:
            edge_detail["status"] = "interface_error"
            edge_detail["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            details.append(edge_detail)
            failed_edge_count += 1
            continue

        raw_candidate_curve, curve_error = _try_method(model_edge, "GetCurve")
        if curve_error or raw_candidate_curve is None:
            edge_detail["status"] = "curve_error" if curve_error else "curve_none"
            if curve_error:
                edge_detail["error"] = curve_error
            details.append(edge_detail)
            failed_edge_count += 1
            continue
        try:
            candidate_curve = typed(raw_candidate_curve, "ICurve")
        except Exception as exc:
            edge_detail["status"] = "curve_interface_error"
            edge_detail["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            details.append(edge_detail)
            failed_edge_count += 1
            continue

        raw_identity, identity_error = _try_method(candidate_curve, "Identity")
        if not identity_error:
            edge_detail["curve_identity_code"] = _integer_code(raw_identity)

        candidate_interval, parameter_error = _edge_curve_parameter_interval(model_edge, typed)
        if parameter_error or candidate_interval is None:
            edge_detail["status"] = "curve_parameter_error"
            edge_detail["error"] = parameter_error or "Model edge parameter range unavailable"
            details.append(edge_detail)
            failed_edge_count += 1
            continue
        candidate_samples, candidate_sample_error = _sample_curve_interval(candidate_curve, candidate_interval)
        if candidate_sample_error or candidate_samples is None:
            edge_detail["status"] = "curve_sample_error"
            edge_detail["error"] = candidate_sample_error or "Model edge curve samples unavailable"
            details.append(edge_detail)
            failed_edge_count += 1
            continue

        candidate_data.append((edge_index, candidate_curve, candidate_interval, candidate_samples))
        maximum_deviation, closest_points_within_trim, comparison_error = _curve_interval_match_deviation(
            silhouette_curve,
            silhouette_interval,
            silhouette_samples,
            candidate_curve,
            candidate_interval,
            candidate_samples,
        )
        if comparison_error:
            edge_detail["status"] = "curve_comparison_error"
            edge_detail["error"] = comparison_error
            failed_edge_count += 1
        else:
            edge_detail["max_sample_deviation_m"] = None if maximum_deviation is None else round(maximum_deviation, 12)
            if (
                closest_points_within_trim
                and maximum_deviation is not None
                and maximum_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M
            ):
                edge_detail["status"] = "raw_sample_candidate"
                matches.append(edge_index)
            else:
                edge_detail["status"] = "different_curve_or_trim_in_raw_coordinates"
        details.append(edge_detail)

    evidence["curve_face_edge_match_count"] = len(matches)
    evidence["curve_face_edge_match_indices"] = matches
    evidence["curve_face_edge_match_details"] = details
    if failed_edge_count or null_edge_count:
        evidence["curve_face_edge_match_status"] = "inconclusive_raw_sample_comparison_errors"
    elif not matches:
        evidence["curve_face_edge_match_status"] = "no_raw_sample_candidate_unverified_frame_tolerance"
    elif len(matches) == 1:
        evidence["curve_face_edge_match_status"] = "unique_raw_sample_candidate_unverified_frame_tolerance"
    else:
        evidence["curve_face_edge_match_status"] = "ambiguous_multiple_raw_sample_candidates_unverified_frame_tolerance"

    polyline_variant_indices: dict[str, list[int]] = {
        "raw_model_curve": [],
        "model_to_view_transform": [],
        "model_to_view_then_inverse_getxform": [],
    }
    polyline_variant_errors = {name: 0 for name in polyline_variant_indices}
    polyline_details: list[dict[str, Any]] = []
    candidate_data_by_index = {item[0]: item[1:] for item in candidate_data}
    if source_polyline_points is None:
        evidence["curve_face_edge_polyline_match_status"] = "not_comparable_source_polyline_unavailable"
    else:
        for edge_index, _raw_edge in edges:
            polyline_detail: dict[str, Any] = {"face_edge_index": edge_index}
            candidate_record = candidate_data_by_index.get(edge_index)
            if candidate_record is None:
                polyline_detail["status"] = "candidate_curve_data_unavailable"
                for name in polyline_variant_errors:
                    polyline_variant_errors[name] += 1
                polyline_details.append(polyline_detail)
                continue
            _candidate_curve, _candidate_interval, candidate_samples = candidate_record
            curve_to_polyline, polyline_to_curve, raw_polyline_deviation = (
                _sampled_geometry_pair_deviation_components(candidate_samples, source_polyline_points)
            )
            polyline_detail["raw_model_curve_vs_source_polyline_max_deviation_m"] = (
                None if raw_polyline_deviation is None else round(raw_polyline_deviation, 12)
            )
            polyline_detail["directional_max_deviations_m"] = {
                "raw_model_curve_vs_source_polyline": _curve_polyline_directional_deviation_record(
                    curve_to_polyline,
                    polyline_to_curve,
                )
            }
            if raw_polyline_deviation is not None and raw_polyline_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M:
                polyline_variant_indices["raw_model_curve"].append(edge_index)

            if view_transform_ready:
                transformed_candidate_samples, candidate_transform_error = _transform_sample_points(
                    candidate_samples,
                    model_to_view,
                    math_utility,
                    typed,
                )
                if candidate_transform_error or transformed_candidate_samples is None:
                    polyline_detail["status"] = "transform_error"
                    polyline_detail["error"] = candidate_transform_error or "Model-to-view samples unavailable"
                    polyline_variant_errors["model_to_view_transform"] += 1
                    polyline_variant_errors["model_to_view_then_inverse_getxform"] += 1
                    polyline_details.append(polyline_detail)
                    continue
                curve_to_polyline, polyline_to_curve, full_polyline_deviation = (
                    _sampled_geometry_pair_deviation_components(
                        transformed_candidate_samples,
                        source_polyline_points,
                    )
                )
                polyline_detail["model_to_view_transform_vs_source_polyline_max_deviation_m"] = (
                    None if full_polyline_deviation is None else round(full_polyline_deviation, 12)
                )
                polyline_detail["directional_max_deviations_m"][
                    "model_to_view_transform_vs_source_polyline"
                ] = _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
                if (
                    full_polyline_deviation is not None
                    and full_polyline_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M
                ):
                    polyline_variant_indices["model_to_view_transform"].append(edge_index)

                localized_candidate_samples: list[tuple[float, float, float]] = []
                localization_error = None
                for point in transformed_candidate_samples:
                    localized, localization_error = _drawing_space_point_to_view_space(
                        point,
                        view_to_sheet_transform,
                    )
                    if localization_error or localized is None:
                        break
                    localized_candidate_samples.append(localized)
                if localization_error:
                    polyline_detail["model_to_view_then_inverse_getxform_status"] = "not_available"
                    polyline_detail["model_to_view_then_inverse_getxform_error"] = localization_error
                    polyline_variant_errors["model_to_view_then_inverse_getxform"] += 1
                else:
                    curve_to_polyline, polyline_to_curve, localized_polyline_deviation = (
                        _sampled_geometry_pair_deviation_components(
                            localized_candidate_samples,
                            source_polyline_points,
                        )
                    )
                    polyline_detail["model_to_view_then_inverse_getxform_status"] = "compared"
                    polyline_detail["model_to_view_then_inverse_getxform_vs_source_polyline_max_deviation_m"] = (
                        None if localized_polyline_deviation is None else round(localized_polyline_deviation, 12)
                    )
                    polyline_detail["directional_max_deviations_m"][
                        "model_to_view_then_inverse_getxform_vs_source_polyline"
                    ] = _curve_polyline_directional_deviation_record(curve_to_polyline, polyline_to_curve)
                    if (
                        localized_polyline_deviation is not None
                        and localized_polyline_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M
                    ):
                        polyline_variant_indices["model_to_view_then_inverse_getxform"].append(edge_index)
                polyline_detail["status"] = "compared"
            else:
                polyline_detail["status"] = "raw_compared_transform_unavailable"
                polyline_variant_errors["model_to_view_transform"] += 1
                polyline_variant_errors["model_to_view_then_inverse_getxform"] += 1
            polyline_details.append(polyline_detail)

        evidence["curve_face_edge_polyline_match_status"] = "diagnostic_variants_reported"

    evidence["curve_face_edge_polyline_match_details"] = polyline_details
    evidence["curve_face_edge_polyline_match_variants"] = {
        variant: {
            "candidate_count": len(indices),
            "candidate_indices": indices,
            "status": "candidate_threshold_unverified" if indices else "no_candidate_or_not_comparable",
            "comparison_error_count": polyline_variant_errors[variant],
            "accepted": False,
        }
        for variant, indices in polyline_variant_indices.items()
    }

    if view_transform_ready:
        view_transform_details: list[dict[str, Any]] = []
        view_transform_matches: list[int] = []
        view_transform_error_count = 0
        candidate_data_by_index = {item[0]: item[1:] for item in candidate_data}
        for edge_index, _raw_edge in edges:
            candidate_record = candidate_data_by_index.get(edge_index)
            if candidate_record is None:
                view_transform_details.append(
                    {
                        "face_edge_index": edge_index,
                        "status": "not_comparable_candidate_data_unavailable",
                    }
                )
                view_transform_error_count += 1
                continue
            candidate_curve, candidate_interval, candidate_samples = candidate_record
            view_deviation, view_points_within_trim, view_error = _curve_interval_match_in_view_space(
                silhouette_curve,
                silhouette_interval,
                silhouette_samples,
                candidate_curve,
                candidate_interval,
                candidate_samples,
                model_to_view,
                view_to_model,
                math_utility,
                typed,
            )
            view_detail: dict[str, Any] = {"face_edge_index": edge_index}
            if view_error:
                view_detail["status"] = "transform_comparison_error"
                view_detail["error"] = view_error
                view_transform_error_count += 1
            else:
                view_detail["max_sample_deviation_m"] = None if view_deviation is None else round(view_deviation, 12)
                if (
                    view_points_within_trim
                    and view_deviation is not None
                    and view_deviation <= _SILHOUETTE_CURVE_MATCH_TOLERANCE_M
                ):
                    view_detail["status"] = "model_to_view_sample_candidate"
                    view_transform_matches.append(edge_index)
                else:
                    view_detail["status"] = "different_curve_or_trim_under_model_to_view_hypothesis"
            view_transform_details.append(view_detail)

        evidence["curve_face_edge_view_transform_match_count"] = len(view_transform_matches)
        evidence["curve_face_edge_view_transform_match_indices"] = view_transform_matches
        evidence["curve_face_edge_view_transform_match_details"] = view_transform_details
        if null_edge_count or view_transform_error_count:
            evidence["curve_face_edge_view_transform_match_status"] = "inconclusive_model_to_view_sample_comparison_errors"
        elif not view_transform_matches:
            evidence["curve_face_edge_view_transform_match_status"] = "no_model_to_view_sample_candidate_unverified_frame_tolerance"
        elif len(view_transform_matches) == 1:
            evidence["curve_face_edge_view_transform_match_status"] = "unique_model_to_view_sample_candidate_unverified_frame_tolerance"
        else:
            evidence["curve_face_edge_view_transform_match_status"] = "ambiguous_multiple_model_to_view_sample_candidates_unverified_frame_tolerance"
    return evidence


def _silhouette_face_curve_evidence(
    source_entity: Any,
    model_extension: Any,
    typed: Callable[[Any, str], Any],
    model_view: Any = None,
    math_utility: Any = None,
    source_polyline: dict[str, Any] | None = None,
    view_to_sheet_transform: dict[str, Any] | None = None,
    scan_body_edges: bool = False,
) -> dict[str, Any]:
    """Read the silhouette's associated face and curve, without reclassifying it."""
    evidence: dict[str, Any] = {
        "face_probe_status": "not_attempted",
        "face_model_mapping_status": "not_attempted",
        "curve_probe_status": "not_attempted",
        "curve_identity_status": "not_attempted",
        "curve_identity_code": None,
        "face_edge_probe_status": "not_attempted",
        "face_edge_count": None,
        "curve_face_edge_match_status": "not_attempted",
        "curve_face_edge_match_count": 0,
        "curve_face_edge_match_indices": [],
        "curve_face_edge_match_details": [],
        "curve_face_edge_match_tolerance_m": None,
        "curve_face_edge_match_sample_count": None,
        "curve_face_edge_match_method": None,
        "curve_coordinate_frame_status": "not_attempted",
        "curve_face_edge_match_tolerance_status": "not_attempted",
        "curve_face_edge_match_accepted": False,
        "face_edge_null_count": None,
        "curve_face_edge_view_transform_probe_status": "not_attempted",
        "curve_face_edge_view_transform_match_status": "not_attempted",
        "curve_face_edge_view_transform_match_count": None,
        "curve_face_edge_view_transform_match_indices": [],
        "curve_face_edge_view_transform_match_details": [],
        "curve_face_edge_view_transform_frame_status": "not_attempted",
        "curve_face_edge_view_transform_tolerance_m": None,
        "curve_face_edge_view_transform_tolerance_status": "not_attempted",
        "curve_face_edge_view_transform_match_accepted": False,
        "source_curve_polyline_frame_status": "not_attempted",
        "source_curve_polyline_frame_details": {},
        "curve_model_face_proximity": {"status": "not_attempted"},
        "curve_sampling_repeatability": {"status": "not_attempted"},
        "body_edge_candidate_scan": {"status": "not_requested"},
        "curve_face_edge_polyline_match_status": "not_attempted",
        "curve_face_edge_polyline_match_tolerance_m": None,
        "curve_face_edge_polyline_match_method": None,
        "curve_face_edge_polyline_match_details": [],
        "curve_face_edge_polyline_match_variants": {},
        "curve_face_edge_polyline_match_accepted": False,
    }
    model_face = None
    silhouette_curve = None
    try:
        silhouette_edge = typed(source_entity, "ISilhouetteEdge")
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        evidence["face_probe_status"] = "interface_error"
        evidence["face_probe_error"] = error
        evidence["curve_probe_status"] = "interface_error"
        evidence["curve_probe_error"] = error
        return evidence

    raw_face, face_error = _try_method(silhouette_edge, "GetFace")
    if face_error:
        evidence["face_probe_status"] = "error"
        evidence["face_probe_error"] = face_error
    elif raw_face is None:
        evidence["face_probe_status"] = "none"
    else:
        try:
            face = typed(raw_face, "IFace2")
        except Exception as exc:
            evidence["face_probe_status"] = "interface_error"
            evidence["face_probe_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        else:
            evidence["face_probe_status"] = "returned"
            if model_extension is None:
                evidence["face_model_mapping_status"] = "model_extension_unavailable"
            else:
                raw_model_face, mapping_error = _try_method(
                    model_extension,
                    "GetCorrespondingEntity2",
                    face,
                )
                if mapping_error:
                    evidence["face_model_mapping_status"] = "error"
                    evidence["face_model_mapping_error"] = mapping_error
                elif raw_model_face is None:
                    evidence["face_model_mapping_status"] = "not_found"
                else:
                    try:
                        model_face = typed(raw_model_face, "IFace2")
                    except Exception as exc:
                        evidence["face_model_mapping_status"] = "returned_interface_error"
                        evidence["face_model_mapping_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
                    else:
                        evidence["face_model_mapping_status"] = "mapped"

    raw_curve, curve_error = _try_method(silhouette_edge, "GetCurve")
    if curve_error:
        evidence["curve_probe_status"] = "error"
        evidence["curve_probe_error"] = curve_error
    elif raw_curve is None:
        evidence["curve_probe_status"] = "none"
    else:
        try:
            curve = typed(raw_curve, "ICurve")
        except Exception as exc:
            evidence["curve_probe_status"] = "interface_error"
            evidence["curve_probe_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        else:
            silhouette_curve = curve
            evidence["curve_probe_status"] = "returned"
            raw_identity, identity_error = _try_method(curve, "Identity")
            if identity_error:
                evidence["curve_identity_status"] = "error"
                evidence["curve_identity_error"] = identity_error
            else:
                identity_code = _integer_code(raw_identity)
                if identity_code is None:
                    evidence["curve_identity_status"] = "invalid_result"
                else:
                    evidence["curve_identity_status"] = "returned"
                    evidence["curve_identity_code"] = identity_code

    if model_face is not None and silhouette_curve is not None:
        evidence.update(
            _silhouette_curve_face_edge_evidence(
                model_face,
                silhouette_edge,
                silhouette_curve,
                typed,
                model_view=model_view,
                math_utility=math_utility,
                source_polyline=source_polyline,
                view_to_sheet_transform=view_to_sheet_transform,
            )
        )
    else:
        evidence["curve_face_edge_match_status"] = "not_attempted_dependencies_unavailable"

    if scan_body_edges:
        if model_face is not None and silhouette_curve is not None:
            evidence["body_edge_candidate_scan"] = _silhouette_body_edge_candidate_scan(
                model_face,
                silhouette_edge,
                silhouette_curve,
                typed=typed,
                model_extension=model_extension,
            )
        else:
            evidence["body_edge_candidate_scan"] = {"status": "not_attempted_dependencies_unavailable"}
    return evidence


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


def _attached_face_feature_evidence(
    face: Any,
    *,
    typed: Callable[[Any, str], Any],
    model_extension: Any,
    requested: bool,
) -> dict[str, Any]:
    """Read the feature directly returned for an attached IFace2, if requested."""
    evidence: dict[str, Any] = {
        "status": "not_requested" if not requested else "not_read",
        "method": "IAnnotation.GetAttachedEntities3 -> IFace2.GetFeature",
        "api_reference": (
            "https://help.solidworks.com/2023/English/api/sldworksapi/"
            "SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IFace2~GetFeature.html"
        ),
        "persistent_reference_api_reference": (
            "https://help.solidworks.com/2023/English/api/sldworksapi/"
            "SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~GetPersistReference3.html"
        ),
        "feature_name": None,
        "feature_type_name": None,
        "persistent_reference_base64": None,
        "persistent_reference_sha256": None,
    }
    if not requested:
        return evidence

    raw_feature, feature_error = _try_method(face, "GetFeature")
    if feature_error:
        evidence["status"] = "method_unavailable" if _api_member_missing(feature_error) else "error"
        evidence["error"] = feature_error
        return evidence
    if raw_feature is None:
        evidence["status"] = "null_return"
        return evidence
    try:
        feature = typed(raw_feature, "IFeature")
    except Exception as exc:
        evidence["status"] = "interface_error"
        evidence["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence

    raw_name, name_error = _try_attribute(feature, "Name")
    if callable(raw_name):
        try:
            raw_name = raw_name()
            name_error = None
        except Exception as exc:
            raw_name = None
            name_error = f"{type(exc).__name__}: {str(exc)[:180]}"
    raw_type_name, type_error = _try_method(feature, "GetTypeName2")
    evidence["feature_name"] = _text(raw_name)
    evidence["feature_type_name"] = _text(raw_type_name)
    if name_error:
        evidence["feature_name_read_error"] = name_error
    if type_error:
        evidence["feature_type_read_error"] = type_error

    if model_extension is None:
        evidence["persistent_reference_status"] = "model_extension_unavailable"
    else:
        raw_reference, reference_error = _try_method(model_extension, "GetPersistReference3", feature)
        if reference_error:
            evidence["persistent_reference_status"] = "error"
            evidence["persistent_reference_error"] = reference_error
        elif raw_reference is None:
            evidence["persistent_reference_status"] = "null_return"
        else:
            try:
                reference_bytes = bytes(raw_reference)
            except (TypeError, ValueError, OverflowError) as exc:
                evidence["persistent_reference_status"] = "invalid_return"
                evidence["persistent_reference_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            else:
                if reference_bytes:
                    evidence["persistent_reference_status"] = "returned"
                    evidence["persistent_reference_base64"] = base64.b64encode(reference_bytes).decode("ascii")
                    evidence["persistent_reference_sha256"] = hashlib.sha256(reference_bytes).hexdigest()
                else:
                    evidence["persistent_reference_status"] = "empty_return"

    evidence["status"] = "feature_returned"
    return evidence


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
    include_feature_evidence: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Return public face evidence and an internal comparison record."""
    evidence: dict[str, Any] = {
        "source_entity_index": source_entity_index,
        "is_cylindrical": False,
        "persistent_reference_available": False,
    }
    try:
        face = typed(raw_face, "IFace2")
    except Exception as exc:
        evidence["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence, None

    if include_feature_evidence:
        evidence["feature_link_evidence"] = _attached_face_feature_evidence(
            face,
            typed=typed,
            model_extension=model_extension,
            requested=True,
        )

    raw_reference = None
    if model_extension is not None:
        raw_reference = _safe_method(model_extension, "GetPersistReference3", face)
    evidence["persistent_reference_available"] = raw_reference is not None
    fingerprint = _persist_fingerprint(raw_reference)
    if fingerprint is not None:
        evidence["reference_fingerprint_sha256"] = fingerprint

    try:
        raw_surface, surface_error = _try_method(face, "GetSurface")
        if surface_error:
            raise ProbeError(surface_error)
        if raw_surface is None:
            raise ProbeError("IFace2.GetSurface returned None")
        surface = typed(raw_surface, "ISurface")
    except Exception as exc:
        evidence["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return evidence, None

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


def _integer_code(value: Any) -> int | None:
    number = _finite_float(value)
    if number is None:
        return None
    rounded = round(number)
    return int(rounded) if abs(number - rounded) <= 1e-9 else None


def _document_units_evidence(document: Any) -> dict[str, Any]:
    """Read the document's display-unit settings without converting measurements."""
    evidence: dict[str, Any] = {
        "method": "IModelDoc2.GetUnits",
        "status": "not_read",
        "returned_value_count": None,
        "raw_values": None,
        "field_order": [
            "length_unit_code",
            "fraction_base_code",
            "fraction_value_code",
            "significant_digits",
            "round_to_fraction_code",
        ],
        "display_units_only": True,
        "api_reference": (
            "https://help.solidworks.com/2023/English/api/sldworksapi/"
            "SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDoc2~GetUnits.html"
        ),
        "unit_code_enum_reference": (
            "https://help.solidworks.com/2018/English/api/swconst/"
            "SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swLengthUnit_e.html"
        ),
    }
    raw_units, error = _try_method(document, "GetUnits")
    if error:
        evidence["status"] = "method_unavailable" if _api_member_missing(error) else "error"
        if evidence["status"] == "error":
            evidence["error"] = error
        return evidence
    if raw_units is None:
        evidence["status"] = "null_return"
        return evidence

    values = _items(raw_units)
    evidence["returned_value_count"] = len(values)
    evidence["raw_values"] = [
        value if value is None or isinstance(value, (str, int, float, bool)) else _text(value)
        for value in values
    ]
    if len(values) != 5:
        evidence["status"] = "invalid_return_count"
        return evidence

    integer_values = [_integer_code(value) for value in values]
    if any(value is None for value in integer_values):
        evidence["status"] = "invalid_return_value"
        return evidence

    length_unit_code = integer_values[0]
    length_unit = _DOCUMENT_LENGTH_UNITS.get(length_unit_code)
    evidence.update(
        {
            "status": "returned",
            "length_unit_code": length_unit_code,
            "length_unit_name": length_unit["name"] if length_unit is not None else None,
            "length_unit_symbol": length_unit["symbol"] if length_unit is not None else None,
            "fraction_base_code": integer_values[1],
            "fraction_value_code": integer_values[2],
            "significant_digits": integer_values[3],
            "round_to_fraction_code": integer_values[4],
        }
    )
    return evidence


def _constant_integer(constants: Any, name: str) -> int | None:
    """Read a SolidWorks constant from the generated swconst type-library module."""
    if constants is None:
        return None
    raw_value, error = _try_attribute(constants, name)
    return None if error else _integer_code(raw_value)


def _tolerance_type_names(type_code: int | None, constants: Any) -> list[str]:
    if type_code is None or constants is None:
        return []
    return [
        name
        for name in _TOLERANCE_TYPE_CONSTANT_NAMES
        if _constant_integer(constants, name) == type_code
    ]


def _boolean_api_evidence(
    target: Any,
    member_name: str,
    *,
    method_label: str,
    is_method: bool,
) -> dict[str, Any]:
    """Read a boolean API member without losing COM failures or coercing guesses."""
    evidence: dict[str, Any] = {
        "method": method_label,
        "read_status": "unavailable" if target is None else "not_read",
        "value": None,
    }
    if target is None:
        return evidence
    if is_method:
        value, error = _try_method(target, member_name)
    else:
        value, error = _try_attribute(target, member_name)
    if error:
        evidence["read_status"] = "error"
        evidence["error"] = error
        return evidence
    if isinstance(value, bool):
        evidence["read_status"] = "returned"
        evidence["value"] = value
        return evidence
    if isinstance(value, int) and value in {-1, 0, 1}:
        evidence["read_status"] = "returned"
        evidence["value"] = value != 0
        return evidence
    evidence["read_status"] = "invalid_return"
    evidence["returned_type"] = type(value).__name__
    return evidence


def _dimension_reference_evidence(display: Any, dimension: Any) -> dict[str, Any]:
    """Read reference and parenthesis indicators without changing them.

    IsReferenceDim and IsReference are retained as semantic role flags;
    ShowParenthesis is a separate formatting setting indicating whether
    parentheses are displayed and is accessed through its getter only. A
    false formatting setting does not itself mean the dimension is non-reference.

    https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~IsReferenceDim.html
    https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDimension~IsReference.html
    https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~ShowParenthesis.html
    """
    reads = {
        "display_dimension_is_reference": _boolean_api_evidence(
            display,
            "IsReferenceDim",
            method_label="IDisplayDimension.IsReferenceDim",
            is_method=True,
        ),
        "dimension_is_reference": _boolean_api_evidence(
            dimension,
            "IsReference",
            method_label="IDimension.IsReference",
            is_method=True,
        ),
        "show_parenthesis": _boolean_api_evidence(
            display,
            "ShowParenthesis",
            method_label="IDisplayDimension.ShowParenthesis getter",
            is_method=False,
        ),
    }
    available = sum(item["read_status"] == "returned" for item in reads.values())
    evidence = {
        "status": "returned" if available == len(reads) else "partial" if available else "unavailable",
        **reads,
    }
    return evidence


def _tolerance_bound_evidence(tolerance: Any, method_name: str) -> dict[str, Any]:
    """Read a signed tolerance deviation and its official validity status.

    GetMinValue2/GetMaxValue2 return tolerance values, not absolute nominal
    limits; each value is preserved in system units and normalized downstream.
    https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDimensionTolerance~GetMinValue2.html
    https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDimensionTolerance~GetMaxValue2.html
    """
    value, error = _try_method(tolerance, method_name)
    record: dict[str, Any] = {
        "method": f"IDimensionTolerance.{method_name}",
        "read_status": "error" if error else "returned",
        "validity_code": None,
        "system_value": None,
        "value_semantics": "signed_deviation_from_nominal",
        "valid": False,
    }
    if error:
        record["error"] = error
        return record

    values = _items(value)
    if len(values) >= 2:
        record["validity_code"] = _integer_code(values[0])
        record["system_value"] = _finite_float(values[1])
    elif len(values) == 1:
        record["system_value"] = _finite_float(values[0])
    if record["validity_code"] is not None:
        record["validity_status"] = "valid" if record["validity_code"] == 0 else "invalid"
        record["valid"] = record["validity_code"] == 0 and record["system_value"] is not None
    else:
        record["validity_status"] = "not_returned"
    return record


def _fit_designation_evidence(tolerance: Any) -> dict[str, Any]:
    """Read the text-only hole/shaft fit designations exposed by IDimensionTolerance."""
    reads: dict[str, dict[str, Any]] = {}
    for key, method_name in (
        ("hole", "GetHoleFitValue"),
        ("shaft", "GetShaftFitValue"),
    ):
        raw_value, error = _try_method(tolerance, method_name)
        read: dict[str, Any] = {
            "method": f"IDimensionTolerance.{method_name}",
            "read_status": "error" if error else "null_return" if raw_value is None else "not_text_return",
        }
        if error:
            read["error"] = error
        elif isinstance(raw_value, str):
            read["read_status"] = "returned"
            read["designation"] = raw_value
        elif raw_value is not None:
            read["returned_type"] = type(raw_value).__name__
        reads[key] = read

    statuses = [item["read_status"] for item in reads.values()]
    status = "returned" if all(item in {"returned", "null_return"} for item in statuses) else "partial"
    return {
        "status": status,
        "hole_fit": reads["hole"],
        "shaft_fit": reads["shaft"],
        "numeric_limits_inferred": False,
    }


def _dimension_tolerance_evidence(
    dimension: Any,
    *,
    typed: Callable[[Any, str], Any],
    constants: Any,
) -> tuple[dict[str, Any], list[str]]:
    evidence: dict[str, Any] = {
        "status": "dimension_unavailable" if dimension is None else "not_read",
        "type_code": None,
        "type_names": [],
        "type_name_mapping_status": "unavailable" if constants is None else "not_read",
        "minimum": None,
        "maximum": None,
        "bounds_value_semantics": "signed_deviation_from_nominal",
        "bounds_unit_note": "Unités système SolidWorks : mètres pour les longueurs, radians pour les angles.",
        "source_methods": [
            "IDimension.Tolerance",
            "IDimensionTolerance.Type",
            "IDimensionTolerance.GetMinValue2",
            "IDimensionTolerance.GetMaxValue2",
        ],
    }
    warnings: list[str] = []
    if dimension is None:
        return evidence, warnings

    raw_tolerance, tolerance_error = _try_attribute(dimension, "Tolerance")
    if tolerance_error:
        evidence["status"] = "property_error"
        evidence["error"] = tolerance_error
        warnings.append(f"Lecture de IDimension.Tolerance impossible: {tolerance_error}")
        return evidence, warnings
    if raw_tolerance is None:
        evidence["status"] = "null_return"
        return evidence, warnings

    try:
        tolerance = typed(raw_tolerance, "IDimensionTolerance")
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        evidence["status"] = "interface_error"
        evidence["error"] = error
        warnings.append(f"Typage de IDimensionTolerance impossible: {error}")
        return evidence, warnings

    raw_type, type_error = _try_attribute(tolerance, "Type")
    if type_error:
        evidence["type_read_status"] = "error"
        evidence["type_error"] = type_error
        warnings.append(f"Lecture de IDimensionTolerance.Type impossible: {type_error}")
    else:
        evidence["type_read_status"] = "returned"
        evidence["type_code"] = _integer_code(raw_type)
        evidence["type_names"] = _tolerance_type_names(evidence["type_code"], constants)
        evidence["type_name_mapping_status"] = (
            "matched" if evidence["type_names"] else "not_found"
        ) if constants is not None else "unavailable"

    evidence["minimum"] = _tolerance_bound_evidence(tolerance, "GetMinValue2")
    evidence["maximum"] = _tolerance_bound_evidence(tolerance, "GetMaxValue2")
    fit_designation_evidence = None
    # The targeted reports use the swTolFIT/swTolMETRIC alias (code 7); do not
    # extend this read to the other fit variants without native validation.
    if evidence["type_code"] == 7:
        fit_designation_evidence = _fit_designation_evidence(tolerance)
        evidence["fit_designation_evidence"] = fit_designation_evidence
        evidence["source_methods"].extend(
            ["IDimensionTolerance.GetHoleFitValue", "IDimensionTolerance.GetShaftFitValue"]
        )
    bounds = (evidence["minimum"], evidence["maximum"])
    evidence["status"] = (
        "returned"
        if evidence.get("type_read_status") == "returned"
        and all(bound["read_status"] == "returned" for bound in bounds)
        and (fit_designation_evidence is None or fit_designation_evidence["status"] == "returned")
        else "partial"
    )

    if fit_designation_evidence is not None:
        for key in ("hole_fit", "shaft_fit"):
            read = fit_designation_evidence[key]
            if read["read_status"] == "error":
                warnings.append(f"Lecture de {read['method']} impossible: {read['error']}")
            elif read["read_status"] == "not_text_return":
                warnings.append(f"{read['method']} n'a pas retourné une chaîne de désignation.")
    if any(bound["read_status"] == "error" for bound in bounds):
        for bound in bounds:
            if bound["read_status"] == "error":
                warnings.append(f"Lecture de {bound['method']} impossible: {bound['error']}")
    elif evidence["type_code"] is None and evidence.get("type_read_status") == "returned":
        warnings.append("IDimensionTolerance.Type a retourné un code non entier ou illisible.")
    elif evidence["type_names"] and not set(evidence["type_names"]).intersection(
        {"swTolNONE", "swTolBASIC", "swTolBLOCK", "swTolGeneral"}
    ) and not all(bound["valid"] for bound in bounds):
        symmetric_maximum_value = _finite_float(evidence["maximum"].get("system_value"))
        symmetric_upper_only = (
            evidence["type_code"] == 4
            and symmetric_maximum_value is not None
            and symmetric_maximum_value >= 0
            and evidence["minimum"].get("read_status") == "returned"
            and evidence["minimum"].get("validity_code") == 1
            and evidence["minimum"].get("valid") is False
            and evidence["maximum"].get("read_status") == "returned"
            and evidence["maximum"].get("validity_code") == 0
            and evidence["maximum"].get("valid") is True
        )
        if not symmetric_upper_only:
            warnings.append(
                "Type de tolérance présent, mais les deux bornes numériques ne sont pas déclarées valides par SolidWorks."
            )
    elif evidence["type_code"] is not None and not evidence["type_names"]:
        warnings.append(
            "Type de tolérance conservé comme code brut; aucun nom n'a pu être établi depuis les constantes swconst."
        )
    return evidence, warnings


def _read_integer_user_preference(
    target: Any,
    *,
    method_name: str,
    method_label: str,
    preference_name: str,
    constants: Any,
    option_name: str | None = None,
    value_constant_names: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Read one integer preference while preserving enum and COM read failures."""
    record: dict[str, Any] = {
        "method": method_label,
        "preference_name": preference_name,
        "preference_code": None,
        "option_name": option_name,
        "option_code": None,
        "status": "not_read",
        "value_code": None,
        "value_name": None,
    }
    preference_code = _constant_integer(constants, preference_name)
    if preference_code is None:
        record["status"] = "preference_constant_unavailable"
        return record
    record["preference_code"] = preference_code

    arguments = [preference_code]
    if option_name is not None:
        option_code = _constant_integer(constants, option_name)
        if option_code is None:
            record["status"] = "option_constant_unavailable"
            return record
        record["option_code"] = option_code
        arguments.append(option_code)

    raw_value, read_error = _try_method(target, method_name, *arguments)
    if read_error:
        record["status"] = "read_error"
        record["read_error"] = read_error
        return record
    value_code = _integer_code(raw_value)
    if value_code is None:
        record["status"] = "invalid_value"
        return record

    record["status"] = "returned"
    record["value_code"] = value_code
    for constant_name in value_constant_names:
        if _constant_integer(constants, constant_name) == value_code:
            record["value_name"] = constant_name
            break
    return record


def _hidden_line_style_preferences(
    application: Any,
    drawing_document: Any,
    *,
    constants: Any,
    constants_error: str | None = None,
    typed: Callable[[Any, str], Any],
) -> dict[str, Any]:
    """Read system and drawing-default hidden-line style preferences only."""
    system_preference = _read_integer_user_preference(
        application,
        method_name="GetUserPreferenceIntegerValue",
        method_label="ISldWorks.GetUserPreferenceIntegerValue",
        preference_name="swEdgesHiddenEdgeDisplay",
        constants=constants,
        value_constant_names=(
            "swEdgesHiddenEdgeDisplaySolid",
            "swEdgesHiddenEdgeDisplayDashed",
        ),
    )
    system_preference["scope"] = "SOLIDWORKS system option; not asserted to control drawing-view HLV rendering"

    document_defaults: dict[str, Any] = {
        "source_interface": "IModelDocExtension",
        "option_name": "swDetailingNoOptionSpecified",
        "scope": "drawing document defaults; component/entity-specific line-font overrides may differ",
        "status": "not_read",
        "hidden_edges_style": {},
        "visible_edges_style": {},
    }
    raw_extension, extension_error = _try_attribute(drawing_document, "Extension")
    extension = None
    if extension_error:
        document_defaults["status"] = "extension_read_error"
        document_defaults["read_error"] = extension_error
    elif raw_extension is None:
        document_defaults["status"] = "extension_unavailable"
    else:
        try:
            extension = typed(raw_extension, "IModelDocExtension")
        except Exception as exc:
            document_defaults["status"] = "extension_interface_error"
            document_defaults["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"

    if extension is not None:
        document_defaults["hidden_edges_style"] = _read_integer_user_preference(
            extension,
            method_name="GetUserPreferenceInteger",
            method_label="IModelDocExtension.GetUserPreferenceInteger",
            preference_name="swLineFontHiddenEdgesStyle",
            constants=constants,
            option_name="swDetailingNoOptionSpecified",
            value_constant_names=tuple(_SW_LINE_STYLE_CONSTANT_NAMES.values()),
        )
        document_defaults["visible_edges_style"] = _read_integer_user_preference(
            extension,
            method_name="GetUserPreferenceInteger",
            method_label="IModelDocExtension.GetUserPreferenceInteger",
            preference_name="swLineFontVisibleEdgesStyle",
            constants=constants,
            option_name="swDetailingNoOptionSpecified",
            value_constant_names=tuple(_SW_LINE_STYLE_CONSTANT_NAMES.values()),
        )
        style_statuses = (
            document_defaults["hidden_edges_style"]["status"],
            document_defaults["visible_edges_style"]["status"],
        )
        document_defaults["status"] = (
            "returned" if all(status == "returned" for status in style_statuses) else "partial"
        )

    if constants_error:
        constants_status = "read_error"
    elif constants is None:
        constants_status = "unavailable"
    else:
        constants_status = "loaded"

    statuses = [system_preference["status"], document_defaults["status"]]
    if all(status == "returned" for status in statuses):
        overall_status = "returned"
    elif any(status == "returned" for status in statuses):
        overall_status = "partial"
    else:
        overall_status = "unavailable"

    evidence: dict[str, Any] = {
        "read_only": True,
        "status": overall_status,
        "enum_source": "SOLIDWORKS Constant type library (swconst.tlb)",
        "enum_library_status": constants_status,
        "application_system_option": system_preference,
        "drawing_document_defaults": document_defaults,
        "limitations": [
            "The system option swEdgesHiddenEdgeDisplay is reported separately and is not treated as proof of a drawing-view hidden-line rendering mode.",
            "Document line-font preferences are defaults; component or entity overrides can differ. GetPolylines7 line styles remain the per-polyline API output.",
            "A preference value does not identify which model edges are hidden, prove that a hidden edge is present, or establish what was rendered in the drawing view.",
        ],
    }
    if constants_error:
        evidence["enum_library_error"] = constants_error
    return evidence


def _polyline_source_association(
    source_entities: list[Any],
    polylines: list[dict[str, Any]],
    *,
    source_truncated: bool,
    typed: Callable[[Any, str], Any],
) -> dict[str, Any]:
    """Expose GetPolylines7's documented positional entity/polyline association."""
    if source_truncated:
        association_status = "not_proven_source_buffer_truncated"
    elif len(source_entities) == len(polylines):
        association_status = "documented_positional_alignment"
    else:
        association_status = "not_proven_array_count_mismatch"

    entity_type_counts: dict[str, int] = {}
    null_entity_count = sum(raw_entity is None for raw_entity in source_entities)
    silhouette_entity_count = 0
    non_null_entity_count = sum(raw_entity is not None for raw_entity in source_entities)
    for polyline_index, polyline in enumerate(polylines):
        has_source_slot = polyline_index < len(source_entities)
        raw_entity = source_entities[polyline_index] if has_source_slot else None
        if not has_source_slot:
            entry_status = "source_array_index_unavailable"
            type_status = "not_attempted_no_source_slot"
        elif raw_entity is None:
            entry_status = "null_source_array_entry"
            type_status = "not_applicable_null"
        else:
            entry_status = "entity_returned_at_index"
            try:
                source_ientity = typed(raw_entity, "IEntity")
            except Exception as exc:
                type_status = "interface_error"
                type_error = f"{type(exc).__name__}: {str(exc)[:180]}"
            else:
                raw_type_code, type_error = _try_method(source_ientity, "GetType")
                type_code = _integer_code(raw_type_code)
                if type_error:
                    type_status = "read_error"
                elif type_code is None:
                    type_status = "invalid_value"
                else:
                    type_status = "returned"
                    polyline["source_entity_type_code"] = type_code
                    polyline["source_entity_type_name"] = _entity_type_name(type_code)
                    type_key = str(type_code)
                    entity_type_counts[type_key] = entity_type_counts.get(type_key, 0) + 1
                    if type_code == _SW_SEL_SILHOUETTES:
                        silhouette_entity_count += 1
            if type_error:
                polyline["source_entity_type_read_error"] = type_error

        polyline["source_entity_index"] = polyline_index if has_source_slot else None
        polyline["source_entity_association_status"] = association_status
        polyline["source_entity_entry_status"] = entry_status
        polyline["source_entity_available"] = bool(has_source_slot and raw_entity is not None)
        polyline["source_entity_type_status"] = type_status

    return {
        "method": "IView.GetPolylines7",
        "association_basis": "The returned source-entity array and polyline-data records correspond by array index, as documented; no geometric reassignment is used.",
        "status": association_status,
        "polyline_count": len(polylines),
        "source_entity_count": len(source_entities),
        "non_null_source_entity_count": non_null_entity_count,
        "null_source_entity_entry_count": null_entity_count,
        "source_entity_type_code_counts_for_decoded_polylines": entity_type_counts,
        "silhouette_edge_entity_count_for_decoded_polylines": silhouette_entity_count,
        "limitations": [
            "The API documents null source-entity entries for some silhouette-rendering polylines; a null slot carries no source object or topological identity.",
            "A returned ISilhouetteEdge is directly associated with its same-index polyline but is not thereby mapped to a persistent model IEdge.",
        ],
    }


def _split_view_polyline_result(value: Any) -> tuple[Any, Any, str | None]:
    """Split GetPolylines7's returned entities and its polyline-data out value."""
    if not isinstance(value, (tuple, list)) or len(value) < 2:
        return None, None, "GetPolylines7 n'a pas renvoyé les tableaux d'entités et de lignes attendus."

    first, second = value[0], value[1]
    first_values = _items(first)
    second_values = _items(second)
    first_numeric = bool(first_values) and all(_finite_float(item) is not None for item in first_values)
    second_numeric = bool(second_values) and all(_finite_float(item) is not None for item in second_values)

    # The documented COM order is (model edges/silhouettes, polyline doubles).
    # Some wrappers expose the numeric SAFEARRAY first, so detect that shape too.
    if first_numeric and not second_numeric:
        return second, first, None
    return first, second, None


def _parse_view_polyline_data(raw_data: Any) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Decode the documented GetPolylines7 variable-length records.

    Each record is [type, geometry-data-size, geometry-data, color, line-style,
    line-font, line-weight, layer-id, layer-override, point-count, XYZ points].
    SolidWorks reports lengths in metres; emitted coordinates are millimetres.
    """
    raw_values = _items(raw_data)
    values: list[float] = []
    for index, raw_value in enumerate(raw_values):
        number = _finite_float(raw_value)
        if number is None:
            return [], [f"GetPolylines7: valeur non numérique à l'index {index}."], False
        values.append(number)

    polylines: list[dict[str, Any]] = []
    warnings: list[str] = []
    offset = 0
    truncated = False
    while offset < len(values):
        remaining_count = len(values) - offset
        if remaining_count < 9:
            if all(abs(values[index]) <= 1e-12 for index in range(offset, len(values))):
                break
            warnings.append(f"GetPolylines7: enregistrement tronqué à l'offset {offset}.")
            break

        geometry_type = _integer_code(values[offset])
        geometry_data_size = _integer_code(values[offset + 1])
        if geometry_type is None or geometry_data_size is None or not 0 <= geometry_data_size <= 64:
            warnings.append(f"GetPolylines7: en-tête invalide à l'offset {offset}.")
            break

        point_count_offset = offset + 8 + geometry_data_size
        if point_count_offset >= len(values):
            warnings.append(f"GetPolylines7: nombre de points absent à l'offset {offset}.")
            break
        point_count = _integer_code(values[point_count_offset])
        if point_count is None or point_count < 0:
            warnings.append(f"GetPolylines7: nombre de points invalide à l'offset {offset}.")
            break
        if point_count == 0 and not any(abs(values[index]) > 1e-12 for index in range(offset, len(values))):
            break

        record_size = 9 + geometry_data_size + 3 * point_count
        record_end = offset + record_size
        if record_end > len(values):
            warnings.append(f"GetPolylines7: coordonnées incomplètes à l'offset {offset}.")
            break

        metadata_offset = offset + 2 + geometry_data_size
        line_style = _integer_code(values[metadata_offset + 1])
        line_font = _integer_code(values[metadata_offset + 2])
        line_weight = _finite_float(values[metadata_offset + 3])
        points_offset = point_count_offset + 1
        points = [
            [round(values[index] * 1000, 6) for index in range(point_index, point_index + 3)]
            for point_index in range(points_offset, record_end, 3)
        ]
        polylines.append(
            {
                "polyline_index": len(polylines),
                "geometry_type_code": geometry_type,
                "geometry_type": {0: "polyline", 1: "arc_or_circle"}.get(geometry_type, "other_or_unknown"),
                "line_color": _integer_code(values[metadata_offset]),
                "line_style_code": line_style,
                "line_font_code": line_font,
                "line_weight": line_weight,
                "layer_id": _integer_code(values[metadata_offset + 4]),
                "layer_override": _integer_code(values[metadata_offset + 5]),
                "point_count": point_count,
                "points_view_mm": points,
            }
        )
        offset = record_end
        if len(polylines) >= _MAX_VIEW_POLYLINES_PER_VIEW and offset < len(values):
            warnings.append(
                f"GetPolylines7: limite de {_MAX_VIEW_POLYLINES_PER_VIEW} lignes atteinte; données restantes ignorées."
            )
            truncated = True
            break

    return polylines, warnings, truncated


def _view_to_sheet_transform(view: Any) -> dict[str, Any] | None:
    """Read the view-origin/scale transform used to place view-space XY on sheet."""
    raw_transform = _safe_method(view, "GetXform")
    values = [_finite_float(item) for item in _items(raw_transform)]
    if len(values) < 3 or any(item is None for item in values[:3]):
        return None
    return {
        "origin_sheet_mm": [round(float(values[0]) * 1000, 6), round(float(values[1]) * 1000, 6)],
        "scale": round(float(values[2]), 9),
        "xy_mapping": "sheet_xy_mm = origin_sheet_mm + points_view_mm_xy * scale",
    }


def _model_to_view_transform(view: Any) -> dict[str, Any] | None:
    """Capture the documented 3x3 rotation, translation, and scale tuple."""
    raw_transform = _safe_method(view, "GetViewXform")
    values = [_finite_float(item) for item in _items(raw_transform)]
    if len(values) < 13 or any(item is None for item in values[:13]):
        return None
    return {
        "rotation_3x3": [
            [round(float(values[row * 3 + column]), 12) for column in range(3)]
            for row in range(3)
        ],
        "translation_mm": [round(float(values[index]) * 1000, 6) for index in range(9, 12)],
        "scale": round(float(values[12]), 12),
    }


def _view_context_record(
    *,
    context_id: str,
    sheet_index: int,
    view_index: int,
    sheet: str,
    view_name: str,
    view_kind: str,
    view_to_sheet_transform: dict[str, Any] | None,
    model_to_view_transform: dict[str, Any] | None,
) -> dict[str, Any]:
    """Keep actual view transforms separate from raw annotation positions."""
    return {
        "view_context_id": context_id,
        "sheet_index": sheet_index,
        "view_index": view_index,
        "sheet": sheet,
        "view": view_name,
        "view_kind": view_kind,
        "view_to_sheet_transform_evidence": {
            "method": "IView.GetXform",
            "read_status": "returned" if view_to_sheet_transform is not None else "unavailable_or_unusable",
            "data": view_to_sheet_transform,
        },
        "model_to_view_transform_evidence": {
            "method": "IView.GetViewXform",
            "read_status": (
                "not_applicable_sheet_view"
                if view_kind == "sheet"
                else "returned" if model_to_view_transform is not None else "unavailable_or_unusable"
            ),
            "data": model_to_view_transform,
        },
        "limitations": [
            "Les transformations de vue ne sont pas appliquées à IAnnotation.GetPosition par la sonde.",
            "La présence d'une transformation ne démontre pas à elle seule le repère de la position d'annotation ni son alignement avec une page PDF.",
        ],
    }


def _colorref_fields(value: Any) -> dict[str, Any]:
    """Preserve COLORREF and decode explicit RGB without guessing defaults."""
    colorref = _integer_code(value)
    if colorref is None:
        return {"colorref": None, "color_rgb": None, "color_is_default": None}
    if colorref in (0, -1):
        return {"colorref": colorref, "color_rgb": None, "color_is_default": True}
    color = colorref & 0xFFFFFF
    return {
        "colorref": colorref,
        "color_rgb": [color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF],
        "color_is_default": False,
    }


def _point_mm(values: list[Any]) -> list[float | None]:
    return [
        None if (number := _finite_float(value)) is None else round(number * 1000, 6)
        for value in values
    ]


def _view_geometry_style(values: list[Any]) -> dict[str, Any]:
    color = _colorref_fields(values[0] if values else None)
    line_style = _integer_code(values[2] if len(values) > 2 else None)
    line_weight = _integer_code(values[3] if len(values) > 3 else None)
    return {
        **color,
        "line_type_code": _integer_code(values[1] if len(values) > 1 else None),
        "line_style_index": line_style,
        "line_style_name": _SW_LINE_STYLE_NAMES.get(line_style),
        "line_weight_code": line_weight,
        "line_weight_name": _SW_LINE_WEIGHT_NAMES.get(line_weight),
        "layer_id": _integer_code(values[4] if len(values) > 4 else None),
        "layer_override": _integer_code(values[5] if len(values) > 5 else None),
    }


def _view_geometry_record(values: list[float | None], *, kind: str, index: int) -> dict[str, Any]:
    record: dict[str, Any] = {"index": index, **_view_geometry_style(values[:6])}
    record["start_point_view_mm"] = _point_mm(values[6:9])
    record["end_point_view_mm"] = _point_mm(values[9:12])
    if kind == "arc":
        record["center_point_view_mm"] = _point_mm(values[12:15])
        record["rotation_direction_code"] = _integer_code(values[15] if len(values) > 15 else None)
    return record


def _flat_view_geometry_evidence(
    view: Any,
    *,
    kind: str,
    method_name: str,
    method_args: tuple[Any, ...],
    count_method: str,
    count_args: tuple[Any, ...],
) -> dict[str, Any]:
    """Decode the fixed-width records returned by GetLines4 or GetArcs4."""
    stride = 12 if kind == "line" else 16
    evidence: dict[str, Any] = {
        "source_method": method_name,
        "status": "not_read",
        "reported_count": None,
        "record_count": 0,
        "coordinate_space": "drawing_view",
        "coordinate_units": "millimeters",
        "records": [],
        "warnings": [],
    }

    raw_count, count_error = _try_method(view, count_method, *count_args)
    if count_error:
        evidence["warnings"].append(f"Lecture de {count_method} impossible: {count_error}")
    else:
        reported_count = _integer_code(raw_count)
        if reported_count is None or reported_count < 0:
            evidence["warnings"].append(f"{count_method} a renvoyé un compte invalide.")
        else:
            evidence["reported_count"] = reported_count

    raw_data, read_error = _try_method(view, method_name, *method_args)
    if read_error:
        evidence["status"] = "read_error"
        evidence["warnings"].append(f"Lecture de {method_name} impossible: {read_error}")
        return evidence
    if raw_data is None:
        if evidence["reported_count"] == 0:
            evidence["status"] = "empty"
        else:
            evidence["status"] = "null_return"
            evidence["warnings"].append(f"{method_name} a retourné None.")
        return evidence

    raw_values = _items(raw_data)
    if not raw_values:
        if evidence["reported_count"] not in (None, 0):
            evidence["status"] = "partial"
            evidence["warnings"].append(
                f"{count_method} annonce {evidence['reported_count']} éléments, mais {method_name} n'a retourné aucune donnée."
            )
        else:
            evidence["status"] = "empty"
        return evidence

    full_record_count, trailing_count = divmod(len(raw_values), stride)
    values = [_finite_float(value) for value in raw_values]
    if trailing_count:
        evidence["warnings"].append(
            f"{method_name}: {trailing_count} valeur(s) surnuméraire(s) ne forment pas un enregistrement {kind} complet."
        )
    if evidence["reported_count"] is not None and evidence["reported_count"] != full_record_count:
        evidence["warnings"].append(
            f"{count_method} annonce {evidence['reported_count']} éléments, mais les données contiennent {full_record_count} enregistrements complets."
        )

    decoded_count = min(full_record_count, _MAX_VIEW_SKETCH_ENTITIES_PER_VIEW)
    for index in range(decoded_count):
        start = index * stride
        record_values = values[start : start + stride]
        if any(value is None for value in record_values):
            evidence["warnings"].append(f"{method_name}: valeur non numérique dans l'enregistrement {index}.")
        evidence["records"].append(_view_geometry_record(record_values, kind=kind, index=index))
    evidence["record_count"] = len(evidence["records"])
    if decoded_count < full_record_count:
        evidence["warnings"].append(
            f"{method_name}: limite de {_MAX_VIEW_SKETCH_ENTITIES_PER_VIEW} enregistrements atteinte; données restantes ignorées."
        )
    evidence["status"] = "partial" if evidence["warnings"] and (
        trailing_count or decoded_count != full_record_count or any(value is None for value in values)
        or (evidence["reported_count"] is not None and evidence["reported_count"] != full_record_count)
    ) else "returned"
    return evidence


def _hidden_edge_evidence(view: Any, *, model_extension: Any, typed: Callable[[Any, str], Any]) -> dict[str, Any]:
    """Read IView.HiddenEdges through its getter only; never assign the property."""
    evidence: dict[str, Any] = {
        "source_property": "IView.HiddenEdges",
        "access": "getter_only",
        "status": "not_read",
        "edge_count": 0,
        "edges": [],
        "warnings": [],
    }
    raw_edges, read_error = _try_attribute(view, "HiddenEdges")
    if read_error:
        evidence["status"] = "read_error"
        evidence["warnings"].append(f"Lecture du getter IView.HiddenEdges impossible: {read_error}")
        return evidence
    if raw_edges is None:
        evidence["status"] = "null_return"
        evidence["warnings"].append("Le getter IView.HiddenEdges a retourné None.")
        return evidence

    items = _items(raw_edges)
    if not items:
        evidence["status"] = "empty"
        return evidence

    partial = False
    evidence["edge_count"] = len(items)
    for index, raw_edge in enumerate(items[:_MAX_VIEW_SKETCH_ENTITIES_PER_VIEW]):
        record: dict[str, Any] = {"index": index, "is_null": raw_edge is None}
        if raw_edge is None:
            partial = True
            evidence["warnings"].append(f"IView.HiddenEdges: entrée nulle à l'index {index}.")
            evidence["edges"].append(record)
            continue
        try:
            edge = typed(raw_edge, "IEdge")
        except Exception as exc:
            partial = True
            record["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            evidence["warnings"].append(f"IView.HiddenEdges: arête illisible à l'index {index}.")
            evidence["edges"].append(record)
            continue

        record["edge_interface_available"] = True
        raw_reference = None
        if model_extension is not None:
            raw_reference, reference_error = _try_method(model_extension, "GetPersistReference3", edge)
            if reference_error:
                record["persistent_reference_read_error"] = reference_error
            record["persistent_reference_available"] = raw_reference is not None
            fingerprint = _persist_fingerprint(raw_reference)
            if fingerprint is not None:
                record["reference_fingerprint_sha256"] = fingerprint
        else:
            record["persistent_reference_available"] = False
        evidence["edges"].append(record)

    if len(items) > _MAX_VIEW_SKETCH_ENTITIES_PER_VIEW:
        partial = True
        evidence["warnings"].append(
            f"IView.HiddenEdges: limite de {_MAX_VIEW_SKETCH_ENTITIES_PER_VIEW} arêtes atteinte; entrées restantes ignorées."
        )
    evidence["status"] = "partial" if partial else "returned"
    return evidence


def _component2_name(raw_component: Any, typed: Callable[[Any, str], Any]) -> str | None:
    if raw_component is None:
        return None
    try:
        component = typed(raw_component, "IComponent2")
    except Exception:
        return None
    return _text(_safe_attribute(component, "Name2")) or _text(_safe_method(component, "GetName2"))


def _model_entity_for_view_edge(
    edge: Any,
    *,
    model_extension: Any,
    referenced_model_kind: str | None,
    typed: Callable[[Any, str], Any],
) -> tuple[Any, str | None]:
    """Map a part-view proxy and type its corresponding model edge before persisting."""
    if referenced_model_kind != "part":
        return edge, None
    raw_model_edge, mapping_error = _try_method(model_extension, "GetCorrespondingEntity2", edge)
    if mapping_error or raw_model_edge is None:
        return raw_model_edge, mapping_error
    try:
        return typed(raw_model_edge, "IEdge"), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"


def _hlv_edge_visibility_comparison(
    view: Any,
    *,
    source_entities: list[Any],
    polylines: list[dict[str, Any]],
    display_mode_code: int | None,
    referenced_model_kind: str | None,
    model_extension: Any,
    typed: Callable[[Any, str], Any],
    math_utility: Any = None,
    view_to_sheet_transform: dict[str, Any] | None = None,
    source_truncated: bool = False,
    unavailable_status: str | None = None,
    scan_silhouette_body_edges: bool = False,
) -> dict[str, Any]:
    """Compare GetPolylines7 source edges with edges returned as visible in HLV.

    The result distinguishes source edges absent from GetVisibleEntities2 from
    owners absent from GetVisibleComponents. Neither candidate state proves
    hidden-line rendering, and partially obscured segments cannot be classified.
    """
    comparison_methods = ["IView.GetVisibleComponents", "IView.GetVisibleEntities2"]
    if referenced_model_kind == "part":
        comparison_methods.append("IModelDocExtension.GetCorrespondingEntity2")

    identity_context = {
        "part": "referenced_part_model_extension",
        "assembly": "referenced_assembly_model_extension",
    }.get(referenced_model_kind, "referenced_model_extension")
    evidence: dict[str, Any] = {
        "source_method": "IView.GetPolylines7",
        "comparison_methods": comparison_methods,
        "entity_mapping_method": "IModelDocExtension.GetCorrespondingEntity2" if referenced_model_kind == "part" else None,
        "identity_method": "IModelDocExtension.IsSamePersistentID",
        "identity_reference_context": identity_context,
        "silhouette_body_edge_candidate_scan_requested": scan_silhouette_body_edges,
        "positive_control": {
            "status": "not_run",
            "reference_source": "IView.GetVisibleEntities2 edge (known visible by API contract)",
            "reference_api_check": {
                "status": "not_run",
                "method": "IModelDocExtension.GetPersistReference3 + IsSamePersistentID",
                "check": "compare two separately acquired persistent references for the same mapped model edge in one model extension",
            },
            "known_visible_edge_match": {
                "status": "not_run",
                "method": "IModelDocExtension.IsSamePersistentID",
                "check": "verify that a GetVisibleEntities2 edge also occurs among GetPolylines7 source entities in the same model context",
            },
        },
        "status": "not_run",
        "display_mode_code": display_mode_code,
        "referenced_model_kind": referenced_model_kind,
        "source_polyline_count": len(polylines),
        "source_entity_count": len(source_entities),
        "visible_component_source": None,
        "visible_component_count": 0,
        "visible_edge_count": 0,
        "visible_edge_reference_count": 0,
        "visible_model_entity_count": 0,
        "source_model_entity_count": 0,
        "persistent_identity_comparison_count": 0,
        "persistent_identity_comparison_limit": _MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW,
        "candidate_not_returned_as_visible_count": 0,
        "candidate_not_returned_by_GetVisibleEntities2_count": 0,
        "owner_component_not_listed_as_visible_count": 0,
        "classification_counts": {},
        "model_to_view_polyline_calibration": {"status": "not_attempted", "details": []},
        "records": [],
        "warnings": [],
        "limitations": [
            "Une entité source absente de GetVisibleEntities2 est seulement une candidate non retournée comme entièrement visible; cela ne prouve pas que son trait soit effectivement rendu en HLV.",
            "GetVisibleEntities2 travaille au niveau des entités et ne sépare pas les portions visibles et masquées d'une même arête; les occultations partielles restent indéterminées.",
            "Les arêtes silhouette, références persistantes absentes et comparaisons non prises en charge restent non résolues.",
            "Dans une vue de pièce, GetCorrespondingEntity2 peut ne retourner aucune entité topologique correspondante; ces cas restent non résolus.",
            f"Les comparaisons IsSamePersistentID sont plafonnées à {_MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW} appels par vue; les cas qui dépassent la limite restent non résolus.",
            "Le contrôle positif valide d'abord la comparaison de deux références de la même arête visible, puis exige un appariement cross-liste avant de classer une absence de GetVisibleEntities2 pour son composant comme candidate.",
            "Une candidate dont le composant propriétaire n'apparaît pas dans GetVisibleComponents est distinguée d'une arête explicitement absente du résultat GetVisibleEntities2 de son composant.",
        ],
    }

    if display_mode_code is None:
        evidence["status"] = "display_mode_unknown"
        return evidence
    if display_mode_code != _SW_DISPLAY_MODE_HLV:
        evidence["status"] = "skipped_not_hlv"
        return evidence
    if unavailable_status is not None:
        evidence["status"] = unavailable_status
        return evidence
    if not polylines:
        evidence["status"] = "no_polylines"
        return evidence
    if model_extension is None:
        evidence["status"] = "model_extension_unavailable"
        evidence["warnings"].append("IModelDocExtension indisponible; les références persistantes ne peuvent pas être comparées.")
        return evidence

    source_mapping_complete = not source_truncated and len(source_entities) == len(polylines)
    partial = not source_mapping_complete
    if source_truncated:
        evidence["warnings"].append("La liste de polylignes source est tronquée.")
    if len(source_entities) != len(polylines):
        evidence["warnings"].append(
            "Le nombre d'entités source de GetPolylines7 diffère du nombre de polylignes décodées."
        )
    if not source_mapping_complete:
        for index, polyline in enumerate(polylines):
            record = {
                "polyline_index": index,
                "line_style_code": polyline.get("line_style_code"),
                "line_font_name": polyline.get("line_font_name"),
                "source_entity_available": index < len(source_entities) and source_entities[index] is not None,
                "source_entity_index": polyline.get("source_entity_index"),
                "source_entity_association_status": polyline.get("source_entity_association_status"),
                "source_entity_entry_status": polyline.get("source_entity_entry_status"),
                "source_entity_type_code": polyline.get("source_entity_type_code"),
                "source_entity_type_name": polyline.get("source_entity_type_name"),
                "source_component_name": None,
                "visibility_evidence_source": None,
                "classification": "source_polyline_entity_mapping_incomplete",
            }
            evidence["records"].append(record)
        evidence["classification_counts"] = {
            "source_polyline_entity_mapping_incomplete": len(polylines)
        } if polylines else {}
        evidence["status"] = "partial"
        return evidence

    raw_components, component_error = _try_method(view, "GetVisibleComponents")
    component_source = "IView.GetVisibleComponents"
    component_items = _items(raw_components) if component_error is None and raw_components is not None else []
    component_inventory_complete = component_error is None and raw_components is not None and bool(component_items)
    if component_error:
        partial = True
        evidence["warnings"].append(f"Lecture de GetVisibleComponents impossible: {component_error}")
    elif raw_components is None:
        partial = True
        evidence["warnings"].append("GetVisibleComponents a retourné None; tentative de repli sur RootDrawingComponent.")
    elif not component_items:
        partial = True
        evidence["warnings"].append("GetVisibleComponents a retourné un tableau vide; tentative de repli sur RootDrawingComponent.")

    components: list[dict[str, Any]] = []
    for index, raw_component in enumerate(component_items[:_MAX_VIEW_COMPONENTS_PER_VIEW]):
        if raw_component is None:
            partial = True
            component_inventory_complete = False
            evidence["warnings"].append(f"GetVisibleComponents: composant nul à l'index {index}.")
            continue
        try:
            component = typed(raw_component, "IComponent2")
        except Exception as exc:
            partial = True
            component_inventory_complete = False
            evidence["warnings"].append(
                f"GetVisibleComponents: composant illisible à l'index {index}: {type(exc).__name__}."
            )
            continue
        component_name = _text(_safe_attribute(component, "Name2")) or _text(_safe_method(component, "GetName2"))
        if component_name is None:
            partial = True
            component_inventory_complete = False
            evidence["warnings"].append(f"Nom indisponible pour le composant visible {index}.")
        components.append(
            {
                "component": component,
                "component_name": component_name,
                "component_key": component_name or f"component-index-{index}",
                "query_status": "not_read",
                "edge_count": 0,
                "references_complete": True,
                "persistent_references": [],
            }
        )

    if len(component_items) > _MAX_VIEW_COMPONENTS_PER_VIEW:
        partial = True
        component_inventory_complete = False
        evidence["warnings"].append(
            f"Limite de {_MAX_VIEW_COMPONENTS_PER_VIEW} composants visibles atteinte; éléments restants ignorés."
        )

    if not components:
        raw_root, root_error = _try_attribute(view, "RootDrawingComponent")
        if root_error:
            partial = True
            evidence["warnings"].append(f"Lecture de RootDrawingComponent impossible: {root_error}")
        elif raw_root is not None:
            try:
                root = typed(raw_root, "IDrawingComponent")
                raw_component, component_read_error = _try_attribute(root, "Component")
                if component_read_error:
                    partial = True
                    evidence["warnings"].append(f"Lecture de RootDrawingComponent.Component impossible: {component_read_error}")
                elif raw_component is not None:
                    component = typed(raw_component, "IComponent2")
                    component_name = _text(_safe_attribute(component, "Name2")) or _text(_safe_method(component, "GetName2"))
                    components.append(
                        {
                            "component": component,
                            "component_name": component_name,
                            "component_key": component_name or "root-component",
                            "query_status": "not_read",
                            "edge_count": 0,
                            "references_complete": True,
                            "persistent_references": [],
                        }
                    )
                    component_source = "IView.RootDrawingComponent.Component (fallback)"
                    component_inventory_complete = False
            except Exception as exc:
                partial = True
                evidence["warnings"].append(
                    f"RootDrawingComponent.Component illisible: {type(exc).__name__}: {str(exc)[:180]}"
                )

    evidence["visible_component_source"] = component_source
    evidence["visible_component_count"] = len(components)
    if not components:
        evidence["status"] = "visible_components_unavailable"
        if not evidence["warnings"]:
            evidence["warnings"].append("Aucun composant du modèle n'a pu être obtenu pour appeler GetVisibleEntities2.")
        return evidence

    visible_edge_count = 0
    visible_reference_count = 0
    processed_visible_edges = 0
    for component_record in components:
        raw_visible_edges, visible_error = _try_method(
            view,
            "GetVisibleEntities2",
            component_record["component"],
            _SW_VIEW_ENTITY_EDGE,
        )
        if visible_error:
            component_record["query_status"] = "read_error"
            component_record["references_complete"] = False
            partial = True
            evidence["warnings"].append(
                f"GetVisibleEntities2 impossible pour {component_record['component_name'] or component_record['component_key']}: {visible_error}"
            )
            continue
        if raw_visible_edges is None:
            component_record["query_status"] = "null_return"
            component_record["references_complete"] = False
            partial = True
            evidence["warnings"].append(
                f"GetVisibleEntities2 a retourné None pour {component_record['component_name'] or component_record['component_key']}."
            )
            continue

        visible_items = _items(raw_visible_edges)
        component_record["edge_count"] = len(visible_items)
        visible_edge_count += len(visible_items)
        component_record["query_status"] = "empty" if not visible_items else "returned"
        for edge_index, raw_edge in enumerate(visible_items):
            if processed_visible_edges >= _MAX_VISIBLE_EDGES_PER_VIEW:
                component_record["references_complete"] = False
                partial = True
                evidence["warnings"].append(
                    f"Limite de {_MAX_VISIBLE_EDGES_PER_VIEW} arêtes visibles atteinte; arêtes restantes ignorées."
                )
                break
            processed_visible_edges += 1
            if raw_edge is None:
                component_record["references_complete"] = False
                partial = True
                evidence["warnings"].append(
                    f"GetVisibleEntities2: arête nulle à l'index {edge_index} pour {component_record['component_key']}."
                )
                continue
            try:
                edge = typed(raw_edge, "IEdge")
            except Exception as exc:
                component_record["references_complete"] = False
                partial = True
                evidence["warnings"].append(
                    f"GetVisibleEntities2: arête illisible à l'index {edge_index}: {type(exc).__name__}."
                )
                continue

            model_edge, mapping_error = _model_entity_for_view_edge(
                edge,
                model_extension=model_extension,
                referenced_model_kind=referenced_model_kind,
                typed=typed,
            )
            if mapping_error or model_edge is None:
                component_record["references_complete"] = False
                partial = True
                issue = mapping_error or "GetCorrespondingEntity2 a retourné None"
                evidence["warnings"].append(
                    f"Correspondance vers l'arête du modèle impossible pour {component_record['component_key']}: {issue}"
                )
                continue
            if referenced_model_kind == "part":
                evidence["visible_model_entity_count"] += 1

            raw_reference, reference_error = _try_method(model_extension, "GetPersistReference3", model_edge)
            fingerprint = _persist_fingerprint(raw_reference)
            if reference_error or raw_reference is None or fingerprint is None:
                component_record["references_complete"] = False
                partial = True
                issue = reference_error or "référence persistante indisponible"
                evidence["warnings"].append(
                    f"Référence d'une arête visible illisible pour {component_record['component_key']}: {issue}"
                )
                continue
            component_record["persistent_references"].append(
                {
                    "fingerprint": fingerprint,
                    "reference": raw_reference,
                    "model_entity": model_edge,
                    "visible_edge_index": edge_index,
                }
            )
            visible_reference_count += 1

    evidence["visible_edge_count"] = visible_edge_count
    evidence["visible_edge_reference_count"] = visible_reference_count

    component_names: dict[str, list[dict[str, Any]]] = {}
    for component_record in components:
        if component_record["component_name"]:
            component_names.setdefault(component_record["component_name"], []).append(component_record)

    classification_counts: dict[str, int] = {}
    candidate_count = 0
    identity_comparison_count = 0
    matched_model_edges_by_polyline_index: dict[int, Any] = {}

    positive_control = evidence["positive_control"]
    reference_api_check = positive_control["reference_api_check"]
    visible_edge_match = positive_control["known_visible_edge_match"]
    first_visible_reference = next(
        (
            (component_record, reference_record)
            for component_record in components
            for reference_record in component_record["persistent_references"]
        ),
        None,
    )
    if first_visible_reference is None:
        reference_api_check["status"] = "no_mapped_visible_reference"
        positive_control["status"] = "no_mapped_visible_reference"
    else:
        control_component, reference_record = first_visible_reference
        positive_control["component_name"] = control_component["component_name"]
        positive_control["visible_edge_index"] = reference_record["visible_edge_index"]
        second_reference, second_reference_error = _try_method(
            model_extension,
            "GetPersistReference3",
            reference_record["model_entity"],
        )
        second_fingerprint = _persist_fingerprint(second_reference)
        if second_reference_error or second_reference is None or second_fingerprint is None:
            reference_api_check["status"] = "reference_read_error"
            reference_api_check["error"] = second_reference_error or "seconde référence persistante indisponible"
        else:
            reference_api_check["second_reference_fingerprint_sha256"] = second_fingerprint
            if identity_comparison_count >= _MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW:
                reference_api_check["status"] = "comparison_budget_exhausted"
            else:
                raw_control_identity, control_identity_error = _try_method(
                    model_extension,
                    "IsSamePersistentID",
                    reference_record["reference"],
                    second_reference,
                )
                identity_comparison_count += 1
                if control_identity_error:
                    reference_api_check["status"] = "comparison_error"
                    reference_api_check["error"] = control_identity_error
                else:
                    control_identity_code = _integer_code(raw_control_identity)
                    reference_api_check["identity_result_code"] = control_identity_code
                    if control_identity_code == _SW_OBJECT_SAME:
                        reference_api_check["status"] = "passed"
                        positive_control["status"] = "known_visible_edge_match_pending"
                    elif control_identity_code == _SW_OBJECT_NOT_SAME:
                        reference_api_check["status"] = "failed"
                    elif control_identity_code == _SW_OBJECT_UNSUPPORTED:
                        reference_api_check["status"] = "unsupported"
                    else:
                        reference_api_check["status"] = "unexpected_result"

        if reference_api_check["status"] != "passed":
            positive_control["status"] = reference_api_check["status"]

    if reference_api_check["status"] != "passed":
        partial = True
        evidence["warnings"].append(
            "Le contrôle des références persistantes n'a pas réussi; aucune non-correspondance ne sera classée comme candidate."
        )
    for index, polyline in enumerate(polylines):
        record: dict[str, Any] = {
            "polyline_index": index,
            "line_style_code": polyline.get("line_style_code"),
            "line_font_name": polyline.get("line_font_name"),
            "source_entity_available": index < len(source_entities) and source_entities[index] is not None,
            "source_entity_index": polyline.get("source_entity_index"),
            "source_entity_association_status": polyline.get("source_entity_association_status"),
            "source_entity_entry_status": polyline.get("source_entity_entry_status"),
            "source_entity_type_code": polyline.get("source_entity_type_code"),
            "source_entity_type_name": polyline.get("source_entity_type_name"),
            "source_component_name": None,
            "component_mapping": None,
            "model_entity_mapping_status": "not_attempted",
            "source_adjacent_face_query_status": "not_attempted",
            "source_adjacent_face_count": None,
            "source_dispatch_typeinfo_status": "not_attempted",
            "source_dispatch_typeinfo_count": None,
            "source_dispatch_typeinfo_name": None,
            "source_silhouette_view_probe_status": "not_attempted",
            "source_silhouette_view_name": None,
            "source_silhouette_view_name_matches_source": None,
            "source_silhouette_face_probe_status": "not_attempted",
            "source_silhouette_face_model_mapping_status": "not_attempted",
            "source_silhouette_curve_probe_status": "not_attempted",
            "source_silhouette_curve_identity_status": "not_attempted",
            "source_silhouette_curve_identity_code": None,
            "source_silhouette_model_face_edge_probe_status": "not_attempted",
            "source_silhouette_model_face_edge_count": None,
            "source_silhouette_curve_face_edge_match_status": "not_attempted",
            "source_silhouette_curve_face_edge_match_count": None,
            "source_silhouette_curve_face_edge_match_indices": [],
            "source_silhouette_curve_face_edge_match_details": [],
            "source_silhouette_curve_face_edge_match_tolerance_m": None,
            "source_silhouette_curve_face_edge_match_sample_count": None,
            "source_silhouette_curve_face_edge_match_method": None,
            "source_silhouette_curve_coordinate_frame_status": "not_attempted",
            "source_silhouette_curve_face_edge_match_tolerance_status": "not_attempted",
            "source_silhouette_curve_face_edge_match_accepted": False,
            "source_silhouette_model_face_edge_null_count": None,
            "source_silhouette_curve_face_edge_view_transform_probe_status": "not_attempted",
            "source_silhouette_curve_face_edge_view_transform_match_status": "not_attempted",
            "source_silhouette_curve_face_edge_view_transform_match_count": None,
            "source_silhouette_curve_face_edge_view_transform_match_indices": [],
            "source_silhouette_curve_face_edge_view_transform_match_details": [],
            "source_silhouette_curve_face_edge_view_transform_frame_status": "not_attempted",
            "source_silhouette_curve_face_edge_view_transform_tolerance_m": None,
            "source_silhouette_curve_face_edge_view_transform_tolerance_status": "not_attempted",
            "source_silhouette_curve_face_edge_view_transform_match_accepted": False,
            "source_silhouette_curve_polyline_frame_status": "not_attempted",
            "source_silhouette_curve_polyline_frame_details": {},
            "source_silhouette_curve_model_face_proximity": {"status": "not_attempted"},
            "source_silhouette_curve_sampling_repeatability": {"status": "not_attempted"},
            "source_silhouette_body_edge_candidate_scan": {"status": "not_requested"},
            "source_silhouette_curve_face_edge_polyline_match_status": "not_attempted",
            "source_silhouette_curve_face_edge_polyline_match_tolerance_m": None,
            "source_silhouette_curve_face_edge_polyline_match_method": None,
            "source_silhouette_curve_face_edge_polyline_match_details": [],
            "source_silhouette_curve_face_edge_polyline_match_variants": {},
            "source_silhouette_curve_face_edge_polyline_match_accepted": False,
            "identity_control_status": None,
            "visibility_evidence_source": None,
            "classification": "unresolved",
        }
        raw_entity = source_entities[index] if index < len(source_entities) else None
        if raw_entity is None:
            record["classification"] = "source_entity_unavailable"
            partial = True
            evidence["records"].append(record)
            classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
            continue

        try:
            edge = typed(raw_entity, "IEdge")
        except Exception as exc:
            record["classification"] = "source_not_model_edge_or_silhouette"
            record["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            partial = True
            evidence["records"].append(record)
            classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
            continue

        owner_name = None
        component_record = None
        if referenced_model_kind == "part":
            # IEntity.GetComponent is documented for assembly entities. A part
            # view is mapped only when its visible-component inventory has one
            # unambiguous entry; no GetComponent call is needed or attempted.
            if len(components) == 1:
                component_record = components[0]
                record["component_mapping"] = "single_referenced_part_fallback"
        else:
            try:
                entity = typed(raw_entity, "IEntity")
            except Exception as exc:
                record["owner_component_read_error"] = f"IEntity: {type(exc).__name__}: {str(exc)[:180]}"
                entity = None
                partial = True
            raw_owner, owner_error = _try_method(entity, "GetComponent") if entity is not None else (None, None)
            if owner_error:
                record["owner_component_read_error"] = owner_error
                partial = True
            owner_name = _component2_name(raw_owner, typed) if raw_owner is not None else None
            record["source_component_name"] = owner_name

        # GetType is an IEntity method; reuse the read-only positional source
        # metadata when available, otherwise retry here for a local error record.
        source_ientity = None
        try:
            source_ientity = typed(raw_entity, "IEntity")
        except Exception as exc:
            entity_type_error = f"IEntity: {type(exc).__name__}: {str(exc)[:180]}"
            entity_type_code = None
        else:
            if polyline.get("source_entity_type_status") == "returned":
                entity_type_code = polyline.get("source_entity_type_code")
                entity_type_error = None
            else:
                raw_entity_type, entity_type_error = _try_method(source_ientity, "GetType")
                entity_type_code = _integer_code(raw_entity_type)
        record["source_entity_type_code"] = entity_type_code
        record["source_entity_type_name"] = _entity_type_name(entity_type_code)
        if entity_type_error:
            record["source_entity_type_read_error"] = entity_type_error
        model_edge, mapping_error = _model_entity_for_view_edge(
            edge,
            model_extension=model_extension,
            referenced_model_kind=referenced_model_kind,
            typed=typed,
        )
        if referenced_model_kind == "part":
            record["model_entity_mapping_status"] = "error" if mapping_error else ("mapped" if model_edge is not None else "not_found")
            if mapping_error or model_edge is None:
                raw_adjacent_faces, adjacent_faces_error = _try_method(edge, "GetTwoAdjacentFaces2")
                if adjacent_faces_error:
                    record["source_adjacent_face_query_status"] = "error"
                    record["source_adjacent_face_query_error"] = adjacent_faces_error
                else:
                    adjacent_faces = [face for face in _items(raw_adjacent_faces) if face is not None]
                    record["source_adjacent_face_count"] = len(adjacent_faces)
                    record["source_adjacent_face_query_status"] = "returned" if adjacent_faces else "empty"
                type_info_evidence = _dispatch_type_info_evidence(source_ientity)
                record["source_dispatch_typeinfo_status"] = type_info_evidence["status"]
                record["source_dispatch_typeinfo_count"] = type_info_evidence["type_info_count"]
                record["source_dispatch_typeinfo_name"] = type_info_evidence["name"]
                if "error" in type_info_evidence:
                    record["source_dispatch_typeinfo_error"] = type_info_evidence["error"]
                silhouette_evidence = _silhouette_view_evidence(raw_entity, view, typed)
                record["source_silhouette_view_probe_status"] = silhouette_evidence["status"]
                record["source_silhouette_view_name"] = silhouette_evidence["view_name"]
                record["source_silhouette_view_name_matches_source"] = silhouette_evidence["view_name_matches_source"]
                if "error" in silhouette_evidence:
                    record["source_silhouette_view_probe_error"] = silhouette_evidence["error"]
                if silhouette_evidence["status"] == "view_name_matches_source":
                    face_curve_evidence = _silhouette_face_curve_evidence(
                        raw_entity,
                        model_extension,
                        typed,
                        model_view=view,
                        math_utility=math_utility,
                        source_polyline=polyline,
                        view_to_sheet_transform=view_to_sheet_transform,
                        scan_body_edges=scan_silhouette_body_edges,
                    )
                    record["source_silhouette_face_probe_status"] = face_curve_evidence["face_probe_status"]
                    record["source_silhouette_face_model_mapping_status"] = face_curve_evidence["face_model_mapping_status"]
                    record["source_silhouette_curve_probe_status"] = face_curve_evidence["curve_probe_status"]
                    record["source_silhouette_curve_identity_status"] = face_curve_evidence["curve_identity_status"]
                    record["source_silhouette_curve_identity_code"] = face_curve_evidence["curve_identity_code"]
                    record["source_silhouette_model_face_edge_probe_status"] = face_curve_evidence["face_edge_probe_status"]
                    record["source_silhouette_model_face_edge_count"] = face_curve_evidence["face_edge_count"]
                    record["source_silhouette_curve_face_edge_match_status"] = face_curve_evidence["curve_face_edge_match_status"]
                    record["source_silhouette_curve_face_edge_match_count"] = face_curve_evidence["curve_face_edge_match_count"]
                    record["source_silhouette_curve_face_edge_match_indices"] = face_curve_evidence["curve_face_edge_match_indices"]
                    record["source_silhouette_curve_face_edge_match_details"] = face_curve_evidence["curve_face_edge_match_details"]
                    record["source_silhouette_curve_face_edge_match_tolerance_m"] = face_curve_evidence["curve_face_edge_match_tolerance_m"]
                    record["source_silhouette_curve_face_edge_match_sample_count"] = face_curve_evidence["curve_face_edge_match_sample_count"]
                    record["source_silhouette_curve_face_edge_match_method"] = face_curve_evidence["curve_face_edge_match_method"]
                    record["source_silhouette_curve_coordinate_frame_status"] = face_curve_evidence["curve_coordinate_frame_status"]
                    record["source_silhouette_curve_face_edge_match_tolerance_status"] = face_curve_evidence["curve_face_edge_match_tolerance_status"]
                    record["source_silhouette_curve_face_edge_match_accepted"] = face_curve_evidence["curve_face_edge_match_accepted"]
                    record["source_silhouette_model_face_edge_null_count"] = face_curve_evidence["face_edge_null_count"]
                    record["source_silhouette_curve_face_edge_view_transform_probe_status"] = face_curve_evidence["curve_face_edge_view_transform_probe_status"]
                    record["source_silhouette_curve_face_edge_view_transform_match_status"] = face_curve_evidence["curve_face_edge_view_transform_match_status"]
                    record["source_silhouette_curve_face_edge_view_transform_match_count"] = face_curve_evidence["curve_face_edge_view_transform_match_count"]
                    record["source_silhouette_curve_face_edge_view_transform_match_indices"] = face_curve_evidence["curve_face_edge_view_transform_match_indices"]
                    record["source_silhouette_curve_face_edge_view_transform_match_details"] = face_curve_evidence["curve_face_edge_view_transform_match_details"]
                    record["source_silhouette_curve_face_edge_view_transform_frame_status"] = face_curve_evidence["curve_face_edge_view_transform_frame_status"]
                    record["source_silhouette_curve_face_edge_view_transform_tolerance_m"] = face_curve_evidence["curve_face_edge_view_transform_tolerance_m"]
                    record["source_silhouette_curve_face_edge_view_transform_tolerance_status"] = face_curve_evidence["curve_face_edge_view_transform_tolerance_status"]
                    record["source_silhouette_curve_face_edge_view_transform_match_accepted"] = face_curve_evidence["curve_face_edge_view_transform_match_accepted"]
                    record["source_silhouette_curve_polyline_frame_status"] = face_curve_evidence["source_curve_polyline_frame_status"]
                    record["source_silhouette_curve_polyline_frame_details"] = face_curve_evidence["source_curve_polyline_frame_details"]
                    record["source_silhouette_curve_model_face_proximity"] = face_curve_evidence["curve_model_face_proximity"]
                    record["source_silhouette_curve_sampling_repeatability"] = face_curve_evidence["curve_sampling_repeatability"]
                    record["source_silhouette_body_edge_candidate_scan"] = face_curve_evidence["body_edge_candidate_scan"]
                    record["source_silhouette_curve_face_edge_polyline_match_status"] = face_curve_evidence["curve_face_edge_polyline_match_status"]
                    record["source_silhouette_curve_face_edge_polyline_match_tolerance_m"] = face_curve_evidence["curve_face_edge_polyline_match_tolerance_m"]
                    record["source_silhouette_curve_face_edge_polyline_match_method"] = face_curve_evidence["curve_face_edge_polyline_match_method"]
                    record["source_silhouette_curve_face_edge_polyline_match_details"] = face_curve_evidence["curve_face_edge_polyline_match_details"]
                    record["source_silhouette_curve_face_edge_polyline_match_variants"] = face_curve_evidence["curve_face_edge_polyline_match_variants"]
                    record["source_silhouette_curve_face_edge_polyline_match_accepted"] = face_curve_evidence["curve_face_edge_polyline_match_accepted"]
                    for evidence_key, record_key in (
                        ("face_probe_error", "source_silhouette_face_probe_error"),
                        ("face_model_mapping_error", "source_silhouette_face_model_mapping_error"),
                        ("curve_probe_error", "source_silhouette_curve_probe_error"),
                        ("curve_identity_error", "source_silhouette_curve_identity_error"),
                        ("curve_face_edge_match_error", "source_silhouette_curve_face_edge_match_error"),
                        (
                            "curve_face_edge_view_transform_error",
                            "source_silhouette_curve_face_edge_view_transform_error",
                        ),
                    ):
                        if evidence_key in face_curve_evidence:
                            record[record_key] = face_curve_evidence[evidence_key]
                else:
                    record["source_silhouette_face_probe_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_face_model_mapping_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_probe_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_identity_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_model_face_edge_probe_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_face_edge_match_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_face_edge_view_transform_probe_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_face_edge_view_transform_match_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_polyline_frame_status"] = "not_attempted_view_unverified"
                    record["source_silhouette_curve_model_face_proximity"] = {"status": "not_attempted_view_unverified"}
                    record["source_silhouette_curve_sampling_repeatability"] = {"status": "not_attempted_view_unverified"}
                    record["source_silhouette_body_edge_candidate_scan"] = {"status": "not_attempted_view_unverified"}
                    record["source_silhouette_curve_face_edge_polyline_match_status"] = "not_attempted_view_unverified"
                record["classification"] = "source_model_entity_unavailable"
                record["model_entity_mapping_error"] = mapping_error or "GetCorrespondingEntity2 a retourné None"
                partial = True
                evidence["records"].append(record)
                classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
                continue
            evidence["source_model_entity_count"] += 1
        else:
            record["model_entity_mapping_status"] = "not_required"

        raw_reference, reference_error = _try_method(model_extension, "GetPersistReference3", model_edge)
        source_fingerprint = _persist_fingerprint(raw_reference)
        if reference_error or raw_reference is None or source_fingerprint is None:
            record["classification"] = "source_reference_unavailable"
            record["reference_error"] = reference_error or "référence persistante indisponible"
            partial = True
            evidence["records"].append(record)
            classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
            continue

        if component_record is None:
            matching_components = component_names.get(owner_name, []) if owner_name is not None else []
            if len(matching_components) == 1:
                component_record = matching_components[0]
            elif len(matching_components) > 1:
                record["classification"] = "source_component_ambiguous"
                partial = True
                evidence["records"].append(record)
                classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
                continue
            elif owner_name is None:
                record["classification"] = "source_component_unresolved"
                partial = True
                evidence["records"].append(record)
                classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
                continue
            elif component_inventory_complete:
                record["classification"] = "owner_component_not_listed_as_visible"
                record["visibility_evidence_source"] = "IView.GetVisibleComponents"
                record["candidate_not_returned_as_visible"] = True
                candidate_count += 1
                evidence["owner_component_not_listed_as_visible_count"] += 1
                evidence["records"].append(record)
                classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
                continue
            else:
                record["classification"] = "source_component_not_in_query_scope"
                partial = True
                evidence["records"].append(record)
                classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
                continue

        record["component_query_status"] = component_record["query_status"]
        record["visibility_evidence_source"] = "IView.GetVisibleEntities2"
        record["identity_control_status"] = reference_api_check["status"]
        if component_record["query_status"] not in ("returned", "empty"):
            record["classification"] = "visible_entity_query_incomplete"
            partial = True
        elif not component_record["references_complete"]:
            record["classification"] = "visible_entity_reference_inventory_incomplete"
            partial = True
        elif reference_api_check["status"] != "passed":
            record["classification"] = "persistent_identity_control_unverified"
            partial = True
        else:
            visible_references = component_record["persistent_references"]
            # A matching hash is only an ordering hint; every candidate identity
            # is decided through IsSamePersistentID, never raw bytes alone.
            same_fingerprint = [
                reference_record
                for reference_record in visible_references
                if reference_record["fingerprint"] == source_fingerprint
            ]
            other_fingerprints = [
                reference_record
                for reference_record in visible_references
                if reference_record["fingerprint"] != source_fingerprint
            ]
            identity_error = None
            identity_unresolved = False
            identity_comparison_limit_reached = False
            is_same = False
            for reference_record in same_fingerprint + other_fingerprints:
                if identity_comparison_count >= _MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW:
                    identity_comparison_limit_reached = True
                    break
                raw_identity, compare_error = _try_method(
                    model_extension,
                    "IsSamePersistentID",
                    raw_reference,
                    reference_record["reference"],
                )
                identity_comparison_count += 1
                if compare_error:
                    identity_error = identity_error or compare_error
                    identity_unresolved = True
                    continue
                identity_code = _integer_code(raw_identity)
                if identity_code == _SW_OBJECT_SAME:
                    is_same = True
                    if visible_edge_match["status"] != "passed":
                        visible_edge_match["status"] = "passed"
                        visible_edge_match["polyline_index"] = index
                        visible_edge_match["component_name"] = component_record["component_name"]
                        visible_edge_match["visible_edge_index"] = reference_record["visible_edge_index"]
                    break
                if identity_code == _SW_OBJECT_NOT_SAME:
                    continue
                if identity_code == _SW_OBJECT_UNSUPPORTED:
                    identity_error = identity_error or "IsSamePersistentID a indiqué une comparaison non prise en charge."
                else:
                    identity_error = identity_error or f"IsSamePersistentID a renvoyé un code inattendu: {identity_code!r}"
                identity_unresolved = True

            if is_same:
                record["classification"] = "matched_visible_entity"
            elif identity_comparison_limit_reached:
                record["classification"] = "persistent_identity_comparison_limit_reached"
                partial = True
            elif identity_unresolved:
                record["classification"] = "persistent_identity_unresolved"
                record["identity_error"] = identity_error
                partial = True
            else:
                record["classification"] = "not_returned_by_GetVisibleEntities2"
                record["candidate_not_returned_as_visible"] = True
                candidate_count += 1
                evidence["candidate_not_returned_by_GetVisibleEntities2_count"] += 1

        evidence["records"].append(record)
        classification_counts[record["classification"]] = classification_counts.get(record["classification"], 0) + 1
        if (
            referenced_model_kind == "part"
            and record["classification"] == "matched_visible_entity"
            and model_edge is not None
        ):
            matched_model_edges_by_polyline_index[index] = model_edge

    if reference_api_check["status"] == "passed":
        if visible_edge_match["status"] == "passed":
            positive_control["status"] = "passed"
        else:
            visible_edge_match["status"] = "not_found"
            positive_control["status"] = "cross_list_match_not_found"
            partial = True
            evidence["warnings"].append(
                "Aucune arête connue visible n'a été appariée à GetPolylines7; les non-correspondances restent non résolues."
            )
            provisional_candidates = classification_counts.pop("not_returned_by_GetVisibleEntities2", 0)
            if provisional_candidates:
                classification_counts["persistent_identity_control_unverified"] = (
                    classification_counts.get("persistent_identity_control_unverified", 0) + provisional_candidates
                )
                candidate_count -= provisional_candidates
                evidence["candidate_not_returned_by_GetVisibleEntities2_count"] = 0
                for record in evidence["records"]:
                    if record["classification"] == "not_returned_by_GetVisibleEntities2":
                        record["classification"] = "persistent_identity_control_unverified"
                        record.pop("candidate_not_returned_as_visible", None)
    for record in evidence["records"]:
        if record.get("identity_control_status") is not None:
            record["identity_control_status"] = positive_control["status"]

    if referenced_model_kind == "part" and positive_control["status"] == "passed":
        evidence["model_to_view_polyline_calibration"] = _model_to_view_polyline_calibration(
            view,
            model_edges_by_polyline_index=matched_model_edges_by_polyline_index,
            polylines=polylines,
            math_utility=math_utility,
            typed=typed,
            view_to_sheet_transform=view_to_sheet_transform,
        )
    elif referenced_model_kind == "part":
        evidence["model_to_view_polyline_calibration"] = {
            "status": "not_run_positive_control_not_passed",
            "details": [],
        }

    evidence["persistent_identity_comparison_count"] = identity_comparison_count
    if any(
        record["classification"] == "persistent_identity_comparison_limit_reached"
        for record in evidence["records"]
    ):
        evidence["warnings"].append(
            f"Plafond de {_MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW} appels IsSamePersistentID atteint; certaines identités restent non résolues."
        )
    evidence["candidate_not_returned_as_visible_count"] = candidate_count
    evidence["classification_counts"] = classification_counts
    evidence["status"] = "partial" if partial else "compared"
    return evidence


def _note_record(
    raw_note: Any,
    *,
    typed: Callable[[Any, str], Any],
    note_id: str,
    sheet: str,
    view: str | None,
    view_kind: str,
    source_method: str = "IView.GetNotes -> INote.GetText",
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "note_id": note_id,
        "sheet": sheet,
        "view": view,
        "view_kind": view_kind,
        "name": None,
        "name_read_status": "not_read",
        "text": None,
        "text_read_status": "not_read",
        "source_method": source_method,
        "warnings": [],
    }
    if raw_note is None:
        record["status"] = "null_note"
        record["warnings"].append(f"{source_method} a retourné un élément de note nul.")
        return record
    try:
        note = typed(raw_note, "INote")
    except Exception as exc:
        record["status"] = "interface_error"
        record["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        record["warnings"].append(f"INote illisible: {record['error']}")
        return record

    raw_name, name_error = _try_method(note, "GetName")
    if name_error:
        record["name_read_status"] = "error"
        record["name_error"] = name_error
        record["warnings"].append(f"Lecture de INote.GetName impossible: {name_error}")
    else:
        record["name_read_status"] = "returned"
        record["name"] = _text(raw_name)

    raw_text, text_error = _try_method(note, "GetText")
    if text_error:
        record["text_read_status"] = "error"
        record["text_error"] = text_error
        record["warnings"].append(f"Lecture de INote.GetText impossible: {text_error}")
    elif raw_text is None:
        record["text_read_status"] = "null_return"
        record["warnings"].append("INote.GetText a retourné None; le texte de la note reste non résolu.")
    elif isinstance(raw_text, str):
        record["text_read_status"] = "returned"
        record["text"] = raw_text
    else:
        converted_text = _text(raw_text)
        record["text_read_status"] = "returned" if converted_text is not None else "conversion_error"
        record["text"] = converted_text
        if converted_text is None:
            record["warnings"].append("INote.GetText a retourné une valeur non textuelle illisible.")
    record["status"] = "returned" if record["text_read_status"] == "returned" else "partial"
    return record


def _api_member_missing(error: str | None) -> bool:
    if error is None:
        return False
    lowered = error.lower()
    return (
        error.startswith("AttributeError:")
        or "member not found" in lowered
        or "unknown name" in lowered
        or "does not support this property or method" in lowered
        or "not a member" in lowered
    )


def _api_requires_arguments(error: str | None) -> bool:
    if error is None:
        return False
    lowered = error.lower()
    return (
        "-2147352561" in error
        or "paramètre non facultatif" in lowered
        or "parameter not optional" in lowered
        or "required positional argument" in lowered
        or "missing required argument" in lowered
    )


def _text_read_record(obj: Any, member: str, *, source: str, is_property: bool = False) -> dict[str, Any]:
    access_mode = "property" if is_property else "method"
    raw_value, error = (
        _try_attribute(obj, member) if is_property else _try_method(obj, member)
    )
    method_error = None
    property_error = None
    if error and not is_property and "'str' object is not callable" in error:
        method_error = error
        raw_value, property_error = _try_attribute(obj, member)
        if property_error is None:
            error = None
            access_mode = "property_fallback"
        else:
            error = property_error
    record: dict[str, Any] = {
        "source": f"{source}.{member}",
        "access_mode": access_mode,
        "read_status": (
            "method_unavailable" if error and _api_member_missing(error)
            else "requires_arguments" if error and _api_requires_arguments(error)
            else "error" if error
            else "null_return" if raw_value is None
            else "returned"
        ),
    }
    if method_error:
        record["method_error"] = method_error
    if property_error:
        record["property_error"] = property_error
    if error and not _api_member_missing(error):
        record["error"] = error
    elif isinstance(raw_value, str):
        record["text"] = raw_value
    elif isinstance(raw_value, (tuple, list)):
        text_values = [item for item in raw_value if isinstance(item, str)]
        if text_values:
            record["text_values"] = text_values
        else:
            record["read_status"] = "non_text_return"
    elif raw_value is not None:
        record["read_status"] = "non_text_return"
    return record


def _callout_api_source(
    obj: Any,
    method: str,
    *,
    source: str,
    typed: Callable[[Any, str], Any] | None = None,
    specific_annotation_type_code: int | None = None,
) -> dict[str, Any]:
    """Read optional callout APIs without assuming a specific COM return interface."""
    raw_value, error = _try_method(obj, method)
    record: dict[str, Any] = {
        "source": f"{source}.{method}",
        "read_status": (
            "method_unavailable" if error and _api_member_missing(error)
            else "requires_arguments" if error and _api_requires_arguments(error)
            else "error" if error
            else "null_return" if raw_value is None
            else "returned_text" if isinstance(raw_value, str)
            else "returned_object"
        ),
    }
    if error:
        if not _api_member_missing(error):
            record["error"] = error
        return record
    if isinstance(raw_value, str):
        record["text"] = raw_value
        return record
    if raw_value is None:
        if (
            method == "GetSpecificAnnotation"
            and source == "IAnnotation"
            and typed is not None
            and specific_annotation_type_code in _SPECIFIC_ANNOTATION_INTERFACES
        ):
            record["specific_annotation_text_evidence"] = _specific_annotation_text_evidence(
                None,
                annotation_type_code=specific_annotation_type_code,
                typed=typed,
            )
        return record
    if isinstance(raw_value, (tuple, list)):
        text_values = [item for item in raw_value if isinstance(item, str)]
        if text_values:
            record["text_values"] = text_values
            record["read_status"] = "returned_text"
        else:
            record["returned_type"] = type(raw_value).__name__
            record["read_status"] = "returned_value"
        return record
    if isinstance(raw_value, (int, float, bool)):
        if isinstance(raw_value, float) and not math.isfinite(raw_value):
            record["read_status"] = "invalid_scalar"
            return record
        record["returned_scalar"] = raw_value
        record["read_status"] = "returned_scalar"
        return record
    record["returned_type"] = type(raw_value).__name__
    text_reads = [
        _text_read_record(raw_value, member, source=record["source"])
        for member in _CALLOUT_TEXT_METHODS
    ]
    text_reads.extend(
        _text_read_record(raw_value, member, source=record["source"], is_property=True)
        for member in _CALLOUT_TEXT_PROPERTIES
    )
    record["text_reads"] = text_reads
    if (
        method == "GetSpecificAnnotation"
        and source == "IAnnotation"
        and typed is not None
        and specific_annotation_type_code in _SPECIFIC_ANNOTATION_INTERFACES
    ):
        specific_text_evidence = _specific_annotation_text_evidence(
            raw_value,
            annotation_type_code=specific_annotation_type_code,
            typed=typed,
        )
        record["specific_annotation_text_evidence"] = specific_text_evidence
        if specific_text_evidence["status"] == "returned":
            record["read_status"] = "returned_text"
        elif specific_text_evidence["status"] == "partial":
            record["read_status"] = "partial"
    if any(
        read.get("read_status") == "returned"
        and (isinstance(read.get("text"), str) or read.get("text_values"))
        for read in text_reads
    ):
        record["read_status"] = "returned_text"
    return record


def _dimension_callout_api_evidence(
    display: Any,
    annotation: Any,
    *,
    typed: Callable[[Any, str], Any],
) -> tuple[dict[str, Any], list[str]]:
    """Retain optional hole-callout and type-specific annotation API results."""
    annotation_type_code = _integer_code(_safe_method(annotation, "GetType"))
    sources = [
        _callout_api_source(display, "GetHoleCallout", source="IDisplayDimension"),
        _callout_api_source(
            annotation,
            "GetSpecificAnnotation",
            source="IAnnotation",
            typed=typed,
            specific_annotation_type_code=annotation_type_code,
        ),
    ]
    warnings = [
        f"Lecture de {source['source']} impossible: {source['error']}"
        for source in sources
        if source.get("read_status") == "error" and isinstance(source.get("error"), str)
    ]
    warnings.extend(
        f"Lecture spécifique de {source['specific_annotation_text_evidence'].get('interface')} partielle."
        for source in sources
        if source.get("specific_annotation_text_evidence", {}).get("status")
        in {"partial", "interface_error", "specific_annotation_unavailable"}
    )
    text_returned = any(
        source.get("read_status") == "returned_text"
        or isinstance(source.get("text"), str)
        or source.get("text_values")
        or _specific_evidence_has_text(source.get("specific_annotation_text_evidence", {}))
        or any(
            read.get("read_status") == "returned"
            and (isinstance(read.get("text"), str) or read.get("text_values"))
            for read in source.get("text_reads", [])
        )
        for source in sources
    )
    nested_read_error = any(
        read.get("read_status") in {"error", "requires_arguments"}
        for source in sources
        for read in source.get("text_reads", [])
        if isinstance(read, dict)
    ) or any(
        source.get("specific_annotation_text_evidence", {}).get("status") == "partial"
        for source in sources
    )
    specific_read_partial = any(
        source.get("specific_annotation_text_evidence", {}).get("status")
        in {"partial", "interface_error", "specific_annotation_unavailable"}
        for source in sources
    )
    if specific_read_partial:
        status = "partial"
    elif text_returned:
        status = "text_returned"
    elif (
        any(source.get("read_status") in {"error", "requires_arguments", "partial"} for source in sources)
        or nested_read_error
    ):
        status = "partial"
    elif any(source.get("read_status") == "returned_object" for source in sources):
        status = "object_returned"
    elif all(source.get("read_status") == "method_unavailable" for source in sources):
        status = "method_unavailable"
    else:
        status = "no_callout_returned"
    return {"status": status, "sources": sources}, warnings


def _callout_text_characterization(
    display_text_parts: dict[str, str | None],
    display_text_part_evidence: dict[str, dict[str, Any]],
    callout_api_evidence: dict[str, Any],
    tolerance_evidence: dict[str, Any],
) -> dict[str, Any]:
    text_sources: list[dict[str, Any]] = []
    for part_name in _TEXT_PARTS:
        part_evidence = display_text_part_evidence.get(part_name, {})
        text = part_evidence.get("text")
        if not isinstance(text, str):
            text = display_text_parts.get(part_name)
        if isinstance(text, str):
            text_sources.append(
                {
                    "source": "IDisplayDimension.GetText",
                    "fragment": part_name,
                    "read_status": part_evidence.get("read_status", "returned"),
                    "text": text,
                }
            )

    for api_source in callout_api_evidence.get("sources", []):
        if not isinstance(api_source, dict):
            continue
        direct_text = api_source.get("text")
        if isinstance(direct_text, str):
            text_sources.append(
                {
                    "source": api_source.get("source"),
                    "read_status": "returned",
                    "text": direct_text,
                }
            )
        for text_index, text_value in enumerate(api_source.get("text_values", [])):
            if isinstance(text_value, str):
                text_sources.append(
                    {
                        "source": api_source.get("source"),
                        "text_index": text_index,
                        "read_status": "returned",
                        "text": text_value,
                    }
                )
        for text_read in api_source.get("text_reads", []):
            if not isinstance(text_read, dict):
                continue
            text = text_read.get("text")
            if isinstance(text, str):
                text_sources.append(
                    {
                        "source": text_read.get("source"),
                        "read_status": text_read.get("read_status"),
                        "text": text,
                    }
                )
            for text_index, text_value in enumerate(text_read.get("text_values", [])):
                if isinstance(text_value, str):
                    text_sources.append(
                        {
                            "source": text_read.get("source"),
                            "text_index": text_index,
                            "read_status": text_read.get("read_status"),
                            "text": text_value,
                        }
                    )
        specific_text_evidence = api_source.get("specific_annotation_text_evidence", {})
        if isinstance(specific_text_evidence, dict):
            for specific_part in specific_text_evidence.get("get_text_parts", []):
                if not isinstance(specific_part, dict) or not isinstance(specific_part.get("text"), str):
                    continue
                text_sources.append(
                    {
                        "source": (
                            f"{api_source.get('source')}.{specific_text_evidence.get('interface')}."
                            f"{specific_part.get('method')}"
                        ),
                        "fragment": specific_part.get("enum_name"),
                        "read_status": specific_part.get("read_status"),
                        "text": specific_part["text"],
                    }
                )

    def matches(pattern: re.Pattern[str]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for source in text_sources:
            text = source.get("text")
            if not isinstance(text, str):
                continue
            for match in pattern.finditer(text):
                found.append(
                    {
                        "source": source.get("source"),
                        **({"fragment": source["fragment"]} if "fragment" in source else {}),
                        "text": match.group(0),
                    }
                )
        return found

    raw_type_names = tolerance_evidence.get("type_names", [])
    fit_type_names = (
        [
            name
            for name in raw_type_names
            if isinstance(name, str) and ("FIT" in name.upper() or name.upper() == "SWTOLMETRIC")
        ]
        if isinstance(raw_type_names, list)
        else []
    )
    has_nonempty_text = any(source["text"].strip() for source in text_sources)
    read_error = any(
        item.get("read_status") == "error"
        for item in display_text_part_evidence.values()
        if isinstance(item, dict)
    ) or callout_api_evidence.get("status") == "partial"
    tolerance_type_code = tolerance_evidence.get("type_code")
    return {
        "status": (
            "returned" if has_nonempty_text
            else "partial" if read_error
            else "returned_empty" if text_sources
            else "no_text_returned"
        ),
        "text_sources": text_sources,
        "thread_designation_matches": matches(_THREAD_CALLOUT_PATTERN),
        "h7_designation_matches": matches(_H7_CALLOUT_PATTERN),
        "fit_text_matches": matches(_FIT_CALLOUT_PATTERN),
        "depth_marker_matches": matches(_DEPTH_CALLOUT_PATTERN),
        "multiplicity_marker_matches": matches(_MULTIPLICITY_CALLOUT_PATTERN),
        "hole_markup_matches": matches(_HOLE_MARKUP_PATTERN),
        "tolerance_type_code": tolerance_type_code,
        "fit_tolerance_type_code": tolerance_type_code if tolerance_type_code == 7 else None,
        "fit_tolerance_type_names": fit_type_names,
        "numeric_limits_inferred": False,
    }


def _specific_api_method_read(obj: Any, method: str, *args: Any) -> tuple[dict[str, Any], Any]:
    """Read one documented type-specific API member and retain its raw return shape."""
    raw_value, error = _try_method(obj, method, *args)
    record: dict[str, Any] = {"method": method}
    if error:
        record["read_status"] = (
            "method_unavailable" if _api_member_missing(error)
            else "requires_arguments" if _api_requires_arguments(error)
            else "error"
        )
        if not _api_member_missing(error):
            record["error"] = error
    elif raw_value is None:
        record["read_status"] = "null_return"
    elif isinstance(raw_value, str):
        record["read_status"] = "returned"
        record["text"] = raw_value
    elif isinstance(raw_value, (tuple, list)):
        record["read_status"] = "returned_values"
        record["values"] = [
            item if item is None or isinstance(item, (str, bool, int))
            else item if isinstance(item, float) and math.isfinite(item)
            else None if isinstance(item, float)
            else _text(item)
            for item in raw_value
        ]
        record["value_count"] = len(raw_value)
    elif isinstance(raw_value, bool):
        record["read_status"] = "returned_scalar"
        record["value"] = raw_value
    elif isinstance(raw_value, int):
        record["read_status"] = "returned_scalar"
        record["value"] = raw_value
    elif isinstance(raw_value, float):
        record["read_status"] = "returned_scalar" if math.isfinite(raw_value) else "invalid_scalar"
        record["value"] = raw_value if math.isfinite(raw_value) else None
    else:
        record["read_status"] = "returned_value"
        record["returned_type"] = type(raw_value).__name__
    return record, raw_value


def _specific_text_method_read(obj: Any, method: str, *args: Any) -> dict[str, Any]:
    record, raw_value = _specific_api_method_read(obj, method, *args)
    if raw_value is not None and not isinstance(raw_value, str) and record["read_status"] not in {
        "method_unavailable",
        "requires_arguments",
        "error",
    }:
        record["read_status"] = "non_text_return"
    return record


def _specific_enum_text_reads(
    obj: Any,
    *,
    method: str,
    enum_type: str,
    members: tuple[tuple[int, str], ...],
) -> list[dict[str, Any]]:
    reads: list[dict[str, Any]] = []
    for enum_value, enum_member in members:
        read = _specific_text_method_read(obj, method, enum_value)
        read["enum_value"] = enum_value
        read["enum_name"] = f"{enum_type}.{enum_member}"
        reads.append(read)
    return reads


def _specific_counted_text_items(
    obj: Any,
    *,
    count_method: str,
    item_method: str,
    index_base: int,
    max_items: int = _MAX_SPECIFIC_ANNOTATION_TEXT_ITEMS,
) -> dict[str, Any]:
    count_read, raw_count = _specific_api_method_read(obj, count_method)
    evidence: dict[str, Any] = {
        "count_method": count_method,
        "item_method": item_method,
        "index_base": index_base,
        "count_read": count_read,
        "reported_count": None,
        "extracted_count": 0,
        "truncated": False,
        "items": [],
    }
    if count_read["read_status"] not in {"returned_scalar"}:
        evidence["status"] = "count_unavailable"
        return evidence
    count = _integer_code(raw_count)
    if count is None or count < 0:
        evidence["status"] = "invalid_count_return"
        if count is not None:
            evidence["reported_count"] = count
        return evidence

    evidence["reported_count"] = count
    item_count = min(count, max_items)
    evidence["truncated"] = count > max_items
    items: list[dict[str, Any]] = []
    for offset in range(item_count):
        index = index_base + offset
        item = _specific_text_method_read(obj, item_method, index)
        item["index"] = index
        items.append(item)
    evidence["items"] = items
    evidence["extracted_count"] = len(items)
    if evidence["truncated"]:
        evidence["status"] = "truncated"
    elif any(
        item["read_status"]
        in {"error", "requires_arguments", "method_unavailable", "non_text_return"}
        for item in items
    ):
        evidence["status"] = "partial"
    elif count == 0:
        evidence["status"] = "empty"
    else:
        evidence["status"] = "returned"
    return evidence


def _specific_gtol_frame_evidence(gtol: Any, *, typed: Callable[[Any, str], Any]) -> dict[str, Any]:
    """Read frame data through the format-appropriate, read-only GTol API."""
    format_read, raw_format = _specific_api_method_read(gtol, "GetFormat")
    evidence: dict[str, Any] = {
        "format_read": format_read,
        "format_code": _integer_code(raw_format),
        "format_name": None,
        "frame_count_read": None,
        "reported_frame_count": None,
        "index_base": 1,
        "frames": [],
    }
    if format_read["read_status"] != "returned_scalar":
        evidence["status"] = "format_unavailable"
        return evidence

    format_code = evidence["format_code"]
    format_names = {1: "GTOL_SW2021", 2: "GTOL_SW2022"}
    evidence["format_name"] = format_names.get(format_code)
    if format_code not in format_names:
        evidence["status"] = "unknown_format"
        return evidence

    frame_count_read, raw_frame_count = _specific_api_method_read(gtol, "GetFrameCount")
    evidence["frame_count_read"] = frame_count_read
    if frame_count_read["read_status"] != "returned_scalar":
        evidence["status"] = "frame_count_unavailable"
        return evidence
    frame_count = _integer_code(raw_frame_count)
    if frame_count is None or frame_count < 0:
        evidence["status"] = "frame_count_invalid"
        if frame_count is not None:
            evidence["reported_frame_count"] = frame_count
        return evidence

    evidence["reported_frame_count"] = frame_count
    max_frames = 2 if format_code == 1 else _MAX_SPECIFIC_ANNOTATION_FRAMES
    read_count = min(frame_count, max_frames)
    evidence["truncated"] = frame_count > max_frames
    frames: list[dict[str, Any]] = []
    for index in range(1, read_count + 1):
        frame: dict[str, Any] = {"index": index}
        if format_code == 1:
            symbols_read, _ = _specific_api_method_read(gtol, "GetFrameSymbols3", index)
            values_read, _ = _specific_api_method_read(gtol, "GetFrameValues", index)
            frame["symbols_read"] = symbols_read
            frame["values_read"] = values_read
            frame["symbols"] = symbols_read.get("values")
            frame["values"] = values_read.get("values")
            frame["status"] = (
                "returned"
                if symbols_read["read_status"] == "returned_values"
                and values_read["read_status"] == "returned_values"
                else "partial"
            )
        else:
            raw_frame, frame_error = _try_method(gtol, "GetFrame", index)
            frame["method"] = "GetFrame"
            if frame_error:
                frame["read_status"] = (
                    "method_unavailable" if _api_member_missing(frame_error)
                    else "requires_arguments" if _api_requires_arguments(frame_error)
                    else "error"
                )
                if not _api_member_missing(frame_error):
                    frame["error"] = frame_error
                frame["status"] = "partial"
            elif raw_frame is None:
                frame["read_status"] = "null_return"
                frame["status"] = "null_frame"
            else:
                try:
                    typed_frame = typed(raw_frame, "IGtolFrame")
                except Exception as exc:
                    frame["read_status"] = "interface_error"
                    frame["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
                    frame["status"] = "interface_error"
                else:
                    frame["read_status"] = "returned"
                    xml_read = _specific_text_method_read(typed_frame, "GetSymbolXml")
                    frame["symbol_xml_read"] = xml_read
                    if xml_read["read_status"] == "returned":
                        frame["symbol_xml"] = xml_read["text"]
                        frame["status"] = "returned"
                    elif xml_read["read_status"] == "null_return":
                        frame["status"] = "null_symbol_xml"
                    else:
                        frame["status"] = "partial"
        frames.append(frame)

    evidence["frames"] = frames
    if evidence["truncated"]:
        evidence["status"] = "truncated"
    elif any(frame.get("status") != "returned" for frame in frames):
        evidence["status"] = "partial"
    elif frame_count == 0:
        evidence["status"] = "empty"
    else:
        evidence["status"] = "returned"
    return evidence


def _specific_evidence_has_problem(value: Any) -> bool:
    problem_statuses = {
        "error",
        "requires_arguments",
        "method_unavailable",
        "non_text_return",
        "invalid_scalar",
        "interface_error",
        "partial",
        "count_unavailable",
        "invalid_count_return",
        "truncated",
        "format_unavailable",
        "unknown_format",
        "frame_count_unavailable",
        "frame_count_invalid",
        "null_frame",
        "null_symbol_xml",
    }
    if isinstance(value, dict):
        if value.get("read_status") in problem_statuses or value.get("status") in problem_statuses:
            return True
        return any(_specific_evidence_has_problem(item) for item in value.values())
    if isinstance(value, (tuple, list)):
        return any(_specific_evidence_has_problem(item) for item in value)
    return False


def _specific_evidence_has_text(value: Any) -> bool:
    if isinstance(value, dict):
        if isinstance(value.get("text"), str) or isinstance(value.get("symbol_xml"), str):
            return True
        raw_values = value.get("values")
        if isinstance(raw_values, list) and any(isinstance(item, str) for item in raw_values):
            return True
        return any(_specific_evidence_has_text(item) for item in value.values())
    if isinstance(value, (tuple, list)):
        return any(_specific_evidence_has_text(item) for item in value)
    return False


def _specific_annotation_text_evidence(
    raw_specific: Any,
    *,
    annotation_type_code: int,
    typed: Callable[[Any, str], Any],
) -> dict[str, Any]:
    """Read documented text members for dimensions, GTols, and surface-finish symbols."""
    interface = _SPECIFIC_ANNOTATION_INTERFACES[annotation_type_code]
    evidence: dict[str, Any] = {
        "annotation_type_code": annotation_type_code,
        "interface": interface,
        "interface_read_status": "not_attempted",
        "status": "not_read",
    }
    if isinstance(raw_specific, str):
        evidence["interface_read_status"] = "not_required"
        evidence["text"] = raw_specific
        evidence["status"] = "returned"
        return evidence
    if raw_specific is None:
        evidence["interface_read_status"] = "null_return"
        evidence["status"] = "specific_annotation_unavailable"
        return evidence

    try:
        specific = typed(raw_specific, interface)
    except Exception as exc:
        evidence["interface_read_status"] = "interface_error"
        evidence["interface_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        evidence["status"] = "interface_error"
        return evidence
    if specific is None:
        evidence["interface_read_status"] = "null_return"
        evidence["status"] = "specific_annotation_unavailable"
        return evidence
    evidence["interface_read_status"] = "returned"

    if annotation_type_code == 4:
        evidence["get_text_parts"] = _specific_enum_text_reads(
            specific,
            method="GetText",
            enum_type="swDimensionTextParts_e",
            members=_DIMENSION_SPECIFIC_TEXT_PARTS,
        )
    elif annotation_type_code == 5:
        evidence["get_text_parts"] = _specific_enum_text_reads(
            specific,
            method="GetText",
            enum_type="swGTolTextParts_e",
            members=_GTOL_SPECIFIC_TEXT_PARTS,
        )
        evidence["text_items"] = _specific_counted_text_items(
            specific,
            count_method="GetTextCount",
            item_method="GetTextAtIndex",
            index_base=0,
        )
        evidence["below_frame_text_lines"] = _specific_counted_text_items(
            specific,
            count_method="GetBelowFrameTextLineCount",
            item_method="GetBelowFrameTextAt",
            index_base=1,
        )
        evidence["frame_evidence"] = _specific_gtol_frame_evidence(specific, typed=typed)
    elif annotation_type_code == 7:
        evidence["text_items"] = _specific_counted_text_items(
            specific,
            count_method="GetTextCount",
            item_method="GetTextAtIndex",
            index_base=0,
        )
        evidence["get_text_parts"] = _specific_enum_text_reads(
            specific,
            method="GetText",
            enum_type="swSurfaceFinishSymbolText_e",
            members=_SURFACE_FINISH_SPECIFIC_TEXT_PARTS,
        )

    has_text = _specific_evidence_has_text(evidence)
    has_problem = _specific_evidence_has_problem(evidence)
    evidence["status"] = "partial" if has_problem else "returned" if has_text else "no_text_returned"
    return evidence


def _view_annotation_record(
    raw_annotation: Any,
    *,
    typed: Callable[[Any, str], Any],
    index: int,
) -> tuple[dict[str, Any], list[str]]:
    record: dict[str, Any] = {
        "index": index,
        "annotation_name": None,
        "annotation_type_code": None,
        "specific_annotation_read_status": "not_read",
        "text_reads": [],
        "warnings": [],
    }
    warnings: list[str] = []
    try:
        annotation = typed(raw_annotation, "IAnnotation")
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        record["status"] = "interface_error"
        record["error"] = error
        record["warnings"].append(f"IAnnotation illisible: {error}")
        return record, [record["warnings"][-1]]

    record["annotation_name"] = _text(_safe_method(annotation, "GetName"))
    record["annotation_type_code"] = _integer_code(_safe_method(annotation, "GetType"))
    for member in ("GetText", "GetCalloutString", "GetCalloutText"):
        record["text_reads"].append(
            _text_read_record(annotation, member, source="IAnnotation")
        )

    specific, specific_error = _try_method(annotation, "GetSpecificAnnotation")
    if specific_error:
        record["specific_annotation_read_status"] = (
            "method_unavailable" if _api_member_missing(specific_error) else "error"
        )
        if not _api_member_missing(specific_error):
            record["specific_annotation_error"] = specific_error
            warnings.append(f"Lecture de IAnnotation.GetSpecificAnnotation impossible: {specific_error}")
    elif specific is None:
        record["specific_annotation_read_status"] = "null_return"
    elif isinstance(specific, str):
        record["specific_annotation_read_status"] = "returned_text"
        record["specific_annotation_text"] = specific
    else:
        record["specific_annotation_read_status"] = "returned_object"
        record["specific_annotation_type"] = type(specific).__name__
        record["specific_annotation_dispatch_type_info"] = _dispatch_type_info_evidence(specific)
        record["text_reads"].extend(
            _text_read_record(
                specific,
                member,
                source="IAnnotation.GetSpecificAnnotation",
            )
            for member in _CALLOUT_TEXT_METHODS
        )
        record["text_reads"].extend(
            _text_read_record(
                specific,
                member,
                source="IAnnotation.GetSpecificAnnotation",
                is_property=True,
            )
            for member in _CALLOUT_TEXT_PROPERTIES
        )

    specific_text_evidence = None
    annotation_type_code = record["annotation_type_code"]
    if annotation_type_code in _SPECIFIC_ANNOTATION_INTERFACES and specific_error is None:
        specific_text_evidence = _specific_annotation_text_evidence(
            specific,
            annotation_type_code=annotation_type_code,
            typed=typed,
        )
        record["specific_annotation_text_evidence"] = specific_text_evidence
        if specific_text_evidence["status"] in {"partial", "interface_error", "specific_annotation_unavailable"}:
            warnings.append(
                f"Lecture spécifique de {specific_text_evidence['interface']} partielle ou indisponible."
            )

    has_text = (
        isinstance(record.get("specific_annotation_text"), str)
        or any(
            read.get("read_status") == "returned"
            and (isinstance(read.get("text"), str) or read.get("text_values"))
            for read in record["text_reads"]
        )
        or (specific_text_evidence is not None and specific_text_evidence.get("status") == "returned")
    )
    expected_specific_gettext_signature = (
        specific_text_evidence is not None
        and specific_text_evidence.get("interface_read_status") == "returned"
    )
    text_read_incomplete = any(
        read.get("read_status") in {"error", "requires_arguments"}
        and not (
            expected_specific_gettext_signature
            and read.get("source") == "IAnnotation.GetSpecificAnnotation.GetText"
            and read.get("read_status") == "requires_arguments"
        )
        for read in record["text_reads"]
    )
    specific_read_partial = (
        specific_text_evidence is not None
        and specific_text_evidence.get("status") in {"partial", "interface_error", "specific_annotation_unavailable"}
    )
    record["status"] = (
        "partial"
        if specific_read_partial
        else "returned_text"
        if has_text
        else "partial"
        if warnings or text_read_incomplete
        else "returned"
    )
    record["warnings"] = warnings.copy()
    return record, warnings


def _view_annotation_evidence(
    view_object: Any,
    *,
    typed: Callable[[Any, str], Any],
    sheet: str,
    view: str,
    view_kind: str,
) -> tuple[dict[str, Any], list[str]]:
    """Probe optional view annotation collections without selecting or editing objects."""
    evidence: dict[str, Any] = {
        "sheet": sheet,
        "view": view,
        "view_kind": view_kind,
        "method": None,
        "status": "not_read",
        "reported_annotation_count": None,
        "extracted_annotation_count": 0,
        "truncated": False,
        "annotations": [],
        "warnings": [],
    }
    warnings: list[str] = []
    raw_items, collection_error = _try_method(view_object, "GetAnnotations")
    if collection_error:
        evidence["get_annotations_read_status"] = (
            "method_unavailable" if _api_member_missing(collection_error) else "error"
        )
        if not _api_member_missing(collection_error):
            evidence["get_annotations_error"] = collection_error
            warnings.append(f"Lecture de IView.GetAnnotations impossible sur {sheet}/{view}: {collection_error}")
    elif raw_items is not None:
        evidence["get_annotations_read_status"] = "returned"
        items = _items(raw_items)
        if items:
            evidence["method"] = "IView.GetAnnotations"
            evidence["reported_annotation_count"] = len(items)
        else:
            evidence["get_annotations_read_status"] = "empty"
            raw_items = None
    else:
        evidence["get_annotations_read_status"] = "null_return"

    if raw_items is None:
        linked_method = None
        raw_first = None
        first_error = None
        for candidate in ("GetFirstAnnotation3", "GetFirstAnnotation2", "GetFirstAnnotation"):
            candidate_value, candidate_error = _try_method(view_object, candidate)
            if candidate_error is None:
                linked_method = candidate
                raw_first = candidate_value
                break
            if not _api_member_missing(candidate_error):
                first_error = candidate_error
                linked_method = candidate
                break
        if linked_method is None:
            evidence["status"] = (
                "partial" if warnings else "method_unavailable"
            )
            evidence["warnings"] = warnings.copy()
            return evidence, warnings
        evidence["method"] = f"IView.{linked_method} -> IAnnotation.GetNext3"
        if first_error:
            evidence["status"] = "partial"
            evidence["first_annotation_error"] = first_error
            warnings.append(
                f"Lecture de IView.{linked_method} impossible sur {sheet}/{view}: {first_error}"
            )
            evidence["warnings"] = warnings.copy()
            return evidence, warnings
        if raw_first is None:
            evidence["status"] = "partial" if warnings else "empty"
            evidence["reported_annotation_count"] = 0
            evidence["warnings"] = warnings.copy()
            return evidence, warnings
        items = []
        current = raw_first
        visited: set[int] = set()
        while current is not None and len(items) < _MAX_ANNOTATIONS_PER_VIEW:
            if id(current) in visited:
                warnings.append(f"Cycle détecté dans les annotations de {sheet}/{view}; parcours interrompu.")
                break
            visited.add(id(current))
            items.append(current)
            next_value = None
            next_error = None
            for next_method in ("GetNext3", "GetNext2", "GetNext"):
                next_value, next_error = _try_method(current, next_method)
                if next_error is None:
                    break
                if not _api_member_missing(next_error):
                    break
            if next_error:
                warnings.append(
                    f"Lecture de IAnnotation.GetNext impossible sur {sheet}/{view}: {next_error}"
                )
                break
            current = next_value
        if current is not None and len(items) >= _MAX_ANNOTATIONS_PER_VIEW:
            evidence["truncated"] = True
            warnings.append(
                f"Limite de {_MAX_ANNOTATIONS_PER_VIEW} annotations atteinte sur {sheet}/{view}."
            )
        evidence["reported_annotation_count"] = None if evidence["truncated"] else len(items)
    else:
        items = _items(raw_items)
        evidence["method"] = "IView.GetAnnotations"
        evidence["reported_annotation_count"] = len(items)

    if len(items) > _MAX_ANNOTATIONS_PER_VIEW:
        evidence["truncated"] = True
        warnings.append(
            f"Limite de {_MAX_ANNOTATIONS_PER_VIEW} annotations atteinte sur {sheet}/{view}."
        )
    records: list[dict[str, Any]] = []
    for index, raw_annotation in enumerate(items[:_MAX_ANNOTATIONS_PER_VIEW]):
        if raw_annotation is None:
            record = {
                "index": index,
                "status": "null_annotation",
                "warnings": ["Annotation nulle retournée par l'API."],
            }
            records.append(record)
            warnings.append(f"Annotation nulle à l'index {index} sur {sheet}/{view}.")
            continue
        record, record_warnings = _view_annotation_record(
            raw_annotation,
            typed=typed,
            index=index,
        )
        records.append(record)
        warnings.extend(f"Annotation {index} sur {sheet}/{view}: {warning}" for warning in record_warnings)
    evidence["annotations"] = records
    evidence["extracted_annotation_count"] = len(records)
    evidence["status"] = (
        "partial"
        if warnings
        or evidence["truncated"]
        or any(record.get("status") in {"partial", "interface_error"} for record in records)
        else "returned"
    )
    evidence["warnings"] = warnings.copy()
    return evidence, warnings


def _view_note_evidence(
    view_object: Any,
    *,
    typed: Callable[[Any, str], Any],
    sheet: str,
    view: str,
    view_kind: str,
    first_note_index: int,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Read note text from a view; fall back to the documented linked traversal."""
    evidence: dict[str, Any] = {
        "sheet": sheet,
        "view": view,
        "view_kind": view_kind,
        "method": "IView.GetNotes",
        "status": "not_read",
        "reported_note_count": None,
        "extracted_note_count": 0,
        "truncated": False,
        "warnings": [],
    }
    warnings: list[str] = []
    raw_notes, read_error = _try_method(view_object, "GetNotes")
    if read_error or raw_notes is None:
        if read_error:
            evidence["status"] = "get_notes_error"
            evidence["get_notes_error"] = read_error
            warnings.append(f"Lecture de IView.GetNotes impossible sur {sheet}/{view}: {read_error}")
        else:
            evidence["status"] = "get_notes_null_return"
            warnings.append(
                f"IView.GetNotes a retourné None sur {sheet}/{view}; essai du parcours alternatif."
            )

        evidence["method"] = "IView.GetFirstNote -> INote.GetNext"
        raw_note, first_error = _try_method(view_object, "GetFirstNote")
        if first_error:
            evidence["status"] = "read_error"
            evidence["fallback_error"] = first_error
            warnings.append(f"Parcours de notes impossible sur {sheet}/{view}: {first_error}")
            evidence["warnings"] = warnings.copy()
            return [], evidence, warnings
        if raw_note is None:
            evidence["status"] = "fallback_empty"
            evidence["reported_note_count"] = 0
            evidence["warnings"] = warnings.copy()
            return [], evidence, warnings

        records: list[dict[str, Any]] = []
        next_note = raw_note
        while next_note is not None and len(records) < _MAX_NOTES_PER_VIEW:
            note_index = first_note_index + len(records)
            record = _note_record(
                next_note,
                typed=typed,
                note_id=f"N{note_index:05d}",
                sheet=sheet,
                view=view,
                view_kind=view_kind,
                source_method="IView.GetFirstNote -> INote.GetNext/GetText",
            )
            records.append(record)
            warnings.extend(f"{record['note_id']}: {warning}" for warning in record["warnings"])
            try:
                typed_note = typed(next_note, "INote")
            except Exception as exc:
                evidence["status"] = "partial"
                warnings.append(f"Note suivante illisible sur {sheet}/{view}: {type(exc).__name__}.")
                break
            next_note, next_error = _try_method(typed_note, "GetNext")
            if next_error:
                evidence["status"] = "partial"
                warnings.append(f"Lecture de INote.GetNext impossible sur {sheet}/{view}: {next_error}")
                break
        else:
            if next_note is not None:
                evidence["status"] = "truncated"
                evidence["truncated"] = True
                warnings.append(f"Limite de {_MAX_NOTES_PER_VIEW} notes atteinte sur {sheet}/{view}.")
        if evidence["status"] in {"get_notes_error", "get_notes_null_return"}:
            evidence["status"] = "fallback_returned"
        evidence["extracted_note_count"] = len(records)
        evidence["reported_note_count"] = len(records) if not evidence["truncated"] else None
        evidence["warnings"] = warnings.copy()
        return records, evidence, warnings

    raw_items = _items(raw_notes)
    evidence["reported_note_count"] = len(raw_items)
    if len(raw_items) > _MAX_NOTES_PER_VIEW:
        evidence["truncated"] = True
        warnings.append(f"Limite de {_MAX_NOTES_PER_VIEW} notes atteinte sur {sheet}/{view}.")
    records = []
    for offset, raw_note in enumerate(raw_items[:_MAX_NOTES_PER_VIEW]):
        note_index = first_note_index + offset
        record = _note_record(
            raw_note,
            typed=typed,
            note_id=f"N{note_index:05d}",
            sheet=sheet,
            view=view,
            view_kind=view_kind,
        )
        records.append(record)
        warnings.extend(f"{record['note_id']}: {warning}" for warning in record["warnings"])
    evidence["extracted_note_count"] = len(records)
    evidence["status"] = "truncated" if evidence["truncated"] else (
        "partial" if any(record["status"] != "returned" for record in records) else "returned"
    )
    evidence["warnings"] = warnings.copy()
    return records, evidence, warnings


def _sheet_title_block_note_evidence(
    drawing: Any,
    *,
    typed: Callable[[Any, str], Any],
    sheet: str,
    first_note_index: int,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Read title-block notes without activating or editing the drawing sheet."""
    evidence: dict[str, Any] = {
        "sheet": sheet,
        "view": None,
        "view_kind": "title_block",
        "method": "IDrawingDoc.Sheet -> ISheet.TitleBlock.GetNotes",
        "title_block_accessor": "ISheet.TitleBlock",
        "status": "not_read",
        "reported_note_count": None,
        "extracted_note_count": 0,
        "truncated": False,
        "warnings": [],
    }
    warnings: list[str] = []
    raw_sheet, sheet_error = _try_method(drawing, "Sheet", sheet)
    if sheet_error or raw_sheet is None:
        error = sheet_error or "IDrawingDoc.Sheet a retourné None."
        evidence["status"] = "read_error"
        evidence["error"] = error
        warnings.append(f"Accès à la feuille {sheet} pour lire son bloc-titre impossible: {error}")
        evidence["warnings"] = warnings.copy()
        return [], evidence, warnings
    try:
        sheet_object = typed(raw_sheet, "ISheet")
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        evidence["status"] = "interface_error"
        evidence["error"] = error
        warnings.append(f"ISheet illisible sur {sheet}: {error}")
        evidence["warnings"] = warnings.copy()
        return [], evidence, warnings

    raw_title_block, title_block_error = _try_attribute(sheet_object, "TitleBlock")
    accessor_errors = []
    if title_block_error:
        accessor_errors.append(title_block_error)
        evidence["title_block_property_error"] = title_block_error
    if raw_title_block is None or title_block_error:
        fallback_title_block, fallback_error = _try_method(sheet_object, "GetTitleBlock")
        evidence["title_block_method_read_status"] = (
            "method_unavailable" if fallback_error and _api_member_missing(fallback_error)
            else "error" if fallback_error
            else "null_return" if fallback_title_block is None
            else "returned"
        )
        if fallback_error and not _api_member_missing(fallback_error):
            evidence["title_block_method_error"] = fallback_error
        if fallback_error is None and fallback_title_block is not None:
            raw_title_block = fallback_title_block
            evidence["title_block_accessor"] = "ISheet.GetTitleBlock"
            evidence["method"] = "IDrawingDoc.Sheet -> ISheet.GetTitleBlock -> ITitleBlock.GetNotes"
        elif fallback_error and not _api_member_missing(fallback_error):
            accessor_errors.append(fallback_error)
    if raw_title_block is None:
        if accessor_errors:
            evidence["status"] = "title_block_read_error"
            evidence["error"] = "; ".join(accessor_errors)
            warnings.append(
                f"Accès au bloc-titre de {sheet} impossible: {evidence['error']}"
            )
        else:
            evidence["status"] = "no_title_block"
            evidence["reported_note_count"] = 0
        evidence["warnings"] = warnings.copy()
        return [], evidence, warnings
    try:
        title_block = typed(raw_title_block, "ITitleBlock")
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        evidence["status"] = "interface_error"
        evidence["error"] = error
        warnings.append(f"ITitleBlock illisible sur {sheet}: {error}")
        evidence["warnings"] = warnings.copy()
        return [], evidence, warnings

    raw_notes, notes_error = _try_method(title_block, "GetNotes")
    using_linked_fallback = notes_error is not None or raw_notes is None
    if using_linked_fallback:
        evidence["get_notes_read_status"] = (
            "error" if notes_error else "null_return"
        )
        if notes_error:
            evidence["get_notes_error"] = notes_error
            if not _api_member_missing(notes_error):
                warnings.append(f"Lecture de ITitleBlock.GetNotes impossible sur {sheet}: {notes_error}")
        else:
            warnings.append(
                f"ITitleBlock.GetNotes a retourné None sur {sheet}; essai du parcours lié des notes."
            )
        evidence["method"] = (
            f"IDrawingDoc.Sheet -> {evidence['title_block_accessor']}.GetFirstNote -> INote.GetNext"
        )
        evidence["fallback_method"] = "ITitleBlock.GetFirstNote -> INote.GetNext"
        raw_note, first_error = _try_method(title_block, "GetFirstNote")
        if first_error:
            evidence["status"] = (
                "fallback_unavailable" if _api_member_missing(first_error) else "read_error"
            )
            if not _api_member_missing(first_error):
                evidence["fallback_error"] = first_error
                warnings.append(f"Parcours alternatif des notes du bloc-titre impossible sur {sheet}: {first_error}")
            evidence["warnings"] = warnings.copy()
            return [], evidence, warnings
        if raw_note is None:
            evidence["status"] = "fallback_empty"
            evidence["reported_note_count"] = 0
            evidence["warnings"] = warnings.copy()
            return [], evidence, warnings

        records: list[dict[str, Any]] = []
        current = raw_note
        visited: set[int] = set()
        while current is not None and len(records) < _MAX_NOTES_PER_VIEW:
            if id(current) in visited:
                evidence["status"] = "partial"
                warnings.append(f"Cycle détecté dans les notes du bloc-titre de {sheet}; parcours interrompu.")
                break
            visited.add(id(current))
            note_index = first_note_index + len(records)
            record = _note_record(
                current,
                typed=typed,
                note_id=f"N{note_index:05d}",
                sheet=sheet,
                view=None,
                view_kind="title_block",
                source_method="ITitleBlock.GetFirstNote -> INote.GetNext/GetText",
            )
            records.append(record)
            warnings.extend(f"{record['note_id']}: {warning}" for warning in record["warnings"])
            try:
                note = typed(current, "INote")
            except Exception as exc:
                evidence["status"] = "partial"
                warnings.append(f"INote illisible dans le bloc-titre de {sheet}: {type(exc).__name__}.")
                break
            next_note, next_error = _try_method(note, "GetNext")
            if next_error:
                evidence["status"] = "partial"
                warnings.append(f"Lecture de INote.GetNext impossible dans le bloc-titre de {sheet}: {next_error}")
                break
            current = next_note
        if current is not None and len(records) >= _MAX_NOTES_PER_VIEW:
            evidence["status"] = "truncated"
            evidence["truncated"] = True
            warnings.append(f"Limite de {_MAX_NOTES_PER_VIEW} notes atteinte dans le bloc-titre de {sheet}.")
        evidence["extracted_note_count"] = len(records)
        evidence["reported_note_count"] = len(records) if not evidence["truncated"] else None
        if evidence["status"] not in {"partial", "truncated"}:
            evidence["status"] = "fallback_returned"
        evidence["warnings"] = warnings.copy()
        return records, evidence, warnings

    raw_items = _items(raw_notes)
    evidence["get_notes_read_status"] = "returned"
    evidence["reported_note_count"] = len(raw_items)
    if len(raw_items) > _MAX_NOTES_PER_VIEW:
        evidence["truncated"] = True
        warnings.append(f"Limite de {_MAX_NOTES_PER_VIEW} notes atteinte dans le bloc-titre de {sheet}.")
    records = []
    for offset, raw_note in enumerate(raw_items[:_MAX_NOTES_PER_VIEW]):
        note_index = first_note_index + offset
        record = _note_record(
            raw_note,
            typed=typed,
            note_id=f"N{note_index:05d}",
            sheet=sheet,
            view=None,
            view_kind="title_block",
            source_method=f"{evidence['title_block_accessor']}.GetNotes -> INote.GetText",
        )
        records.append(record)
        warnings.extend(f"{record['note_id']}: {warning}" for warning in record["warnings"])
    evidence["extracted_note_count"] = len(records)
    evidence["status"] = "truncated" if evidence["truncated"] else (
        "partial" if any(record["status"] != "returned" for record in records) else "returned"
    )
    evidence["warnings"] = warnings.copy()
    return records, evidence, warnings


def _display_data_annotation(raw_annotation: Any, *, typed: Callable[[Any, str], Any]) -> dict[str, Any]:
    """Read an annotation's displayed line records, retaining raw API coordinates."""
    record: dict[str, Any] = {
        "annotation_name": None,
        "annotation_type_code": None,
        "display_data_status": "not_read",
        "reported_line_count": None,
        "line_count": 0,
        "coordinate_space": "IDisplayData.GetLineAtIndex3 (frame not normalized to view or sheet)",
        "coordinate_units": "API system lengths; raw meter values and millimeters are both retained",
        "lines": [],
        "warnings": [],
    }
    try:
        annotation = typed(raw_annotation, "IAnnotation")
    except Exception as exc:
        record["display_data_status"] = "annotation_error"
        record["warnings"].append(f"IAnnotation illisible: {type(exc).__name__}: {str(exc)[:180]}")
        return record

    record["annotation_name"] = _text(_safe_method(annotation, "GetName"))
    record["annotation_type_code"] = _integer_code(_safe_method(annotation, "GetType"))
    raw_display_data, display_error = _try_method(annotation, "GetDisplayData")
    if display_error:
        record["display_data_status"] = "read_error"
        record["warnings"].append(f"Lecture de IAnnotation.GetDisplayData impossible: {display_error}")
        return record
    if raw_display_data is None:
        record["display_data_status"] = "null_return"
        record["warnings"].append("IAnnotation.GetDisplayData a retourné None.")
        return record
    try:
        display_data = typed(raw_display_data, "IDisplayData")
    except Exception as exc:
        record["display_data_status"] = "display_data_error"
        record["warnings"].append(f"IDisplayData illisible: {type(exc).__name__}: {str(exc)[:180]}")
        return record

    raw_count, count_error = _try_method(display_data, "GetLineCount")
    if count_error:
        record["display_data_status"] = "count_read_error"
        record["warnings"].append(f"Lecture de IDisplayData.GetLineCount impossible: {count_error}")
        return record
    line_count = _integer_code(raw_count)
    if line_count is None or line_count < 0:
        record["display_data_status"] = "count_invalid"
        record["warnings"].append("IDisplayData.GetLineCount a renvoyé un compte invalide.")
        return record
    record["reported_line_count"] = line_count
    if line_count == 0:
        record["display_data_status"] = "empty"
        return record

    partial = False
    for index in range(min(line_count, _MAX_DISPLAYDATA_LINES_PER_ANNOTATION)):
        raw_line, line_error = _try_method(display_data, "GetLineAtIndex3", index)
        line: dict[str, Any] = {"index": index}
        if line_error:
            partial = True
            line["read_error"] = line_error
            record["warnings"].append(f"GetLineAtIndex3({index}) impossible: {line_error}")
            record["lines"].append(line)
            continue

        line_values = [_finite_float(value) for value in _items(raw_line)]
        if len(line_values) < 10:
            partial = True
            record["warnings"].append(
                f"GetLineAtIndex3({index}) a retourné {len(line_values)} valeur(s), 10 attendues."
            )
        elif len(line_values) > 10:
            partial = True
            record["warnings"].append(
                f"GetLineAtIndex3({index}) a retourné {len(line_values)} valeur(s), 10 attendues."
            )
        if any(value is None for value in line_values[:10]):
            partial = True
            record["warnings"].append(f"GetLineAtIndex3({index}) contient une valeur non numérique.")
        fields = line_values[:10] + [None] * max(0, 10 - len(line_values))
        line.update(_colorref_fields(fields[0]))
        line["line_type_code"] = _integer_code(fields[1])
        line_style_code = _integer_code(fields[2])
        line_weight_code = _integer_code(fields[3])
        line["line_style_code"] = line_style_code
        line["line_style_name"] = _SW_LINE_STYLE_NAMES.get(line_style_code)
        line["line_weight_code"] = line_weight_code
        line["line_weight_name"] = _SW_LINE_WEIGHT_NAMES.get(line_weight_code)
        line["start_point_m"] = [None if value is None else round(value, 12) for value in fields[4:7]]
        line["end_point_m"] = [None if value is None else round(value, 12) for value in fields[7:10]]
        line["start_point_mm"] = _point_mm(fields[4:7])
        line["end_point_mm"] = _point_mm(fields[7:10])
        record["lines"].append(line)

    record["line_count"] = len(record["lines"])
    if line_count > _MAX_DISPLAYDATA_LINES_PER_ANNOTATION:
        partial = True
        record["warnings"].append(
            f"Limite de {_MAX_DISPLAYDATA_LINES_PER_ANNOTATION} segments par annotation atteinte; segments restants ignorés."
        )
    record["display_data_status"] = "partial" if partial else "returned"
    return record


def _annotation_collection_evidence(
    view: Any,
    *,
    collection_method: str,
    item_interface: str,
    typed: Callable[[Any, str], Any],
) -> dict[str, Any]:
    """Read centerline/center-mark annotation collections without selection edits."""
    evidence: dict[str, Any] = {
        "source_method": collection_method,
        "item_interface": item_interface,
        "status": "not_read",
        "annotation_count": 0,
        "annotations": [],
        "warnings": [],
    }
    raw_items, read_error = _try_method(view, collection_method)
    if read_error:
        evidence["status"] = "read_error"
        evidence["warnings"].append(f"Lecture de {collection_method} impossible: {read_error}")
        return evidence
    if raw_items is None:
        evidence["status"] = "null_return"
        evidence["warnings"].append(f"{collection_method} a retourné None.")
        return evidence

    items = _items(raw_items)
    if not items:
        evidence["status"] = "empty"
        return evidence

    evidence["annotation_count"] = len(items)
    partial = False
    for index, raw_item in enumerate(items[:_MAX_VIEW_CENTER_ANNOTATIONS]):
        annotation_record: dict[str, Any] = {"index": index}
        if raw_item is None:
            partial = True
            annotation_record["read_error"] = "Objet d'annotation nul."
            evidence["warnings"].append(f"{collection_method}: annotation nulle à l'index {index}.")
            evidence["annotations"].append(annotation_record)
            continue
        try:
            item = typed(raw_item, item_interface)
        except Exception as exc:
            partial = True
            annotation_record["read_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            evidence["warnings"].append(f"{item_interface} illisible à l'index {index}.")
            evidence["annotations"].append(annotation_record)
            continue

        raw_annotation, annotation_error = _try_method(item, "GetAnnotation")
        if annotation_error:
            partial = True
            annotation_record["read_error"] = annotation_error
            evidence["warnings"].append(f"{item_interface}.GetAnnotation impossible à l'index {index}: {annotation_error}")
        elif raw_annotation is None:
            partial = True
            annotation_record["read_error"] = "GetAnnotation a retourné None."
            evidence["warnings"].append(f"{item_interface}.GetAnnotation a retourné None à l'index {index}.")
        else:
            annotation_record.update(_display_data_annotation(raw_annotation, typed=typed))
            if annotation_record.get("display_data_status") not in ("returned", "empty"):
                partial = True
            if annotation_record.get("warnings"):
                evidence["warnings"].extend(
                    f"{item_interface} {index}: {warning}" for warning in annotation_record["warnings"]
                )
        evidence["annotations"].append(annotation_record)

    if len(items) > _MAX_VIEW_CENTER_ANNOTATIONS:
        partial = True
        evidence["warnings"].append(
            f"Limite de {_MAX_VIEW_CENTER_ANNOTATIONS} annotations atteinte; annotations restantes ignorées."
        )
    evidence["status"] = "partial" if partial else "returned"
    return evidence


def _view_line_evidence(
    view: Any,
    *,
    drawing: Any,
    typed: Callable[[Any, str], Any],
    model_extension: Any,
    sheet: str,
    view_name: str,
    model_scope: str | None,
    configuration: str | None,
    referenced_model_kind: str | None,
    math_utility: Any = None,
    compare_visible_edges: bool = False,
    edge_comparison_only: bool = False,
) -> dict[str, Any]:
    """Read distinct line sources without changing the drawing view."""
    display_mode_code = _integer_code(_safe_method(view, "GetDisplayMode2"))
    evidence: dict[str, Any] = {
        "sheet": sheet,
        "view": view_name,
        "model_scope": model_scope,
        "configuration": configuration,
        "referenced_model_kind": referenced_model_kind,
        "coordinate_space": "drawing_view",
        "coordinate_space_scope": "polylines and view_sketch_lines/view_sketch_arcs; annotation display lines retain their separate frame",
        "display_mode_code": display_mode_code,
        "view_to_sheet_transform": _view_to_sheet_transform(view),
        "model_to_view_transform": _model_to_view_transform(view),
        "polyline_status": "not_read",
        "polyline_count": 0,
        "source_entity_count": 0,
        "edge_comparison_only": edge_comparison_only,
        "line_style_index_counts": {},
        "line_font_name_counts": {},
        "line_font_lookup_error_count": 0,
        "polylines": [],
        "warnings": [],
    }

    def comparison_not_run(status: str) -> None:
        if compare_visible_edges:
            evidence["edge_visibility_comparison"] = _hlv_edge_visibility_comparison(
                view,
                source_entities=[],
                polylines=[],
                display_mode_code=display_mode_code,
                referenced_model_kind=referenced_model_kind,
                model_extension=model_extension,
                typed=typed,
                math_utility=math_utility,
                view_to_sheet_transform=evidence["view_to_sheet_transform"],
                unavailable_status=status,
                scan_silhouette_body_edges=edge_comparison_only,
            )

    # HiddenEdges is a getter-only diagnostic even in the narrowed HLV mode;
    # it is reported separately from GetPolylines7 and visible model edges.
    evidence["hidden_edges"] = _hidden_edge_evidence(
        view, model_extension=model_extension, typed=typed
    )
    # Centerlines/center marks are ALWAYS collected (cheap annotation
    # reads): the analyzer needs them on every extraction to detect a
    # missing axis line on revolved parts (« pièce test 2-4 »).
    evidence["centerlines"] = _annotation_collection_evidence(
        view,
        collection_method="GetCenterLines",
        item_interface="ICenterLine",
        typed=typed,
    )
    evidence["center_marks"] = _annotation_collection_evidence(
        view,
        collection_method="GetCenterMarks",
        item_interface="ICenterMark",
        typed=typed,
    )
    if not edge_comparison_only:
        evidence["view_sketch_lines"] = _flat_view_geometry_evidence(
            view,
            kind="line",
            method_name="GetLines4",
            method_args=(1,),
            count_method="GetLineCount2",
            count_args=(1,),
        )
        evidence["view_sketch_arcs"] = _flat_view_geometry_evidence(
            view,
            kind="arc",
            method_name="GetArcs4",
            method_args=(),
            count_method="GetArcCount",
            count_args=(),
        )

    raw_result, read_error = _try_method(view, "GetPolylines7", 1)
    if read_error:
        evidence["polyline_status"] = "read_error"
        evidence["warnings"].append(f"Lecture de IView.GetPolylines7 impossible: {read_error}")
        comparison_not_run("polylines_read_error")
        return evidence
    if raw_result is None:
        evidence["polyline_status"] = "null_return"
        evidence["warnings"].append("IView.GetPolylines7 a retourné None.")
        comparison_not_run("polylines_null_return")
        return evidence

    raw_entities, raw_data, split_error = _split_view_polyline_result(raw_result)
    if split_error:
        evidence["polyline_status"] = "unexpected_return"
        evidence["warnings"].append(split_error)
        comparison_not_run("polyline_return_unexpected")
        return evidence

    entities = _items(raw_entities)
    evidence["source_entity_count"] = len(entities)
    polylines, parse_warnings, truncated = _parse_view_polyline_data(raw_data)
    evidence["polyline_count"] = len(polylines)
    evidence["warnings"].extend(parse_warnings)
    evidence["source_entity_association"] = _polyline_source_association(
        entities,
        polylines,
        source_truncated=truncated,
        typed=typed,
    )
    if evidence["source_entity_association"]["status"] != "documented_positional_alignment":
        evidence["warnings"].append(
            "L'association source GetPolylines7 / polyline par indice n'est pas confirmée pour ce résultat incomplet ou de compte différent."
        )

    style_counts: dict[str, int] = {}
    font_name_counts: dict[str, int] = {}
    font_lookup_cache: dict[tuple[str, int], tuple[str | None, str | None]] = {}
    font_lookup_errors: set[tuple[str, int]] = set()
    for line in polylines:
        style_code = line["line_style_code"]
        style_key = "unknown" if style_code is None else str(style_code)
        style_counts[style_key] = style_counts.get(style_key, 0) + 1

        # SOLIDWORKS documents different lookup methods for these cases:
        # LineStyle (except -1) -> obsolete GetLineFontName; when LineStyle
        # is -1, LineFont -> GetLineFontName2. Neither value is swLineStyles_e.
        if style_code == -1:
            font_index = line["line_font_code"]
            font_name_api = "GetLineFontName2"
        else:
            font_index = style_code
            font_name_api = "GetLineFontName"

        font_name = None
        lookup_error = None
        if font_index is not None:
            cache_key = (font_name_api, font_index)
            if cache_key not in font_lookup_cache:
                raw_font_name, lookup_error = _try_method(drawing, font_name_api, font_index)
                font_lookup_cache[cache_key] = (_text(raw_font_name), lookup_error)
            font_name, lookup_error = font_lookup_cache[cache_key]
            if lookup_error:
                font_lookup_errors.add(cache_key)

        font_key = font_name or f"unresolved:{font_index}"
        font_name_counts[font_key] = font_name_counts.get(font_key, 0) + 1

        line_record = dict(line)
        line_record["line_font_lookup_index"] = font_index
        line_record["line_font_name_api"] = font_name_api if font_index is not None else None
        line_record["line_font_name"] = font_name
        if font_name:
            lookup_status = "resolved"
        elif lookup_error:
            lookup_status = "read_error"
        else:
            lookup_status = "name_unresolved" if font_index is not None else "index_unavailable"
        line_record["line_font_lookup_status"] = lookup_status
        source_entity = entities[line["polyline_index"]] if line["polyline_index"] < len(entities) else None
        line_record["source_entity_available"] = source_entity is not None
        evidence["polylines"].append(line_record)

    evidence["line_style_index_counts"] = style_counts
    evidence["line_font_name_counts"] = font_name_counts
    evidence["line_font_lookup_error_count"] = len(font_lookup_errors)
    if not polylines and not entities:
        evidence["polyline_status"] = "empty"
        evidence["warnings"].append(
            "Aucune polyligne renvoyée; le mode d'affichage ou l'état de génération de la vue peut limiter les données exposées."
        )
    elif truncated:
        evidence["polyline_status"] = "truncated"
    elif parse_warnings or len(entities) != len(polylines):
        evidence["polyline_status"] = "partial"
    else:
        evidence["polyline_status"] = "returned"

    if compare_visible_edges:
        evidence["edge_visibility_comparison"] = _hlv_edge_visibility_comparison(
            view,
            source_entities=entities,
            polylines=evidence["polylines"],
            display_mode_code=display_mode_code,
            referenced_model_kind=referenced_model_kind,
            model_extension=model_extension,
            typed=typed,
            math_utility=math_utility,
            view_to_sheet_transform=evidence["view_to_sheet_transform"],
            source_truncated=truncated,
            scan_silhouette_body_edges=edge_comparison_only,
        )
    return evidence


def extract_probe(
    drawing_document: Any,
    *,
    typed: Callable[[Any, str], Any],
    drawing_name: str | None = None,
    solidworks_revision: str | None = None,
    include_view_lines: bool = False,
    include_dimensions: bool = True,
    compare_visible_edges: bool = False,
    view_edge_visibility_only: bool = False,
    include_model_geometry: bool = False,
    math_utility: Any = None,
    hidden_line_style_preferences: dict[str, Any] | None = None,
    constants: Any = None,
) -> dict[str, Any]:
    """Extract read-only drawing evidence from an open drawing.

    ``include_dimensions=False`` keeps only per-view evidence. Set
    ``view_edge_visibility_only=True`` to enable the narrow HLV comparison
    without dimensions, centerlines, center marks, or user-sketch collection;
    the getter-only ``IView.HiddenEdges`` read remains enabled. The report also
    exposes the documented positional association between the entity array and
    polyline records from ``IView.GetPolylines7``. ``compare_visible_edges=True``
    compares those source entities with ``GetVisibleEntities2`` results. This
    comparison is exploratory and does not prove that missing entities render
    as hidden lines. ``hidden_line_style_preferences`` is optional, read-only
    preference evidence supplied by the native ``run_probe`` path. ``typed``
    converts COM objects to named SolidWorks interfaces and is injectable so
    the traversal can be tested without Windows or SolidWorks.
    """
    if view_edge_visibility_only:
        include_view_lines = True
        include_dimensions = False
        compare_visible_edges = True
    elif compare_visible_edges:
        include_view_lines = True

    drawing = typed(drawing_document, "IDrawingDoc")
    document_units_evidence = _document_units_evidence(drawing_document)
    warnings: list[str] = []
    dimensions: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    note_view_evidence: list[dict[str, Any]] = []
    note_scan_partial = False
    annotation_view_evidence: list[dict[str, Any]] = []
    annotation_scan_partial = False
    annotation_scan_available = False
    model_identity_evidence: list[dict[str, Any]] = []
    model_identity_ids_by_key: dict[str, str] = {}
    model_identity_by_id: dict[str, dict[str, Any]] = {}
    annotation_feature_links: list[dict[str, Any]] = []
    face_records: list[dict[str, Any]] = []
    view_line_records: list[dict[str, Any]] = []
    view_context_records: list[dict[str, Any]] = []
    seen_annotation_ids: set[str] = set()
    display_counter = 0

    raw_sheet_groups = _safe_method(drawing, "GetViews")
    sheet_groups = _items(raw_sheet_groups)
    if not sheet_groups:
        warnings.append("SOLIDWORKS n'a retourné aucune feuille/vue via IDrawingDoc.GetViews.")
        if include_dimensions:
            note_scan_partial = True

    for sheet_index, raw_group in enumerate(sheet_groups, start=1):
        raw_views = _items(raw_group)
        if not raw_views:
            warnings.append(f"Groupe de vues vide à l'index {sheet_index}.")
            if include_dimensions:
                note_scan_partial = True
            continue
        try:
            sheet_view = typed(raw_views[0], "IView")
        except Exception as exc:
            warnings.append(f"Impossible de lire la vue feuille {sheet_index}: {type(exc).__name__}.")
            if include_dimensions:
                note_scan_partial = True
            continue
        sheet_name = _text(_safe_method(sheet_view, "GetName2")) or f"sheet-{sheet_index}"
        if include_dimensions:
            title_block_notes, title_block_record, title_block_warnings = _sheet_title_block_note_evidence(
                drawing,
                typed=typed,
                sheet=sheet_name,
                first_note_index=len(notes) + 1,
            )
            notes.extend(title_block_notes)
            note_view_evidence.append(title_block_record)
            warnings.extend(title_block_warnings)
            if title_block_record["status"] in {
                "null_return",
                "partial",
                "read_error",
                "title_block_read_error",
                "interface_error",
                "fallback_empty",
                "fallback_returned",
                "fallback_unavailable",
                "truncated",
            }:
                note_scan_partial = True

        # The first IView in each GetViews() group is the sheet view itself.
        # It can carry sheet-level dimensions, so it is included rather than
        # silently skipped. The remaining views are model drawing views.
        for view_index, raw_view in enumerate(raw_views):
            try:
                view = typed(raw_view, "IView")
            except Exception as exc:
                warnings.append(f"Vue illisible sur {sheet_name}: {type(exc).__name__}.")
                if include_dimensions:
                    note_scan_partial = True
                continue
            view_name = _text(_safe_method(view, "GetName2")) or f"view-{view_index}"
            view_kind = "sheet" if view_index == 0 else "model_view"
            view_context_id = f"S{sheet_index:03d}/V{view_index:03d}"

            view_annotations: dict[str, Any] | None = None
            if include_dimensions:
                view_notes, view_note_record, view_note_warnings = _view_note_evidence(
                    view,
                    typed=typed,
                    sheet=sheet_name,
                    view=view_name,
                    view_kind=view_kind,
                    first_note_index=len(notes) + 1,
                )
                notes.extend(view_notes)
                note_view_evidence.append(view_note_record)
                warnings.extend(view_note_warnings)
                if view_note_record["status"] in {
                    "get_notes_error",
                    "get_notes_null_return",
                    "fallback_empty",
                    "fallback_returned",
                    "null_return",
                    "partial",
                    "read_error",
                    "truncated",
                }:
                    note_scan_partial = True

                view_annotations, annotation_warnings = _view_annotation_evidence(
                    view,
                    typed=typed,
                    sheet=sheet_name,
                    view=view_name,
                    view_kind=view_kind,
                )
                annotation_view_evidence.append(view_annotations)
                warnings.extend(annotation_warnings)
                if view_annotations["status"] == "partial":
                    annotation_scan_partial = True
                if view_annotations["status"] != "method_unavailable":
                    annotation_scan_available = True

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
            referenced_extension = ntpath.splitext(model_path or "")[1].lower()
            referenced_model_kind = {".sldprt": "part", ".sldasm": "assembly"}.get(referenced_extension)
            model_file_name = ntpath.basename(model_path) if model_path else None
            model_identity_id = None
            if model_document is not None:
                if model_path:
                    identity_key = (
                        ntpath.normcase(ntpath.normpath(model_path))
                        + "\\0"
                        + (configuration or "")
                    )
                else:
                    identity_key = f"unresolved-path:{view_context_id}"
                model_identity_id = model_identity_ids_by_key.get(identity_key)
                if model_identity_id is None:
                    model_identity_id = f"M{len(model_identity_evidence) + 1:04d}"
                    model_identity_ids_by_key[identity_key] = model_identity_id
                    file_identity = _file_identity(model_path)
                    save_state = _document_save_state(model_document)
                    identity_record: dict[str, Any] = {
                        "model_identity_id": model_identity_id,
                        "source_method": "IView.ReferencedDocument + IView.ReferencedConfiguration",
                        "model_file_name": model_file_name,
                        "model_kind": referenced_model_kind,
                        "configuration": configuration,
                        "model_scope": model_scope,
                        "file_identity": file_identity,
                        "document_save_state_evidence": save_state,
                        "identity_status": (
                            "source_hash_configuration_and_clean_state_available"
                            if file_identity.get("status") == "hashed"
                            and configuration
                            and save_state.get("status") == "returned"
                            and save_state.get("value") is False
                            else "incomplete_or_unsaved_source_state"
                        ),
                    }
                    model_identity_evidence.append(identity_record)
                    model_identity_by_id[model_identity_id] = identity_record
            if view_annotations is not None:
                view_annotations["model_file_name"] = model_file_name
                view_annotations["configuration"] = configuration
                view_annotations["model_scope"] = model_scope
                view_annotations["model_identity_id"] = model_identity_id
                view_annotations["model_identity_status"] = (
                    "referenced_document_unavailable" if model_document is None
                    else model_identity_by_id[model_identity_id]["identity_status"]
                )
            if view_kind == "model_view" and model_document is None:
                warnings.append(f"Modèle référencé indisponible pour la vue {sheet_name}/{view_name}.")
            elif view_kind == "model_view" and model_scope is None:
                warnings.append(f"Chemin/configuration non résolu pour la vue {sheet_name}/{view_name}; aucune comparaison inter-vue ne sera faite.")

            view_line_record = None
            if include_view_lines and view_kind == "model_view":
                view_line_record = _view_line_evidence(
                    view,
                    drawing=drawing,
                    typed=typed,
                    model_extension=model_extension,
                    sheet=sheet_name,
                    view_name=view_name,
                    model_scope=model_scope,
                    configuration=configuration,
                    referenced_model_kind=referenced_model_kind,
                    math_utility=math_utility,
                    compare_visible_edges=compare_visible_edges,
                    edge_comparison_only=view_edge_visibility_only,
                )
                view_line_records.append(view_line_record)
            elif view_kind == "model_view":
                # Minimal record: centerline evidence is cheap and always
                # required by the analyzer (trait d'axe des pièces de
                # révolution), even when full view-line diagnostics
                # (polylines/edges) were not requested.
                view_line_record = {
                    "sheet": sheet_name,
                    "view": view_name,
                    "model_scope": model_scope,
                    "configuration": configuration,
                    "referenced_model_kind": referenced_model_kind,
                    "minimal_centerline_record": True,
                    "centerlines": _annotation_collection_evidence(
                        view,
                        collection_method="GetCenterLines",
                        item_interface="ICenterLine",
                        typed=typed,
                    ),
                    "center_marks": _annotation_collection_evidence(
                        view,
                        collection_method="GetCenterMarks",
                        item_interface="ICenterMark",
                        typed=typed,
                    ),
                }
                view_line_records.append(view_line_record)

            if view_line_record is not None:
                view_to_sheet_transform = view_line_record.get("view_to_sheet_transform")
                model_to_view_transform = view_line_record.get("model_to_view_transform")
            else:
                view_to_sheet_transform = _view_to_sheet_transform(view)
                model_to_view_transform = (
                    _model_to_view_transform(view) if view_kind == "model_view" else None
                )
            view_context_record = _view_context_record(
                context_id=view_context_id,
                sheet_index=sheet_index,
                view_index=view_index,
                sheet=sheet_name,
                view_name=view_name,
                view_kind=view_kind,
                view_to_sheet_transform=view_to_sheet_transform,
                model_to_view_transform=model_to_view_transform,
            )
            view_context_record["model_identity_id"] = model_identity_id
            view_context_record["model_file_name"] = model_file_name
            view_context_record["model_scope"] = model_scope
            view_context_record["configuration"] = configuration
            view_context_records.append(view_context_record)

            if not include_dimensions:
                continue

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

                raw_position = None
                position_error = None
                if annotation is not None:
                    raw_position, position_error = _try_method(annotation, "GetPosition")
                position_values = [_finite_float(item) for item in _items(raw_position)]
                position_mm = None
                if len(position_values) >= 2 and all(item is not None for item in position_values[:2]):
                    position_mm = [round(float(item) * 1000, 6) for item in position_values[:3] if item is not None]
                if position_error:
                    dimension_warnings.append(f"Lecture de IAnnotation.GetPosition impossible: {position_error}")
                if annotation is None:
                    position_read_status = "not_attempted_annotation_unavailable"
                elif position_error:
                    position_read_status = "error"
                elif raw_position is None:
                    position_read_status = "null_return"
                elif position_mm is None:
                    position_read_status = "invalid_or_incomplete_return"
                else:
                    position_read_status = "returned"
                position_evidence = {
                    "method": "IAnnotation.GetPosition",
                    "read_status": position_read_status,
                    "raw_system_values_m": position_values,
                    "normalized_mm": position_mm,
                    "transformation_applied": False,
                    "coordinate_frame_status": "not_determined_by_probe",
                }
                if position_error:
                    position_evidence["error"] = position_error

                text_parts: dict[str, str | None] = {}
                text_part_evidence: dict[str, dict[str, Any]] = {}
                for part_name, part_code in _TEXT_PARTS.items():
                    raw_text, text_error = _try_method(display, "GetText", part_code)
                    text_parts[part_name] = _text(raw_text) if not text_error else None
                    part_evidence: dict[str, Any] = {
                        "part_code": part_code,
                        "method": "IDisplayDimension.GetText",
                        "text": None,
                        "read_status": "error" if text_error else "null_return" if raw_text is None else "returned",
                    }
                    if text_error:
                        part_evidence["error"] = text_error
                        dimension_warnings.append(
                            f"Lecture de IDisplayDimension.GetText({part_code}) impossible: {text_error}"
                        )
                    elif raw_text is not None:
                        part_evidence["text"] = raw_text if isinstance(raw_text, str) else _text(raw_text)
                    text_part_evidence[part_name] = part_evidence

                tolerance_evidence, tolerance_warnings = _dimension_tolerance_evidence(
                    dimension_object,
                    typed=typed,
                    constants=constants,
                )
                dimension_warnings.extend(tolerance_warnings)
                callout_api_evidence, callout_warnings = _dimension_callout_api_evidence(
                    display,
                    annotation,
                    typed=typed,
                )
                dimension_warnings.extend(callout_warnings)
                callout_text_evidence = {
                    "api_evidence": callout_api_evidence,
                    "text_characterization": _callout_text_characterization(
                        text_parts,
                        text_part_evidence,
                        callout_api_evidence,
                        tolerance_evidence,
                    ),
                }
                reference_dimension_evidence = _dimension_reference_evidence(
                    display,
                    dimension_object,
                )

                dimension_type_code = _safe_method(display, "GetType")
                model_dimension_type_code = (
                    _safe_method(dimension_object, "GetType") if dimension_object is not None else None
                )
                dimension_record: dict[str, Any] = {
                    "annotation_id": annotation_id,
                    "annotation_name": annotation_name,
                    "model_dimension_name": model_dimension_name,
                    "sheet": sheet_name,
                    "view": view_name,
                    "view_kind": view_kind,
                    "view_context_id": view_context_id,
                    "model_file_name": model_file_name,
                    "model_scope": model_scope,
                    "model_identity_id": model_identity_id,
                    "configuration": configuration,
                    "position_mm": position_mm,
                    "position_evidence": position_evidence,
                    "system_value": _dimension_value(dimension_object) if dimension_object is not None else None,
                    "dimension_type_code": dimension_type_code,
                    "model_dimension_type_code": model_dimension_type_code,
                    "diametric": _safe_attribute(display, "Diametric"),
                    "show_parenthesis": _safe_attribute(display, "ShowParenthesis"),
                    "driven_state": _safe_attribute(dimension_object, "DrivenState") if dimension_object is not None else None,
                    "dimension_tolerance_evidence": tolerance_evidence,
                    "reference_dimension_evidence": reference_dimension_evidence,
                    "display_text_parts": text_parts,
                    "display_text_part_evidence": text_part_evidence,
                    "callout_text_evidence": callout_text_evidence,
                    "attached_entities": [],
                    "attachment_status": "annotation_unavailable" if annotation is None else "not_read",
                    "warnings": dimension_warnings,
                }
                if _integer_code(model_dimension_type_code) == 1:
                    dimension_record["angular_shorter_side_length"] = None
                    dimension_record["angular_shorter_side_measurement_evidence"] = {
                        "status": "unresolved",
                        "value": None,
                        "unit": "mm",
                        "method": None,
                        "reason": (
                            "L'angle et les entités attachées ne suffisent pas à établir la longueur nominale "
                            "du côté le plus court. Aucun segment complet, côté fonctionnel ou mesure ne "
                            "peut être désigné sans hypothèse; aucune longueur n'est calculée."
                        ),
                        "source_evidence": [
                            "IDimension.GetType indique une cote angulaire (swDimensionParamTypeDoubleAngular = 1).",
                            "IAnnotation.GetAttachedEntityTypes/GetAttachedEntities3 sont lus, sans convertir "
                            "les longueurs des entités en côté court.",
                        ],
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
                    if raw_entity is None:
                        resolution_status = (
                            "ambiguous_null_entity"
                            if type_code in {None, _SW_SEL_NOTHING}
                            else "null_entity_with_non_nothing_type"
                        )
                    elif type_code == _SW_SEL_NOTHING:
                        resolution_status = "unexpected_entity_for_nothing_type"
                    else:
                        resolution_status = "entity_returned"
                    entity_record: dict[str, Any] = {
                        "index": entity_index,
                        "type_code": type_code,
                        "type_name": _entity_type_name(type_code),
                        "selection_enum_name": _entity_selection_enum_name(type_code),
                        "documented_interfaces": _entity_documented_interfaces(type_code),
                        "model_identity_id": model_identity_id,
                        "model_scope": model_scope,
                        "configuration": configuration,
                        "is_null": raw_entity is None,
                        "resolution_status": resolution_status,
                        "persistent_reference_available": False,
                        "adjacent_faces": [],
                    }
                    raw_entity_ref = None
                    if raw_entity is not None and model_extension is not None:
                        raw_entity_ref = _safe_method(model_extension, "GetPersistReference3", raw_entity)
                    entity_record["persistent_reference_available"] = raw_entity_ref is not None
                    entity_fingerprint = _persist_fingerprint(raw_entity_ref)
                    if type_code in (1, "1") and raw_entity is not None:
                        # In drawing/section views, GetPersistReference3 on an IEdge via the drawing
                        # extension can return a constant placeholder (e.g. d77ef8).
                        # Derive a unique fingerprint from the edge's 3D curve parameters / vertices.
                        try:
                            key = None
                            edge_obj = typed(raw_entity, "IEdge")
                            # 1) Direct IEdge.GetCurveParams2() (works for lines, circles, arcs, splines)
                            cp2 = _safe_method(edge_obj, "GetCurveParams2")
                            if cp2 is not None:
                                try:
                                    vals = [round(float(x), 5) for x in cp2]
                                    if vals:
                                        key = "edge_cp2:" + ",".join(f"{x:.5f}" for x in vals[:11])
                                except Exception:
                                    pass
                            # 2) ICurve.CircleParams / LineParams
                            if not key:
                                curve_obj = typed(_safe_method(edge_obj, "GetCurve"), "ICurve")
                                if curve_obj is not None:
                                    if bool(_safe_method(curve_obj, "IsCircle")):
                                        cp = _safe_method(curve_obj, "CircleParams")
                                        if cp is not None:
                                            key = "edge_circle:" + ",".join(f"{float(x):.5f}" for x in cp)
                                    elif bool(_safe_method(curve_obj, "IsLine")):
                                        lp = _safe_method(curve_obj, "LineParams")
                                        if lp is not None:
                                            key = "edge_line:" + ",".join(f"{float(x):.5f}" for x in lp)
                            # 3) Start / end vertex coordinates
                            if not key:
                                sv = _safe_method(edge_obj, "GetStartVertex")
                                ev = _safe_method(edge_obj, "GetEndVertex")
                                pts = []
                                for vtx in (sv, ev):
                                    if vtx is not None:
                                        pt = _safe_method(typed(vtx, "IVertex"), "GetPoint")
                                        if pt is not None:
                                            pts.append(tuple(round(float(x), 5) for x in pt))
                                if pts:
                                    key = f"edge_vtx:{tuple(sorted(pts))}"
                            if key:
                                entity_fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()
                                entity_record["fingerprint_source"] = "edge_curve_params"
                            else:
                                entity_record["fingerprint_fallback_note"] = "edge: cp2/curve/vtx all empty"
                        except Exception as exc:
                            entity_record["fingerprint_fallback_note"] = f"edge:{exc}"
                    elif type_code == 10 and raw_entity is not None:
                        # GetPersistReference3 can return a constant placeholder for swSelSKETCHSEGS
                        # in drawing/section views. Try direct ISketchSegment methods without typed() wrapper.
                        try:
                            seg_id = _safe_method(raw_entity, "GetID")
                            seg_name = _safe_method(raw_entity, "GetName")
                            key = None
                            if seg_id is not None:
                                try:
                                    key = f"sketchseg:{tuple(seg_id)}"
                                except TypeError:
                                    key = f"sketchseg:{seg_id}"
                            elif seg_name:
                                key = f"sketchseg_name:{seg_name}"
                            if key:
                                entity_fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()
                                entity_record["fingerprint_source"] = "sketch_segment_id"
                            else:
                                # Fallback to 2D sketch geometry (start/end or center/radius)
                                try:
                                    sp = _safe_method(raw_entity, "GetStartPoint2")
                                    ep = _safe_method(raw_entity, "GetEndPoint2")
                                    if sp is not None and ep is not None:
                                        p0 = (round(float(sp.X), 5), round(float(sp.Y), 5), round(float(sp.Z), 5))
                                        p1 = (round(float(ep.X), 5), round(float(ep.Y), 5), round(float(ep.Z), 5))
                                        key = f"sketchseg_pts:{tuple(sorted([p0, p1]))}"
                                except Exception:
                                    pass
                                if not key:
                                    try:
                                        cp = _safe_method(raw_entity, "GetCenterPoint2")
                                        rad = _safe_method(raw_entity, "GetRadius")
                                        if cp is not None and isinstance(rad, (int, float)):
                                            c0 = (round(float(cp.X), 5), round(float(cp.Y), 5), round(float(cp.Z), 5))
                                            key = f"sketchseg_arc:{c0}:{round(float(rad), 5)}"
                                    except Exception:
                                        pass
                                if key:
                                    entity_fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()
                                    entity_record["fingerprint_source"] = "sketch_segment_geometry"
                                else:
                                    entity_record["fingerprint_fallback_note"] = "GetID, GetName, and geometry returned empty"
                        except Exception as exc:
                            entity_record["fingerprint_fallback_note"] = str(exc)
                    if entity_fingerprint is not None:
                        entity_record["reference_fingerprint_sha256"] = entity_fingerprint
                    if type_code in (1, "1") and raw_entity is not None:
                        # Endpoints of the attached model edge (model space,
                        # mm): lets the analyzer chain cotes that share a
                        # physical point (user ruling: « une chaîne part
                        # d'un point et revient à ce même point »).
                        try:
                            _edge_for_pts = typed(raw_entity, "IEdge")
                            _sv = _safe_method(_edge_for_pts, "GetStartVertex")
                            _ev = _safe_method(_edge_for_pts, "GetEndVertex")
                            _pts_mm = []
                            for _vtx in (_sv, _ev):
                                _pt = (
                                    _safe_method(typed(_vtx, "IVertex"), "GetPoint")
                                    if _vtx is not None
                                    else None
                                )
                                if _pt is not None:
                                    _pts_mm.append(
                                        [round(float(_x) * 1000.0, 6) for _x in _pt]
                                    )
                            if len(_pts_mm) == 2:
                                entity_record["start_mm"] = _pts_mm[0]
                                entity_record["end_mm"] = _pts_mm[1]
                                entity_record["endpoint_evidence"] = {
                                    "method": "IEdge.GetStartVertex/GetEndVertex -> IVertex.GetPoint",
                                    "unit": "mm",
                                }
                        except Exception as _exc:
                            entity_record["endpoint_error"] = (
                                f"{type(_exc).__name__}: {str(_exc)[:160]}"
                            )
                    elif type_code in (
                        _SW_SEL_SKETCH_SEGS,
                        _SW_SEL_EXT_SKETCH_SEGS,
                    ) and raw_entity is not None:
                        # Endpoints of an attached sketch segment (centerlines
                        # included): ISketchSegment.GetStartPoint2/GetEndPoint2
                        # are SKETCH-frame points, so transform them to model
                        # space with the inverse ModelToSketchTransform before
                        # exposing them as start_mm/end_mm (analyzer chains
                        # cotes by shared physical points).
                        try:
                            _seg = typed(raw_entity, "ISketchSegment")
                            _pts_m: list[tuple[float, float, float]] = []
                            for _raw_pt in (
                                _safe_method(_seg, "GetStartPoint2"),
                                _safe_method(_seg, "GetEndPoint2"),
                            ):
                                _pt, _pt_err = _point_coordinates(_raw_pt, typed)
                                if _pt is not None and _pt_err is None:
                                    _pts_m.append(_pt)
                            if len(_pts_m) == 2:
                                entity_record["sketch_start_mm"] = [
                                    round(float(_x) * 1000.0, 6) for _x in _pts_m[0]
                                ]
                                entity_record["sketch_end_mm"] = [
                                    round(float(_x) * 1000.0, 6) for _x in _pts_m[1]
                                ]
                                _sketch = _safe_method(_seg, "GetSketch")
                                _xform = None
                                if _sketch is not None:
                                    _xform = _safe_attribute(
                                        typed(_sketch, "ISketch"),
                                        "ModelToSketchTransform",
                                    )
                                    if callable(_xform):
                                        try:
                                            _xform = _xform()
                                        except Exception:
                                            _xform = None
                                _inverse = (
                                    _safe_method(
                                        typed(_xform, "IMathTransform"), "Inverse"
                                    )
                                    if _xform is not None
                                    else None
                                )
                                _model_pts_mm: list[list[float]] = []
                                _transform_error: str | None = None
                                if _inverse is None:
                                    _transform_error = (
                                        "ModelToSketchTransform inverse unavailable"
                                    )
                                else:
                                    for _pt_m in _pts_m:
                                        _tp, _terr = _transform_point_coordinates(
                                            _pt_m, _inverse, math_utility, typed
                                        )
                                        if _tp is None:
                                            _transform_error = _terr
                                            break
                                        _model_pts_mm.append(
                                            [
                                                round(float(_x) * 1000.0, 6)
                                                for _x in _tp
                                            ]
                                        )
                                if len(_model_pts_mm) == 2:
                                    entity_record["start_mm"] = _model_pts_mm[0]
                                    entity_record["end_mm"] = _model_pts_mm[1]
                                    entity_record["endpoint_evidence"] = {
                                        "method": (
                                            "ISketchSegment.GetStartPoint2/GetEndPoint2 "
                                            "(sketch frame) -> inverse "
                                            "ModelToSketchTransform (model frame)"
                                        ),
                                        "unit": "mm",
                                    }
                                elif _transform_error:
                                    entity_record[
                                        "endpoint_transform_error"
                                    ] = str(_transform_error)[:180]
                        except Exception as _exc:
                            entity_record["endpoint_error"] = (
                                f"{type(_exc).__name__}: {str(_exc)[:160]}"
                            )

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
                            include_feature_evidence=True,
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
                    elif type_code in {
                        _SW_SEL_SKETCH_SEGS,
                        _SW_SEL_EXT_SKETCH_SEGS,
                        _SW_SEL_CTHREADS,
                        _SW_SEL_CENTERLINES,
                    }:
                        dimension_warnings.append(
                            f"Entité attachée {entity_index} de type {_entity_type_name(type_code)} "
                            f"(code {type_code}) conservée avec ses interfaces documentées; "
                            "aucune identité de face n'est déduite."
                        )
                    else:
                        dimension_warnings.append(
                            f"Type d'entité {type_code!r} non traité pour la résolution de faces; conservé comme preuve brute."
                        )
                    dimension_record["attached_entities"].append(entity_record)

                feature_link_ids: list[str] = []
                for entity_record in dimension_record["attached_entities"]:
                    if entity_record.get("type_code") != _SW_SEL_FACES:
                        continue
                    for face_evidence in entity_record.get("adjacent_faces", []):
                        feature_evidence = face_evidence.get("feature_link_evidence")
                        if not isinstance(feature_evidence, dict) or feature_evidence.get("status") != "feature_returned":
                            continue
                        model_identity = model_identity_by_id.get(model_identity_id or "", {})
                        model_file_identity = model_identity.get("file_identity", {})
                        save_state = model_identity.get("document_save_state_evidence", {})
                        feature_reference = feature_evidence.get("persistent_reference_base64")
                        feature_reference_status = feature_evidence.get("persistent_reference_status")
                        model_identity_status = model_identity.get("identity_status", "unavailable")
                        link_id = f"FL{len(annotation_feature_links) + 1:05d}"
                        link = {
                            "link_id": link_id,
                            "annotation_id": annotation_id,
                            "drawing_file_name": drawing_name,
                            "sheet": sheet_name,
                            "view": view_name,
                            "view_context_id": view_context_id,
                            "model_identity_id": model_identity_id,
                            "model_file_name": model_file_name,
                            "model_file_sha256": model_file_identity.get("sha256"),
                            "model_path_scope_sha256": model_file_identity.get("path_scope_sha256"),
                            "model_scope": model_scope,
                            "configuration": configuration,
                            "source_entity_index": entity_record.get("index"),
                            "source_entity_type": "face",
                            "source_entity_reference_fingerprint_sha256": entity_record.get(
                                "reference_fingerprint_sha256"
                            ),
                            "feature_name": feature_evidence.get("feature_name"),
                            "feature_type_name": feature_evidence.get("feature_type_name"),
                            "feature_persistent_reference_base64": feature_reference,
                            "feature_persistent_reference_sha256": feature_evidence.get(
                                "persistent_reference_sha256"
                            ),
                            "relation": "annotation_attached_face_to_IFace2.GetFeature",
                            "api_relation_status": (
                                "direct_api_relation_with_persistent_feature_reference"
                                if feature_reference_status == "returned" and feature_reference
                                else "direct_api_feature_object_identity_incomplete"
                            ),
                            "model_identity_status": model_identity_status,
                            "model_document_save_flag": save_state.get("value"),
                            "provenance_status": (
                                "source_hash_configuration_and_clean_state_available"
                                if model_identity_status == "source_hash_configuration_and_clean_state_available"
                                else "incomplete_or_unsaved_source_state"
                            ),
                            "semantic_scope": (
                                "L'API relie la face directement attachée à l'annotation à son IFeature retourné. "
                                "Cela ne prouve pas que ce feature est la caractéristique fonctionnelle visée, "
                                "ni qu'il est unique parmi toutes les faces qui la composent."
                            ),
                        }
                        annotation_feature_links.append(link)
                        feature_link_ids.append(link_id)
                dimension_record["annotation_feature_link_ids"] = feature_link_ids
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

    limitations = [
        "L'extraction ne conclut pas à elle seule qu'une annotation est un doublon ou qu'un dessin est conforme.",
        "Les liens annotation_feature_links ne décrivent que la relation API directe annotation -> face attachée -> IFeature retourné par IFace2.GetFeature. Ils ne prouvent pas que ce feature est la caractéristique fonctionnelle visée, ni qu'il représente à lui seul une caractéristique physique complète.",
        "same_persistent_face prouve que les deux références visent la même face cylindrique persistante dans le même modèle/configuration; l'ingénieur doit confirmer que cette face représente bien la caractéristique fonctionnelle cotée.",
        "different_persistent_faces ne prouve pas que les annotations visent des caractéristiques physiques distinctes: une caractéristique peut être constituée de plusieurs faces.",
        "Les empreintes SHA-256 de références sont des traces de cette lecture, pas des identifiants stables ni des clés de rapprochement.",
        "La position d'une annotation est conservée depuis IAnnotation.GetPosition, en mm après conversion d'unités seulement; aucune transformation de vue n'est appliquée et son repère n'est pas inféré. view_context_evidence expose les transformations IView.GetXform/GetViewXform pour audit, mais ne prouve pas que ces transformations s'appliquent directement à cette position ni qu'elle correspond à un point du texte affiché sur un PDF.",
        "L'évidence des polylignes, lorsqu'elle est demandée, décrit les lignes projetées exposées par l'API dans le mode d'affichage courant; leur présence, leur absence ou leur style ne prouve pas seul l'identité d'une caractéristique.",
        "L'association par indice entre le tableau d'entités source et les enregistrements de polylignes GetPolylines7 suit le contrat documenté; elle ne constitue pas une identité persistante avec une arête topologique du modèle ni une preuve du rendu caché.",
        "GetPolylines7 peut ne rien renvoyer selon le mode d'affichage et l'état de génération des vues; la sonde ne change pas le mode et ne force pas ViewZoomtofit2.",
        "IView.HiddenEdges est lu exclusivement par son getter et reste distinct de la géométrie des arêtes occultées rendues en HLR/HLV; une liste vide ou nulle ne prouve pas l'absence de traits cachés.",
        "GetCenterLines/GetCenterMarks et leurs lignes IDisplayData, ainsi que GetLines4/GetArcs4, sont rapportés dans des catégories séparées; les derniers ne renvoient que les segments esquissés par l'utilisateur dans la vue.",
        "Les vues d'assemblage, références manquantes, entités silhouette et comparaisons API non prises en charge restent non résolues.",
    ]
    if include_dimensions:
        limitations.append(
            "Les fragments GetText restent distincts; les observations callout API et les indicateurs (filetage, H7, FIT, profondeur, multiplicité) ne reconstruisent pas un affichage complet, ne calculent aucune limite et ne remplacent pas une validation SolidWorks native."
        )
        limitations.append(
            "Les notes de vues et les notes accessibles du bloc-titre sont conservées comme texte brut; aucune note n'est filtrée ou interprétée comme profil ISO, exigence ou tolérance générale. Aucun état de visibilité ou d'export n'est exposé sans getter fiable validé."
        )
        limitations.append(
            "Le parcours IView.GetAnnotations/GetFirstAnnotation* est optionnel et rapporte uniquement les membres effectivement disponibles; il n'applique aucune transformation de position ni ne modifie le dessin."
        )
        limitations.append(
            "IModelDoc2.GetUnits consigne les unités d'affichage du document; cela ne prouve pas l'unité associée aux chaînes de valeurs GTol du XML. Les valeurs GTol restent brutes et non converties."
        )
        limitations.append(
            "Pour une cote angulaire, angular_shorter_side_length reste null tant qu'une longueur nominale de côté court n'est pas directement établie. Aucune longueur d'arête attachée, valeur d'angle, position ou mesure voisine n'est substituée."
        )
    if compare_visible_edges:
        limitations.append(
            "La comparaison GetPolylines7/GetVisibleEntities2 signale seulement des candidates non retournées comme entièrement visibles; elle ne prouve pas que ces segments sont rendus en HLV et ne localise pas les occultations partielles."
        )
        limitations.append(
            "La comparaison échantillonnée d'une courbe silhouette aux courbes des arêtes de sa face modèle rapporte séparément les candidates en coordonnées brutes et sous l'hypothèse que la courbe silhouette est en espace de vue (IView.ModelToViewTransform). Le repère de GetCurve/GetStartPoint/GetEndPoint et le seuil restent à valider sur SOLIDWORKS natif. Aucune candidate n'est acceptée comme lien, identité persistante, style ou rendu, et la classification de la source ne change pas."
        )
        limitations.append(
            "Les distances IFace2.GetClosestPointOn sous les hypothèses de repère et les répétitions de GetCurve/GetStartPoint/GetEndPoint sont des diagnostics d'échantillons seulement. Elles ne valident aucun repère, ne prouvent pas l'identité d'une arête, un lien topologique ou le rendu, et ne modifient aucune classification."
        )
    if view_edge_visibility_only:
        limitations.append(
            "Pour les sources associées par indice aux polylignes GetPolylines7, le parcours compare la courbe ISilhouetteEdge.GetCurve aux courbes IEdge du corps de la face mappée, sous une hypothèse de coordonnées brutes et un seuil provisoire. IsSamePersistentID indique seulement si une candidate est l'une des arêtes de bord de la face porteuse; même 'different from all' ne relie pas la candidate à la silhouette. Le parcours est limité à 5 000 arêtes par source, et aucune classification, visibilité, style ou conclusion de rendu n'en découle."
        )
    if not include_dimensions:
        limitations.append("Ce rapport est limité aux données de vues; aucune dimension ni pièce cylindrique n'a été extraite.")

    result = {
        "extractor_version": EXTRACTOR_VERSION,
        "extraction_kind": "solidworks_native_drawing_extraction",
        "probe_schema_version": "0.1.0",
        "probe_kind": (
            "solidworks_drawing_view_edge_visibility_diagnostic"
            if compare_visible_edges and not include_dimensions
            else "solidworks_drawing_attachment_diagnostic"
        ),
        "probe_scope": "view_geometry_only" if not include_dimensions else "dimensions_and_attachments",
        "read_only": True,
        "drawing_file_name": drawing_name,
        "solidworks_revision": solidworks_revision,
        "system_value_unit_note": "Unités système SolidWorks : mètres pour les longueurs, radians pour les angles.",
        "document_units_evidence": document_units_evidence,
        "model_identity_evidence": model_identity_evidence,
        "dimensions_requested": include_dimensions,
        "dimensions": dimensions,
        "annotation_feature_link_scope": "display_dimensions_with_directly_attached_faces_only",
        "annotation_feature_links": annotation_feature_links,
        "annotations_requested": include_dimensions,
        "annotation_scan_status": (
            "not_requested"
            if not include_dimensions
            else "partial"
            if annotation_scan_partial
            else "returned"
            if annotation_scan_available
            else "unavailable"
        ),
        "annotation_view_evidence": annotation_view_evidence,
        "notes_requested": include_dimensions,
        "note_scan_status": (
            "not_requested" if not include_dimensions else "partial" if note_scan_partial else "returned"
        ),
        "notes": notes,
        "note_view_evidence": note_view_evidence,
        "view_context_evidence": view_context_records,
        "cylindrical_face_comparisons": comparisons,
        "view_line_evidence_requested": include_view_lines,
        "view_edge_visibility_comparison_requested": compare_visible_edges,
        "view_edge_visibility_only": view_edge_visibility_only,
        "view_line_evidence": view_line_records,
        "warnings": warnings,
        "limitations": limitations,
    }
    if hidden_line_style_preferences is not None:
        result["hidden_line_style_preferences"] = hidden_line_style_preferences
    if include_model_geometry:
        try:
            from solidworks_model_geometry import extract_gdt_evidence, extract_model_geometry_evidence

            result["gdt_evidence"] = extract_gdt_evidence(drawing_document, typed=typed)

            ref_doc = None
            ref_name = ""
            # Locate the first referenced model document from drawing views
            drawing_doc = typed(drawing_document, "IDrawingDoc")
            v_iter = drawing_doc.GetFirstView()
            while v_iter is not None:
                view_obj = typed(v_iter, "IView")
                try:
                    rd = view_obj.ReferencedDocument
                    if callable(rd):
                        rd = rd()
                    if rd is not None:
                        ref_doc = rd
                        title = getattr(typed(rd, "IModelDoc2"), "GetTitle", None)
                        ref_name = str(title() if callable(title) else (title or ""))
                        break
                except Exception:
                    pass
                try:
                    nxt = view_obj.GetNextView
                    v_iter = nxt() if callable(nxt) else nxt
                except Exception:
                    break
            if ref_doc is not None:
                result["model_geometry_evidence"] = extract_model_geometry_evidence(
                    ref_doc, ref_name, typed=typed
                )
            else:
                result["model_geometry_evidence"] = {
                    "schema_version": "1.0.0",
                    "status": "no_referenced_model",
                    "warnings": ["Aucun document modèle référencé trouvé dans les vues du plan."],
                }
        except Exception as exc:
            result["model_geometry_evidence"] = {
                "schema_version": "1.0.0",
                "status": "error",
                "warnings": [f"Extraction géométrie 3D échouée: {exc}"],
            }
    return result


def _typed_factory(module: Any, pythoncom: Any) -> Callable[[Any, str], Any]:
    def typed(obj: Any, interface: str) -> Any:
        if obj is None:
            return None
        interface_type = getattr(module, interface, None)
        if interface_type is None:
            raise ProbeError(f"Interface SolidWorks introuvable dans la bibliothèque de types: {interface}")
        return interface_type(_as_idispatch(obj, pythoncom))

    return typed


def _open_drawing_readonly(
    application: Any,
    drawing_path: Path,
    typed: Callable[[Any, str], Any],
) -> Any:
    """Reject an existing drawing document, then open it with read-only flags."""
    existing, existing_error = _try_method(application, "GetOpenDocumentByName", str(drawing_path))
    if existing_error:
        raise ProbeError(
            "Impossible de vérifier si le dessin est déjà ouvert; extraction annulée "
            f"plutôt que de lire une session potentiellement modifiable: {existing_error}"
        )
    if existing is not None:
        raise ProbeError(
            "Le dessin est déjà ouvert dans SOLIDWORKS. Fermez-le avant l'extraction; "
            "le script ne réutilise jamais un document dont l'état lecture seule n'est pas établi."
        )
    try:
        opened_result = application.OpenDoc6(
            str(drawing_path), _DOC_DRAWING, _OPEN_SILENT_READONLY, "", 0, 0
        )
    except Exception as exc:
        raise ProbeError(
            "SOLIDWORKS n'a pas pu ouvrir la mise en plan avec les options Silent | ReadOnly: "
            f"{type(exc).__name__}: {str(exc)[:180]}"
        ) from exc
    raw_document = opened_result[0] if isinstance(opened_result, (tuple, list)) else opened_result
    if raw_document is None:
        raise ProbeError("SOLIDWORKS n'a pas pu ouvrir la mise en plan en lecture seule.")
    try:
        return typed(raw_document, "IModelDoc2")
    except Exception as exc:
        raise ProbeError(
            f"Interface IModelDoc2 indisponible après l'ouverture en lecture seule: "
            f"{type(exc).__name__}: {str(exc)[:180]}"
        ) from exc


def _close_drawing_checked(application: Any, document: Any, drawing_path: Path) -> dict[str, Any]:
    """Close the document opened by the extractor and verify it is no longer open."""
    title = _text(_safe_method(document, "GetTitle"))
    if not title:
        raise ProbeError("Impossible de lire le titre du dessin pour le fermer après extraction.")
    _, close_error = _try_method(application, "CloseDoc", title)
    if close_error:
        raise ProbeError(f"Impossible de fermer le dessin après extraction: {close_error}")
    remaining_document, remaining_error = _try_method(
        application, "GetOpenDocumentByName", str(drawing_path)
    )
    if remaining_error or remaining_document is not None:
        raise ProbeError(
            "La fermeture du dessin source n'a pas pu être confirmée; "
            f"status={remaining_error or 'document_still_open'}"
        )
    return {
        "method": "ISldWorks.CloseDoc",
        "status": "closed_and_absence_verified",
        "closed_document_title": title,
    }


def run_probe(
    drawing_path: str | os.PathLike[str],
    *,
    include_view_lines: bool = False,
    include_dimensions: bool = True,
    compare_visible_edges: bool = False,
    view_edge_visibility_only: bool = False,
    include_model_geometry: bool = False,
    keep_application_open: bool = False,
) -> dict[str, Any]:
    """Open a drawing read-only; batch callers may keep a probe-started app alive between plans."""
    path = Path(drawing_path).expanduser().resolve()
    if not path.is_file():
        raise ProbeError(f"Fichier introuvable: {path}")
    if path.suffix.lower() != ".slddrw":
        raise ProbeError("Le fichier d'entrée doit être une mise en plan .SLDDRW.")
    if os.name != "nt":
        raise ProbeError("L'extracteur natif nécessite Windows et SOLIDWORKS 2023; l'environnement courant est Linux.")
    drawing_identity_before = _file_identity(path)
    if drawing_identity_before.get("status") != "hashed":
        raise ProbeError(
            "Impossible de calculer l'empreinte SHA-256 du dessin source; extraction annulée "
            "pour conserver une provenance vérifiable."
        )

    try:
        import pythoncom
        import win32com.client
        from win32com.client import gencache
    except ImportError as exc:
        raise ProbeError("pywin32 est requis sous Windows (installer le paquet pywin32 dans Python 64 bits).") from exc

    com_initialized = False
    started_by_probe = False
    opened_by_probe = False
    opened_by_extractor = False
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

        view_diagnostics_requested = include_view_lines or compare_visible_edges or view_edge_visibility_only
        constants_requested = include_dimensions or view_diagnostics_requested
        constants = None
        constants_error = None
        if constants_requested:
            try:
                swconst_module = gencache.EnsureModule(*_SWCONST_TLB)
                constants = getattr(swconst_module, "constants", None)
                if constants is None:
                    constants_error = "Le module swconst généré n'expose pas son objet constants."
            except Exception as exc:
                constants_error = f"{type(exc).__name__}: {str(exc)[:180]}"

        document = _open_drawing_readonly(sw, path, typed)
        opened_by_probe = True
        opened_by_extractor = True

        revision = _text(_safe_method(sw, "RevisionNumber"))
        math_utility = None
        math_utility_probe: dict[str, Any] = {
            "status": "not_requested",
            "method": "ISldWorks.GetMathUtility",
        }
        if compare_visible_edges or view_edge_visibility_only:
            raw_math_utility, math_utility_error = _try_method(sw, "GetMathUtility")
            if math_utility_error:
                math_utility_probe["status"] = "error"
                math_utility_probe["error"] = math_utility_error
            elif raw_math_utility is None:
                math_utility_probe["status"] = "null_return"
            else:
                try:
                    math_utility = typed(raw_math_utility, "IMathUtility")
                except Exception as exc:
                    math_utility_probe["status"] = "interface_error"
                    math_utility_probe["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
                else:
                    math_utility_probe["status"] = "available"

        hidden_line_style_preferences = None
        if view_diagnostics_requested:
            hidden_line_style_preferences = _hidden_line_style_preferences(
                sw,
                document,
                constants=constants,
                constants_error=constants_error,
                typed=typed,
            )

        output = extract_probe(
            document,
            typed=typed,
            drawing_name=path.name,
            solidworks_revision=revision,
            include_view_lines=include_view_lines,
            include_dimensions=include_dimensions,
            compare_visible_edges=compare_visible_edges,
            view_edge_visibility_only=view_edge_visibility_only,
            include_model_geometry=include_model_geometry,
            math_utility=math_utility,
            hidden_line_style_preferences=hidden_line_style_preferences,
            constants=constants,
        )
        if constants_error and include_dimensions:
            output["warnings"].append(
                "Les noms de types swTolType_e n'ont pas pu être chargés; seuls les codes bruts de tolérance seront conservés. "
                f"({constants_error})"
            )
        if math_utility_probe["status"] != "not_requested":
            output["math_utility_probe"] = math_utility_probe
        output["drawing_path_scope_sha256"] = hashlib.sha256(
            ntpath.normcase(ntpath.normpath(str(path))).encode("utf-8", errors="replace")
        ).hexdigest()
        if not opened_by_probe:
            raise ProbeError("Invariant interne: le dessin n'a pas été ouvert par l'extracteur.")
        document_close_evidence = _close_drawing_checked(sw, document, path)
        opened_by_probe = False

        drawing_identity_after = _file_identity(path)
        if (
            drawing_identity_after.get("status") != "hashed"
            or drawing_identity_after.get("sha256") != drawing_identity_before.get("sha256")
        ):
            raise ProbeError(
                "L'empreinte du dessin source a changé pendant l'extraction; aucun rapport n'est validé."
            )
        output["drawing_source_identity"] = {
            **drawing_identity_before,
            "hash_method": "SHA-256 of source file bytes",
            "integrity_status": "unchanged_during_extraction",
            "sha256_after_extraction": drawing_identity_after.get("sha256"),
        }
        output["read_only_execution_evidence"] = {
            "drawing_open_method": "ISldWorks.OpenDoc6",
            "open_options_code": _OPEN_SILENT_READONLY,
            "open_options_meaning": ["swOpenDocOptions_Silent", "swOpenDocOptions_ReadOnly"],
            "reused_previously_open_drawing": False,
            "document_close_evidence": document_close_evidence,
            "save_or_edit_calls_made": False,
            "source_hash_unchanged": True,
        }
        for link in output.get("annotation_feature_links", []):
            link["drawing_file_sha256"] = drawing_identity_before.get("sha256")
        output["drawing_path_scope_sha256"] = drawing_identity_before.get("path_scope_sha256")
        output["opened_by_extractor"] = opened_by_extractor
        output["opened_readonly_by_extractor"] = opened_by_extractor
        output["opened_by_probe"] = opened_by_extractor
        output["opened_readonly_by_probe"] = opened_by_extractor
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
        if started_by_probe and sw is not None and not keep_application_open:
            _safe_method(sw, "ExitApp")
        if com_initialized:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _same_path(left: Path, right: Path) -> bool:
    """Compare paths safely, including existing aliases and case-insensitive Windows paths."""
    left = left.expanduser()
    right = right.expanduser()
    try:
        if left.samefile(right):
            return True
    except OSError:
        pass
    try:
        left_normalized = os.path.normcase(str(left.resolve(strict=False)))
        right_normalized = os.path.normcase(str(right.resolve(strict=False)))
    except OSError:
        left_normalized = os.path.normcase(os.path.abspath(str(left)))
        right_normalized = os.path.normcase(os.path.abspath(str(right)))
    return left_normalized == right_normalized


def _load_batch_drawing_paths(batch_list_path: Path) -> list[Path]:
    """Read, resolve, and validate one drawing path per line before any COM work."""
    source_list = batch_list_path.expanduser().resolve()
    try:
        lines = source_list.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise ProbeError(f"Liste de plans illisible: {source_list} ({exc})") from exc

    drawing_paths: list[Path] = []
    seen_paths: set[str] = set()
    seen_stems: dict[str, Path] = {}
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if len(line) >= 2 and line[0] == line[-1] and line[0] in {"'", '"'}:
            line = line[1:-1].strip()
        candidate = Path(line).expanduser()
        if not candidate.is_absolute():
            candidate = source_list.parent / candidate
        try:
            candidate = candidate.resolve(strict=True)
        except OSError as exc:
            raise ProbeError(
                f"Plan introuvable à la ligne {line_number} de {source_list}: {line} ({exc})"
            ) from exc
        if not candidate.is_file():
            raise ProbeError(f"Ligne {line_number} de {source_list} ne désigne pas un fichier: {candidate}")
        if candidate.suffix.lower() != ".slddrw":
            raise ProbeError(f"Ligne {line_number} de {source_list} n'est pas un fichier .SLDDRW: {candidate}")

        normalized_path = os.path.normcase(str(candidate))
        if normalized_path in seen_paths:
            raise ProbeError(f"Plan présent plusieurs fois dans la liste: {candidate}")
        seen_paths.add(normalized_path)

        normalized_stem = candidate.stem.casefold()
        previous_path = seen_stems.get(normalized_stem)
        if previous_path is not None:
            raise ProbeError(
                "Deux plans ont le même nom de fichier et ne peuvent pas produire des JSON distincts: "
                f"{previous_path} ; {candidate}"
            )
        seen_stems[normalized_stem] = candidate
        drawing_paths.append(candidate)

    if not drawing_paths:
        raise ProbeError(f"La liste ne contient aucun plan .SLDDRW: {source_list}")
    return drawing_paths


def _write_json_atomically(path: Path, value: Any) -> str:
    """Write UTF-8 JSON through a sibling temporary file and return its exact text."""
    serialized = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            temporary_file.write(serialized)
        os.replace(temporary_name, path)
    except OSError as exc:
        raise ProbeError(f"Écriture JSON impossible pour {path}: {exc}") from exc
    finally:
        if temporary_name is not None:
            try:
                Path(temporary_name).unlink()
            except FileNotFoundError:
                pass
    return serialized


def _run_batch(
    drawing_paths: list[Path],
    *,
    output_directory: Path,
    batch_list_path: Path,
    include_view_lines: bool,
    view_edge_visibility_only: bool,
    include_model_geometry: bool = False,
) -> int:
    output_directory = output_directory.expanduser().resolve()
    if output_directory.suffix.lower() in {".slddrw", ".sldprt", ".sldasm"}:
        raise ProbeError("Le dossier de sortie ne peut pas avoir l'extension d'un document SolidWorks.")
    if output_directory.exists() and not output_directory.is_dir():
        raise ProbeError(f"Le dossier de sortie est un fichier: {output_directory}")

    manifest_path = output_directory / "solidworks-extractor-batch-manifest.json"
    report_paths = [output_directory / f"{drawing_path.stem}.json" for drawing_path in drawing_paths]
    if manifest_path.exists():
        raise ProbeError(f"Le manifeste existe déjà; aucun fichier ne sera écrasé: {manifest_path}")
    existing_reports = [path for path in report_paths if path.exists()]
    if existing_reports:
        raise ProbeError(
            "Un ou plusieurs JSON de sortie existent déjà; aucun fichier ne sera écrasé: "
            + ", ".join(str(path) for path in existing_reports)
        )
    for drawing_path, report_path in zip(drawing_paths, report_paths):
        if _same_path(drawing_path, report_path):
            raise ProbeError(f"La sortie ne peut pas écraser le plan source: {drawing_path}")

    try:
        output_directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ProbeError(f"Création du dossier de sortie impossible: {output_directory} ({exc})") from exc

    manifest: dict[str, Any] = {
        "format": "solidworks_native_extractor_batch_manifest",
        "schema_version": "1.0.0",
        "extractor_name": "solidworks_extractor",
        "extractor_version": EXTRACTOR_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "read_only": True,
        "solidworks_session_policy": "active_instance_reused; extractor_started_instance_left_open",
        "batch_list_path": str(batch_list_path.expanduser().resolve()),
        "output_directory": str(output_directory),
        "requested_count": len(drawing_paths),
        "completed_count": 0,
        "failed_count": 0,
        "entries": [
            {
                "index": index,
                "drawing_file_name": drawing_path.name,
                "drawing_path": str(drawing_path),
                "report_path": str(report_path),
                "drawing_source_identity": _file_identity(drawing_path),
                "status": "pending",
                "opened_by_extractor": None,
                "opened_readonly_by_extractor": None,
                "opened_by_probe": None,
                "opened_readonly_by_probe": None,
                "model_identity_count": None,
                "annotation_feature_link_count": None,
                "report_sha256": None,
                "error": None,
            }
            for index, (drawing_path, report_path) in enumerate(zip(drawing_paths, report_paths), start=1)
        ],
    }
    unhashed_inputs = [
        entry["drawing_file_name"]
        for entry in manifest["entries"]
        if entry["drawing_source_identity"].get("status") != "hashed"
    ]
    if unhashed_inputs:
        raise ProbeError(
            "Empreinte SHA-256 illisible pour les dessins source; aucun document n'est ouvert: "
            + ", ".join(unhashed_inputs)
        )
    _write_json_atomically(manifest_path, manifest)

    for index, (drawing_path, report_path, entry) in enumerate(
        zip(drawing_paths, report_paths, manifest["entries"]), start=1
    ):
        entry["status"] = "running"
        _write_json_atomically(manifest_path, manifest)
        try:
            result = run_probe(
                drawing_path,
                include_view_lines=include_view_lines,
                view_edge_visibility_only=view_edge_visibility_only,
                include_model_geometry=include_model_geometry,
                keep_application_open=True,
            )
            entry["opened_by_extractor"] = result.get("opened_by_probe")
            entry["opened_readonly_by_extractor"] = result.get("opened_readonly_by_probe")
            entry["opened_by_probe"] = result.get("opened_by_probe")
            entry["opened_readonly_by_probe"] = result.get("opened_readonly_by_probe")
            reported_drawing_hash = result.get("drawing_source_identity", {}).get("sha256")
            expected_drawing_hash = entry["drawing_source_identity"].get("sha256")
            if reported_drawing_hash is not None and reported_drawing_hash != expected_drawing_hash:
                raise ProbeError("Le SHA-256 source du rapport ne correspond pas au manifeste prévol.")
            current_source_identity = _file_identity(drawing_path)
            if current_source_identity.get("sha256") != expected_drawing_hash:
                raise ProbeError("Le dessin source a changé depuis le prévol du lot.")
            entry["model_identity_count"] = len(result.get("model_identity_evidence", []))
            entry["annotation_feature_link_count"] = len(result.get("annotation_feature_links", []))
            serialized_report = _write_json_atomically(report_path, result)
            entry["status"] = "completed"
            entry["report_sha256"] = hashlib.sha256(serialized_report.encode("utf-8")).hexdigest()
            print(f"[{index}/{len(drawing_paths)}] OK {drawing_path.name}")
        except Exception as exc:
            entry["status"] = "failed"
            entry["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
            print(f"[{index}/{len(drawing_paths)}] ÉCHEC {drawing_path.name}: {entry['error']}", file=sys.stderr)
        manifest["completed_count"] = sum(item["status"] == "completed" for item in manifest["entries"])
        manifest["failed_count"] = sum(item["status"] == "failed" for item in manifest["entries"])
        _write_json_atomically(manifest_path, manifest)

    print(
        f"Lot terminé: {manifest['completed_count']}/{manifest['requested_count']} rapports; "
        f"manifeste avec chemins complets: {manifest_path}"
    )
    return 0 if manifest["failed_count"] == 0 else 1


def main(argv: list[str] | None = None, *, tool_name: str = "solidworks_extractor") -> int:
    parser = argparse.ArgumentParser(
        description="Extracteur natif en lecture seule d'un plan ou d'un lot de plans SolidWorks 2023."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{tool_name} {EXTRACTOR_VERSION}",
        help="afficher la version de l'extracteur et quitter",
    )
    parser.add_argument("drawing", nargs="?", help="chemin d'un fichier .SLDDRW")
    parser.add_argument("--out", type=Path, help="écrire le rapport d'extraction JSON dans ce fichier (sinon stdout)")
    parser.add_argument(
        "--batch-list",
        type=Path,
        help="liste UTF-8: un chemin de plan .SLDDRW par ligne; lignes vides et commentaires # ignorés",
    )
    parser.add_argument(
        "--batch-out-dir",
        type=Path,
        help="dossier JSON de sortie pour --batch-list; crée aussi un manifeste local avec chemins source et empreintes",
    )
    parser.add_argument(
        "--include-view-lines",
        action="store_true",
        help="extraire en lecture seule les sources de lignes distinctes de chaque vue modèle (polylignes, arêtes cachées, axes et esquisses)",
    )
    parser.add_argument(
        "--view-edge-visibility-only",
        action="store_true",
        help="HLV seulement : lire HiddenEdges et les préférences, comparer sources/visibles, puis échantillonner les IEdge du corps des silhouettes non mappées (max. 5 000/source); aucune identité silhouette→IEdge n'est acceptée",
    )
    parser.add_argument(
        "--include-model-geometry",
        action="store_true",
        help="extraire en lecture seule la géométrie 3D du modèle référencé (boîte englobante, faces cylindriques/planes et relations d'esquisse)",
    )
    args = parser.parse_args(argv)

    if args.batch_list is not None:
        if args.drawing is not None or args.out is not None:
            parser.error("--batch-list ne peut pas être combiné avec un plan positionnel ou --out.")
        if args.batch_out_dir is None:
            parser.error("--batch-list requiert --batch-out-dir.")
        try:
            drawing_paths = _load_batch_drawing_paths(args.batch_list)
            return _run_batch(
                drawing_paths,
                output_directory=args.batch_out_dir,
                batch_list_path=args.batch_list,
                include_view_lines=args.include_view_lines,
                view_edge_visibility_only=args.view_edge_visibility_only,
                include_model_geometry=args.include_model_geometry,
            )
        except ProbeError as exc:
            print(f"Erreur: {exc}", file=sys.stderr)
            return 2

    if args.drawing is None:
        parser.error("indiquer un plan .SLDDRW ou utiliser --batch-list.")
    if args.batch_out_dir is not None:
        parser.error("--batch-out-dir ne peut être utilisé qu'avec --batch-list.")

    output_path = args.out.expanduser() if args.out is not None else None
    if output_path is not None:
        drawing_path = Path(args.drawing).expanduser()
        if _same_path(drawing_path, output_path):
            print("Erreur: le fichier de sortie ne peut pas écraser le dessin d'entrée.", file=sys.stderr)
            return 2
        if output_path.exists():
            print("Erreur: le fichier de sortie existe déjà; aucun fichier n'est écrasé.", file=sys.stderr)
            return 2
        if output_path.suffix.lower() in {".slddrw", ".sldprt", ".sldasm"}:
            print(
                "Erreur: le fichier de sortie ne peut pas avoir l'extension d'un document SolidWorks.",
                file=sys.stderr,
            )
            return 2

    try:
        result = run_probe(
            args.drawing,
            include_view_lines=args.include_view_lines,
            view_edge_visibility_only=args.view_edge_visibility_only,
            include_model_geometry=args.include_model_geometry,
        )
    except ProbeError as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 2

    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if output_path is None:
        print(serialized, end="")
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomically(output_path, result)
        print(f"Rapport d'extraction écrit dans: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(tool_name="solidworks_probe"))
