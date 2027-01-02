"""Read-only 3D model geometry and sketch relation extractor for SOLIDWORKS.

Designed to be called optionally from ``solidworks_probe`` without modifying
existing 2D drawing extraction behavior. Extracts:
- Part bounding box (L x W x H in mm)
- Solid body cylindrical faces (diameter, axis, origin, area)
- Solid body planar faces (normal, origin, signed offset, area)
- Sketch relations (concentric, collinear, midpoint, parallel, symmetric, equal...)

All SOLIDWORKS COM values are read-only; no save, rebuild, or edit calls are made.
"""

from __future__ import annotations

import math
import re
from typing import Any

# SolidWorks swConstraintType_e (subset of most relevant sketch relations)
SW_CONSTRAINT_TYPE_NAMES: dict[int, str] = {
    0: "sgINVALID",
    1: "sgDISTANCE",
    2: "sgANGLE",
    3: "sgRADIUS",
    4: "sgDIAMETER",
    5: "sgOFFSET",
    6: "sgHORIZONTAL",
    7: "sgVERTICAL",
    8: "sgCOLINEAR",
    9: "sgPERPENDICULAR",
    10: "sgPARALLEL",
    11: "sgTANGENT",
    12: "sgCONCENTRIC",
    13: "sgCORADIAL",
    14: "sgMIDPOINT",
    15: "sgSYMMETRIC",
    16: "sgCOINCIDENT",
    17: "sgEQUAL",
    18: "sgFIXED",
    19: "sgATMIDDLE",
    20: "sgATINTERSECT",
    21: "sgATPIERCE",
}


def _com_value(obj: Any, attr: str) -> Any:
    """Safely read a SOLIDWORKS COM property or zero-arg method."""
    val = getattr(obj, attr)
    return val() if callable(val) else val


def _safe_float_list(seq: Any, expected_len: int | None = None) -> list[float] | None:
    if seq is None:
        return None
    try:
        vals = [float(x) for x in seq]
    except Exception:
        return None
    if expected_len is not None and len(vals) != expected_len:
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    return vals


def _extract_part_box(part_doc: Any, warnings: list[str], *, typed: Any = None) -> dict[str, Any]:
    """Extract TRUE solid-body bounding box in mm (excludes hidden sketches/axes).

    Uses union of ``IBody2.GetBodyBox()`` across all visible solid bodies (swSolidBody = 0),
    falling back to ``IPartDoc.GetPartBox(True)`` only if no solid body box is returned.
    """
    min_xyz = [float("inf"), float("inf"), float("inf")]
    max_xyz = [float("-inf"), float("-inf"), float("-inf")]
    source = "IBody2.GetBodyBox"
    body_count = 0

    try:
        bodies = part_doc.GetBodies2(0, True)  # 0 = swSolidBody, True = visible only
        if bodies:
            for body_raw in bodies:
                body = _cast(typed, body_raw, "IBody2")
                try:
                    bb = _safe_float_list(_com_value(body, "GetBodyBox"), 6)
                except Exception:
                    bb = None
                if bb is not None:
                    body_count += 1
                    for i in range(3):
                        min_xyz[i] = min(min_xyz[i], bb[i])
                        max_xyz[i] = max(max_xyz[i], bb[i + 3])
    except Exception as exc:
        warnings.append(f"GetBodies2(0, True) for body box failed: {exc}")

    if body_count == 0:
        source = "IPartDoc.GetPartBox(True)"
        try:
            box = part_doc.GetPartBox(True)
        except Exception as exc:
            warnings.append(f"GetPartBox(True) failed: {exc}")
            return {"status": "error", "error": str(exc)}
        vals = _safe_float_list(box, 6)
        if vals is None:
            return {"status": "unavailable", "raw": None}
        min_xyz = vals[:3]
        max_xyz = vals[3:]

    x0, y0, z0 = (v * 1000.0 for v in min_xyz)
    x1, y1, z1 = (v * 1000.0 for v in max_xyz)
    dims = sorted([abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)], reverse=True)
    return {
        "status": "returned",
        "source": source,
        "solid_body_count": body_count,
        "unit": "mm",
        "min_mm": [round(x0, 6), round(y0, 6), round(z0, 6)],
        "max_mm": [round(x1, 6), round(y1, 6), round(z1, 6)],
        "size_xyz_mm": [round(abs(x1 - x0), 6), round(abs(y1 - y0), 6), round(abs(z1 - z0), 6)],
        "size_sorted_desc_mm": [round(d, 6) for d in dims],
    }


def _cast(typed: Any, obj: Any, interface: str) -> Any:
    if obj is None or typed is None:
        return obj
    try:
        res = typed(obj, interface)
        return res if res is not None else obj
    except Exception:
        return obj


def _extract_brep_faces(
    model_doc: Any, warnings: list[str], *, typed: Any = None
) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]
]:
    """Extract cylindrical, planar, conical and toroidal faces from solid
    bodies (swSolidBody = 0). Cones/tori carry chamfers (« pièce test 2-4 »:
    bout d'arbre chanfreiné, congés de bride) that cylinders/planes miss."""
    cylinders: list[dict[str, Any]] = []
    planes: list[dict[str, Any]] = []
    cones: list[dict[str, Any]] = []
    tori: list[dict[str, Any]] = []
    try:
        bodies = model_doc.GetBodies2(0, True)  # 0 = swSolidBody, True = visible only
    except Exception as exc:
        warnings.append(f"GetBodies2(0, True) failed: {exc}")
        return cylinders, planes, cones, tori
    if not bodies:
        return cylinders, planes, cones, tori

    cyl_idx = 0
    pln_idx = 0
    con_idx = 0
    tor_idx = 0
    unclassified_count = 0
    for body_raw in bodies:
        body = _cast(typed, body_raw, "IBody2")
        try:
            faces = body.GetFaces()
        except Exception as exc:
            warnings.append(f"body.GetFaces() failed: {exc}")
            continue
        if not faces:
            continue
        for face_raw in faces:
            face = _cast(typed, face_raw, "IFace2")
            try:
                surf = _cast(typed, face.GetSurface(), "ISurface")
                if surf is None:
                    continue
                area_m2 = None
                try:
                    area_m2 = float(face.GetArea())
                except Exception:
                    pass
                is_cyl = bool(surf.IsCylinder()) if hasattr(surf, "IsCylinder") else False
                is_pln = bool(surf.IsPlane()) if hasattr(surf, "IsPlane") else False
                def _surf_flag(_name: str) -> bool:
                    # Property-or-method safe read: surface-type flags are
                    # not uniform across SolidWorks versions (« pièce
                    # test 2-4 »: conge torique jamais classe avec un
                    # simple appel IsToroid()).
                    try:
                        _v = getattr(surf, _name)
                    except Exception:
                        return False
                    try:
                        return bool(_v() if callable(_v) else _v)
                    except Exception:
                        return False

                is_cone = _surf_flag("IsCone")
                is_tor = (
                    _surf_flag("IsToroid")
                    or _surf_flag("IsToroidal")
                    or _surf_flag("IsTorus")
                )
                if is_cyl:
                    params = _safe_float_list(_com_value(surf, "CylinderParams"), 7)
                    if params is not None:
                        ox, oy, oz, ax, ay, az, rad_m = params
                        cyl_idx += 1
                        src_feat_type = None
                        src_feat_name = None
                        try:
                            f_obj = _cast(typed, _com_value(face, "GetFeature"), "IFeature")
                            if f_obj is not None:
                                src_feat_type = str(_com_value(f_obj, "GetTypeName2") or "")
                                src_feat_name = str(_com_value(f_obj, "Name") or "")
                        except Exception:
                            pass
                        face_box_size_mm = None
                        try:
                            fb = _safe_float_list(_com_value(face, "GetBox"), 6)
                            if fb is not None:
                                face_box_size_mm = [
                                    round(abs(fb[3] - fb[0]) * 1000.0, 3),
                                    round(abs(fb[4] - fb[1]) * 1000.0, 3),
                                    round(abs(fb[5] - fb[2]) * 1000.0, 3),
                                ]
                        except Exception:
                            pass
                        cylinders.append({
                            "face_id": f"cyl_{cyl_idx:04d}",
                            "origin_mm": [round(ox * 1000.0, 6), round(oy * 1000.0, 6), round(oz * 1000.0, 6)],
                            "axis": [round(ax, 8), round(ay, 8), round(az, 8)],
                            "radius_mm": round(rad_m * 1000.0, 6),
                            "diameter_mm": round(rad_m * 2000.0, 6),
                            "area_m2": round(area_m2, 9) if area_m2 is not None else None,
                            "source_feature_type": src_feat_type,
                            "source_feature_name": src_feat_name,
                            "is_from_profile_feature": (src_feat_type == "WeldMemberFeat"),
                            "face_box_size_mm": face_box_size_mm,
                        })
                elif is_pln:
                    params = _safe_float_list(_com_value(surf, "PlaneParams"), 6)
                    if params is not None:
                        nx, ny, nz, ox, oy, oz = params
                        n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
                        if n_len > 0:
                            nx, ny, nz = nx / n_len, ny / n_len, nz / n_len
                        offset_mm = (nx * ox + ny * oy + nz * oz) * 1000.0
                        # §102 : même lecture de feature que les cylindres
                        # (les faces planes du profilé n'étaient jamais
                        # marquées is_from_profile_feature — terrain test1)
                        src_feat_type = None
                        src_feat_name = None
                        try:
                            f_obj = _cast(typed, _com_value(face, "GetFeature"), "IFeature")
                            if f_obj is not None:
                                src_feat_type = str(_com_value(f_obj, "GetTypeName2") or "")
                                src_feat_name = str(_com_value(f_obj, "Name") or "")
                        except Exception:
                            pass
                        pln_idx += 1
                        planes.append({
                            "face_id": f"pln_{pln_idx:04d}",
                            "normal": [round(nx, 8), round(ny, 8), round(nz, 8)],
                            "origin_mm": [round(ox * 1000.0, 6), round(oy * 1000.0, 6), round(oz * 1000.0, 6)],
                            "signed_offset_mm": round(offset_mm, 6),
                            "source_feature_type": src_feat_type,
                            "source_feature_name": src_feat_name,
                            "is_from_profile_feature": (src_feat_type == "WeldMemberFeat"),
                            "area_m2": round(area_m2, 9) if area_m2 is not None else None,
                        })
                elif is_cone:
                    con_idx += 1
                    src_feat_type = None
                    src_feat_name = None
                    try:
                        f_obj = _cast(typed, _com_value(face, "GetFeature"), "IFeature")
                        if f_obj is not None:
                            src_feat_type = str(_com_value(f_obj, "GetTypeName2") or "")
                            src_feat_name = str(_com_value(f_obj, "Name") or "")
                    except Exception:
                        pass
                    face_box_size_mm = None
                    try:
                        fb = _safe_float_list(_com_value(face, "GetBox"), 6)
                        if fb is not None:
                            face_box_size_mm = [
                                round(abs(fb[3] - fb[0]) * 1000.0, 3),
                                round(abs(fb[4] - fb[1]) * 1000.0, 3),
                                round(abs(fb[5] - fb[2]) * 1000.0, 3),
                            ]
                    except Exception:
                        pass
                    cone_params = _safe_float_list(_com_value(surf, "ConeParams"))
                    cone_origin = None
                    cone_axis = None
                    cone_half_angle = None
                    cone_ref_radius_mm = None
                    if cone_params is not None and len(cone_params) >= 7:
                        # Layout observed (« pièce test 2-4 », retour Windows):
                        # [origin(3), axis(3), ref_radius_m, half_angle_rad]
                        cone_origin = [round(cone_params[0] * 1000.0, 6), round(cone_params[1] * 1000.0, 6), round(cone_params[2] * 1000.0, 6)]
                        cone_axis = [round(cone_params[3], 8), round(cone_params[4], 8), round(cone_params[5], 8)]
                        cone_ref_radius_mm = round(cone_params[6] * 1000.0, 6)
                        cone_half_angle = round(cone_params[7], 8) if len(cone_params) >= 8 else None
                    cones.append({
                        "face_id": f"con_{con_idx:04d}",
                        "origin_mm": cone_origin,
                        "axis": cone_axis,
                        "half_angle_rad": cone_half_angle,
                        "reference_radius_mm": cone_ref_radius_mm,
                        "surface_params_raw": [round(float(v), 10) for v in cone_params] if cone_params else None,
                        "area_m2": round(area_m2, 9) if area_m2 is not None else None,
                        "source_feature_type": src_feat_type,
                        "source_feature_name": src_feat_name,
                        "is_from_profile_feature": (src_feat_type == "WeldMemberFeat"),  # §102 : même règle que cylindres/planes
                        "face_box_size_mm": face_box_size_mm,
                    })
                elif is_tor:
                    tor_idx += 1
                    src_feat_type = None
                    src_feat_name = None
                    try:
                        f_obj = _cast(typed, _com_value(face, "GetFeature"), "IFeature")
                        if f_obj is not None:
                            src_feat_type = str(_com_value(f_obj, "GetTypeName2") or "")
                            src_feat_name = str(_com_value(f_obj, "Name") or "")
                    except Exception:
                        pass
                    face_box_size_mm = None
                    try:
                        fb = _safe_float_list(_com_value(face, "GetBox"), 6)
                        if fb is not None:
                            face_box_size_mm = [
                                round(abs(fb[3] - fb[0]) * 1000.0, 3),
                                round(abs(fb[4] - fb[1]) * 1000.0, 3),
                                round(abs(fb[5] - fb[2]) * 1000.0, 3),
                            ]
                    except Exception:
                        pass
                    tor_params = _safe_float_list(_com_value(surf, "TorusParams"))
                    tor_origin = None
                    tor_axis = None
                    tor_major_mm = None
                    tor_minor_mm = None
                    if tor_params is not None and len(tor_params) >= 8:
                        tor_origin = [round(tor_params[0] * 1000.0, 6), round(tor_params[1] * 1000.0, 6), round(tor_params[2] * 1000.0, 6)]
                        tor_axis = [round(tor_params[3], 8), round(tor_params[4], 8), round(tor_params[5], 8)]
                        tor_major_mm = round(tor_params[6] * 1000.0, 6)
                        tor_minor_mm = round(tor_params[7] * 1000.0, 6)
                    tori.append({
                        "face_id": f"tor_{tor_idx:04d}",
                        "origin_mm": tor_origin,
                        "axis": tor_axis,
                        "major_radius_mm": tor_major_mm,
                        "minor_radius_mm": tor_minor_mm,
                        "surface_params_raw": [round(float(v), 10) for v in tor_params] if tor_params else None,
                        "area_m2": round(area_m2, 9) if area_m2 is not None else None,
                        "source_feature_type": src_feat_type,
                        "source_feature_name": src_feat_name,
                        "is_from_profile_feature": (src_feat_type == "WeldMemberFeat"),  # §102
                        "face_box_size_mm": face_box_size_mm,
                    })
                else:
                    unclassified_count += 1
            except Exception as exc:
                warnings.append(f"Face inspection failed: {exc}")
    if unclassified_count:
        warnings.append(f"{unclassified_count} face(s) sans type cylindre/plan/cone/tore reconnu (surface non classee).")
    return cylinders, planes, cones, tori


def _extract_sketch_relations_and_weldment(
    model_doc: Any, warnings: list[str], *, typed: Any = None
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Walk feature tree and extract sketch relations + weldment detection."""
    relations: list[dict[str, Any]] = []
    weldment_features: list[str] = []
    profile_names: list[str] = []
    _profile_re = re.compile(
        r"\b(bosch|ipn|ipe|hea|heb|upn|uap|tube|profil[ée]?|corni[èe]re|item|t-slot)\b",
        re.IGNORECASE,
    )
    try:
        feat = _cast(typed, _com_value(model_doc, "FirstFeature"), "IFeature")
    except Exception as exc:
        warnings.append(f"FirstFeature failed: {exc}")
        return relations, False, weldment_features, profile_names

    seen_features = 0
    while feat is not None and seen_features < 5000:
        seen_features += 1
        try:
            type_name = str(_com_value(feat, "GetTypeName2") or "")
            feat_name = str(_com_value(feat, "Name") or "")
            if type_name in ("WeldmentFeature", "CutListFolder", "WeldMemberFeat", "SolidBodyFolder"):
                if type_name in ("WeldmentFeature", "CutListFolder", "WeldMemberFeat"):
                    weldment_features.append(f"{type_name}:{feat_name}")
                    if type_name == "WeldMemberFeat" and feat_name.strip():
                        if feat_name.strip() not in profile_names:
                            profile_names.append(feat_name.strip())
            if type_name in ("ProfileFeature", "3DProfileFeature"):
                if feat_name.strip() and _profile_re.search(feat_name):
                    if feat_name.strip() not in profile_names:
                        profile_names.append(feat_name.strip())
                sketch = _cast(typed, _com_value(feat, "GetSpecificFeature2"), "ISketch")
                if sketch is not None:
                    rel_mgr = _cast(typed, _com_value(sketch, "RelationManager"), "ISketchRelationManager")
                    if rel_mgr is not None:
                        rels = rel_mgr.GetRelations(0)  # 0 = swAll
                        if rels:
                            for rel_raw in rels:
                                rel = _cast(typed, rel_raw, "ISketchRelation")
                                try:
                                    rtype = int(_com_value(rel, "GetRelationType"))
                                except Exception:
                                    rtype = 0
                                relations.append({
                                    "sketch_name": feat_name,
                                    "sketch_type": type_name,
                                    "relation_type_code": rtype,
                                    "relation_type_name": SW_CONSTRAINT_TYPE_NAMES.get(rtype, f"sgCODE_{rtype}"),
                                })
        except Exception as exc:
            warnings.append(f"Sketch relation scan warning on feature {seen_features}: {exc}")
        try:
            feat = _cast(typed, _com_value(feat, "GetNextFeature"), "IFeature")
        except Exception:
            break
    return relations, bool(weldment_features), weldment_features, profile_names


def _extract_custom_properties(
    model_doc: Any, warnings: list[str], *, typed: Any = None, config_name: str = ""
) -> dict[str, Any]:
    """Read-only extraction of custom properties from a SOLIDWORKS ModelDoc2."""
    props: dict[str, dict[str, str]] = {}
    try:
        m_doc = _cast(typed, model_doc, "IModelDoc2")
        ext = _cast(typed, _com_value(m_doc, "Extension"), "IModelDocExtension")
        cpm = _cast(typed, ext.CustomPropertyManager(config_name), "ICustomPropertyManager")
        names = _com_value(cpm, "GetNames")
        if names:
            for name in names:
                name_s = str(name)
                try:
                    # Get4(FieldName, UseCached, ValOut, ResolvedValOut) -> tuple/bool
                    res = cpm.Get4(name_s, False, "", "")
                    raw_val = ""
                    resolved_val = ""
                    if isinstance(res, tuple):
                        # pywin32 early-bound typically returns (ret, val_out, resolved_out)
                        if len(res) >= 3:
                            raw_val = str(res[1] or "")
                            resolved_val = str(res[2] or "")
                        elif len(res) == 2:
                            raw_val = str(res[0] or "")
                            resolved_val = str(res[1] or "")
                    props[name_s] = {"raw": raw_val, "resolved": resolved_val}
                except Exception as exc:
                    warnings.append(f"CustomProperty Get4 failed for '{name_s}': {exc}")
    except Exception as exc:
        warnings.append(f"CustomPropertyManager('{config_name}') failed: {exc}")
    return {"config_name": config_name, "property_count": len(props), "properties": props}


def _extract_material_and_config_props(
    model_doc: Any, part_doc: Any, warnings: list[str], *, typed: Any = None
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Read-only extraction of material name and configuration-specific custom properties."""
    materials: dict[str, str] = {}
    config_props: dict[str, dict[str, Any]] = {}
    try:
        m_doc = _cast(typed, model_doc, "IModelDoc2")
        cfg_names = _com_value(m_doc, "GetConfigurationNames") or []
    except Exception as exc:
        warnings.append(f"GetConfigurationNames failed: {exc}")
        cfg_names = []

    for cfg in cfg_names:
        cfg_s = str(cfg)
        try:
            mat = part_doc.GetMaterialPropertyName2(cfg_s, "")
            materials[cfg_s] = str(mat or "")
        except Exception as exc:
            warnings.append(f"GetMaterialPropertyName2('{cfg_s}') failed: {exc}")
        config_props[cfg_s] = _extract_custom_properties(
            model_doc, warnings, typed=typed, config_name=cfg_s
        )
    return materials, config_props


def _extract_sheet_templates(drawing_doc: Any, *, typed: Any = None) -> list[dict[str, str]]:
    """Read-only list of sheet names and their .slddrt template paths."""
    templates: list[dict[str, str]] = []
    try:
        names = _com_value(drawing_doc, "GetSheetNames") or []
        for name in names:
            name_s = str(name)
            tpl = ""
            try:
                sheet = _cast(typed, drawing_doc.Sheet(name_s), "ISheet")
                tpl = str(_com_value(sheet, "GetTemplateName") or "")
            except Exception:
                pass
            templates.append({"sheet_name": name_s, "template_path": tpl})
    except Exception:
        pass
    return templates


def extract_gdt_evidence(drawing_document: Any, *, typed: Any = None) -> dict[str, Any]:
    """Read-only extraction of DatumTag labels and GTol frames from all drawing views."""
    warnings: list[str] = []
    datums: list[dict[str, Any]] = []
    gtols: list[dict[str, Any]] = []
    sheet_format_notes: list[dict[str, str]] = []
    sheet_templates: list[dict[str, str]] = []
    drawing_tables: list[dict[str, Any]] = []  # §314 : tableaux (gabarits)

    view_list: list[Any] = []
    try:
        drawing_doc = _cast(typed, drawing_document, "IDrawingDoc")
        sheet_templates = _extract_sheet_templates(drawing_doc, typed=typed)
        # IDrawingDoc.GetViews() returns views across ALL sheets without changing active sheet
        raw_sheets = _com_value(drawing_doc, "GetViews")
        if raw_sheets:
            for sheet_group in raw_sheets:
                if isinstance(sheet_group, (list, tuple)):
                    view_list.extend(sheet_group)
                elif sheet_group is not None:
                    view_list.append(sheet_group)
        if not view_list:
            v_iter = drawing_doc.GetFirstView()
            while v_iter is not None and len(view_list) < 500:
                view_list.append(v_iter)
                vo = _cast(typed, v_iter, "IView")
                nxt = vo.GetNextView
                v_iter = nxt() if callable(nxt) else nxt
    except Exception as exc:
        return {"schema_version": "1.0.2", "datums": [], "gtols": [], "warnings": [f"GetViews failed: {exc}"]}

    seen_views = 0
    seen_annotations = 0
    for v_iter in view_list:
        seen_views += 1
        view_obj = _cast(typed, v_iter, "IView")
        try:
            view_name = str(_com_value(view_obj, "Name") or "")
        except Exception:
            view_name = ""

        anns = []
        try:
            raw_anns = view_obj.GetAnnotations()
            if raw_anns:
                anns = list(raw_anns)
        except Exception as exc:
            warnings.append(f"GetAnnotations failed on '{view_name}': {exc}")
        if not anns:
            try:
                cur = _com_value(view_obj, "GetFirstAnnotation3")
                while cur is not None and len(anns) < 2000:
                    anns.append(cur)
                    cur_ann = _cast(typed, cur, "IAnnotation")
                    cur = _com_value(cur_ann, "GetNext3")
            except Exception as exc:
                warnings.append(f"GetFirstAnnotation3 fallback failed on '{view_name}': {exc}")

        for ann_raw in anns:
            seen_annotations += 1
            ann = _cast(typed, ann_raw, "IAnnotation")
            try:
                atype = int(_com_value(ann, "GetType"))
            except Exception as exc:
                warnings.append(f"IAnnotation.GetType failed on '{view_name}': {exc}")
                continue
            try:
                aname = str(_com_value(ann, "GetName") or "")
            except Exception:
                aname = ""
            if atype == 6:  # swNote (includes fixed sheet-format / title-block notes)
                try:
                    spec_n = _cast(typed, _com_value(ann, "GetSpecificAnnotation"), "INote")
                    ntxt = str(_com_value(spec_n, "GetText") or "").strip()
                    if ntxt:
                        sheet_format_notes.append({"view": view_name, "annotation_name": aname, "text": ntxt})
                except Exception:
                    pass
            elif atype == 2:  # swDatumTag
                label = ""
                try:
                    spec = _cast(typed, _com_value(ann, "GetSpecificAnnotation"), "IDatumTag")
                    label = str(_com_value(spec, "GetLabel") or "").strip()
                except Exception as exc:
                    warnings.append(f"IDatumTag.GetLabel failed on '{aname}': {exc}")
                datums.append({"view": view_name, "annotation_name": aname, "label": label})
            elif atype == 5:  # swGTol
                parts: dict[str, str] = {}
                try:
                    spec = _cast(typed, _com_value(ann, "GetSpecificAnnotation"), "IGtol")
                    # IGtol frames are 1-based in SolidWorks API
                    try:
                        sym = spec.GetFrameSymbols2(1)
                        parts["frame_symbol_1"] = str(sym or "").strip()
                    except Exception:
                        parts["frame_symbol_1"] = ""
                    try:
                        vals = spec.GetFrameValues(1)
                        if isinstance(vals, (list, tuple)):
                            parts["tol_1"] = str(vals[0] or "").strip() if len(vals) > 0 else ""
                            parts["tol_2"] = str(vals[1] or "").strip() if len(vals) > 1 else ""
                            parts["datum_1"] = str(vals[2] or "").strip() if len(vals) > 2 else ""
                            parts["datum_2"] = str(vals[3] or "").strip() if len(vals) > 3 else ""
                            parts["datum_3"] = str(vals[4] or "").strip() if len(vals) > 4 else ""
                        else:
                            parts["frame_values_1"] = str(vals or "")
                    except Exception:
                        parts["frame_values_1"] = ""
                    try:
                        parts["raw_text"] = str(_com_value(spec, "GetFrameDiameterSymbols") or "")
                    except Exception:
                        pass
                except Exception as exc:
                    warnings.append(f"IGtol extraction failed on '{aname}': {exc}")
                target_desc = aname
                target_surface_type = None
                try:
                    attached = _com_value(ann, "GetAttachedEntities")
                    if attached:
                        for ent in attached:
                            # 1) Attached directly to a display dimension (e.g. Ø15)
                            try:
                                dd = _cast(typed, ent, "IDisplayDimension")
                                if dd is not None:
                                    dim = _cast(typed, dd.GetDimension2(0), "IDimension")
                                    if dim is not None:
                                        val = _com_value(dim, "SystemValue")
                                        if isinstance(val, (int, float)):
                                            is_diam = False
                                            try:
                                                _gt = getattr(dd, "GetText")
                                                prefix = str(
                                                    (_gt(0) if callable(_gt) else _gt) or ""
                                                )
                                                if "<MOD-DIAM>" in prefix or "Ø" in prefix or "⌀" in prefix:
                                                    is_diam = True
                                            except Exception:
                                                pass
                                            if not is_diam:
                                                try:
                                                    if bool(_com_value(dd, "Diametric")):
                                                        is_diam = True
                                                except Exception:
                                                    pass
                                            if not is_diam:
                                                try:
                                                    # swDimensionType_e diameter
                                                    # variants (4 / 5 observed on
                                                    # cosmetic-thread dimensions)
                                                    if int(_com_value(dd, "Type2")) in (4, 5):
                                                        is_diam = True
                                                except Exception:
                                                    pass
                                            label = "Ø" if is_diam else "cote "
                                            target_desc = f"{label}{float(val) * 1000.0:.2f} mm"
                                            target_surface_type = "cylindrical" if is_diam else "planar"
                                            break
                            except Exception:
                                pass
                            # 2) Attached to a circular edge (hole / shaft diameter)
                            try:
                                edge = _cast(typed, ent, "IEdge")
                                if edge is not None:
                                    curve = _cast(typed, edge.GetCurve(), "ICurve")
                                    if curve is not None and bool(curve.IsCircle()):
                                        cp = _safe_float_list(_com_value(curve, "CircleParams"), 7)
                                        if cp is not None:
                                            target_desc = f"Ø{cp[6] * 2000.0:.2f} mm"
                                            break
                            except Exception:
                                pass
                            # 3) Attached to a cylindrical face
                            try:
                                face = _cast(typed, ent, "IFace2")
                                if face is not None:
                                    surf = _cast(typed, face.GetSurface(), "ISurface")
                                if surf is not None and bool(surf.IsCylinder()):
                                    target_surface_type = "cylindrical"
                                    cp = _safe_float_list(_com_value(surf, "CylinderParams"), 7)
                                    if cp is not None:
                                        target_desc = f"Ø{cp[6] * 2000.0:.2f} mm"
                                        break
                                elif surf is not None and bool(surf.IsPlane()):
                                    target_surface_type = "planar"
                                    break
                                elif surf is not None and bool(surf.IsCone()):
                                    target_surface_type = "conical"
                                    break
                            except Exception:
                                continue
                except Exception:
                    pass
                gtols.append({"view": view_name, "annotation_name": aname, "target_desc": target_desc, "target_surface_type": target_surface_type, "parts": parts})

        # §314 (terrain run-312 : tableaux de gabarit REPERE/POSITION
        # X/POSITION Y/TAILLE — l'analyseur doit les lire pour ne pas
        # crier aux Ø/positions « manquants ») : lecture défensive,
        # échec = tableau absent des preuves, jamais d'exception.
        try:
            _tab314 = None
            for _tm314 in ("GetFirstTableAnnotation3", "GetFirstTableAnnotation"):
                _tab314 = _com_value(view_obj, _tm314)
                if _tab314 is not None:
                    break
            _vu314 = 0
            while _tab314 is not None and _vu314 < 50:
                _vu314 += 1
                _tabo314 = _cast(typed, _tab314, "ITableAnnotation") or _tab314
                _cells314 = []
                _ncol314 = _com_value(_tabo314, "ColumnCount")
                _nrow314 = _com_value(_tabo314, "RowCount")
                if not isinstance(_ncol314, (int, float)):
                    _ncol314 = _com_value(_tabo314, "GetColumnCount")
                if not isinstance(_nrow314, (int, float)):
                    _nrow314 = _com_value(_tabo314, "GetRowCount")
                try:
                    _ncol314 = int(_ncol314 or 0)
                    _nrow314 = int(_nrow314 or 0)
                except (TypeError, ValueError):
                    _ncol314 = _nrow314 = 0
                for _r314 in range(min(_nrow314, 200)):
                    for _c314 in range(min(_ncol314, 50)):
                        _cell314 = None
                        for _cm314 in ("GetCellText", "GetText", "GetCellContents"):
                            try:
                                _fn314 = getattr(_tabo314, _cm314, None)
                                _cell314 = _fn314(_c314, _r314) if callable(_fn314) else None
                            except Exception:
                                _cell314 = None
                            if _cell314:
                                break
                        if _cell314:
                            _cells314.append(str(_cell314))
                if _cells314:
                    drawing_tables.append({
                        "view": view_name,
                        "text": " ".join(_cells314),
                    })
                _tab314 = None
                for _nm314 in ("GetNext", "GetNext3"):
                    _tab314 = _com_value(_tabo314, _nm314)
                    if _tab314 is not None:
                        break
        except Exception as exc:
            warnings.append(f"§314 tables lecture échouée sur '{view_name}': {exc}")

    return {
        "schema_version": "1.0.2",
        "views_scanned": seen_views,
        "annotations_scanned": seen_annotations,
        "datum_count": len(datums),
        "datums": datums,
        "gtol_count": len(gtols),
        "gtols": gtols,
        "sheet_format_note_count": len(sheet_format_notes),
        "sheet_format_notes": sheet_format_notes,
        "sheet_templates": sheet_templates,
        "drawing_tables": drawing_tables,  # §314
        "warnings": warnings,
    }


# swEndConditions_e values whose depth is defined by geometry, not by a
# dimensionable value → treated like ThroughAll (no depth cote required):
#   1 = ThroughAll (« à travers tout »)
#   2 = ThroughNext (« jusqu'à la prochaine surface »)
#   4 = UpToSurface (« jusqu'à la surface »)
#   9 = legacy through value observed on HoleWzd
_THROUGH_END_CONDS = frozenset({1, 2, 4, 9})


def _extract_machining_depths(
    model_doc: Any, warnings: list[str], *, typed: Any = None
) -> list[dict[str, Any]]:
    """Read-only extraction of blind depths for Cut/Extrude (ICE) and Hole Wizard (HoleWzd) features."""
    depths: list[dict[str, Any]] = []
    try:
        feat = _cast(typed, _com_value(model_doc, "FirstFeature"), "IFeature")
    except Exception:
        return depths
    seen = 0
    while feat is not None and seen < 5000:
        seen += 1
        try:
            tname = str(_com_value(feat, "GetTypeName2") or "")
            fname = str(_com_value(feat, "Name") or "")
            if tname in ("ICE", "HoleWzd", "Cut"):
                defn = _com_value(feat, "GetDefinition")
                if defn is not None:
                    end_cond = None
                    depth_mm = None
                    is_through = False
                    if tname == "HoleWzd":
                        try:
                            hd = _cast(typed, defn, "IWizardHoleFeatureData2")
                            end_cond = _com_value(hd, "EndCondition")
                            if end_cond in _THROUGH_END_CONDS:
                                is_through = True
                            else:
                                dv = _com_value(hd, "HoleDepth")
                                if not isinstance(dv, (int, float)) or dv <= 0:
                                    dv = _com_value(hd, "Depth")
                                if isinstance(dv, (int, float)) and dv > 0:
                                    depth_mm = round(float(dv) * 1000.0, 3)
                        except Exception:
                            pass
                    else:
                        try:
                            ed = _cast(typed, defn, "IExtrudeFeatureData2") or defn
                            try:
                                end_cond = ed.GetEndCondition(True)
                            except Exception:
                                end_cond = _com_value(ed, "GetEndCondition", True)
                            if end_cond in _THROUGH_END_CONDS:
                                is_through = True
                            else:
                                try:
                                    dv = ed.GetDepth(True)
                                except Exception:
                                    dv = _com_value(ed, "GetDepth", True)
                                if isinstance(dv, (int, float)) and dv > 0:
                                    depth_mm = round(float(dv) * 1000.0, 3)
                        except Exception as exc:
                            warnings.append(f"machining_depths '{fname}' ({tname}): {exc}")
                    # Read-only fallback via IFeature.GetFirstDisplayDimension() (needs no AccessSelections)
                    if not is_through and depth_mm is None:
                        try:
                            dd = feat.GetFirstDisplayDimension()
                            while dd is not None:
                                try:
                                    dim = dd.GetDimension2(0)
                                    if dim is not None:
                                        full_name = str(dim.FullName or "").lower()
                                        if any(k in full_name for k in ("d1@", "depth", "prof")):
                                            dv = dim.SystemValue
                                            if isinstance(dv, (int, float)) and dv > 0:
                                                depth_mm = round(float(dv) * 1000.0, 3)
                                                break
                                except Exception:
                                    pass
                                try:
                                    dd = feat.GetNextDisplayDimension(dd)
                                except Exception:
                                    break
                        except Exception as exc:
                            warnings.append(f"machining_depths display_dim '{fname}' ({tname}): {exc}")
                    if is_through or depth_mm is not None:
                        depths.append({
                            "feature_name": fname,
                            "feature_type": tname,
                            "end_condition": end_cond,
                            "depth_mm": depth_mm,
                            "is_through": bool(is_through),
                        })
        except Exception:
            pass
        try:
            feat = _cast(typed, _com_value(feat, "GetNextFeature"), "IFeature")
        except Exception:
            break
    return depths



def _extract_model_cosmetic_threads(
    model_doc: Any, warnings: list[str], *, typed: Any = None
) -> list[dict[str, Any]]:
    """Cosmetic threads stored in the MODEL feature tree (subfeatures of
    type CosmeticThread; definition ICosmeticThreadFeatureData exposes
    ThreadCallout / Diameter / BlindDepth — official traversal example).
    A thread dressed in 3D but never called out on the drawing leaves no
    drawing-annotation trace (« pièce test 2-4 »: filetage M6 de l'arbre);
    the analyzer needs this evidence to demand the thread designation
    and its length instead of a bare Ø. Read-only, fully guarded."""
    threads: list[dict[str, Any]] = []
    try:
        feat = _cast(typed, _com_value(model_doc, "FirstFeature"), "IFeature")
    except Exception:
        return threads
    seen = 0
    while feat is not None and seen < 5000:
        seen += 1
        try:
            parent_name = str(_com_value(feat, "Name") or "")
            parent_type = str(_com_value(feat, "GetTypeName2") or "")
            sub = _cast(typed, _com_value(feat, "GetFirstSubFeature"), "IFeature")
            sub_seen = 0
            while sub is not None and sub_seen < 500:
                sub_seen += 1
                try:
                    stype = str(_com_value(sub, "GetTypeName2") or "")
                    if stype == "CosmeticThread":
                        defn = _com_value(sub, "GetDefinition")
                        if defn is not None:
                            defn = _cast(typed, defn, "ICosmeticThreadFeatureData") or defn
                        diam_mm = None
                        blind_mm = None
                        if defn is not None:
                            dv = _com_value(defn, "Diameter")
                            if isinstance(dv, (int, float)) and dv > 0:
                                diam_mm = round(float(dv) * 1000.0, 3)
                            bv = _com_value(defn, "BlindDepth")
                            if isinstance(bv, (int, float)) and bv > 0:
                                blind_mm = round(float(bv) * 1000.0, 3)
                        threads.append({
                            "feature_name": str(_com_value(sub, "Name") or ""),
                            "parent_feature_name": parent_name,
                            "parent_feature_type": parent_type,
                            "designation_raw": str(_com_value(defn, "ThreadCallout") or "") if defn is not None else "",
                            "size_raw": str(_com_value(defn, "Size") or "") if defn is not None else "",
                            "diameter_mm": diam_mm,
                            "blind_depth_mm": blind_mm,
                            "end_condition": _com_value(defn, "EndCondition") if defn is not None else None,
                            "diameter_type": _com_value(defn, "DiameterType") if defn is not None else None,
                            "apply_thread": _com_value(defn, "ApplyThread") if defn is not None else None,
                        })
                except Exception:
                    pass
                try:
                    sub = _cast(typed, _com_value(sub, "GetNextSubFeature"), "IFeature")
                except Exception:
                    break
        except Exception:
            pass
        try:
            feat = _cast(typed, _com_value(feat, "GetNextFeature"), "IFeature")
        except Exception:
            break
    return threads


# §134 Phase A (workflow « arbre de création » validé par l'utilisateur) :
# dump LECTURE SEULE de l'arbre de features du modèle — définitions
# (profondeurs, diamètres, angles, specs HoleWizard/filetages), cotes
# AFFICHÉES de chaque feature (GetFirstDisplayDimension) et cotes des
# esquisses rattachées (GetDimensions2/GetDimensions). Aucune pose ici :
# la Phase A sert à comparer hors ligne, sur pièces réelles, ce que
# l'arbre donne vs le plan inféré B-Rep actuel. Entiers bruts SI
# (mètres/radians) conservés tels quels pour les cotes d'esquisse ;
# conversions mm/degrés appliquées seulement aux propriétés nommées.
# §135 (retour terrain Phase A test2) : listes BLANCHES par interface.
# Le §134 lisait un sac générique de propriétés sur toute définition ->
# valeurs parasites prouvées terrain (Révolution Diameter_mm=3000,
# Chanfrein Diameter_mm=1000, ThreadCallout=0.0 du HoleWzd) : chaque
# interface ne lit désormais que SES propriétés, et seulement via un
# cast réel (cd is not defn) — jamais en late-bound aveugle.
_IFACE_PROPS134 = {
    "IWizardHoleFeatureData2": (("HoleDepth", "ThreadDepth", "Diameter", "Depth"), (), (), ("EndCondition", "ThreadType")),
    "IExtrudeFeatureData2": (("Depth", "Depth2"), (), (), ("EndCondition",)),
    "IRevolveFeatureData": ((), ("Angle",), (), ()),
    "ICosmeticThreadFeatureData": (("Diameter", "BlindDepth"), (), ("ThreadCallout", "Size"), ("EndCondition", "DiameterType")),
    "IChamferFeatureData": (("Distance", "Distance2"), ("Angle", "Angle2"), (), ("ChamferType",)),
    "IFilletFeatureData": (("Radius",), (), (), ()),
}


def _def_val134(defn, nom, *args):
    try:
        _v = getattr(defn, nom)
        return _v(*args) if callable(_v) else _v
    except Exception:
        return None


def _read_props134(obj, longs, angles, strs, ints):
    """Lit UNIQUEMENT les propriétés de la liste blanche d'une interface."""
    params: dict[str, Any] = {}
    if obj is None:
        return params
    for _nom in longs:
        _v = _def_val134(obj, _nom)
        if isinstance(_v, (int, float)) and not isinstance(_v, bool):
            params[f"{_nom}_mm"] = round(float(_v) * 1000.0, 4)
        elif isinstance(_v, (list, tuple)):
            _vals = [round(float(x) * 1000.0, 4) for x in _v if isinstance(x, (int, float))]
            if _vals:
                params[f"{_nom}_mm"] = _vals
    for _nom in angles:
        _v = _def_val134(obj, _nom)
        if isinstance(_v, (int, float)) and not isinstance(_v, bool):
            params[f"{_nom}_deg"] = round(math.degrees(float(_v)), 4)
    for _nom in strs:
        _v = _def_val134(obj, _nom)
        if isinstance(_v, str) and _v:
            params[_nom] = _v
    for _nom in ints:
        _v = _def_val134(obj, _nom)
        if isinstance(_v, int) and not isinstance(_v, bool):
            params[_nom] = _v
    return params


def _params_feature134(feat, typed):
    """§135 : paramètres de définition d'une feature, listes blanches
    par interface via casts réels uniquement. Sans fabrique typée
    (typed=None), repli late-bound limité filetage cosmétique/HoleWzd."""
    params: dict[str, Any] = {}
    try:
        defn = _com_value(feat, "GetDefinition")
    except Exception:
        defn = None
    if defn is None:
        return params
    for _iface, _spec in _IFACE_PROPS134.items():
        try:
            _cd = _cast(typed, defn, _iface)
        except Exception:
            continue
        if _cd is None or _cd is defn:
            continue
        for _k, _v in _read_props134(_cd, *_spec).items():
            params.setdefault(_k, _v)
    if typed is None:
        for _iface in ("ICosmeticThreadFeatureData", "IWizardHoleFeatureData2"):
            for _k, _v in _read_props134(defn, *_IFACE_PROPS134[_iface]).items():
                params.setdefault(_k, _v)
    return params


def _sketch_rec134(feat, typed):
    """§135 : enregistrement esquisse d'une feature. Le type COM FR
    renvoie 'ProfileFeature' (jamais 'Sketch') pour les esquisses :
    le §134 ratait Esquisse1/2/3 terrain (Type2/driven absents)."""
    _sk = None
    try:
        _sk = _cast(typed, _com_value(feat, "GetSpecificFeature2"), "ISketch")
    except Exception:
        pass
    if _sk is None:
        try:
            _sk = _cast(typed, _com_value(feat, "GetDefinition"), "ISketch")
        except Exception:
            pass
    if _sk is None:
        return None
    _dims, _src = _sketch_dims134(_sk)
    return {
        "dimensions": _dims,
        "dimension_source": _src,
        "point_count": _sketch_count134(_sk, ("GetSketchPointsCount2", "GetPointCount")),
        "segment_count": _sketch_count134(_sk, ("GetSegmentCount2", "GetSegmentCount")),
    }


def _display_dims134(feat):
    """Cotes affichées d'une feature (chaîne GetFirstDisplayDimension :
    même voie que machining_depths, valeurs SI brutes + Type2)."""
    out: list[dict[str, Any]] = []
    try:
        dd = _com_value(feat, "GetFirstDisplayDimension")
    except Exception:
        return out
    seen = 0
    while dd is not None and seen < 40:
        seen += 1
        try:
            dim = dd.GetDimension2(0)
        except Exception:
            dim = None
        if dim is not None:
            _sv = _def_val134(dim, "SystemValue")
            _t2 = _def_val134(dim, "Type2")
            out.append({
                "name": str(_def_val134(dim, "Name") or ""),
                "full_name": str(_def_val134(dim, "FullName") or ""),
                "system_value": float(_sv) if isinstance(_sv, (int, float)) else None,
                "type2": int(_t2) if isinstance(_t2, int) else None,
            })
        try:
            dd = feat.GetNextDisplayDimension(dd)
        except Exception:
            break
    return out


def _sketch_dims134(sketch):
    """Cotes d'une esquisse : GetDimensions2 (count byref) sinon
    GetDimensions ; retourne (dims, source). Valeurs SI brutes."""
    dims: list[dict[str, Any]] = []
    source = None
    seq = None
    try:  # voie moderne : tableau + compteur byref
        import pythoncom
        from win32com.client import VARIANT

        _cnt = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        _raw = sketch.GetDimensions2(_cnt)
        if _raw is not None:
            seq = list(_raw)
            source = "GetDimensions2"
    except Exception:
        seq = None
    if not seq:
        try:
            _raw = _com_value(sketch, "GetDimensions")
            if _raw is not None:
                seq = list(_raw)
                source = "GetDimensions"
        except Exception:
            seq = []
    for dim in seq or []:
        if dim is None:
            continue
        _sv = _def_val134(dim, "SystemValue")
        _t2 = _def_val134(dim, "Type2")
        _ds = _def_val134(dim, "DrivenState")
        dims.append({
            "name": str(_def_val134(dim, "Name") or ""),
            "full_name": str(_def_val134(dim, "FullName") or ""),
            "system_value": float(_sv) if isinstance(_sv, (int, float)) else None,
            "type2": int(_t2) if isinstance(_t2, int) else None,
            "driven_state": int(_ds) if isinstance(_ds, int) else None,
        })
    return dims, source


def _sketch_count134(sketch, noms):
    for _nom in noms:
        _v = _def_val134(sketch, _nom)
        if isinstance(_v, int) and not isinstance(_v, bool):
            return _v
    return None


def _extract_feature_tree(model_doc, warnings, *, typed=None):
    """§134 Phase A : arbre de création du modèle en lecture seule —
    chaque feature (nom, type, supprimée, paramètres de définition,
    cotes affichées, sous-features) et, pour les esquisses, leurs
    cotes + compteurs. Ordre de l'arbre conservé (l'esquisse d'un
    solide est usuellement la feature précédente)."""
    features: list[dict[str, Any]] = []
    try:
        feat = _cast(typed, _com_value(model_doc, "FirstFeature"), "IFeature")
    except Exception:
        return features
    seen = 0
    while feat is not None and seen < 5000:
        seen += 1
        rec: dict[str, Any] = {"index": len(features)}
        try:
            rec["name"] = str(_com_value(feat, "Name") or "")
            rec["type"] = str(_com_value(feat, "GetTypeName2") or "")
        except Exception:
            pass
        _supp = _def_val134(feat, "IsSuppressed")
        rec["suppressed"] = bool(_supp) if isinstance(_supp, (int, bool)) else None
        rec["params"] = _params_feature134(feat, typed)  # §135
        rec["display_dimensions"] = _display_dims134(feat)
        _type_low = str(rec.get("type") or "").lower()
        if "sketch" in _type_low or "profile" in _type_low:  # §135
            _skrec = _sketch_rec134(feat, typed)
            if _skrec is not None:
                rec["sketch"] = _skrec
        _subs: list[dict[str, Any]] = []
        try:
            _sub = _cast(typed, _com_value(feat, "GetFirstSubFeature"), "IFeature")
            _ss = 0
            while _sub is not None and _ss < 200:
                _ss += 1
                _srec: dict[str, Any] = {}
                try:
                    _srec["name"] = str(_com_value(_sub, "Name") or "")
                    _srec["type"] = str(_com_value(_sub, "GetTypeName2") or "")
                    _srec["params"] = _params_feature134(_sub, typed)  # §135
                    _srec["display_dimensions"] = _display_dims134(_sub)
                    _tslow = str(_srec.get("type") or "").lower()  # §135
                    if "sketch" in _tslow or "profile" in _tslow:
                        _skrec = _sketch_rec134(_sub, typed)
                        if _skrec is not None:
                            _srec["sketch"] = _skrec
                except Exception:
                    pass
                _subs.append(_srec)
                try:
                    _sub = _cast(typed, _com_value(_sub, "GetNextSubFeature"), "IFeature")
                except Exception:
                    break
        except Exception:
            pass
        if _subs:
            rec["subfeatures"] = _subs
        features.append(rec)
        try:
            feat = _cast(typed, _com_value(feat, "GetNextFeature"), "IFeature")
        except Exception:
            break
    return features


def extract_model_geometry_evidence(
    model_doc: Any, model_file_name: str = "", *, typed: Any = None
) -> dict[str, Any]:
    """Extract read-only 3D B-Rep geometry, sketch relations, material, and custom properties."""
    warnings: list[str] = []
    part_doc = _cast(typed, model_doc, "IPartDoc")
    bbox = _extract_part_box(part_doc, warnings, typed=typed)
    cylinders, planes, cones, tori = _extract_brep_faces(part_doc, warnings, typed=typed)
    model_threads = _extract_model_cosmetic_threads(model_doc, warnings, typed=typed)
    sketch_relations, is_weldment, weldment_features, profile_names = _extract_sketch_relations_and_weldment(
        model_doc, warnings, typed=typed
    )
    machining_depths = _extract_machining_depths(model_doc, warnings, typed=typed)
    feature_tree = _extract_feature_tree(model_doc, warnings, typed=typed)  # §134 Phase A
    custom_props = _extract_custom_properties(model_doc, warnings, typed=typed, config_name="")
    materials, config_props = _extract_material_and_config_props(model_doc, part_doc, warnings, typed=typed)

    # Summarize relation counts
    rel_counts: dict[str, int] = {}
    for r in sketch_relations:
        name = r["relation_type_name"]
        rel_counts[name] = rel_counts.get(name, 0) + 1

    active_cfg = ""
    cfg_names: list[str] = []
    try:
        m_doc = _cast(typed, model_doc, "IModelDoc2")
        cfg_names = [str(c) for c in (_com_value(m_doc, "GetConfigurationNames") or [])]
        cfg_mgr = _cast(typed, _com_value(m_doc, "ConfigurationManager"), "IConfigurationManager")
        active_cfg_obj = _cast(typed, _com_value(cfg_mgr, "ActiveConfiguration"), "IConfiguration")
        active_cfg = str(_com_value(active_cfg_obj, "Name") or "")
    except Exception:
        pass

    return {
        "schema_version": "1.6.0",  # §134 : + feature_tree (arbre de création)
        "model_file_name": model_file_name,
        "active_configuration": active_cfg,
        "configuration_names": cfg_names,
        "read_only": True,
        "is_weldment": is_weldment,
        "weldment_features": weldment_features,
        "profile_names": profile_names,
        "bounding_box": bbox,
        "cylindrical_face_count": len(cylinders),
        "cylindrical_faces": cylinders,
        "planar_face_count": len(planes),
        "planar_faces": planes,
        "conical_face_count": len(cones),
        "conical_faces": cones,
        "toroidal_face_count": len(tori),
        "toroidal_faces": tori,
        "model_cosmetic_thread_count": len(model_threads),
        "model_cosmetic_threads": model_threads,
        "sketch_relation_count": len(sketch_relations),
        "sketch_relation_summary": rel_counts,
        "sketch_relations": sketch_relations,
        "custom_properties": custom_props,
        "materials_by_config": materials,
        "config_custom_properties": config_props,
        # Features whose depth is geometry-defined (ThroughAll / ThroughNext /
        # UpToSurface …) → no depth cote required on the plan.
        "feature_tree_count": len(feature_tree),  # §134 Phase A
        "feature_tree": feature_tree,
        "through_machining_features": [
            str(md.get("feature_name") or "")
            for md in machining_depths
            if md.get("is_through") and md.get("feature_name")
        ],
        "warnings": warnings,
    }
