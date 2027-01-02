"""Standalone rule engine for SOLIDWORKS drawing verification (Phases 1 + 2).

Works offline without SOLIDWORKS on any JSON produced by ``solidworks_extractor.py``.
- Always runs 2D sanity checks (dimension count, driven/reference, tolerance coverage,
  notes, ISO 2768 mention, attachment status, cylindrical face comparisons).
- When ``model_geometry_evidence`` is present (generated with ``--include-model-geometry``),
  runs Phase 1 + Phase 2 3D-vs-2D checks:
  * Bounding box L x W x H coverage
  * Cylindrical face diameter coverage
  * Coaxial cylinder grouping (concentricity rule - no center-to-center distance required)
  * Coplanar planar face grouping (collinearity rule - one offset dimension covers cluster)
  * Sketch relation summary explaining implicit constraints (sgCONCENTRIC, sgCOLINEAR,
    sgMIDPOINT, sgPARALLEL, sgSYMMETRIC, sgEQUAL...)

Usage:
    python analyze_drawing.py path/to/drawing.json [--out report.json]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
_POS_TRACE = bool(__import__("os").environ.get("POS_TRACE"))
from pathlib import Path
from typing import Any

TOL_MM = 0.05  # Matching tolerance between 3D geometry and 2D displayed value

# ISO 2768-1:1989 class m (medium) permissible deviations for linear dimensions (±mm)
ISO_2768_M_LINEAR_MM: list[tuple[float, float, float]] = [
    (0.5, 3.0, 0.1),
    (3.0, 6.0, 0.1),
    (6.0, 30.0, 0.2),
    (30.0, 120.0, 0.3),
    (120.0, 400.0, 0.5),
    (400.0, 1000.0, 0.8),
    (1000.0, 2000.0, 1.2),
    (2000.0, 4000.0, 2.0),
]


def _iso2768_m_limit(nominal_mm: float) -> float | None:
    for lo, hi, tol in ISO_2768_M_LINEAR_MM:
        if lo < nominal_mm <= hi or (lo == 0.5 and nominal_mm == 0.5):
            return tol
    return None


def _check_iso2768m_redundant_tolerances(dims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag explicit bilateral/symmetric tolerances wider than ISO 2768-1 class m."""
    findings: list[dict[str, Any]] = []
    for d in dims:
        v = _dim_value_mm(d)
        if v is None or v <= 0:
            continue
        iso_tol = _iso2768_m_limit(v)
        if iso_tol is None:
            continue
        tol_ev = d.get("dimension_tolerance_evidence") or {}
        if not isinstance(tol_ev, dict):
            continue
        min_obj = tol_ev.get("minimum") or {}
        max_obj = tol_ev.get("maximum") or {}
        type_names = tol_ev.get("type_names") or []
        min_v = min_obj.get("system_value") if isinstance(min_obj, dict) and min_obj.get("valid") is not False else None
        max_v = max_obj.get("system_value") if isinstance(max_obj, dict) and max_obj.get("valid") is not False else None
        # SolidWorks stores swTolSYMMETRIC (±x) only in maximum, leaving minimum invalid
        if "swTolSYMMETRIC" in type_names and isinstance(max_v, (int, float)) and min_v is None:
            min_v = -abs(float(max_v))
        if isinstance(min_v, (int, float)) and isinstance(max_v, (int, float)):
            # SolidWorks stores signed tolerance deviations in meters.
            # An explicit tolerance is wider than symmetric ISO 2768-m (±iso_tol)
            # ONLY if it completely contains the [-iso_tol, +iso_tol] interval.
            lo_signed_mm = float(min_v) * 1000.0
            hi_signed_mm = float(max_v) * 1000.0
            if lo_signed_mm <= -iso_tol - 1e-4 and hi_signed_mm >= iso_tol + 1e-4:
                aid = str(d.get("annotation_id") or d.get("annotation_name") or "?")
                findings.append({
                    "severity": "warning",
                    "rule": "TOLERANCE_WIDER_THAN_ISO2768M",
                    "message": (
                        f"La cote {v:.2f} mm ({aid}) a une tolérance individuelle ({lo_signed_mm:+.3f} / {hi_signed_mm:+.3f} mm) "
                        f"qui englobe entièrement l'ISO 2768-m (±{iso_tol:.1f} mm) : cette tolérance est inutile."
                    ),
                })
    return findings


def _check_material_treatment_compatibility(model_geom: dict[str, Any]) -> list[dict[str, Any]]:
    """Check material vs hand-entered treatment using regles_matiere_traitement.csv."""
    _candidates = []
    if getattr(sys, "frozen", False):
        _candidates.append(
            Path(sys.executable).resolve().parent / "regles_matiere_traitement.csv"
        )
    _candidates.append(
        Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        / "regles_matiere_traitement.csv"
    )
    _candidates.append(Path(__file__).resolve().parent / "regles_matiere_traitement.csv")
    rules_path = next((p for p in _candidates if p.is_file()), _candidates[-1])
    if not rules_path.is_file():
        return []
    mat_texts: list[str] = []
    trt_texts: list[str] = []
    for v in (model_geom.get("materials_by_config") or {}).values():
        if v:
            mat_texts.append(str(v))
    for block in [model_geom.get("custom_properties") or {}] + list(
        (model_geom.get("config_custom_properties") or {}).values()
    ):
        props = (block.get("properties") or {}) if isinstance(block, dict) else {}
        for k, pv in props.items():
            kl = str(k).lower()
            val = str((pv or {}).get("resolved") or (pv or {}).get("raw") or "").strip() if isinstance(pv, dict) else ""
            if not val:
                continue
            if "matériau" in kl or "materiau" in kl or "material" in kl:
                mat_texts.append(val)
            elif "traitement" in kl or "treatment" in kl or "finition" in kl:
                trt_texts.append(val)
    if not mat_texts or not trt_texts:
        return []

    mat_blob = " ".join(mat_texts).lower()
    trt_blob = " ".join(trt_texts).lower()
    findings: list[dict[str, Any]] = []
    with rules_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            mat_kws = [x.strip().lower() for x in (row.get("material_keywords") or "").split(",") if x.strip()]
            trt_kws = [x.strip().lower() for x in (row.get("incompatible_treatment_keywords") or "").split(",") if x.strip()]
            if any(mk in mat_blob for mk in mat_kws) and any(tk in trt_blob for tk in trt_kws):
                findings.append({
                    "severity": str(row.get("severity") or "error"),
                    "rule": "MATERIAL_TREATMENT_INCOMPATIBLE",
                    "message": (
                        f"Incompatibilité matière / traitement détectée "
                        f"(matériau='{mat_texts[0]}', traitement='{trt_texts[0]}') : {row.get('message')}"
                    ),
                })
    return findings

# Standard tap drill diameters (mm): ISO metric coarse/fine, BSP (Gaz), UNC/UNF (US), BSW/BSF (UK), TR (trapezoidal)
ISO_METRIC_TAP_DRILL_MM: dict[str, float] = {
    # ISO metric coarse
    "M2": 1.6,
    "M2.5": 2.05,
    "M3": 2.5,
    "M4": 3.3,
    "M5": 4.2,
    "M6": 5.0,
    "M8": 6.8,
    "M10": 8.5,
    "M12": 10.2,
    "M14": 12.0,
    "M16": 14.0,
    "M18": 15.5,
    "M20": 17.5,
    "M22": 19.5,
    "M24": 21.0,
    "M27": 24.0,
    "M30": 26.5,
    # ISO metric theoretical minor diameters D1 (d - 0.866025*P) used by SolidWorks cosmetic threads
    "M3_D1": 2.459,
    "M4_D1": 3.242,
    "M5_D1": 4.134,
    "M6_D1": 4.917,
    "M8_D1": 6.647,
    "M10_D1": 8.376,
    "M12_D1": 10.106,
    # ISO metric fine
    "M6X0.75": 5.2,
    "M8X1": 7.0,
    "M10X1": 9.0,
    "M10X1.25": 8.8,
    "M12X1.25": 10.8,
    "M12X1.5": 10.5,
    "M14X1.5": 12.5,
    "M16X1.5": 14.5,
    "M18X1.5": 16.5,
    "M20X1.5": 18.5,
    "M24X2": 22.0,
    "M30X2": 28.0,
    # BSP / Gaz (ISO 228)
    "G1/8": 8.8,
    "G1/4": 11.8,
    "G3/8": 15.25,
    "G1/2": 19.0,
    "G3/4": 24.5,
    "G1": 30.75,
    # US UNC / UNF (ASME B1.1)
    "#4-40": 2.26,
    "#6-32": 2.7,
    "#8-32": 3.45,
    "#10-24": 3.8,
    "#10-32": 4.05,
    "1/4-20": 5.1,
    "1/4-28": 5.5,
    "5/16-18": 6.6,
    "5/16-24": 6.9,
    "3/8-16": 8.0,
    "3/8-24": 8.5,
    "1/2-13": 10.8,
    "1/2-20": 11.5,
    "5/8-11": 13.5,
    "3/4-10": 16.5,
    # UK BSW / BSF
    "BSW1/4": 5.1,
    "BSW3/8": 7.9,
    "BSW1/2": 10.5,
    "BSF1/4": 5.3,
    "BSF3/8": 8.1,
    "BSF1/2": 10.8,
    # Trapezoidal (DIN 103 / ISO 2901) - minor diameter D1
    "TR10X2": 8.0,
    "TR12X3": 9.0,
    "TR16X4": 12.0,
    "TR20X4": 16.0,
    "TR24X5": 19.0,
    "TR30X6": 24.0,
    "TR36X6": 30.0,
    "TR40X7": 33.0,
}


def _dim_value_mm(dim: dict[str, Any]) -> float | None:
    """Convert SolidWorks system_value (meters for lengths) to mm."""
    val = dim.get("system_value")
    if val is None or not isinstance(val, (int, float)):
        return None
    # §314 (terrain run-312 : « cote 2356.19 mm » = 135° et « 785.40 »
    # = 45° lus comme des mm, DUPLICATE_DIM fantômes sur les plans
    # Alice) : les cotes angulaires (type d'affichage 3) et chanfrein
    # (10, valeur système = angle en radians) ne sont jamais des
    # longueurs ; l'angle de modèle (code 1) et le champ
    # angular_shorter_side_length relèvent du même refus.
    if dim.get("dimension_type_code") in (3, 10):
        return None
    if dim.get("model_dimension_type_code") == 1:
        return None
    if dim.get("angular_shorter_side_length") is not None:
        return None
    return float(val) * 1000.0


def _fmt_g(x: Any) -> str:
    """Shortest numeric label: 5.0 -> '5', 5.5 -> '5.5', 4.13 -> '4.13'."""
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return str(x)


def _norm_thread_nominal(tok: str) -> str | None:
    """'M42' -> 'M4' (SolidWorks feature-instance digit), 'M2.5' -> 'M2.5'."""
    t = tok.upper().replace(",", ".")
    if t in ISO_METRIC_TAP_DRILL_MM:
        return t
    if len(t) > 2 and t[:-1] in ISO_METRIC_TAP_DRILL_MM:
        return t[:-1]
    return None


_G_PIPE_DENOMS = {"1", "2", "4", "8", "16", "32", "64"}


def _g_thread_designation(fname: str) -> str | None:
    """« Trou taraudé G1/81 » -> « G1/8 » (SolidWorks glues an instance
    counter to the designation, same pattern as « M201 » = M20 + counter)."""
    m = re.search(r"G\s*\d+\s*/\s*\d+", fname or "")
    if not m:
        return None
    raw = re.sub(r"\s+", "", m.group(0)).upper()
    num, _, den = raw.partition("/")
    if den not in _G_PIPE_DENOMS and len(den) > 1 and den[:-1] in _G_PIPE_DENOMS:
        den = den[:-1]
    return f"{num}/{den}"


# ISO 228-1 G (pipe parallel) major diameters, mm — the value SolidWorks
# stores on a cosmetic-thread dimension whose displayed text is « G1/8 ».
_G_MAJOR_DIAMETER_MM = {
    "G1/16": 7.723,
    "G1/8": 9.728,
    "G1/4": 13.157,
    "G3/8": 16.662,
    "G1/2": 20.955,
    "G5/8": 22.911,
    "G3/4": 26.441,
    "G7/8": 30.201,
}


def _is_cosmetic_thread_dim(d: dict[str, Any]) -> bool:
    return any(
        (a or {}).get("type_name") == "cosmetic_thread"
        or (a or {}).get("type_code") == 39
        or (a or {}).get("selection_enum_name") == "swSelCTHREADS"
        for a in (d.get("attached_entities") or [])
    )


def _plan_has_cosmetic_thread_cote(
    fname: str, dims: list[dict[str, Any]]
) -> bool:
    """True when the plan carries the thread dimension of a tapped feature
    whose designation is read from its model feature name.

    The displayed designation text is not always extractable (hole callout
    reads fail), but the dimension itself IS: a diametric cote attached to
    a cosmetic-thread entity, valued at the designation's major diameter
    (G: ISO 228-1 table; M: nominal). « Trou taraudé G1/81 » + a cosmetic
    Ø9.728 cote = the plan already says « G1/8 »."""
    fn = (fname or "").strip()
    if not fn or not re.search(r"taraud|\btap", fn, re.IGNORECASE):
        return False
    g_desig = _g_thread_designation(fn)
    g_major = _G_MAJOR_DIAMETER_MM.get(g_desig) if g_desig else None
    m_nom: float | None = None
    _mm = re.search(r"M\d+(?:[.,]\d+)?", fn)
    if _mm:
        _nom = _norm_thread_nominal(_mm.group(0))
        if _nom:
            try:
                m_nom = float(_nom[1:])
            except ValueError:
                m_nom = None
    for d in dims:
        if not _is_cosmetic_thread_dim(d):
            continue
        _parts = d.get("display_text_parts") or {}
        _joined = " ".join(str(_v) for _v in _parts.values() if _v)
        if g_desig and g_desig in re.sub(r"\s+", "", _joined).upper():
            return True
        v = _dim_value_mm(d)
        if v is None:
            continue
        if g_major is not None and abs(float(v) - g_major) <= TOL_MM:
            return True
        if m_nom is not None and abs(float(v) - m_nom) <= TOL_MM:
            return True
    return False


def _thread_designation_from_entry(entry: dict[str, Any], fallback_mm: Any = None) -> str | None:
    """Designation (« M6 », « G1/8 ») of a model cosmetic thread, from its
    stored callout/size text, else from its nominal diameter."""
    raw = str(
        (entry or {}).get("designation_raw")
        or (entry or {}).get("size_raw")
        or ""
    )
    g = _g_thread_designation(raw)
    if g:
        return g
    m = re.search(r"M\s*(\d+(?:[.,]\d+)?)", raw, re.IGNORECASE)
    if m:
        nom = _norm_thread_nominal("M" + m.group(1).replace(",", "."))
        if nom:
            return nom
    d_mm = (entry or {}).get("diameter_mm")
    if not isinstance(d_mm, (int, float)):
        d_mm = fallback_mm
    if isinstance(d_mm, (int, float)):
        for _k in ISO_METRIC_TAP_DRILL_MM:
            if _k.endswith("_D1"):
                continue
            _nom_k = _norm_thread_nominal(_k)
            # §70 : les cles « M6X0.75 » (avec pas) ne donnent pas un
            # nominal numerique par [1:] — terrain test4 : ValueError,
            # analyse impossible. On saute ces cles au lieu de planter.
            try:
                _val_k = float(_nom_k[1:]) if _nom_k else None
            except ValueError:
                continue
            if _val_k is not None and abs(_val_k - float(d_mm)) <= 0.05:
                return _nom_k
        for _gname, _maj in _G_MAJOR_DIAMETER_MM.items():
            if abs(_maj - float(d_mm)) <= 0.05:
                return _gname
        return f"M{_fmt_g(d_mm)}"
    return None



def _thread_nominal_mm(entry: dict[str, Any]) -> float | None:
    """Nominal (M) / major (G) diameter of a model cosmetic thread, from
    its designation — the stored Diameter is the MINOR diameter on a
    boss (« pièce test 2-4 » retour Windows: M6x1.0 stocké Ø4.891,
    face Ø6.0 ; sur un trou, c'est le nominal qui est stocké)."""
    desig = _thread_designation_from_entry(entry, None)
    if desig:
        _maj = _G_MAJOR_DIAMETER_MM.get(desig)
        if _maj is not None:
            return _maj
        _nom = _norm_thread_nominal(desig)
        if _nom:
            try:
                return float(_nom[1:])
            except ValueError:
                pass
    _d = (entry or {}).get("diameter_mm")
    return float(_d) if isinstance(_d, (int, float)) else None

def _notes_textes118(notes: Any) -> list[str]:
    """§118 : textes des notes du plan (extraites par le probe)."""
    return [str(_n.get("text") or "") for _n in (notes or []) if isinstance(_n, dict)]


def _note_thread_profs118(notes_texts: list[str]) -> dict[str, list[float]]:
    """§118 : nominal -> profondeurs lues dans les notes d'appel
    (« M4x0.7, prof. 8 » posé par Alice §§112-113 en repli du Ø nu).
    Terrain journal-8 (extraction-16) : la note EST sur le plan mais
    l'analyseur ne lisait que les cotes — conflit « M4 manquant »
    alors que l'appel est écrit, simplement mal placé (pose §118)."""
    _out118: dict[str, list[float]] = {}
    for _t118 in notes_texts or []:
        # §315 : classe de tolérance tolérée entre désignation et
        # profondeur (« M6-6H ↧12 », terrain run-312 3533) + ↓.
        for _m118 in re.finditer(
            r"(?<![A-Z0-9])M\s*(\d+(?:[.,]\d+)?)(?:\s*[x×]\s*\d+(?:[.,]\d+)?)?(?:\s*-\s*[0-9][A-Z0-9]*)?\s*,?\s*(?:prof\.?|↧|↓|depth)\s*(\d+(?:[.,]\d+)?)",
            str(_t118), re.IGNORECASE,
        ):
            _nom118 = _norm_thread_nominal("M" + _m118.group(1))
            if _nom118:
                try:
                    _out118.setdefault(_nom118, []).append(float(_m118.group(2).replace(",", ".")))
                except ValueError:
                    pass
    return _out118


def _note_longueurs118(desig: str | None, notes_texts: list[str]) -> list[float]:
    """§118 : longueurs lues dans les notes « Longueur filetage
    M6x1.0 3 » (repli §112 quand SW refuse la cote linéaire)."""
    if not desig:
        return []
    _desig_u118 = re.sub(r"\s+", "", desig).upper().replace("×", "X")
    _out118 = []
    for _t118 in notes_texts or []:
        _tu118 = re.sub(r"\s+", "", str(_t118)).upper().replace("×", "X")
        _m118 = re.search(  # pas optionnel : modèle « M6 », note « M6x1.0 3 »
            rf"LONGUEURFILETAGE{re.escape(_desig_u118)}(?:X[0-9]+(?:[.,][0-9]+)?)?([0-9]+(?:[.,][0-9]+)?)", _tu118)
        if _m118:
            try:
                _out118.append(float(_m118.group(1).replace(",", ".")))
            except ValueError:
                pass
    return _out118


def _plan_has_thread_cote(desig: str | None, nominal_mm: Any, dims: list[dict[str, Any]], notes_texts: list[str] | None = None) -> bool:
    """True when the plan already carries a thread dimension: cosmetic-
    thread cote at major/nominal value, or designation written in a
    callout text. (« pièce test 2-4 » lot probe: filetage M6 du modèle.)"""
    if not desig:
        return False
    _maj = _G_MAJOR_DIAMETER_MM.get(desig)
    _target = _maj if _maj is not None else nominal_mm
    _desig_u = re.sub(r"\s+", "", desig).upper()
    for _d in dims:
        _parts = _d.get("display_text_parts") or {}
        _joined = (
            " ".join(str(_v) for _v in _parts.values() if _v)
            if isinstance(_parts, dict)
            else ""
        )
        if _desig_u and re.search(
            rf"(?<![A-Z0-9]){re.escape(_desig_u)}(?![0-9])",
            re.sub(r"\s+", "", _joined).upper(),
        ):
            return True
        if "HW-THREADDESC" in re.sub(r"\s+", "", _joined).upper():
            # Appel HoleWizard natif (§58) : la designation est portee
            # par la feature du modele, le texte extrait garde les
            # jetons <hw-threaddesc> / <HOLE-DEPTH> / <hw-threaddepth>.
            return True
        if _is_cosmetic_thread_dim(_d) and isinstance(_target, (int, float)):
            _v = _dim_value_mm(_d)
            if _v is not None and abs(float(_v) - float(_target)) <= TOL_MM:
                return True
    if notes_texts:  # §118 : l'appel peut vivre en note (repli §112)
        for _t118 in notes_texts:
            _tu118 = re.sub(r"\s+", "", str(_t118)).upper()
            if _desig_u and re.search(
                rf"(?<![A-Z0-9]){re.escape(_desig_u)}(?![0-9])", _tu118
            ):
                return True
    return False


def _feat_label(
    d_mm: Any,
    fname: str,
    src_t: str,
    is_hole: bool,
    thread_lbl: dict[str, str],
) -> str:
    """French feature label for the X/Y/Z reporting style:
    « taraudage M8x1.00 », « perçage Ø5 », « usinage de la forme "…" »."""
    fn = (fname or "").strip()
    if fn and re.search(r"taraud|\btap", fn, re.IGNORECASE):
        m = re.search(r"M\d+(?:[.,]\d+)?", fn)
        if m:
            nom = _norm_thread_nominal(m.group(0))
            if nom:
                return f"le taraudage {thread_lbl.get(nom, nom)}"
        g = _g_thread_designation(fn)
        if g:
            return f"le taraudage {g}"
        # A tapped hole must never be named after its pre-drill (Ø):
        # « le taraudage » beats a wrong « le perçage Ø8.8 ».
        return "le taraudage"
    if d_mm is not None and (is_hole or src_t == "HoleWzd"):
        return f"le perçage Ø{_fmt_g(d_mm)}"
    if fn and re.search(r"perçage|perfor", fn, re.IGNORECASE):
        mo = re.search(r"Ø\s*(\d+(?:[.,]\d+)?)", fn)
        if mo:
            return f"le perçage Ø{_fmt_g(mo.group(1).replace(',', '.'))}"
        return "le perçage"
    if fn and fn.lower() != "usinage":
        return f"l'usinage de la forme \"{fn}\""
    if d_mm is not None:
        return f"le perçage Ø{_fmt_g(d_mm)}"
    return "l'usinage"


def _depth_axis_index(group: list[dict[str, Any]]) -> int:
    """Model axis (0=X, 1=Y, 2=Z) of the feature; default Z (vertical)."""
    for c in group or []:
        ax = c.get("axis")
        if isinstance(ax, (list, tuple)) and len(ax) == 3:
            try:
                return max(range(3), key=lambda k: abs(float(ax[k])))
            except (TypeError, ValueError):
                continue
    return 2


def _pos_axis_labels(depth_ax: int, missing_axes: list[int]) -> list[str]:
    """Local frame (user ruling): depth axis -> always 'Z'; the two
    position axes -> 'X','Y' in model-axis order, whatever the orientation."""
    pos = [a for a in (0, 1, 2) if a != depth_ax]
    names = {a: ("X" if i == 0 else "Y") for i, a in enumerate(pos)}
    return [names[a] for a in sorted(missing_axes, key=lambda a: names[a])]


def _vec_dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vec_cross_norm(a: list[float], b: list[float]) -> float:
    cx = a[1] * b[2] - a[2] * b[1]
    cy = a[2] * b[0] - a[0] * b[2]
    cz = a[0] * b[1] - a[1] * b[0]
    return math.sqrt(cx * cx + cy * cy + cz * cz)


def _axes_coaxial(c1: dict[str, Any], c2: dict[str, Any], angle_tol: float = 1e-3, dist_tol_mm: float = 0.05) -> bool:
    a1 = c1["axis"]
    a2 = c2["axis"]
    if _vec_cross_norm(a1, a2) > angle_tol:
        return False
    p1 = c1["origin_mm"]
    p2 = c2["origin_mm"]
    diff = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]]
    return _vec_cross_norm(diff, a1) <= dist_tol_mm


def _cluster_coaxial_cylinders(cylinders: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    for c in cylinders:
        placed = False
        for g in groups:
            if _axes_coaxial(g[0], c):
                g.append(c)
                placed = True
                break
        if not placed:
            groups.append([c])
    return groups


def _cluster_coplanar_planes(planes: list[dict[str, Any]], normal_tol: float = 1e-3, offset_tol_mm: float = 0.05) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    for p in planes:
        n = p["normal"]
        d = p["signed_offset_mm"]
        placed = False
        for g in groups:
            gn = g[0]["normal"]
            gd = g[0]["signed_offset_mm"]
            dot = _vec_dot(n, gn)
            if abs(abs(dot) - 1.0) <= normal_tol:
                signed_d = d if dot > 0 else -d
                if abs(signed_d - gd) <= offset_tol_mm:
                    g.append(p)
                    placed = True
                    break
        if not placed:
            groups.append([p])
    return groups


def _value_present(target_mm: float, values_mm: list[float], tol_mm: float = TOL_MM) -> bool:
    return any(abs(v - target_mm) <= tol_mm for v in values_mm)


def _find_topological_chain(
    target_mm: float,
    dims: list[dict[str, Any]],
    tol_mm: float = TOL_MM,
    max_hops: int = 4,
) -> tuple[str, list[tuple[str, float]]] | None:
    """Find a connected topological chain of >=2 linear dimensions in the same view
    whose shared ``reference_fingerprint_sha256`` nodes sum to ``target_mm``.

    Unlike a naive numeric sum, two unrelated dimensions (e.g. two independent grooves)
    do NOT share an entity fingerprint node and therefore never produce a false pass.
    """
    by_view: dict[str, dict[str, list[tuple[str, float, str]]]] = {}
    for d in dims:
        v = _dim_value_mm(d)
        if v is None or v <= 0 or v >= target_mm + tol_mm:
            continue
        if d.get("diametric"):
            continue
        ae = d.get("attached_entities") or []
        if len(ae) != 2:
            continue
        fp0 = ae[0].get("reference_fingerprint_sha256")
        fp1 = ae[1].get("reference_fingerprint_sha256")
        if not fp0 or not fp1 or fp0 == fp1:
            continue
        view_key = f"{d.get('sheet') or ''}/{d.get('view') or ''}"
        aid = str(d.get("annotation_id") or d.get("annotation_name") or "?")
        adj = by_view.setdefault(view_key, {})
        adj.setdefault(fp0, []).append((fp1, v, aid))
        adj.setdefault(fp1, []).append((fp0, v, aid))

    for view_key, adj in by_view.items():
        # DFS over simple paths of length 2..max_hops
        for start_node in adj:
            stack: list[tuple[str, float, set[str], list[tuple[str, float]]]] = [
                (start_node, 0.0, {start_node}, [])
            ]
            while stack:
                node, total, visited, path = stack.pop()
                if len(path) >= 2 and abs(total - target_mm) <= tol_mm:
                    return (view_key, path)
                if len(path) >= max_hops or total >= target_mm + tol_mm:
                    continue
                for nxt, val, aid in adj.get(node, []):
                    if nxt in visited:
                        continue
                    nxt_total = total + val
                    if nxt_total <= target_mm + tol_mm:
                        stack.append((nxt, nxt_total, visited | {nxt}, path + [(aid, val)]))
    return None


def _local_axis_labels(size_xyz: list[Any]) -> dict[int, str]:
    """One single rule (user ruling): rank the bbox extents — largest =
    'X', middle = 'Y', smallest = 'Z' — so every chain message uses the
    same local frame whatever the model orientation."""
    try:
        sizes = [float(s) for s in size_xyz[:3]]
    except (TypeError, ValueError):
        return {}
    if len(sizes) != 3:
        return {}
    order = sorted(range(3), key=lambda i: (-sizes[i], i))
    return {order[0]: "X", order[1]: "Y", order[2]: "Z"}


def _chain_axis_label(values: list[float], size_xyz: list[Any]) -> str | None:
    """Local label of the chain: the bbox extent a chain value matches.
    Largest value first — the loop's total identifies the direction, a
    smaller coincidental value must not steal the label."""
    labels = _local_axis_labels(size_xyz)
    for v in sorted(values, reverse=True):
        for i, s in enumerate(size_xyz[:3]):
            try:
                if abs(float(s) - float(v)) <= TOL_MM:
                    return labels.get(i)
            except (TypeError, ValueError):
                continue
    return None


def _surcote_message(axis: str | None, values: list[float]) -> str:
    vals = ";".join(_fmt_g(v) for v in values)
    head = (
        f"La pièce est surcotée sur {axis}, cotes en trop"
        if axis
        else "La pièce est surcotée, cotes en trop"
    )
    return f"{head} : {vals}."


def _dim_geom_segment(d: dict[str, Any]) -> tuple[int, float, float] | None:
    """(axis, start, end) of a dimension from its attached model-edge
    endpoints (extractor start_mm/end_mm, model space, mm).

    One attached edge = the edge the cote measures (span parallel to the
    cote); two = the reference edges the cote spans between (axis = the
    direction joining their midpoints). Returns None without endpoint
    geometry (older extractions — callers fall back to fingerprints).
    """
    ae = d.get("attached_entities") or []
    if not ae or len(ae) > 2:
        return None
    edges: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for e in ae:
        s = e.get("start_mm")
        t = e.get("end_mm")
        # EVERY attached entity must carry endpoints: with only one of two
        # references located, the measured span/axis cannot be established
        # (e.g. a centerline sketch segment still missing its points).
        if not (isinstance(s, (list, tuple)) and isinstance(t, (list, tuple))):
            return None
        if len(s) != 3 or len(t) != 3:
            return None
        try:
            edges.append(
                (
                    (float(s[0]), float(s[1]), float(s[2])),
                    (float(t[0]), float(t[1]), float(t[2])),
                )
            )
        except (TypeError, ValueError):
            return None
    if not edges:
        return None
    if len(edges) == 1:
        a, b = edges[0]
        axis = max(range(3), key=lambda k: abs(b[k] - a[k]))
        lo, hi = sorted((a[axis], b[axis]))
        return axis, lo, hi
    m1 = tuple(sum(p[k] for p in edges[0]) / 2.0 for k in range(3))
    m2 = tuple(sum(p[k] for p in edges[1]) / 2.0 for k in range(3))
    axis = max(range(3), key=lambda k: abs(m2[k] - m1[k]))
    coords = [p[axis] for ed in edges for p in ed]
    return axis, min(coords), max(coords)


def _dim_geom_segment_checked(
    d: dict[str, Any], tol_mm: float = TOL_MM
) -> tuple[int, float, float] | None:
    """Geometry segment kept only when its span equals the cote value —
    a lone reference edge perpendicular to the cote never does, so it
    cannot pin the cote to the wrong axis."""
    seg = _dim_geom_segment(d)
    if seg is None:
        return None
    v = _dim_value_mm(d)
    if v is None or abs((seg[2] - seg[1]) - float(v)) > tol_mm:
        return None
    return seg


def _check_overdimensioning_chains(
    dims: list[dict[str, Any]],
    size_xyz: list[Any] | None = None,
    tol_mm: float = TOL_MM,
    max_hops: int = 5,
) -> list[dict[str, Any]]:
    """Detect closed topological chains of non-reference linear dimensions.

    User ruling: « une chaîne de cotes part d'un point et revient à ce
    même point » — chain members MUST share a physical point, never a
    value. Two point-based topologies:

    - endpoint geometry (extractor start_mm/end_mm): shared coordinates
      on the measurement axis, scoped per view (the plan's own chains);
    - endpoint fingerprints for older extractions without geometry.
    """
    findings: list[dict[str, Any]] = []
    all_edges: list[tuple[str, str, float, str, dict[str, Any]]] = []
    geom_segs: list[tuple[str, int, float, float, float, str]] = []
    hybrid_edges: list[tuple[tuple, tuple, float, str]] = []
    for d in dims:
        parts = d.get("display_text_parts") or {}
        prefix = str(parts.get("prefix") or "")
        suffix = str(parts.get("suffix") or "")
        disp_text = str(d.get("display_text") or "").strip()
        is_paren = (
            bool(d.get("is_parenthesized") or d.get("parenthesized") or d.get("show_parenthesis"))
            or ("(" in prefix and ")" in suffix)
            or (disp_text.startswith("(") and disp_text.endswith(")"))
        )
        if d.get("diametric") or d.get("is_reference_dimension") or is_paren:
            continue
        v = _dim_value_mm(d)
        if v is None or v <= 0:
            continue
        aid = str(d.get("annotation_id") or d.get("annotation_name") or "?")
        view_key = f"{d.get('sheet') or ''}/{d.get('view') or ''}"
        ae = d.get("attached_entities") or []
        if len(ae) == 2:
            fp0 = ae[0].get("reference_fingerprint_sha256")
            fp1 = ae[1].get("reference_fingerprint_sha256")
            if fp0 and fp1 and fp0 != fp1:
                all_edges.append((fp0, fp1, v, aid, d))
        gseg = _dim_geom_segment(d)
        if gseg is not None:
            g_axis, g_s, g_e = gseg
            # The edge span must equal the cote value: a lone REFERENCE
            # edge (perpendicular to the cote) never equals it → rejected.
            if abs((g_e - g_s) - v) <= tol_mm:
                geom_segs.append((view_key, g_axis, g_s, g_e, v, aid))
        # Hybrid partial edge: exactly one located entity + one unlocated
        # entity carrying a fingerprint (e.g. a centerline sketch segment
        # whose endpoints the extractor does not report).
        if len(ae) == 2:
            _loc_pts = []
            _unloc_fp = None
            _partial_ok = True
            for _e in ae:
                _ss = _e.get("start_mm")
                _tt = _e.get("end_mm")
                if (
                    isinstance(_ss, (list, tuple)) and isinstance(_tt, (list, tuple))
                    and len(_ss) == 3 and len(_tt) == 3
                ):
                    try:
                        _loc_pts.append((
                            float(_ss[0]), float(_ss[1]), float(_ss[2]),
                            float(_tt[0]), float(_tt[1]), float(_tt[2]),
                        ))
                    except (TypeError, ValueError):
                        _partial_ok = False
                        break
                else:
                    _fp_u = _e.get("reference_fingerprint_sha256")
                    if not _fp_u or _unloc_fp is not None:
                        _partial_ok = False
                        break
                    _unloc_fp = str(_fp_u)
            if _partial_ok and len(_loc_pts) == 1 and _unloc_fp:
                _p = _loc_pts[0]
                for _k in range(3):
                    if abs(_p[_k] - _p[_k + 3]) <= 0.001:
                        hybrid_edges.append((
                            ("c", _k, round(_p[_k], 3)),
                            ("e", view_key, _unloc_fp),
                            v, aid,
                        ))

    seen_loops: set[frozenset[str]] = set()
    seen_loop_sigs: set[frozenset] = set()
    edges = all_edges
    if len(edges) >= 3:
        adj: dict[str, list[tuple[str, float, str]]] = {}
        for fp0, fp1, v, aid, _ in edges:
            adj.setdefault(fp0, []).append((fp1, v, aid))
            adj.setdefault(fp1, []).append((fp0, v, aid))
        for fp0, fp1, target_v, target_aid, _ in edges:
            # Strict closed topological loop only: chain MUST share both endpoints (fp0, fp1)
            # with the target dimension. Never match unrelated chains summing numerically
            # (prevents X+Y axis mixing false positives across multi-feature drawings).
            matched_loop = None
            stack: list[tuple[str, float, set[str], list[tuple[str, float]]]] = [
                (fp0, 0.0, {fp0}, [])
            ]
            while stack:
                node, total, visited, path = stack.pop()
                if node == fp1 and len(path) >= 2 and abs(total - target_v) <= tol_mm:
                    matched_loop = path
                    break
                if len(path) >= max_hops or total >= target_v + tol_mm:
                    continue
                for nxt, val, aid in adj.get(node, []):
                    if aid == target_aid or nxt in visited:
                        continue
                    nxt_total = total + val
                    if nxt_total <= target_v + tol_mm:
                        stack.append((nxt, nxt_total, visited | {nxt}, path + [(aid, val)]))
            if matched_loop is not None:
                loop_ids = frozenset([target_aid] + [p[0] for p in matched_loop])
                if loop_ids not in seen_loops:
                    seen_loops.add(loop_ids)
                    loop_vals = [target_v] + [p[1] for p in matched_loop]
                    _ax = _chain_axis_label(loop_vals, size_xyz or [])
                    findings.append({
                        "severity": "error",
                        "rule": "OVERDIMENSIONED_CHAIN",
                        "message": _surcote_message(_ax, loop_vals),
                    })

    # Geometry path — shared endpoint coordinates, scoped per view (a
    # chain lives on ONE view of the plan; a same overall cote repeated
    # in another view is DUPLICATE_DIM_ACROSS_VIEWS' business).
    local_labels = _local_axis_labels(size_xyz or [])
    by_view_axis: dict[tuple[str, int], list[tuple[str, int, float, float, float, str]]] = {}
    for g in geom_segs:
        by_view_axis.setdefault((g[0], g[1]), []).append(g)
    for (view_key, g_axis), segs in by_view_axis.items():
        if len(segs) < 2:
            continue

        def _nk(x: float) -> int:
            return round(x, 3)

        adj: dict[int, list[tuple[int, float, str]]] = {}
        for _, _, s, e, v, aid in segs:
            adj.setdefault(_nk(s), []).append((_nk(e), v, aid))
            adj.setdefault(_nk(e), []).append((_nk(s), v, aid))
        for _, _, s, e, target_v, target_aid in segs:
            src, dst = _nk(s), _nk(e)
            stack: list[tuple[int, float, set[int], list[tuple[str, float]]]] = [
                (src, 0.0, {src}, [])
            ]
            matched_path: list[tuple[str, float]] | None = None
            while stack:
                node, total, visited, path = stack.pop()
                if (
                    node == dst
                    and len(path) >= 2
                    and abs(total - target_v) <= tol_mm
                ):
                    matched_path = path
                    break
                if len(path) >= max_hops or total >= target_v + tol_mm:
                    continue
                for nxt, val, aid in adj.get(node, []):
                    if aid == target_aid or nxt in visited:
                        continue
                    nxt_total = total + val
                    if nxt_total <= target_v + tol_mm:
                        stack.append(
                            (nxt, nxt_total, visited | {nxt}, path + [(aid, val)])
                        )
            if matched_path is not None:
                loop_ids = frozenset([target_aid] + [p[0] for p in matched_path])
                _sig = frozenset(("c", g_axis, _n) for _n in visited)
                if loop_ids not in seen_loops and _sig not in seen_loop_sigs:
                    seen_loops.add(loop_ids)
                    seen_loop_sigs.add(_sig)
                    loop_vals = [target_v] + [p[1] for p in matched_path]
                    _ax = local_labels.get(g_axis)
                    findings.append({
                        "severity": "error",
                        "rule": "OVERDIMENSIONED_CHAIN",
                        "message": _surcote_message(_ax, loop_vals),
                    })

    # Hybrid path — one located end + one unlocated end sharing an entity
    # fingerprint in the same view (« pièce test » UPE140 : la cote 30 part
    # du bord d'extrémité localisé, l'autre référence est le segment d'axe
    # du trou sans extrémités ; la cote 180 repart du même segment vers
    # l'autre bord ; la cote d'ensemble 210, elle, est localisée). The
    # unlocated node is shared ONLY via the same entity fingerprint in the
    # same view; the located node is the located entity's constant
    # coordinate in MODEL space (shared across views — a chain split
    # over several views still closes). Never joined by value alone.
    hybrid_all: list[tuple[tuple, tuple, float, str]] = list(hybrid_edges)
    for _vk, _gax, _gs, _ge, _gv, _aid in geom_segs:
        hybrid_all.append((
            ("c", _gax, round(_gs, 3)),
            ("c", _gax, round(_ge, 3)),
            _gv, _aid,
        ))
    if len(hybrid_all) >= 3:
        hadj: dict[tuple, list[tuple[tuple, float, str]]] = {}
        for _na, _nb, _v, _aid in hybrid_all:
            hadj.setdefault(_na, []).append((_nb, _v, _aid))
            hadj.setdefault(_nb, []).append((_na, _v, _aid))
        for _na, _nb, _tv, _taid in hybrid_all:
            _stack: list[tuple[tuple, float, set, list]] = [(_na, 0.0, {_na}, [])]
            _matched: list[tuple[str, float]] | None = None
            while _stack:
                _node, _tot, _vis, _path = _stack.pop()
                if _node == _nb and len(_path) >= 2 and abs(_tot - _tv) <= tol_mm:
                    _matched = _path
                    break
                if len(_path) >= max_hops or _tot >= _tv + tol_mm:
                    continue
                for _nxt, _val, _aid2 in hadj.get(_node, []):
                    if _aid2 == _taid or _nxt in _vis:
                        continue
                    _nt = _tot + _val
                    if _nt <= _tv + tol_mm:
                        _stack.append((_nxt, _nt, _vis | {_nxt}, _path + [(_aid2, _val)]))
            if _matched is not None:
                _lids = frozenset([_taid] + [p[0] for p in _matched])
                _sig2 = frozenset(_vis)
                if _lids not in seen_loops and _sig2 not in seen_loop_sigs:
                    seen_loops.add(_lids)
                    seen_loop_sigs.add(_sig2)
                    _lvals = [_tv] + [p[1] for p in _matched]
                    _ax2 = None
                    if (
                        _na[0] == "c" and _nb[0] == "c"
                        and _na[1] == _nb[1]
                    ):
                        _ax2 = local_labels.get(_na[1])
                    if _ax2 is None:
                        _ax2 = _chain_axis_label(_lvals, size_xyz or [])
                    findings.append({
                        "severity": "error",
                        "rule": "OVERDIMENSIONED_CHAIN",
                        "message": _surcote_message(_ax2, _lvals),
                    })
    return findings


def _interval_closure(assigned: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """Derivable interval sums from assigned runs (i..j over gap indices).

    Rules: contiguous sums, and differences sharing a start or an end
    (S(i,j) - S(i,k) = S(k+1,j) ...). Closure is monotone to a fixpoint.
    """
    known = set(assigned)
    changed = True
    while changed:
        changed = False
        for (i, j) in list(known):
            for (k, l) in list(known):
                if j + 1 == k and (i, l) not in known:
                    known.add((i, l))
                    changed = True
                if l + 1 == i and (k, j) not in known:
                    known.add((k, j))
                    changed = True
                if i == k:
                    if j < l and (j + 1, l) not in known:
                        known.add((j + 1, l))
                        changed = True
                    if l < j and (l + 1, j) not in known:
                        known.add((l + 1, j))
                        changed = True
                if j == l:
                    if i < k and (i, k - 1) not in known:
                        known.add((i, k - 1))
                        changed = True
                    if k < i and (k, i - 1) not in known:
                        known.add((k, i - 1))
                        changed = True
    return known


def _chain_coverage(
    cand_runs: list[list[tuple[int, int]]],
    n: int,
    max_states: int = 120000,
) -> tuple[bool | None, set[tuple[int, int]], bool]:
    """Best gap coverage over assignments (each candidate: one of its runs,
    or skipped). Returns (full_covered, covered_singles, overflow).
    full_covered is None when the search overflows — callers must treat
    unknown as 'no finding' (never guess)."""
    best: set[tuple[int, int]] = set()
    overflow = False
    states = 0

    def rec(idx: int, assigned: frozenset[tuple[int, int]]) -> None:
        nonlocal best, overflow, states
        if overflow:
            return
        states += 1
        if states > max_states:
            overflow = True
            return
        if idx >= len(cand_runs):
            got = {(i, i) for i in range(n)} & _interval_closure(set(assigned))
            if len(got) >= len(best):
                best = got
            return
        for run in cand_runs[idx]:
            rec(idx + 1, assigned | {run})
            if overflow:
                return
        rec(idx + 1, assigned)

    rec(0, frozenset())
    full_set = {(i, i) for i in range(n)}
    if overflow:
        return None, set(), True
    return full_set <= best, best, False


def _check_segment_chaining(
    model_geom: dict[str, Any],
    dims: list[dict[str, Any]],
    under_out: dict[int, set[float]] | None = None,
    tol_mm: float = TOL_MM,
) -> list[dict[str, Any]]:
    """User ruling — sous-coté on the chain of cotes (all views pooled):

    - sous-coté : the direct hors-tout cote exists but at least one segment
      of the feature chain is not determinable (the '20 seul' case).

    Topological gate (« une chaîne part d'un point et revient à ce même
    point »): only cotes sharing an endpoint (fingerprint) with the direct
    hors-tout cote may join the chain — cotes of other directions/axes
    never mix in, whatever their value. Surcoté is handled by the closed
    topological loop rule (_check_overdimensioning_chains).

    Segments = model feature spans along each bbox axis (faces PARALLEL to
    the axis; holes excluded — their depth belongs to the depth rule).
    Reference (parenthesised) cotes never count.
    """
    findings: list[dict[str, Any]] = []
    bbox = model_geom.get("bounding_box") or {}
    bmin = bbox.get("min_mm") or []
    bmax = bbox.get("max_mm") or []
    if len(bmin) != 3 or len(bmax) != 3:
        return findings
    try:
        sizes_xyz = [float(bmax[i]) - float(bmin[i]) for i in range(3)]
    except (TypeError, ValueError):
        return findings
    local_labels = _local_axis_labels(sizes_xyz)

    # Real (non-reference) linear cote instances with their endpoints,
    # pooled across all views.
    cote_reals: list[tuple[float, str | None, str | None]] = []
    for d in dims:
        parts = d.get("display_text_parts") or {}
        prefix = str(parts.get("prefix") or "")
        suffix = str(parts.get("suffix") or "")
        disp_text = str(d.get("display_text") or "").strip()
        is_paren = (
            bool(
                d.get("is_parenthesized")
                or d.get("parenthesized")
                or d.get("show_parenthesis")
            )
            or (prefix.startswith("(") and suffix.endswith(")"))
            or (disp_text.startswith("(") and disp_text.endswith(")"))
        )
        if d.get("diametric") or d.get("is_reference_dimension") or is_paren:
            continue
        ref_ev = d.get("reference_dimension_evidence") or {}
        if isinstance(ref_ev, dict) and ref_ev.get("is_reference") is True:
            continue
        v = _dim_value_mm(d)
        if v is not None and v > 0:
            ae = d.get("attached_entities") or []
            f0 = (
                ae[0].get("reference_fingerprint_sha256")
                if len(ae) == 2
                else None
            )
            f1 = (
                ae[1].get("reference_fingerprint_sha256")
                if len(ae) == 2
                else None
            )
            cote_reals.append((round(float(v), 3), f0, f1))
    if not cote_reals:
        return findings

    for axis in (0, 1, 2):
        try:
            b0 = float(bmin[axis])
            size = float(bmax[axis]) - b0
        except (TypeError, ValueError):
            continue
        if size <= tol_mm:
            continue
        # Topological gate (user ruling): only cotes sharing a POINT with
        # the direct hors-tout cote join this axis's chain — cotes from
        # other directions/axes never mix in, whatever their value.
        totals = [
            (v, f0, f1) for v, f0, f1 in cote_reals
            if abs(v - size) <= tol_mm
        ]
        if not totals:
            continue  # no direct total: the bbox rules own this axis
        total_ends: set[str] = set()
        fps_ok = False
        for _, f0, f1 in totals:
            if f0 and f1 and f0 != f1:
                fps_ok = True
                total_ends.add(f0)
                total_ends.add(f1)
        if fps_ok:
            sharing = [
                v for v, f0, f1 in cote_reals
                if (f0 and f0 in total_ends) or (f1 and f1 in total_ends)
            ]
            if len(sharing) <= len(totals):
                # No other cote touches the total's points. Either the
                # plan really has only the total (case '20 seul'), or the
                # segments live in another view whose fingerprints do not
                # link here (4121) — with other cotes present the truth is
                # unknown: never guess, no finding.
                if len(cote_reals) > len(totals):
                    continue
                chain_vals = [v for v, _, _ in totals]
            else:
                chain_vals = sharing
        else:
            # Endpoints unusable: with any other cote present the sharing
            # cannot be verified — never guess (no finding).
            if len(cote_reals) > len(totals):
                continue
            chain_vals = [v for v, _, _ in totals]
        # Interior landmarks = SHOULDERS: a boundary where one qualifying
        # face span ENDS and another BEGINS (turned/stepped features).
        # origin_mm is the face-box START along the axis, not its centre:
        # try both [o, o+f] and [o-f, o], keep the overlap with the bbox
        # (ties = ambiguous orientation -> face skipped).
        starts: dict[float, int] = {}
        ends: dict[float, int] = {}

        def _bump(table: dict[float, int], m: float) -> None:
            key = round(m, 3)
            for k in table:
                if abs(k - key) <= max(tol_mm, 0.01):
                    table[k] += 1
                    return
            table[key] = 1

        for c in model_geom.get("cylindrical_faces") or []:
            ax = c.get("axis") or []
            if len(ax) != 3:
                continue
            try:
                if abs(float(ax[axis])) <= 0.9:
                    continue
            except (TypeError, ValueError):
                continue
            src_t = str(c.get("source_feature_type") or "")
            if "Fillet" in src_t or "Round" in src_t or src_t == "HoleWzd":
                continue
            fname = str(c.get("source_feature_name") or "")
            if re.search(
                r"taraud|\btap|perçage|perfor", fname, re.IGNORECASE
            ):
                continue
            fbox = c.get("face_box_size_mm") or []
            org = c.get("origin_mm") or []
            if len(fbox) != 3 or len(org) != 3:
                continue
            try:
                o = float(org[axis])
                f = float(fbox[axis])
            except (TypeError, ValueError):
                continue
            if f <= tol_mm:
                continue
            b1 = b0 + size

            def _ovl(sp: tuple[float, float]) -> float:
                return max(
                    0.0, min(sp[1], b1) - max(sp[0], b0)
                )

            # Orientation from the axis vector sign (the face extends
            # along its own axis); fall back to the other side when the
            # sign does not overlap the bbox (arbitrary axis directions).
            span = (o, o + f) if float(ax[axis]) >= 0 else (o - f, o)
            if _ovl(span) <= tol_mm:
                span = (o - f, o) if span[0] == o else (o, o + f)
                if _ovl(span) <= tol_mm:
                    continue
            lo = max(span[0], b0)
            hi = min(span[1], b1)
            if tol_mm < (lo - b0) < size - tol_mm:
                _bump(starts, lo)
            if tol_mm < (hi - b0) < size - tol_mm:
                _bump(ends, hi)
        interior = sorted(
            m
            for m in set(starts) | set(ends)
            if starts.get(m, 0) >= 1 and ends.get(m, 0) >= 1
        )
        merged: list[float] = []
        for m in interior:
            if not merged or m - merged[-1] > max(tol_mm, 0.01):
                merged.append(m)
        interior = merged
        if not interior:
            continue
        pts = [b0] + interior + [float(bmax[axis])]
        gaps = [round(pts[i + 1] - pts[i], 3) for i in range(len(pts) - 1)]
        if len(gaps) < 2 or any(g <= tol_mm for g in gaps):
            continue
        n = len(gaps)

        def run_sum(i: int, j: int) -> float:
            return sum(gaps[i : j + 1])

        # Each chain cote instance -> the gap-runs it could measure.
        cand_pairs: list[tuple[float, list[tuple[int, int]]]] = []
        has_total = False
        for v in chain_vals:
            if v > size + tol_mm:
                continue
            rr = [
                (i, j)
                for i in range(n)
                for j in range(i, n)
                if abs(run_sum(i, j) - v) <= tol_mm
            ]
            if not rr:
                continue
            cand_pairs.append((v, rr))
            if any(i == 0 and j == n - 1 for i, j in rr):
                has_total = True
        if not cand_pairs:
            continue
        cand_runs = [rr for _, rr in cand_pairs]
        full, best, overflow = _chain_coverage(cand_runs, n)
        if not full and has_total and not overflow:
            # Never claim « non coté » if ANY real cote of the plan (even
            # in another view, even not sharing the total's points) could
            # measure these segments: foreign values may only silence the
            # finding, never assert one (4121: section cotes exist).
            all_runs: list[list[tuple[int, int]]] = []
            for v, _, _ in cote_reals:
                if v > size + tol_mm:
                    continue
                rr_all = [
                    (i, j)
                    for i in range(n)
                    for j in range(i, n)
                    if abs(run_sum(i, j) - v) <= tol_mm
                ]
                if rr_all:
                    all_runs.append(rr_all)
            all_full, _, _ = _chain_coverage(all_runs, n) if all_runs else (
                False,
                set(),
                False,
            )
            if all_full:
                continue
            # SOUS-COTÉ: total coted, but some segment is not determinable.
            unknown = [
                gaps[i] for i in range(n) if (i, i) not in best
            ]
            if unknown:
                if under_out is not None:
                    under_out.setdefault(axis, set()).update(unknown)
                ax_lbl = local_labels.get(axis)
                if ax_lbl is None:
                    continue
                if len(unknown) == 1:
                    msg = (
                        f"La pièce est sous-cotée sur {ax_lbl} : "
                        f"le segment de {_fmt_g(unknown[0])} mm "
                        f"n'est pas coté."
                    )
                else:
                    msg = (
                        f"La pièce est sous-cotée sur {ax_lbl} : "
                        "segments non cotés : "
                        + ";".join(_fmt_g(g) for g in unknown)
                        + "."
                    )
                findings.append({
                    "severity": "error",
                    "rule": "SEGMENT_CHAIN_UNDERCOTED",
                    "message": msg,
                })
    return findings


def _find_sum_pair(target_mm: float, values_mm: list[float], tol_mm: float = TOL_MM) -> tuple[float, float] | None:
    """Return (a, b) if target_mm equals a + b for two dimensions already on the drawing."""
    n = len(values_mm)
    for i in range(n):
        a = values_mm[i]
        if a <= 0 or a >= target_mm:
            continue
        for j in range(i + 1, n):
            b = values_mm[j]
            if b <= 0 or b >= target_mm:
                continue
            if abs((a + b) - target_mm) <= tol_mm:
                return (a, b)
    return None


def _extract_texts_from_annotation(ann: dict[str, Any]) -> list[str]:
    """Collect non-empty text strings from an annotation's ``text_reads`` evidence."""
    texts: list[str] = []
    tr = ann.get("text_reads")
    if isinstance(tr, list):
        # §72 : le probe actuel rend text_reads en LISTE d'entrées
        # {'source': ..., 'text': ...} — la forme dictionnaire seule
        # perdait les textes de notes (bulle profilé jamais vue par
        # PROFILE_NAME_MISSING après re-extraction terrain test1).
        for item in tr:
            if isinstance(item, dict):
                for key in ("text", "value", "raw_text"):
                    sv = item.get(key)
                    if isinstance(sv, str) and sv.strip():
                        texts.append(sv.strip())
            elif isinstance(item, str) and item.strip():
                texts.append(item.strip())
        return texts
    if isinstance(tr, dict):
        for v in tr.values():
            if isinstance(v, dict):
                for key in ("text", "value", "raw_text"):
                    s = v.get(key)
                    if isinstance(s, str) and s.strip():
                        texts.append(s.strip())
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        for key in ("text", "value", "raw_text"):
                            s = item.get(key)
                            if isinstance(s, str) and s.strip():
                                texts.append(s.strip())
                    elif isinstance(item, str) and item.strip():
                        texts.append(item.strip())
            elif isinstance(v, str) and v.strip():
                texts.append(v.strip())
    return texts


def _collect_text_strings(obj: Any) -> list[str]:
    """Recursively collect non-empty strings from a text-evidence subtree.

    Used to recover callout texts (e.g. 'M20', '4 x Ø 9') that live in
    evidence structures (``display_text_part_evidence`` /
    ``callout_text_evidence``) while ``display_text_parts`` is empty.
    """
    out: list[str] = []
    if isinstance(obj, str):
        if obj.strip():
            out.append(obj.strip())
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_collect_text_strings(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_collect_text_strings(v))
    return out


def _analyze_gtols_and_datums(data: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Deterministic GD&T check: DatumTag (swAnnotationType_e=2) vs GTol (swAnnotationType_e=5)."""
    declared_datums: set[str] = set()
    gtol_count = 0
    referenced_datums: set[str] = set()
    findings: list[dict[str, Any]] = []

    gdt_ev = data.get("gdt_evidence")
    if isinstance(gdt_ev, dict):
        for dm in gdt_ev.get("datums") or []:
            lbl = str(dm.get("label") or "").strip().upper()
            if lbl:
                declared_datums.add(lbl)
        for gt in gdt_ev.get("gtols") or []:
            gtol_count += 1
            parts = gt.get("parts") or {}
            sym = str(parts.get("frame_symbol_1") or "").strip().upper()
            gt_datums: list[str] = []
            for dk in ("datum_1", "datum_2", "datum_3"):
                dv = str(parts.get(dk) or "").strip().upper()
                for tok in re.findall(r"\b([A-Z]{1,2})\b", dv):
                    if tok not in ("M", "L", "S", "P", "F", "E", "U", "CZ"):
                        referenced_datums.add(tok)
                        gt_datums.append(tok)
            gname = str(gt.get("target_desc") or gt.get("annotation_name") or "?")
            gview = str(gt.get("view") or "?")
            stype = gt.get("target_surface_type")
            sym_labels = {
                "CONC": "concentricité",
                "FLAT": "planéité",
                "CYL": "cylindricité",
                "CIRC": "circularité",
                "RUN": "battement",
                "PERP": "perpendicularité",
                "PARA": "parallélisme",
                "ANGU": "angularité",
                "SYMM": "symétrie",
                "POSI": "localisation",
            }
            sym_label = next((lbl for k, lbl in sym_labels.items() if k in sym), sym)
            # Human-readable position target: a GTol hung on a cosmetic
            # thread dimension (« G1/8 » stored as Ø9.728) must be named
            # as the thread, not as an anonymous « cote 9.73 mm ».
            _pos_sur = f"sur {gname}"
            _is_thread_target = False
            _stype_eff = stype
            _from_cote_dim = False
            _num_m = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*mm", gname)
            _num = None
            if _num_m:
                try:
                    _num = float(_num_m.group(1).replace(",", "."))
                except ValueError:
                    _num = None
                if _num is not None:
                    _cos_vals = [
                        float(_cv)
                        for _cv in (
                            _dim_value_mm(_dd)
                            for _dd in (data.get("dimensions") or [])
                            if _is_cosmetic_thread_dim(_dd)
                        )
                        if _cv is not None
                    ]
                    _majors: list[tuple[float, str]] = []
                    _mg = data.get("model_geometry_evidence") or {}
                    for _c in _mg.get("cylindrical_faces") or []:
                        _fn_p = str(_c.get("source_feature_name") or "")
                        _g_p = _g_thread_designation(_fn_p)
                        if _g_p and _g_p in _G_MAJOR_DIAMETER_MM:
                            _majors.append((_G_MAJOR_DIAMETER_MM[_g_p], _g_p))
                        _mm_p = re.search(r"M\d+(?:[.,]\d+)?", _fn_p)
                        if _mm_p:
                            _nom_p = _norm_thread_nominal(_mm_p.group(0))
                            if _nom_p:
                                try:
                                    _majors.append(
                                        (float(_nom_p[1:]), _nom_p)
                                    )
                                except ValueError:
                                    pass
                    _tol_p = max(TOL_MM, 0.05)
                    for _maj, _lbl_p in _majors:
                        if abs(_num - _maj) <= _tol_p and any(
                            abs(_cv - _num) <= _tol_p for _cv in _cos_vals
                        ):
                            # User ruling: a thread is coted ONLY by its
                            # designation (« G1/8 », « M6 ») — never by the
                            # stored major-diameter value (Ø9.728).
                            _pos_sur = f"sur le taraudage {_lbl_p}"
                            _is_thread_target = True
                            break
                    else:
                        # GTol hung on the drilled circle (Ø8.80) of a tapped
                        # hole: still a THREAD target — user ruling « pour les
                        # taraudages et filetages, on ne s'occupe pas des
                        # diametres de percage ». Name the designation from
                        # the tapped face whose drill diameter matches.
                        _drill_lbl: str | None = None
                        for _c in _mg.get("cylindrical_faces") or []:
                            _fn_d = str(_c.get("source_feature_name") or "")
                            if not re.search(
                                r"taraud|\btap", _fn_d, re.IGNORECASE
                            ):
                                continue
                            _fd = _c.get("diameter_mm")
                            if not isinstance(_fd, (int, float)):
                                continue
                            if abs(_num - float(_fd)) > _tol_p:
                                continue
                            _drill_lbl = _g_thread_designation(_fn_d)
                            if not _drill_lbl:
                                _mm_d = re.search(r"M\d+(?:[.,]\d+)?", _fn_d)
                                if _mm_d:
                                    _nom_d = _norm_thread_nominal(
                                        _mm_d.group(0)
                                    )
                                    if _nom_d:
                                        _drill_lbl = _nom_d
                            if _drill_lbl:
                                break
                        if _drill_lbl:
                            _pos_sur = f"sur le taraudage {_drill_lbl}"
                            _is_thread_target = True
                        elif gname.lstrip().startswith("cote"):
                            # GTol hung on a plain dimension (« cote 10.00 »,
                            # extractor surface type unreliable): if exactly
                            # one non-tapped cylindrical face carries that
                            # diameter, the frame targets that cylinder —
                            # never a plane (« pièce test 2-4 »: concentricité
                            # sur l'arbre Ø10 de révolution).
                            _cyl_hits = [
                                _c
                                for _c in (_mg.get("cylindrical_faces") or [])
                                if isinstance(_c.get("diameter_mm"), (int, float))
                                and abs(float(_c["diameter_mm"]) - _num) <= _tol_p
                                and not re.search(
                                    r"taraud|\btap",
                                    str(_c.get("source_feature_name") or ""),
                                    re.IGNORECASE,
                                )
                            ]
                            if len(_cyl_hits) == 1:
                                _pos_sur = f"sur le cylindre Ø{_num:.2f} mm"
                                _stype_eff = "cylindrical"
                                _from_cote_dim = True
                        elif gname.lstrip().startswith("Ø"):
                            _pos_sur = f"sur le trou {gname}"
            # Frame hung on a plain dimension (« cote 10.00 ») with the
            # Ø dimension shown on the same view (« pièce test 2-4 »:
            # Ø10 RD4 au-dessus du cadre): the diametral zone is shown
            # with its cote — concentricity Ø warning suppressed below.
            _cote_diam_shown = False
            if _from_cote_dim and _num is not None:
                for _dd in (data.get("dimensions") or []):
                    if str(_dd.get("view") or "") != gview:
                        continue
                    _parts_dd = _dd.get("display_text_parts") or {}
                    _pfx_dd = (
                        str(_parts_dd.get("prefix") or "")
                        if isinstance(_parts_dd, dict)
                        else ""
                    )
                    if not (
                        _dd.get("diametric")
                        or "<MOD-DIAM>" in _pfx_dd
                        or "Ø" in _pfx_dd
                        or "⌀" in _pfx_dd
                    ):
                        continue
                    _vv_dd = _dim_value_mm(_dd)
                    if _vv_dd is not None and abs(float(_vv_dd) - _num) <= max(TOL_MM, 0.05):
                        _cote_diam_shown = True
                        break
            # ISO 1101 / GPS: check geometric tolerance compatibility with target surface type
            if _stype_eff and sym:
                if "FLAT" in sym and _stype_eff != "planar":
                    findings.append({
                        "severity": "error",
                        "rule": "GTOL_INCOMPATIBLE_GEOMETRY",
                        "message": f"Sur la vue '{gview}', la {sym_label} {_pos_sur} est appliquée à une surface {_stype_eff} : elle ne s'applique qu'à une face plane.",
                    })
                elif "CYL" in sym and _stype_eff != "cylindrical":
                    findings.append({
                        "severity": "error",
                        "rule": "GTOL_INCOMPATIBLE_GEOMETRY",
                        "message": f"Sur la vue '{gview}', la {sym_label} {_pos_sur} est appliquée à une surface {_stype_eff} : elle ne s'applique qu'à une face cylindrique.",
                    })
                elif ("CIRC" in sym or "CONC" in sym or "RUN" in sym) and _stype_eff == "planar":
                    findings.append({
                        "severity": "error",
                        "rule": "GTOL_INCOMPATIBLE_GEOMETRY",
                        "message": f"Sur la vue '{gview}', la {sym_label} {_pos_sur} est appliquée à une face plane : elle ne s'applique qu'à une surface de révolution (cylindre, cône).",
                    })
            if sym and any(k in sym for k in ("FLAT", "STRG", "STRAIGHT", "CIRC", "CYL")):
                if gt_datums and "RUN" not in sym:
                    findings.append({
                        "severity": "warning",
                        "rule": "GTOL_FORM_WITH_DATUM",
                        "message": f"Sur la vue '{gview}', la tolérance de forme ({sym}) {_pos_sur} ne doit pas avoir de référence ({', '.join(gt_datums)}).",
                    })
            elif sym and any(k in sym for k in ("PERP", "PARA", "ANGU", "RUN", "CONC", "SYMM")):
                if not gt_datums:
                    findings.append({
                        "severity": "error",
                        "rule": "GTOL_MISSING_REQUIRED_DATUM",
                        "message": f"Sur la vue '{gview}', la {sym_label} {_pos_sur} n'a aucune référence : il faut en ajouter une.",
                    })
                if "CONC" in sym:
                    raw_diam = str(parts.get("raw_text") or "")
                    # §314 : raw_text vide = extraction muette (symbole
                    # illisible), pas un Ø absent — on ne crie que sur
                    # une preuve non vide (terrain run-312 : 9 faux
                    # avertissements sur les plans manuels).
                    if (
                        raw_diam.strip()
                        and not _is_thread_target
                        and not _cote_diam_shown
                        and "DIAM" not in raw_diam.upper()
                        and "Ø" not in raw_diam
                        and "⌀" not in raw_diam
                    ):
                        findings.append({
                            "severity": "warning",
                            "rule": "GTOL_MISSING_DIAMETER_ZONE",
                            "message": (
                                f"Sur la vue '{gview}', la concentricité {_pos_sur} n'a pas de symbole Ø "
                                "devant la valeur de tolérance (ISO 1101)."
                            ),
                        })
            elif sym and "POSI" in sym:
                # §314 (terrain run-312 : 18 faux positifs sur les
                # plans MANUELS de l'utilisateur — cadres à datum
                # unique A + cotes de base Ø) : une localisation à un
                # seul datum est complète dès qu'elle en a un ; seul
                # le cadre SANS référence est fautif.
                if len(gt_datums) < 1:
                    suggested = [d for d in ("A", "B", "C") if d not in gt_datums]
                    findings.append({
                        "severity": "error",
                        "rule": "GTOL_POSITION_INCOMPLETE_DATUMS",
                        "message": (
                            f"Sur la vue '{gview}', la localisation {_pos_sur} n'est définie que par "
                            f"{', '.join(gt_datums) if gt_datums else 'aucune référence'} : "
                            f"il manque au moins une référence ({' / '.join(suggested[:2])})."
                        ),
                    })
                if _stype_eff == "cylindrical":
                    raw_diam = str(parts.get("raw_text") or "")
                    if (
                        raw_diam.strip()  # §314 : preuve vide = pas d'alerte
                        and not _is_thread_target
                        and "DIAM" not in raw_diam.upper()
                        and "Ø" not in raw_diam
                        and "⌀" not in raw_diam
                    ):
                        findings.append({
                            "severity": "warning",
                            "rule": "GTOL_MISSING_DIAMETER_ZONE",
                            "message": (
                                f"Sur la vue '{gview}', la localisation {_pos_sur} (axe/cylindre) n'a pas de symbole Ø "
                                "devant la valeur de tolérance (ISO 1101)."
                            ),
                        })
            elif sym and "CONC" in sym:
                raw_diam = str(parts.get("raw_text") or "")
                if (
                    raw_diam.strip()  # §314 : preuve vide = pas d'alerte
                    and not _is_thread_target
                    and not _cote_diam_shown
                    and "DIAM" not in raw_diam.upper()
                    and "Ø" not in raw_diam
                    and "⌀" not in raw_diam
                ):
                    findings.append({
                        "severity": "warning",
                        "rule": "GTOL_MISSING_DIAMETER_ZONE",
                        "message": (
                            f"Sur la vue '{gview}', la concentricité {_pos_sur} n'a pas de symbole Ø "
                            "devant la valeur de tolérance (ISO 1101)."
                        ),
                    })
    else:
        for view_ev in data.get("annotation_view_evidence") or []:
            for ann in view_ev.get("annotations") or []:
                code = ann.get("annotation_type_code")
                texts = _extract_texts_from_annotation(ann)
                if code == 2:  # swDatumTag
                    for t in texts:
                        m = re.fullmatch(r"\s*([A-Z]{1,2})\s*", t)
                        if m:
                            declared_datums.add(m.group(1))
                elif code == 5:  # swGTol
                    gtol_count += 1
                    joined = " ".join(texts)
                    for tok in re.findall(r"\b([A-HJKN-OQRT-Z])\b", joined):
                        if tok in declared_datums or len(tok) == 1:
                            referenced_datums.add(tok)

    missing_datums = sorted(referenced_datums - declared_datums)
    unused_datums = sorted(declared_datums - referenced_datums)

    if missing_datums:
        findings.append({
            "severity": "error",
            "rule": "GTOL_MISSING_DATUM_DECLARATION",
            "message": (
                "Référence(s) citée(s) dans un cadre géométrique (GTol) mais non déclarée(s) comme DatumTag sur le plan : "
                + ", ".join(missing_datums)
                + "."
            ),
        })
    if unused_datums:
        findings.append({
            "severity": "info",
            "rule": "DATUM_UNUSED",
            "message": (
                "Référence(s) DatumTag déclarée(s) mais non utilisée(s) dans un cadre GTol extrait : "
                + ", ".join(unused_datums)
                + "."
            ),
        })

    summary = {
        "datum_tags": sorted(declared_datums),
        "gtol_count": gtol_count,
        "referenced_datums": sorted(referenced_datums),
        "missing_datum_declarations": missing_datums,
        "unused_datums": unused_datums,
    }
    return summary, findings


def analyze_drawing(data: dict[str, Any]) -> dict[str, Any]:
    dims = data.get("dimensions") or []
    notes = data.get("notes") or []
    _notes_txt118 = _notes_textes118(notes)  # §118 : appels en notes reconnus
    # §314 (terrain run-312, gabarits 3511/3521 manuels : Ø17/Ø8 et
    # positions X/Y portés par un TABLEAU REPERE/POSITION X/POSITION Y/
    # TAILLE, jamais en cotes — l'analyseur criait « Ø manquant » et
    # « position X et Y manquante » sur les plans de référence) :
    # textes des tableaux extraits (§314 extracteur) + notes.
    _table_txt314 = " ".join(
        str(_t314.get("text") or "")
        for _t314 in ((data.get("gdt_evidence") or {}).get("drawing_tables") or [])
    ) + " " + " ".join(_notes_txt118)

    def _table_diam_covers314(_diam314: float) -> bool:
        return any(
            abs(float(_m314.group(1).replace(",", ".")) - float(_diam314)) <= 0.06
            for _m314 in re.finditer(
                r"[Ø⌀]\s*([0-9]+(?:[.,][0-9]+)?)", _table_txt314)
        )

    def _table_pos_covers314(_diam314: float) -> bool:
        _up314 = _table_txt314.upper()
        return ("POSITION X" in _up314 and "POSITION Y" in _up314
                and _table_diam_covers314(_diam314))

    # §315 (terrain run-312, 3533 : « M6-6H ↧12 » porté par le TEXTE du
    # callout, pas par une note — THREAD_LENGTH ×4 à tort des deux
    # côtés) : les textes de cotes alimentent la même recherche.
    _dim_txts315: list[str] = []
    for _d315 in dims:
        _tp315 = _d315.get("display_text_parts") or {}
        if isinstance(_tp315, dict):
            _dim_txts315.append(" ".join(
                str(_tp315.get(_k315) or "")
                for _k315 in ("prefix", "suffix", "callout_above",
                              "callout_below", "text")))
        _ev315 = _d315.get("display_text_part_evidence") or {}
        if isinstance(_ev315, dict):
            for _evv315 in _ev315.values():
                if isinstance(_evv315, dict) and isinstance(_evv315.get("text"), str):
                    _dim_txts315.append(_evv315["text"])
    _note_profs118 = _note_thread_profs118(_notes_txt118 + _dim_txts315)
    _note_profs_all118 = [_v118 for _vs118 in _note_profs118.values() for _v118 in _vs118]
    cyl_comps = data.get("cylindrical_face_comparisons") or []

    dim_values_mm: list[float] = []
    diametric_values_mm: list[float] = []
    unattached_dims: list[str] = []
    driven_dims: list[str] = []
    ref_dims: list[str] = []

    for d in dims:
        aid = str(d.get("annotation_id") or d.get("annotation_name") or "?")
        ref_ev = d.get("reference_dimension_evidence") or {}
        parts = d.get("display_text_parts")
        prefix_s = str(parts.get("prefix") or "").strip() if isinstance(parts, dict) else ""
        suffix_s = str(parts.get("suffix") or "").strip() if isinstance(parts, dict) else ""
        is_ref_parens = prefix_s.startswith("(") and suffix_s.endswith(")")
        # Parenthesised references (user ruling): the plan writes the
        # hors-tout "entre parenthèses" for information — it does NOT count
        # for coverage. The extraction carries the flag as show_parenthesis.
        is_paren_flag = bool(
            d.get("show_parenthesis") or d.get("parenthesized")
        )
        is_reference = (
            (isinstance(ref_ev, dict) and ref_ev.get("is_reference") is True)
            or is_ref_parens
            or is_paren_flag
        )
        if is_reference:
            ref_dims.append(aid)
            # Reference dimensions (in parentheses) are indicative only and do not count for coverage
            continue

        v = _dim_value_mm(d)
        if v is not None:
            dim_values_mm.append(round(v, 4))
            if d.get("diametric"):
                diametric_values_mm.append(round(v, 4))
        # Also collect diameters/values embedded in hole callout display_text_parts
        if isinstance(parts, dict):
            combined = " ".join(str(x) for x in parts.values() if x)
            for num_str in re.findall(r"<MOD-DIAM>\s*(\d+(?:[.,]\d+)?)", combined):
                val_f = float(num_str.replace(",", "."))
                dim_values_mm.append(round(val_f, 4))
                diametric_values_mm.append(round(val_f, 4))
            for thr in re.findall(r"\b(M(?:2\.5|2|3|4|5|6|8|10|12|14|16|20|24))\b", combined):
                if thr in ISO_METRIC_TAP_DRILL_MM:
                    tap_d = ISO_METRIC_TAP_DRILL_MM[thr]
                    dim_values_mm.append(tap_d)
                    diametric_values_mm.append(tap_d)
        if d.get("attachment_status") not in ("entities_returned", "attached", "returned", "ok", None):
            unattached_dims.append(aid)
        if d.get("driven_state") is True:
            driven_dims.append(aid)

    # Thread callout labels for the X/Y/Z reporting style:
    # "M4" -> "M4", or "M8x1.00" when the plan writes the pitch.
    _thread_lbl: dict[str, str] = {}
    for _d in dims:
        _txts: list[str] = []
        _cte = _d.get("callout_text_evidence")
        if isinstance(_cte, str):
            _txts.append(_cte)
        _pt = _d.get("display_text_parts")
        if isinstance(_pt, dict):
            _txts.extend(str(_v) for _v in _pt.values() if _v)
        _mdn = str(_d.get("model_dimension_name") or "")
        if _mdn:
            _txts.append(_mdn)
        for _t in _txts:
            for _m in re.finditer(
                r"M\d+(?:[.,]\d+)?(?:\s*[xX×]\s*\d+(?:[.,]\d+)?)?", _t
            ):
                _tok = (
                    _m.group(0)
                    .replace(" ", "")
                    .replace("×", "x")
                    .replace(",", ".")
                )
                _mm2 = re.match(
                    r"(M\d+(?:\.\d+)?)(?:x(\d+(?:\.\d+)?))?", _tok, re.I
                )
                if not _mm2:
                    continue
                _nom = _norm_thread_nominal(_mm2.group(1))
                if not _nom:
                    continue
                _lbl = _nom + (f"x{_mm2.group(2)}" if _mm2.group(2) else "")
                _prev = _thread_lbl.get(_nom)
                if _prev is None or ("x" not in _prev and "x" in _lbl):
                    _thread_lbl[_nom] = _lbl

    # ISO 2768 mention check in notes and part custom properties (title block)
    iso2768_mentions: list[str] = []
    for n in notes:
        txt = str(n.get("text") or "")
        for m in re.findall(r"ISO\s*2768[^\n;]*", txt, flags=re.IGNORECASE):
            iso2768_mentions.append(m.strip())
    mg_for_props = data.get("model_geometry_evidence")
    if isinstance(mg_for_props, dict):
        cp_block = mg_for_props.get("custom_properties") or {}
        cp_dict = cp_block.get("properties") or {}
        if isinstance(cp_dict, dict):
            for prop_name, prop_vals in cp_dict.items():
                if isinstance(prop_vals, dict):
                    txt = f"{prop_vals.get('resolved') or ''} {prop_vals.get('raw') or ''}"
                    for m in re.findall(r"ISO\s*2768[^\n;]*", txt, flags=re.IGNORECASE):
                        iso2768_mentions.append(f"{prop_name}: {m.strip()}")

    gdt_for_notes = data.get("gdt_evidence")
    if isinstance(gdt_for_notes, dict):
        for sfn in gdt_for_notes.get("sheet_format_notes") or []:
            txt = str(sfn.get("text") or "")
            for m in re.findall(r"ISO\s*2768[^\n;]*", txt, flags=re.IGNORECASE):
                iso2768_mentions.append(f"sheet_format: {m.strip()}")

    # Detect multi-configuration / multi-state drawings
    model_ids = data.get("model_identity_evidence") or []
    configs = sorted({
        str(m.get("configuration"))
        for m in model_ids
        if isinstance(m, dict) and m.get("configuration")
    } | {
        str(d.get("configuration"))
        for d in dims
        if isinstance(d, dict) and d.get("configuration")
    })
    is_multi_config = len(configs) > 1

    report: dict[str, Any] = {
        "drawing_file_name": data.get("drawing_file_name"),
        "solidworks_revision": data.get("solidworks_revision"),
        "phase_2d_summary": {
            "dimension_count": len(dims),
            "linear_or_diametric_value_count": len(dim_values_mm),
            "diametric_value_count": len(diametric_values_mm),
            "note_count": len(notes),
            "iso2768_mentions": iso2768_mentions,
            "annotation_feature_link_count": len(data.get("annotation_feature_links") or []),
            "cylindrical_face_comparison_count": len(cyl_comps),
            "unattached_dimension_ids": unattached_dims,
            "driven_dimension_ids": driven_dims,
            "reference_dimension_ids": ref_dims,
            "is_multi_configuration": is_multi_config,
            "configurations": configs,
        },
        "phase_3d_checks": None,
        "findings": [],
    }

    if is_multi_config:
        report["findings"].append({
            "severity": "info",
            "rule": "MULTI_CONFIGURATION_DRAWING",
            "message": (
                f"Plan multi-configurations détecté ({len(configs)} configs : {', '.join(configs)}). "
                "Les écarts 3D/2D sont passés en 'warning' tant que chaque configuration n'est pas extraite séparément."
            ),
        })

    has_sheet_template = bool(
        isinstance(gdt_for_notes, dict) and gdt_for_notes.get("sheet_templates")
    )
    if not iso2768_mentions and not has_sheet_template:
        report["findings"].append({
            "severity": "info",
            "rule": "ISO2768_NOTE_MISSING",
            "message": "Aucune mention ISO 2768 détectée dans les notes extraites.",
        })

    model_geom = data.get("model_geometry_evidence")
    if not isinstance(model_geom, dict):
        report["findings"].append({
            "severity": "warning",
            "rule": "MODEL_GEOMETRY_MISSING",
            "message": (
                "Le bloc 'model_geometry_evidence' est absent. "
                "Relance l'extracteur avec --include-model-geometry pour activer les contrôles "
                "boîte englobante, faces cylindriques/planes et relations d'esquisse."
            ),
        })
        return report

    is_weldment = bool(model_geom.get("is_weldment"))
    if is_weldment:
        report["findings"].append({
            "severity": "info",
            "rule": "WELDMENT_PART_DETECTED",
            "message": (
                "Pièce mécano-soudée (construction soudée / liste des pièces soudées) détectée : "
                "les écarts BBox/cylindres sont passés en 'warning' (règles pièce usinée non bloquantes)."
            ),
        })
    downgrade_machined_errors = is_multi_config or is_weldment

    # Phase 1: Bounding box coverage
    bbox = model_geom.get("bounding_box") or {}
    bbox_missing: list[float] = []
    bbox_sizes = bbox.get("size_sorted_desc_mm") or []

    # Axis-aware presence (« pièce test 2 »): a cote whose endpoint
    # geometry pins it to an axis only proves THAT axis — the notch 50s
    # measured along X/Y must not « cover » the missing thickness 50 (Z).
    # Cotes without geometry (older extractions) and axis-less callout
    # values (Ø, tap drills) keep counting for every axis, as before.
    _pinned_by_axis: dict[int, list[float]] = {0: [], 1: [], 2: []}
    _axisless_vals: list[float] = []
    for _d in dims:
        _ref_ev = _d.get("reference_dimension_evidence") or {}
        _parts = _d.get("display_text_parts")
        _pfx = (
            str(_parts.get("prefix") or "").strip()
            if isinstance(_parts, dict)
            else ""
        )
        _sfx = (
            str(_parts.get("suffix") or "").strip()
            if isinstance(_parts, dict)
            else ""
        )
        if (
            (isinstance(_ref_ev, dict) and _ref_ev.get("is_reference") is True)
            or (_pfx.startswith("(") and _sfx.endswith(")"))
            or bool(_d.get("show_parenthesis") or _d.get("parenthesized"))
        ):
            continue
        _seg_ax = _dim_geom_segment_checked(_d)
        _v = _dim_value_mm(_d)
        if _v is not None:
            if _seg_ax is None:
                _axisless_vals.append(round(_v, 4))
            else:
                _pinned_by_axis[_seg_ax[0]].append(round(_v, 4))
        if isinstance(_parts, dict):
            _combined = " ".join(str(x) for x in _parts.values() if x)
            for _num in re.findall(
                r"<MOD-DIAM>\s*(\d+(?:[.,]\d+)?)", _combined
            ):
                try:
                    _axisless_vals.append(
                        round(float(_num.replace(",", ".")), 4)
                    )
                except ValueError:
                    pass
            for _thr in re.findall(
                r"\b(M(?:2\.5|2|3|4|5|6|8|10|12|14|16|20|24))\b", _combined
            ):
                if _thr in ISO_METRIC_TAP_DRILL_MM:
                    _axisless_vals.append(ISO_METRIC_TAP_DRILL_MM[_thr])

    # Diametric cote on a surface of revolution (« pièce test 2-4 »: Ø15):
    # a Ø dimension measures the part across BOTH transverse axes, but
    # its endpoint geometry pins it to one axis only (section view), so
    # the other transverse extent looked missing (« épaisseur 15 »).
    # Credit both transverse axes when a cylindrical face of that
    # diameter has its axis on the third axis and both transverse
    # extents equal the diameter — UNLESS an extent is defined by a
    # planar face (prismatic guard: a Ø50 hole in a 50x50 plate must
    # never « cover » the plate's extents).
    _cyl_faces_bb = model_geom.get("cylindrical_faces") or []
    _pln_faces_bb = model_geom.get("planar_faces") or []
    _bb_min = bbox.get("min_mm") or [0, 0, 0]
    _bb_max = bbox.get("max_mm") or [0, 0, 0]
    _bb_size_raw = bbox.get("size_xyz_mm") or []
    if (
        len(_bb_size_raw) == 3
        and _cyl_faces_bb
        and len(_bb_min) == 3
        and len(_bb_max) == 3
    ):
        for _d in dims:
            _v = _dim_value_mm(_d)
            if _v is None:
                continue
            _parts_bb = _d.get("display_text_parts") or {}
            _pfx_bb = (
                str(_parts_bb.get("prefix") or "")
                if isinstance(_parts_bb, dict)
                else ""
            )
            _sfx_bb = (
                str(_parts_bb.get("suffix") or "")
                if isinstance(_parts_bb, dict)
                else ""
            )
            if not (
                _d.get("diametric")
                or "<MOD-DIAM>" in _pfx_bb
                or "Ø" in _pfx_bb
                or "⌀" in _pfx_bb
            ):
                continue
            _ref_bb = _d.get("reference_dimension_evidence") or {}
            if (
                (isinstance(_ref_bb, dict) and _ref_bb.get("is_reference") is True)
                or (_pfx_bb.startswith("(") and _sfx_bb.endswith(")"))
                or bool(_d.get("show_parenthesis") or _d.get("parenthesized"))
            ):
                continue
            for _c in _cyl_faces_bb:
                _fd = _c.get("diameter_mm")
                _ax_c = _c.get("axis")
                if not isinstance(_fd, (int, float)) or abs(float(_fd) - float(_v)) > 0.05:
                    continue
                if not (isinstance(_ax_c, (list, tuple)) and len(_ax_c) == 3):
                    continue
                try:
                    _adom = max(range(3), key=lambda _i: abs(float(_ax_c[_i])))
                except (TypeError, ValueError):
                    continue
                if abs(float(_ax_c[_adom])) < 0.9:
                    continue
                for _t in (0, 1, 2):
                    if _t == _adom or abs(float(_bb_size_raw[_t]) - float(_v)) > 0.05:
                        continue
                    _planar_def = False
                    for _p in _pln_faces_bb:
                        _n = _p.get("normal") or []
                        _o = _p.get("origin_mm") or []
                        if len(_n) != 3 or len(_o) != 3:
                            continue
                        try:
                            _pdom = max(range(3), key=lambda _i: abs(float(_n[_i])))
                            _pos_t = float(_o[_t])
                        except (TypeError, ValueError):
                            continue
                        if _pdom != _t or abs(float(_n[_t])) < 0.9:
                            continue
                        if (
                            abs(_pos_t - float(_bb_min[_t])) <= 0.05
                            or abs(_pos_t - float(_bb_max[_t])) <= 0.05
                        ):
                            _planar_def = True
                            break
                    if not _planar_def and round(float(_v), 4) not in _pinned_by_axis[_t]:
                        _pinned_by_axis[_t].append(round(float(_v), 4))
                break

    _xyz = bbox.get("size_xyz_mm") or []
    _has_xyz = len(_xyz) == 3 and len(bbox_sizes) == 3
    if _has_xyz:
        _axis_order = sorted(range(3), key=lambda _i: -float(_xyz[_i]))
        _axis_sizes: list[tuple[int | None, float]] = [
            (_i, float(_xyz[_i])) for _i in _axis_order
        ]
    else:
        _axis_sizes = [(None, float(_sz)) for _sz in bbox_sizes]

    # §81 terrain test4 : Ø100 coté une fois en coupe (axe radial Y)
    # — l'autre axe radial d'égale étendue, sur une pièce de
    # révolution, ne réclame pas une seconde cote identique.
    _equiv_rad81: dict[int, int] = {}
    if _has_xyz:
        _present81 = {
            _i81: _value_present(float(_xyz[_i81]),
                                 _pinned_by_axis[_i81] + _axisless_vals)
            for _i81 in range(3)}
        for _grp81 in _cluster_coaxial_cylinders(
                model_geom.get("cylindrical_faces") or []):
            if len(_grp81) < 2:
                continue
            _axv81 = _grp81[0].get("axis")
            if not (isinstance(_axv81, (list, tuple)) and len(_axv81) == 3):
                continue
            try:
                _k81 = max(range(3), key=lambda _j81: abs(float(_axv81[_j81] or 0.0)))
            except (TypeError, ValueError):
                continue
            if abs(float(_axv81[_k81] or 0.0)) < 0.9:
                continue
            _i81, _j81 = [kk for kk in range(3) if kk != _k81]
            if abs(float(_xyz[_i81]) - float(_xyz[_j81])) <= 0.05:
                if _present81.get(_j81) and not _present81.get(_i81):
                    _equiv_rad81[_i81] = _j81
                if _present81.get(_i81) and not _present81.get(_j81):
                    _equiv_rad81[_j81] = _i81

    # §108 (décision utilisateur) : profilé standard détecté -> les
    # encombrements de SECTION ne sont plus réclamés (la désignation
    # définit la section, §72 — ex. largeur 65 d'un UPE 140) ; l'axe
    # du profilé (longueur de coupe) reste exigé. Axe du profilé =
    # axe dominant des cylindres marqués is_from_profile_feature.
    _prof_ax108 = None
    if model_geom.get("profile_names"):
        for _fc108 in model_geom.get("cylindrical_faces") or []:
            if not _fc108.get("is_from_profile_feature"):
                continue
            _av108 = _fc108.get("axis")
            if isinstance(_av108, (list, tuple)) and len(_av108) == 3:
                try:
                    _k108 = max(range(3), key=lambda _i: abs(float(_av108[_i] or 0.0)))
                    if abs(float(_av108[_k108] or 0.0)) >= 0.9:
                        _prof_ax108 = _k108
                except (TypeError, ValueError):
                    pass
            break

    for _ax, sz_f in _axis_sizes:
        if _ax is None:
            _vals_here = dim_values_mm
            _dims_here = dims
        else:
            _vals_here = _pinned_by_axis[_ax] + _axisless_vals
            _dims_here = [
                _dd
                for _dd in dims
                if (_sg2 := _dim_geom_segment(_dd)) is None or _sg2[0] == _ax
            ]
        if not _value_present(sz_f, _vals_here):
            if _ax is not None and _ax in _equiv_rad81:
                report["findings"].append({
                    "severity": "info",
                    "rule": "BBOX_COVERED_BY_RADIAL_EQUIVALENCE",
                    "message": (
                        f"Cote hors-tout {sz_f:.2f} mm couverte par la même "
                        "cote sur l'autre axe radial (pièce de révolution : "
                        "un seul Ø suffit)."
                    ),
                })
                continue
            chain = _find_topological_chain(sz_f, _dims_here)
            if chain is not None:
                view_key, chain_path = chain
                expr = " + ".join(f"{val:.2f}" for _, val in chain_path)
                report["findings"].append({
                    "severity": "info",
                    "rule": "BBOX_COVERED_BY_CHAIN",
                    "message": (
                        f"Cote hors-tout {sz_f:.2f} mm couverte par une chaîne topologique continue "
                        f"dans '{view_key}' ({expr} mm)."
                    ),
                })
                continue
            if _prof_ax108 is not None and _ax is not None and _ax != _prof_ax108:
                continue  # §108 : encombrement de section couvert par la désignation (§72)
            # §114 (demande utilisateur §113) : un hors-tout présent
            # entre parenthèses couvre l'exigence en référence — il a
            # été ajouté faute de cote directe, la chaîne des tronçons
            # le définit. Info, pas erreur.
            _ref114 = False
            for _dd114 in dims:
                _pf114 = str((_dd114.get("display_text_parts") or {}).get("prefix") or "").strip()
                _sf114 = str((_dd114.get("display_text_parts") or {}).get("suffix") or "").strip()
                _paren114 = (_pf114.startswith("(") and _sf114.endswith(")")) \
                    or _dd114.get("show_parenthesis") or _dd114.get("parenthesized") \
                    or _dd114.get("is_parenthesized")
                _vv114 = _dim_value_mm(_dd114)
                if _paren114 and _vv114 is not None and abs(float(_vv114) - sz_f) <= 0.05:
                    _ref114 = True
                    break
            if _ref114:
                report["findings"].append({
                    "severity": "info",
                    "rule": "BBOX_COVERED_BY_REFERENCE",
                    "message": (
                        f"Cote hors-tout {sz_f:.2f} mm couverte en référence entre parenthèses "
                        "(ajoutée faute de cote directe ; définie par la chaîne des tronçons)."
                    ),
                })
                continue
            # §83 (ref test1 : 65 = 30 + 35) : une cote Ø ne peut pas
            # chaîner un encombrement linéaire — candidats limités aux
            # cotes linéaires non diamétrales de cet axe.
            _sum_cands83 = []
            for _dd83 in _dims_here:
                _vv83 = _dim_value_mm(_dd83)
                if _vv83 is None:
                    continue
                _pf83 = str((_dd83.get("display_text_parts") or {}).get("prefix") or "")
                if (_dd83.get("diametric") or "<MOD-DIAM>" in _pf83
                        or "Ø" in _pf83 or "⌀" in _pf83):
                    continue
                _sum_cands83.append(float(_vv83))
            sum_pair = _find_sum_pair(sz_f, _sum_cands83)
            if sum_pair is not None:
                report["findings"].append({
                    "severity": "warning",
                    "rule": "BBOX_POSSIBLE_SUM",
                    "message": (
                        f"Cote hors-tout {sz_f:.2f} mm absente en cote directe ; somme numérique indicative trouvée "
                        f"({sum_pair[0]:.2f} + {sum_pair[1]:.2f} mm). "
                        "À vérifier manuellement : il doit s'agir d'une chaîne de cotes continues sur la même direction, "
                        "et non de deux cotes indépendantes."
                    ),
                })
                continue
            bbox_missing.append(round(sz_f, 3))
            is_non_integer = abs(sz_f - round(sz_f)) > 0.01
            _axis_loc = (
                _local_axis_labels(_xyz).get(_ax)
                if _ax is not None and len(_xyz) == 3
                else None
            )
            if _axis_loc == "Z":
                _axis_phrase = " sur Z (épaisseur de la pièce)"
            elif _axis_loc:
                _axis_phrase = f" sur {_axis_loc}"
            else:
                _axis_phrase = ""
            report["findings"].append({
                "severity": "warning" if (is_non_integer or downgrade_machined_errors) else "error",
                "rule": "BBOX_DIM_MISSING",
                "message": (
                    f"Cote hors-tout {sz_f:.2f} mm{_axis_phrase} absente des cotes contrôlées du plan : il faut l'ajouter sur le plan"
                    + (" (valeur non entière : vérifier si pièce inclinée/congé/chanfrein)." if is_non_integer else ".")
                ),
            })

    # Phase 1 + 2: Cylindrical faces & coaxial clustering
    cylinders = model_geom.get("cylindrical_faces") or []
    model_threads = model_geom.get("model_cosmetic_threads") or []
    coaxial_groups = _cluster_coaxial_cylinders(cylinders)
    # --- Rainures (§54, dégel utilisateur) : paires de demi-cylindres ------
    # Une rainure = 2 extrémités en demi-cylindre (boîte transverse 2R×R),
    # même feature, même rayon, axes parallèles. Elles ne sont PAS des
    # diamètres : cotées en largeur (bloc formes plus bas).
    def _norm54(v):
        try:
            vv = [float(x) for x in v]
            nn = math.sqrt(sum(x * x for x in vv))
            return [x / nn for x in vv] if nn > 1e-9 else None
        except Exception:
            return None

    def _orig54(f):
        try:
            return [float(x) for x in (f.get("origin_mm") or [0.0, 0.0, 0.0])]
        except Exception:
            return [0.0, 0.0, 0.0]

    _slots54: list[dict] = []
    _slot_face_ids: set[str] = set()
    _planes_slot54 = model_geom.get("planar_faces") or []
    _slot_plan_offsets54: dict[int, list[float]] = {0: [], 1: [], 2: []}
    for _pl54 in _planes_slot54:
        _n54 = _norm54(_pl54.get("normal") or [0.0, 0.0, 0.0])
        if _n54 is None:
            continue
        _ax54 = max(range(3), key=lambda k: abs(_n54[k]))
        if abs(abs(_n54[_ax54]) - 1.0) <= 0.01:
            _slot_plan_offsets54[_ax54].append(_orig54(_pl54)[_ax54])
    _par_feat54: dict[str, list] = {}
    for _f54 in cylinders:
        if isinstance(_f54.get("diameter_mm"), (int, float)) and _f54.get("source_feature_name"):
            _par_feat54.setdefault(str(_f54["source_feature_name"]), []).append(_f54)
    for _nom54, _faces54 in _par_feat54.items():
        for _i54 in range(len(_faces54)):
            for _j54 in range(_i54 + 1, len(_faces54)):
                _fa54, _fb54 = _faces54[_i54], _faces54[_j54]
                if str(_fa54.get("face_id")) in _slot_face_ids or str(_fb54.get("face_id")) in _slot_face_ids:
                    continue
                if abs(float(_fa54["diameter_mm"]) - float(_fb54["diameter_mm"])) > 0.01:
                    continue
                _aa54 = _norm54(_fa54.get("axis") or [0.0, 0.0, 0.0])
                _ab54 = _norm54(_fb54.get("axis") or [0.0, 0.0, 0.0])
                if _aa54 is None or _ab54 is None:
                    continue
                if abs(abs(sum(_aa54[k] * _ab54[k] for k in range(3))) - 1.0) > 0.01:
                    continue
                _box54 = _fa54.get("face_box_size_mm") or []
                if len(_box54) != 3:
                    continue
                _ax54 = max(range(3), key=lambda k: abs(_aa54[k]))
                _tr54 = [k for k in range(3) if k != _ax54]
                _r54 = float(_fa54["radius_mm"]) if isinstance(_fa54.get("radius_mm"), (int, float)) else float(_fa54["diameter_mm"]) / 2.0
                if _r54 <= 0 or max(float(_box54[_tr54[0]]), float(_box54[_tr54[1]])) < 1.5 * _r54 or min(float(_box54[_tr54[0]]), float(_box54[_tr54[1]])) > 1.3 * _r54:
                    continue
                _w54 = _tr54[0] if float(_box54[_tr54[0]]) >= float(_box54[_tr54[1]]) else _tr54[1]
                # Vraie rainure : les deux faces latérales planes existent
                # aux offsets centre ± r le long de la largeur.
                _cw54 = _orig54(_fa54)[_w54]
                _offs54 = _slot_plan_offsets54[_w54]
                if not (any(abs(o54 - (_cw54 - _r54)) <= 0.05 for o54 in _offs54)
                        and any(abs(o54 - (_cw54 + _r54)) <= 0.05 for o54 in _offs54)):
                    continue
                _slots54.append({"faces": [_fa54, _fb54], "r": _r54, "w_idx": _w54, "feat": _nom54})
                _slot_face_ids.add(str(_fa54.get("face_id")))
                _slot_face_ids.add(str(_fb54.get("face_id")))
    unique_diameters = sorted({round(float(c["diameter_mm"]), 3) for c in cylinders})
    missing_diameters: list[float] = []
    # 100% deterministic tap-drill rule: ONLY suppress a cylinder diameter as an implicit
    # tap drill if a matching thread callout (e.g. 'M5', 'M8x1') actually appears on the drawing.
    # Never guess from diameter alone (e.g. a plain Ø3.3 or Ø5.0 hole with no M4/M6 note MUST be flagged).
    drawing_thread_diams: set[float] = set()
    _thread_pat = re.compile(r"\b(M\d+(?:\.\d+)?(?:\s*[xX×]\s*\d+(?:\.\d+)?)?)\b")
    _all_dim_texts: list[str] = []
    for _d in dims:
        _tp = _d.get("display_text_parts") or {}
        for _k in ("prefix", "suffix", "callout_above", "callout_below"):
            if _tp.get(_k):
                _all_dim_texts.append(str(_tp[_k]))
        # Evidence-level texts: display_text_parts may be empty while the
        # GetText evidence still carries the callout (e.g. an 'M20' whose
        # primary text read failed) → harvest those subtrees too.
        _all_dim_texts.extend(_collect_text_strings(_d.get("display_text_part_evidence")))
        _all_dim_texts.extend(_collect_text_strings(_d.get("callout_text_evidence")))
    for _view_ev in data.get("annotation_view_evidence") or []:
        for _ann in _view_ev.get("annotations") or []:
            _all_dim_texts.extend(_extract_texts_from_annotation(_ann))
            _all_dim_texts.extend(
                _collect_text_strings(_ann.get("specific_annotation_text_evidence"))
            )
    # A thread callout may also live in a plain NOTE (texte libre avec
    # leader, ex. "M20") — it is still a callout appearing on the drawing.
    for _note in data.get("notes") or []:
        _nt = _note.get("text")
        if _nt:
            _all_dim_texts.append(str(_nt))
    # The sheet callout text is not always readable (GetText failures), but
    # the MODEL feature name states the thread explicitly:
    # "Trou taraudé M201" = M20 + instance counter 1,
    # "Chambrage pour vis à six pans creux M81" = M8.
    # Thread scan only — a feature name is NOT a drawing cote, so it must
    # never satisfy the Ø-value check.
    _feature_thread_texts: list[str] = []
    for _c in cylinders:
        _fn = str(_c.get("source_feature_name") or "").strip()
        if _fn:
            _feature_thread_texts.append(_fn)
    for _fn in model_geom.get("through_machining_features") or []:
        if isinstance(_fn, str) and _fn.strip():
            _feature_thread_texts.append(_fn.strip())
    for _txt in _all_dim_texts + _feature_thread_texts:
        for _tm in _thread_pat.findall(_txt):
            _norm_t = re.sub(r"\s+", "", _tm).upper().replace("×", "X")
            _candidates = [_norm_t]
            # Instance counter glued to the designation ("M201" = M20 + "1"):
            # also try the designation without its trailing digit.
            if len(_norm_t) > 2 and _norm_t[-1].isdigit():
                _candidates.append(_norm_t[:-1])
            for _cand in _candidates:
                _hit = False
                if _cand in ISO_METRIC_TAP_DRILL_MM:
                    drawing_thread_diams.add(ISO_METRIC_TAP_DRILL_MM[_cand])
                    _hit = True
                if f"{_cand}_D1" in ISO_METRIC_TAP_DRILL_MM:
                    drawing_thread_diams.add(ISO_METRIC_TAP_DRILL_MM[f"{_cand}_D1"])
                    _hit = True
                if _hit:
                    break
    iso_tap_drill_values = drawing_thread_diams
    # Ø-values written in callout TEXTS: a counterbore callout may be stored
    # with system_value = c'bore Ø15 while its text also says "4 x Ø 9" —
    # any Ø<number> appearing on the drawing counts as diameter evidence.
    _text_diam_pat = re.compile(r"(?:<MOD-DIAM>|Ø|⌀)\s*([0-9]+(?:[.,][0-9]+)?)")
    _text_diam_values_mm: list[float] = []
    for _txt in _all_dim_texts:
        for _m in _text_diam_pat.findall(_txt):
            try:
                _text_diam_values_mm.append(float(_m.replace(",", ".")))
            except ValueError:
                pass
    # --- Hoisted ONCE for all diameters: cote values that qualify as a
    # diameter or radius reference, split Ø vs R. Used by (a) the strict
    # diameter match below and (b) the bolt-circle position reference
    # (feature on a Ø/R cote circle → no linear cote needed). The split
    # prevents an Ø88 cote from "matching" a hole at radius 88 (Ø176). ---
    _hoist_diam_mm: list[float] = []
    _hoist_radius_mm: list[float] = []
    for _d in dims:
        _v = _dim_value_mm(_d)
        if _v is None:
            continue
        _parts = _d.get("display_text_parts") or {}
        _pfx = str(_parts.get("prefix") or "")
        if "<MOD-DIAM>" in _pfx or "Ø" in _pfx or "⌀" in _pfx:
            _hoist_diam_mm.append(_v)
        elif "R" in _pfx:
            _hoist_radius_mm.append(_v)
        elif _d.get("diametric") or _d.get("dimension_type_code") in (3, 4):
            # radial/diametric without an explicit marker: keep both
            # interpretations (legacy behaviour of the mixed list).
            _hoist_diam_mm.append(_v)
            _hoist_radius_mm.append(_v)
    _hoist_diam_mm.extend(_text_diam_values_mm)

    # §83 (ref test5 : « Ø12 » exigé à tort) : les faces cylindriques
    # issues d'un pli (SketchBend/OneBend) sont les surfaces du pli —
    # la surface extérieure (R intérieur + épaisseur, ex. R3+3 = Ø12)
    # ne se cote jamais en Ø ; seule la surface intérieure relève du
    # rayon de pli R, comme un congé.
    def _is_bend_face83(_c83):
        _t83 = str(_c83.get("source_feature_type") or "")
        _n83 = str(_c83.get("source_feature_name") or "").casefold()
        return (_t83 in ("SketchBend", "OneBend")
                or "pli" in _n83 or "bend" in _n83)

    _bend_min_by_feat83: dict[tuple, float] = {}
    for _bc83 in cylinders:
        if not _is_bend_face83(_bc83):
            continue
        _bd83 = _bc83.get("diameter_mm")
        if not isinstance(_bd83, (int, float)):
            continue
        _bk83 = (str(_bc83.get("source_feature_name") or ""),
                 str(_bc83.get("source_feature_type") or ""))
        _bend_min_by_feat83[_bk83] = min(
            float(_bd83), _bend_min_by_feat83.get(_bk83, float("inf")))

    for diam in unique_diameters:
        _faces_diam = [c for c in cylinders if isinstance(c.get("diameter_mm"), (int, float))
                       and abs(float(c["diameter_mm"]) - diam) <= 0.02
                       and str(c.get("face_id")) not in _slot_face_ids]
        if not _faces_diam:
            continue
        # Diametric/radial cote values (hoisted): a linear position like '30'
        # does NOT hide a missing 'Ø30'.
        diam_or_rad_values_mm: list[float] = list(_hoist_diam_mm) + list(_hoist_radius_mm)
        # For slots / pockets (non-HoleWzd), the WIDTH cote is linear but IS
        # the cylinder diameter → also match against linear dimension values.
        # Holes keep the strict diametric-only match (a linear '30' position
        # must not hide a missing 'Ø30').
        _src_types_for_diam = {
            str(c.get("source_feature_type") or "")
            for c in _faces_diam
            if isinstance(c.get("diameter_mm"), (int, float))
            and abs(float(c["diameter_mm"]) - diam) <= 0.02
        }
        # Only a KNOWN non-HoleWzd type counts as slot-like; unknown type
        # (old extraction without source_feature_type) keeps the strict
        # diametric-only match so a linear cote never hides a missing Ø.
        _known_types = {t for t in _src_types_for_diam if t}
        _is_slot_like = bool(_known_types) and not any(
            "HoleWzd" in t for t in _known_types
        )
        if _is_slot_like:
            for _d in dims:
                _v = _dim_value_mm(_d)
                if _v is None:
                    continue
                _parts = _d.get("display_text_parts") or {}
                _pfx = str(_parts.get("prefix") or "")
                if (
                    not _d.get("diametric")
                    and _d.get("dimension_type_code") not in (3, 4)
                    and "<MOD-DIAM>" not in _pfx
                    and "Ø" not in _pfx
                    and "⌀" not in _pfx
                    and not _pfx.strip().startswith("R")
                ):
                    diam_or_rad_values_mm.append(_v)
        # Ø-values from callout texts are already in the hoisted list.
        # Match either full diameter (Ø) or corresponding radius (R = Ø/2, e.g. fillets/arcs)
        _bend_inner83 = False
        if _faces_diam and all(_is_bend_face83(_c83) for _c83 in _faces_diam):
            _is_outer_bend83 = any(
                diam > _bend_min_by_feat83.get(
                    (str(_c83.get("source_feature_name") or ""),
                     str(_c83.get("source_feature_type") or "")), diam) + 0.02
                for _c83 in _faces_diam)
            if _is_outer_bend83:
                continue  # surface extérieure de pli : aucun Ø à coter (§83)
            _bend_inner83 = True  # surface intérieure : rayon de pli (R)
        if not _value_present(diam, diam_or_rad_values_mm) and not _value_present(diam / 2.0, diam_or_rad_values_mm) and not _table_diam_covers314(diam):  # §314 : Ø porté par un tableau/note = coté
            # Tap minor/drill diameter is implied by the thread designation
            # the plan carries (4133/4143: feature 'Tap1/Tap2' Ø4.134 = M5
            # minor diameter, plan shows 'M5') — explicit feature-name
            # evidence + thread on the plan → never a missing Ø.
            _tap_face_hit = False
            for c in _faces_diam:
                if not isinstance(c.get("diameter_mm"), (int, float)):
                    continue
                if abs(float(c["diameter_mm"]) - diam) > 0.02:
                    continue
                _fn_t = str(c.get("source_feature_name") or "")
                if re.search(r"taraud", _fn_t, re.IGNORECASE) or re.match(
                    r"tap\s*\d", _fn_t, re.IGNORECASE
                ):
                    _tap_face_hit = True
                    break
            if _tap_face_hit:
                # Cosmetic-thread dimension on the plan (« G1/8 » stored as
                # Ø9.728 on a swSelCTHREADS entity): the thread IS coted —
                # nothing is missing, whatever the pre-drill Ø says.
                _fn_tap = ""
                for c in _faces_diam:
                    if not isinstance(c.get("diameter_mm"), (int, float)):
                        continue
                    if abs(float(c["diameter_mm"]) - diam) > 0.02:
                        continue
                    _candidate = str(c.get("source_feature_name") or "")
                    if re.search(r"taraud|\btap", _candidate, re.IGNORECASE):
                        _fn_tap = _candidate
                        break
                if _fn_tap and _plan_has_cosmetic_thread_cote(_fn_tap, dims):
                    continue
                _tap_nominals: list[float] = []
                for _d in dims:
                    _tp2 = _d.get("display_text_parts") or {}
                    _p2 = str(_tp2.get("prefix") or "").strip()
                    _mm2 = re.match(r"^M\s*([0-9]+(?:[.,][0-9]+)?)", _p2, re.IGNORECASE)
                    if _mm2:
                        try:
                            _tap_nominals.append(float(_mm2.group(1).replace(",", ".")))
                        except ValueError:
                            pass
                    elif _p2.upper() == "M":
                        _vv2 = _dim_value_mm(_d)
                        if _vv2:
                            _tap_nominals.append(float(_vv2))
                for _tn118 in _notes_txt118:  # §118 : « M4x0.7, prof. 8 » en note couvre le Ø3,3
                    for _mn118 in re.finditer(
                        r"(?<![A-Z0-9])M\s*([0-9]+(?:[.,][0-9]+)?)(?:\s*[x×]\s*[0-9]+(?:[.,][0-9]+)?)?",
                        _tn118, re.IGNORECASE,
                    ):
                        try:
                            _tap_nominals.append(float(_mn118.group(1).replace(",", ".")))
                        except ValueError:
                            pass
                if any(0.0 < n - diam <= 1.5 for n in _tap_nominals):
                    continue
            is_likely_tap_drill = any(abs(diam - td) <= 0.02 for td in iso_tap_drill_values)
            if is_likely_tap_drill:
                report["findings"].append({
                    "severity": "info",
                    "rule": "LIKELY_ISO_TAP_DRILL",
                    "message": (
                        f"Cylindre Ø{diam:.3f} mm non coté directement : correspond à un avant-trou métrique ISO "
                        "(M3/M4/M5/M6/M8/M10/M12), non bloquant."
                    ),
                })
            else:
                missing_diameters.append(diam)
                src_types = {
                    str(c.get("source_feature_type") or "")
                    for c in _faces_diam
                    if isinstance(c.get("diameter_mm"), (int, float))
                    and abs(float(c["diameter_mm"]) - diam) <= 0.02
                }
                is_fillet = bool(src_types) and all("Fillet" in t or "Round" in t for t in src_types)
                if is_fillet or _bend_inner83:
                    msg = f"Il manque la cote du rayon R{diam/2.0:.2f} mm sur le plan."
                else:
                    # A tapped hole's missing cote is the THREAD callout,
                    # never its pre-drill Ø (« Trou taraudé G1/81 » → the
                    # plan must carry « G1/8 », not « Ø8.80 »).
                    _is_tap_face = False
                    _tap_desig: str | None = None
                    for c in _faces_diam:
                        if not isinstance(c.get("diameter_mm"), (int, float)):
                            continue
                        if abs(float(c["diameter_mm"]) - diam) > 0.02:
                            continue
                        _fn_g = str(c.get("source_feature_name") or "")
                        if re.search(r"taraud|\btap", _fn_g, re.IGNORECASE):
                            _is_tap_face = True
                            _d_g = _g_thread_designation(_fn_g)
                            if not _d_g:
                                _mm_g = re.search(r"M\d+(?:[.,]\d+)?", _fn_g)
                                if _mm_g:
                                    _d_g = _norm_thread_nominal(_mm_g.group(0))
                            if _d_g:
                                _tap_desig = _d_g
                                break
                    if _is_tap_face:
                        _suffix = f" {_tap_desig}" if _tap_desig else ""
                        msg = f"Il manque la cote du taraudage{_suffix} sur le plan."
                    else:
                        # Model cosmetic thread on this very face (« pièce
                        # test 2-4 »: filetage M6 de l'arbre Ø6): the plan
                        # must carry the thread designation, not a bare Ø.
                        _ct_hit = None
                        for _ct in model_threads:
                            _ctd = _thread_nominal_mm(_ct)
                            if _ctd is not None and abs(_ctd - diam) <= 0.05:
                                _ct_hit = _ct
                                break
                        if _ct_hit is not None:
                            _desig_ct = _thread_designation_from_entry(_ct_hit, diam)
                            if _plan_has_thread_cote(_desig_ct, _thread_nominal_mm(_ct_hit), dims, _notes_txt118):  # §118 : en cote ou en note
                                msg = None
                            else:
                                msg = f"Il manque la cote du filetage {_desig_ct} sur le plan."
                        else:
                            msg = f"Il manque la cote du diamètre Ø{diam:.2f} mm sur le plan."
                if msg is not None:
                    report["findings"].append({
                        "severity": "warning" if downgrade_machined_errors else "error",
                        "rule": "CYLINDER_DIAMETER_MISSING",
                        "message": msg,
                    })

    # --- §81 terrain test2/test1 : double Ø rendu, notes dupliquées ---
    # « ØØ4,4 » / « ØØ10 » (PNG, préfixe Ø forcé devant <MOD-DIAM>)
    # passaient inaperçus ; les ~17 notes « UPE 140 » orphelines non
    # plus (le jeton présent suffisait à PROFILE_NAME_MISSING).
    _dd_seen81 = set()
    for _d81 in dims:
        _tps81 = _d81.get("display_text_parts") or {}
        _txts81 = [str(_tps81.get(_k81) or "")
                   for _k81 in ("prefix", "suffix", "callout_above", "callout_below")]
        _ev81 = _d81.get("display_text_part_evidence") or {}
        if isinstance(_ev81, dict):
            for _evv81 in _ev81.values():
                if isinstance(_evv81, dict) and isinstance(_evv81.get("text"), str):
                    _txts81.append(_evv81["text"])
        for _tx81 in _txts81:
            if _tx81.count("Ø") + _tx81.count("<MOD-DIAM>") > 1:
                _v81 = _dim_value_mm(_d81)
                _cle81 = (_d81.get("view"), _v81)
                if _cle81 in _dd_seen81:
                    break
                _dd_seen81.add(_cle81)
                report["findings"].append({
                    "severity": "error", "rule": "DOUBLE_DIAMETER_SYMBOL",
                    "message": (
                        f"Cote en double Ø (« {_tx81.strip()} »)"
                        + (f" sur {_v81:.2f} mm" if _v81 is not None else "")
                        + f" dans « {_d81.get('view') or '?'} » : préfixe "
                        "Ø superflu devant le symbole diamètre de SolidWorks."
                    ),
                })
                break
    _notes81: dict = {}
    for _n81 in notes:
        if not isinstance(_n81, dict):
            continue
        _tx81 = " ".join(str(_n81.get("text") or "").split())
        if not _tx81:
            continue
        _cle81 = (_tx81.casefold(), str(_n81.get("view") or ""))
        _notes81.setdefault(_cle81, [0, _tx81])
        _notes81[_cle81][0] += 1
    for (_ct81, _vue81), (_nb81, _tx81) in sorted(_notes81.items()):
        if _nb81 >= 2 and len(_tx81) >= 2:
            report["findings"].append({
                "severity": "warning", "rule": "DUPLICATE_NOTE_TEXT",
                "message": (
                    f"Note « {_tx81} » répétée {_nb81} fois dans "
                    f"« {_vue81 or '?'} » : doublons à supprimer "
                    "(une seule note rattachée à la pièce)."
                ),
            })

    # --- Lot probe 2-4 : filetages du modèle, chanfreins, rayons, axe ---
    # Dormant without the new probe evidence (old extractions, corpus):
    # model_cosmetic_threads / conical_faces / toroidal_faces absent and
    # view_line_evidence without centerline collections -> no findings.

    # Thread LENGTH of a modelled cosmetic thread (« pièce test 2-4 »:
    # l'arbre est coté 8 au total, le filetage M6 court sur 7.2).
    for _ct in model_threads:
        _desig_ct = _thread_designation_from_entry(_ct, None)
        _ctd = _thread_nominal_mm(_ct)
        if not _desig_ct or _ctd is None:
            continue
        # §77 : filetage traversant (end_condition SW 1 = ThroughAll) —
        # aucune longueur à coter, on ne réclame rien.
        if _ct.get("end_condition") == 1:
            continue
        _face = None
        for _c in cylinders:
            if (
                isinstance(_c.get("diameter_mm"), (int, float))
                and abs(float(_c["diameter_mm"]) - float(_ctd)) <= 0.05
                and isinstance(_c.get("axis"), (list, tuple))
                and len(_c["axis"]) == 3
            ):
                _face = _c
                break
        if _face is None:
            # Internal thread: nominal Ø != drill Ø — the tap-depth rule
            # already owns it (MACHINING_DEPTH_MISSING).
            continue
        _ax_dom = max(range(3), key=lambda _i: abs(float(_face["axis"][_i])))
        # Either length coted is enough: the modelled blind depth
        # (« pièce test 2-4 »: 3.0 lu dans le modèle) or the dressed
        # face length (7.2) — the plan may legitimately dimension one.
        _lens: list[float] = []
        _blind = _ct.get("blind_depth_mm")
        if isinstance(_blind, (int, float)) and _blind > 0:
            _lens.append(float(_blind))
        _box = _face.get("face_box_size_mm") or []
        if len(_box) == 3 and float(_box[_ax_dom]) > 0:
            _lens.append(float(_box[_ax_dom]))
        if not _lens:
            continue
        _pool_len = _pinned_by_axis[_ax_dom] + _axisless_vals
        _pool_len = _pool_len + _note_longueurs118(_desig_ct, _notes_txt118)  # §118 : repli note §112
        _pool_len = _pool_len + _note_profs118.get(  # §315 : ↧ en texte de cote
            _norm_thread_nominal(_desig_ct) or "", [])
        if not any(_value_present(_l, _pool_len) for _l in _lens):
            report["findings"].append({
                "severity": "warning" if downgrade_machined_errors else "error",
                "rule": "THREAD_LENGTH_MISSING",
                "message": f"La longueur du filetage {_desig_ct} n'est pas cotée sur le plan.",
            })

    # Chamfers (conical faces from Chamfer features; drill-point and
    # countersink cones from HoleWzd stay out of scope).
    _chamfer_legs_done: set[float] = set()
    for _cone in model_geom.get("conical_faces") or []:
        _fid = f"{_cone.get('source_feature_type') or ''} {_cone.get('source_feature_name') or ''}"
        if not re.search(r"chamfer|chanfrein", _fid, re.IGNORECASE):
            continue
        _box = _cone.get("face_box_size_mm") or []
        if len(_box) != 3:
            continue
        _ax_c = _cone.get("axis")
        if isinstance(_ax_c, (list, tuple)) and len(_ax_c) == 3:
            try:
                _adom = max(range(3), key=lambda _i: abs(float(_ax_c[_i])))
                _leg = float(_box[_adom])
            except (TypeError, ValueError):
                continue
        else:
            _leg = float(min(_box))
        if _leg <= 0:
            continue
        _key = round(_leg, 2)
        if _key in _chamfer_legs_done:
            continue
        _chamfer_legs_done.add(_key)
        if not _value_present(_leg, dim_values_mm):
            # Angle cote (« pièce test 2-6 »: appel Øx45° dont la valeur
            # stockée est l'angle en radians, supplémentaire 135° =
            # π − demi-angle du cône). « Øx45° » cote le chanfrein.
            _angle_coted = False
            _ha = _cone.get("half_angle_rad")
            if isinstance(_ha, (int, float)):
                for _d in dims:
                    if _d.get("dimension_type_code") not in (3, -1) and _d.get("model_dimension_type_code") != 1:
                        continue
                    _raw = _d.get("system_value")
                    if not isinstance(_raw, (int, float)):
                        continue
                    _rawf = float(_raw)
                    _rad = _rawf if _rawf <= 3.15 else (math.radians(_rawf) if _rawf <= 360.0 else None)
                    if _rad is None:
                        continue
                    if abs(_rad - float(_ha)) <= 0.01 or abs(_rad - (math.pi - float(_ha))) <= 0.01:
                        _angle_coted = True
                        break
            if not _angle_coted:
                # Appel « Ø × angle » (§59) : valeur = diamètre
                # d'embouchure et angle en texte de la cote.
                _rref_c = _cone.get("reference_radius_mm")
                _ha2_c = _cone.get("half_angle_rad")
                if isinstance(_rref_c, (int, float)) and isinstance(_ha2_c, (int, float)) and _ha2_c > 0:
                    # §81 : embouchure = petit OU grand rayon de la
                    # bande (boîte transverse) selon externe/interne —
                    # l'ancien calcul unique r_ref + jambe*tan valait
                    # Ø7,6 pour le chanfrein Ø4,4 externe du test2.
                    _mouths_c = [2.0 * (float(_rref_c) + _leg * math.tan(float(_ha2_c)))]
                    if len(_box) == 3:
                        _trans_c = [float(_box[_kk]) for _kk in range(3) if _kk != _adom]
                        if _trans_c and max(_trans_c) > 0:
                            _rmax_c = max(_trans_c) / 2.0
                            _rmin_c = max(0.0, _rmax_c - _leg * math.tan(float(_ha2_c)))
                            _mouths_c += [2.0 * _rmin_c, 2.0 * _rmax_c]
                    _ang_c = math.degrees(float(_ha2_c))
                    for _d in dims:
                        _v_c = _dim_value_mm(_d)
                        if _v_c is None or not any(
                                abs(float(_v_c) - _mm_c) <= TOL_MM for _mm_c in _mouths_c):
                            continue
                        _tp_c = _d.get("display_text_parts") or {}
                        _joined_c = " ".join(str(_tp_c.get(k) or "") for k in ("prefix", "suffix", "callout_above", "callout_below", "text"))  # §315 : partie 0
                        for _m_c in re.finditer(r"(\d+(?:[.,]\d+)?)\s*°", _joined_c):
                            _av_c = float(_m_c.group(1).replace(",", "."))
                            if abs(_av_c - _ang_c) <= 0.6 or abs(_av_c - (180.0 - _ang_c)) <= 0.6:
                                _angle_coted = True
                                break
                        if _angle_coted:
                            break
            if not _angle_coted:
                # §315 (terrain run-312, 4161 « C0.5 » signalé des deux
                # côtés) : notation jambe×angle en texte de cote
                # (type10 inclus) ou de note — la forme d'appel maison.
                _ha315 = _cone.get("half_angle_rad")
                if isinstance(_ha315, (int, float)) and float(_ha315) > 0:
                    _ang315 = math.degrees(float(_ha315))
                    for _tx315 in list(_dim_txts315) + list(_notes_txt118):
                        for _mn315 in re.finditer(
                                r"(?<![0-9])(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*°",
                                str(_tx315)):
                            _lg315 = float(_mn315.group(1).replace(",", "."))
                            _ag315 = float(_mn315.group(2).replace(",", "."))
                            if (abs(_lg315 - float(_leg)) <= TOL_MM
                                    and (abs(_ag315 - _ang315) <= 0.6
                                         or abs(_ag315 - (180.0 - _ang315)) <= 0.6)):
                                _angle_coted = True
                                break
                        if _angle_coted:
                            break
                        _cpat315 = (r"C\s*" + re.escape(_fmt_g(_leg)).replace(
                            r"\.", "[.,]") + r"(?![0-9])")
                        if re.search(_cpat315, str(_tx315)):
                            _angle_coted = True
                            break
            if not _angle_coted:
                report["findings"].append({
                    "severity": "warning" if downgrade_machined_errors else "error",
                    "rule": "CHAMFER_DIMENSION_MISSING",
                    "message": f"Il manque la cote du chanfrein C{_fmt_g(_leg)} sur le plan.",
                })

    # Fillets on revolved edges (toroidal faces; straight-edge fillets
    # are cylindrical and already handled in the diameter loop).
    _fillet_r_done: set[float] = set()
    for _tor in model_geom.get("toroidal_faces") or []:
        _fid = f"{_tor.get('source_feature_type') or ''} {_tor.get('source_feature_name') or ''}"
        if not re.search(r"fillet|round|congé|arrondi", _fid, re.IGNORECASE):
            continue
        _r = _tor.get("minor_radius_mm")
        if not (isinstance(_r, (int, float)) and _r > 0):
            _box = _tor.get("face_box_size_mm") or []
            if len(_box) != 3:
                continue
            _r = float(min(_box))
        _key = round(float(_r), 2)
        if _key in _fillet_r_done:
            continue
        _fillet_r_done.add(_key)
        # Radius cote only: a coincidental linear dim at 2R (« pièce
        # test 2-4 »: la rainure 2.0 masquait le conge R1) must not cover it.
        if not _value_present(float(_r), dim_values_mm):
            report["findings"].append({
                "severity": "warning" if downgrade_machined_errors else "error",
                "rule": "FILLET_DIMENSION_MISSING",
                "message": f"Il manque la cote du rayon R{_fmt_g(float(_r))} sur le plan.",
            })

    # Revolved part: axis line (trait d'axe) required on longitudinal
    # views (« pièce test 2-4 »). Dormant unless centerline collections
    # were actually read (status returned/partial/empty).
    _vl_recs = data.get("view_line_evidence") or []
    if _vl_recs and cylinders:
        _coax_ok = [
            _c
            for _c in cylinders
            if isinstance(_c.get("axis"), (list, tuple))
            and len(_c["axis"]) == 3
            and isinstance(_c.get("origin_mm"), (list, tuple))
            and len(_c["origin_mm"]) == 3
            and isinstance(_c.get("diameter_mm"), (int, float))
        ]
        if _coax_ok:
            _big = max(_coax_ok, key=lambda _c: float(_c["diameter_mm"]))
            try:
                _coax_rev = [_c for _c in _coax_ok if _axes_coaxial(_big, _c)]

                def _is_revolution_face(_c: dict) -> bool:
                    import unicodedata

                    def _fold(_t: str) -> str:
                        return "".join(
                            ch
                            for ch in unicodedata.normalize("NFKD", _t)
                            if not unicodedata.combining(ch)
                        ).lower()

                    return (
                        "revol" in _fold(str(_c.get("source_feature_type") or ""))
                        or "revol" in _fold(str(_c.get("source_feature_name") or ""))
                    )

                # A coaxial pair alone does NOT make a revolved part: a
                # counterbored/tapped hole on a prismatic block also has
                # coaxial faces (« 24-019-4116 »: Ø4 + M3 coaxial, bloc
                # prismatique -> faux trait d'axe exige). A true revolved
                # part carries several faces born from a Revolution
                # feature (« pièce test 2-4/2-5 »: 4 faces Révolution1).
                _rev_face_count = sum(
                    1 for _c in _coax_rev if _is_revolution_face(_c)
                )
                _rev_axis = (
                    max(range(3), key=lambda _i: abs(float(_big["axis"][_i])))
                    if len(_coax_rev) >= 2 and _rev_face_count >= 2
                    else None
                )
            except (TypeError, ValueError, KeyError):
                _rev_axis = None
            if _rev_axis is not None:
                for _rec in _vl_recs:
                    if not isinstance(_rec, dict):
                        continue
                    _cl = _rec.get("centerlines")
                    if not isinstance(_cl, dict):
                        continue
                    # "null_return": SolidWorks returns None when the
                    # view holds no centerline (« pièce test 2-4 » retour
                    # Windows) — collected, and empty.
                    if _cl.get("status") not in ("returned", "partial", "empty", "null_return"):
                        continue
                    if int(_cl.get("annotation_count") or 0) > 0:
                        continue
                    _vname = str(_rec.get("view") or "")
                    _longitudinal = any(
                        str(_d.get("view") or "") == _vname
                        and (_sg := _dim_geom_segment_checked(_d)) is not None
                        and _sg[0] == _rev_axis
                        for _d in dims
                    )
                    if not _longitudinal:
                        # Vue longitudinale aussi lue par la cote de
                        # longueur/profondeur d'un filetage cosmetique
                        # (« pièce test 2-6 »: les cotes de la vue du
                        # dessus n'ont aucune géométrie d'extrémités,
                        # mais la longueur 3,0 du M6 n'a de sens qu'en
                        # vue longitudinale — une vue en bout ne cote
                        # que le diamètre nominal).
                        _thread_blinds = [
                            float(_ct["blind_depth_mm"])
                            for _ct in model_threads
                            if isinstance(_ct.get("blind_depth_mm"), (int, float))
                            and _ct["blind_depth_mm"] > 0
                        ]
                        for _d in dims:
                            if str(_d.get("view") or "") != _vname:
                                continue
                            if not _is_cosmetic_thread_dim(_d):
                                continue
                            _parts_tl = _d.get("display_text_parts") or {}
                            _pfx_tl = str(_parts_tl.get("prefix") or "") if isinstance(_parts_tl, dict) else ""
                            if (
                                _d.get("diametric")
                                or _d.get("dimension_type_code") in (3, 4, 5)
                                or "<MOD-DIAM>" in _pfx_tl
                                or "Ø" in _pfx_tl
                                or "⌀" in _pfx_tl
                            ):
                                continue
                            _v_tl = _dim_value_mm(_d)
                            if _v_tl is not None and any(
                                abs(float(_v_tl) - _b) <= max(TOL_MM, 0.05)
                                for _b in _thread_blinds
                            ):
                                _longitudinal = True
                                break
                    if _longitudinal:
                        # §83 (ref test2) : le trait d'axe de la vue
                        # longitudinale est confondu avec la ligne de
                        # coupe (coupe longitudinale par l'axe) — il
                        # n'est pas lisible comme centerline séparée
                        # (GetCenterLines ne la remonte pas) mais la
                        # coupe dérivée porte ses traits d'axe :
                        # l'axe EST indiqué, pas de défaut.
                        # Couverture : autre vue avec traits d'axe ET
                        # longitudinale (coupe renommée possible —
                        # « pièce test 2-6 » : coupe = plan1, aucun nom
                        # « coupe »), ou nom de coupe explicite.
                        def _vue_couvre83(_r83):
                            if not isinstance(_r83, dict):
                                return False
                            _vn83 = str(_r83.get("view") or "")
                            if _vn83 == _vname:
                                return False
                            _cl83 = _r83.get("centerlines")
                            if not (isinstance(_cl83, dict)
                                    and int(_cl83.get("annotation_count") or 0) > 0):
                                return False
                            if ("coupe" in _vn83.casefold()
                                    or "section" in _vn83.casefold()):
                                return True
                            return any(
                                str(_d83.get("view") or "") == _vn83
                                and (_sg83 := _dim_geom_segment_checked(_d83)) is not None
                                and _sg83[0] == _rev_axis
                                for _d83 in dims)
                        _sec83 = any(_vue_couvre83(_r83) for _r83 in _vl_recs)
                        if _sec83:
                            report["findings"].append({
                                "severity": "info",
                                "rule": "AXIS_LINE_COVERED_BY_SECTION",
                                "message": (
                                    f"Sur la vue '{_vname}', le trait d'axe est confondu "
                                    "avec la ligne de coupe (coupe longitudinale) ; "
                                    "l'axe est indiqué dans la vue en coupe dérivée."
                                ),
                            })
                        else:
                            report["findings"].append({
                                "severity": "warning" if downgrade_machined_errors else "error",
                                "rule": "REVOLUTION_AXIS_LINE_MISSING",
                                "message": f"Sur la vue '{_vname}', il manque le trait d'axe : la pièce est de révolution, il faut indiquer son axe de révolution.",
                            })

    # Phase 2: Coplanar planes
    planes = model_geom.get("planar_faces") or []
    coplanar_groups = _cluster_coplanar_planes(planes)

    report["phase_3d_checks"] = {
        "model_file_name": model_geom.get("model_file_name"),
        "bounding_box_sorted_desc_mm": bbox_sizes,
        "bounding_box_missing_mm": bbox_missing,
        "cylindrical_face_count": len(cylinders),
        "coaxial_axis_group_count": len(coaxial_groups),
        "unique_cylinder_diameters_mm": unique_diameters,
        "missing_cylinder_diameters_mm": missing_diameters,
        "planar_face_count": len(planes),
        "coplanar_plane_group_count": len(coplanar_groups),
        "sketch_relation_summary": model_geom.get("sketch_relation_summary") or {},
    }

    if len(coaxial_groups) < len(cylinders):
        report["findings"].append({
            "severity": "info",
            "rule": "COAXIAL_GROUPING_APPLIED",
            "message": (
                f"{len(cylinders)} faces cylindriques regroupées en {len(coaxial_groups)} axes coaxiaux "
                "(aucun entraxe exigé entre cylindres coaxiaux)."
            ),
        })
    if len(coplanar_groups) < len(planes):
        report["findings"].append({
            "severity": "info",
            "rule": "COPLANAR_GROUPING_APPLIED",
            "message": (
                f"{len(planes)} faces planes regroupées en {len(coplanar_groups)} plans coplanaires "
                "(une seule cote de hauteur couvre le groupe)."
            ),
        })

    gdt_summary, gdt_findings = _analyze_gtols_and_datums(data)
    report["gdt_summary"] = gdt_summary
    report["findings"].extend(gdt_findings)
    report["findings"].extend(_check_iso2768m_redundant_tolerances(dims))
    report["findings"].extend(_check_material_treatment_compatibility(model_geom))
    _size_xyz = (model_geom.get("bounding_box") or {}).get(
        "size_xyz_mm"
    ) or []
    report["findings"].extend(
        _check_overdimensioning_chains(dims, _size_xyz)
    )
    # Commercial / extruded profile rule (e.g. Bosch 45x45, IPN 80, tubes):
    # require profile name note on drawing, suppress raw section BBox/cylinder errors.
    profile_names = model_geom.get("profile_names") or []
    if profile_names:
        all_note_texts: list[str] = []
        for view_ev in data.get("annotation_view_evidence") or []:
            for ann in view_ev.get("annotations") or []:
                all_note_texts.extend(_extract_texts_from_annotation(ann))
        for sf_note in (data.get("gdt_evidence") or {}).get("sheet_format_notes") or []:
            all_note_texts.append(str(sf_note))
        norm_notes = re.sub(r"[\s×xX_-]+", "", " ".join(all_note_texts)).lower()
        found_profile = False
        _desig_re = re.compile(
            r"(?:ipn|ipe|hea|heb|upe|upn|uap|bosch|tube|corni[èe]re|profil[ée]?)\s*[\dx×X./-]+",
            re.IGNORECASE,
        )
        for pname in profile_names:
            cleaned_p = re.sub(r"\s*\(\d+\)\s*$", "", str(pname))
            cleaned_p = re.sub(r"<[^>]+>", "", cleaned_p)
            norm_p = re.sub(r"[\s×xX_-]+", "", cleaned_p).lower()
            if norm_p and norm_p in norm_notes:
                found_profile = True
                break
            # Also match just the profile designation token (e.g. 'UPE 140' inside 'Poutrelle upe 140(1)')
            for m in _desig_re.findall(cleaned_p):
                norm_m = re.sub(r"[\s×xX_-]+", "", m).lower()
                if len(norm_m) >= 3 and norm_m in norm_notes:
                    found_profile = True
                    break
            if found_profile:
                break
        if not found_profile:
            display_names: list[str] = []
            for pname in profile_names:
                cleaned_p = re.sub(r"\s*\(\d+\)\s*$", "", str(pname))
                cleaned_p = re.sub(r"<[^>]+>", "", cleaned_p).strip()
                m_desig = _desig_re.search(cleaned_p)
                display_names.append(m_desig.group(0).upper() if m_desig else cleaned_p)
            joined = ", ".join(f"'{p}'" for p in display_names)
            report["findings"].append({
                "severity": "error",
                "rule": "PROFILE_NAME_MISSING",
                "message": (
                    f"Le profilé ({joined}) détecté dans le modèle 3D n'apparaît pas en note sur le plan : "
                    "ajoute le nom du profilé (Bulle --> propriété personnalisée --> Description)."
                ),
            })
        # 100% deterministic feature-origin rule via IFace2.GetFeature():
        # suppress CYL_DIAMETER_MISSING ONLY for diameters whose faces ALL originate
        # from WeldMemberFeat (raw extruded profile). EVERY face from any machining
        # feature (cut, hole, thread, pocket, fillet, chamfer — any size/orientation)
        # is ALWAYS checked.
        bbox = model_geom.get("bounding_box") or {}
        xyz = bbox.get("size_xyz_mm") or []
        by_diam: dict[float, list[bool]] = {}
        for c in model_geom.get("cylindrical_faces") or []:
            d_mm = c.get("diameter_mm")
            if isinstance(d_mm, (int, float)):
                key_d = round(float(d_mm), 3)
                by_diam.setdefault(key_d, []).append(bool(c.get("is_from_profile_feature")))
        profile_only_diams: set[float] = {
            d_mm for d_mm, flags in by_diam.items() if flags and all(flags)
        }

        def _is_suppressed_profile_finding(f: dict[str, Any]) -> bool:
            rule = f.get("rule")
            if rule in ("BBOX_DIM_MISSING", "BBOX_POSSIBLE_SUM"):
                # §83/§86 (ref : ligne §83 supprimait même sans note de
                # désignation — run B+C test1 : bulle jamais créée mais
                # suppression appliquée quand même) : la section du
                # profilé standard est couverte par sa désignation
                # UNIQUEMENT si la note existe réellement sur le plan.
                return bool(found_profile)
            if rule == "CYLINDER_DIAMETER_MISSING" and profile_only_diams:
                m_d = re.search(r"Ø(\d+(?:\.\d+)?)", str(f.get("message") or ""))
                if m_d:
                    val = float(m_d.group(1))
                    if any(abs(val - ld) <= 0.02 for ld in profile_only_diams):
                        return True
            return False

        report["findings"] = [
            f for f in report["findings"] if not _is_suppressed_profile_finding(f)
        ]
        raw_sizes = bbox.get("size_sorted_desc_mm") or xyz
        sizes = [float(x) for x in raw_sizes if isinstance(x, (int, float))]
        if sizes:
            prof_len = max(sizes)
            if not _value_present(prof_len, dim_values_mm):
                report["findings"].append({
                    "severity": "error",
                    "rule": "PROFILE_LENGTH_MISSING",
                    "message": (
                        f"Il manque la longueur de coupe du profilé ({prof_len:.2f} mm) sur le plan."
                    ),
                })

    # Blind machining depth check (HoleWzd / ICE / Cut — skips ThroughAll)
    for md in model_geom.get("machining_depths") or []:
        depth_mm = md.get("depth_mm")
        fname = str(md.get("feature_name") or md.get("feature_type") or "usinage")
        if not isinstance(depth_mm, (int, float)) or depth_mm <= 0:
            continue
        if not _value_present(float(depth_mm), dim_values_mm):
            # Also check text callouts containing '↧ <depth>'
            found_in_text = False
            for _d in dims:
                _tp = _d.get("display_text_parts") or {}
                _joined = " ".join(str(_tp.get(k) or "") for k in ("prefix", "suffix", "callout_above", "callout_below"))
                if re.search(rf"(?:↧|prof|depth)?\s*{re.escape(f'{depth_mm:g}')}", _joined, re.IGNORECASE):
                    found_in_text = True
                    break
            if not found_in_text and any(  # §118 : « prof. 8 » lu en note d'appel
                abs(_pv118 - float(depth_mm)) <= TOL_MM for _pv118 in _note_profs_all118
            ):
                found_in_text = True
            if not found_in_text:
                _lbl_m = _feat_label(None, fname, "", False, _thread_lbl)
                report["findings"].append({
                    "severity": "error",
                    "rule": "MACHINING_DEPTH_MISSING",
                    "message": f"Pour {_lbl_m} il manque la profondeur Z.",
                    "_feature": _lbl_m,
                })

    # Build linear-only dimension values so a diameter like Ø30 never masks a missing linear position of 30 mm.
    # Axis-aware pools: a cote whose endpoint geometry pins it to one axis
    # (span == value) positions ONLY that axis; cotes without usable
    # geometry (older extractions) stay axis-less, available everywhere.
    linear_only_values_mm: list[float] = []
    linear_only_by_axis: dict[int, list[float]] = {0: [], 1: [], 2: []}
    axisless_linear_values_mm: list[float] = []
    for _d in dims:
        _parts = _d.get("display_text_parts") or {}
        _pfx = str(_parts.get("prefix") or "")
        if (
            _d.get("diametric")
            or _d.get("dimension_type_code") in (3, 4, 5)
            or "<MOD-DIAM>" in _pfx
            or "Ø" in _pfx
            or "⌀" in _pfx
            or _pfx.strip().startswith("R")
        ):
            continue
        # Thread designations (M45x1.5 stores value 45, '4x M5-6H' stores
        # 4.2) are NOT linear position cotes — keep them out of the pool.
        _joined_tp = " ".join(
            str(_parts.get(k) or "")
            for k in ("prefix", "suffix", "callout_above", "callout_below")
        )
        if re.search(r"M\s*[0-9]|6H|HOLE-DEPTH|MOD-DEEP|↧", _joined_tp, re.IGNORECASE):
            continue
        _v = _dim_value_mm(_d)
        if _v is not None:
            linear_only_values_mm.append(_v)
            _seg_lin = _dim_geom_segment_checked(_d)
            if _seg_lin is None:
                axisless_linear_values_mm.append(_v)
            else:
                linear_only_by_axis[_seg_lin[0]].append(_v)

    # Q5: depths attached to a cosmetic thread entity — the plan cotes the
    # THREAD depth on the thread itself (↧ or plain) while the model stores
    # the deeper drill. The extraction carries cosmetic-thread entities as
    # attached_entities type_name == 'cosmetic_thread'.
    thread_depth_values_mm: list[float] = []
    for _d in dims:
        if any(
            (a or {}).get("type_name") == "cosmetic_thread"
            for a in (_d.get("attached_entities") or [])
        ):
            _v = _dim_value_mm(_d)
            if _v is not None:
                thread_depth_values_mm.append(_v)
    # Q2a: angle cotes (dimension code 3, radians) — the plan positions
    # arcs / circular patterns by angle instead of linear distances.
    _has_angle_dims = any(d.get("dimension_type_code") == 3 for d in dims)
    # Coordinates of feature ends already positioned on an axis (any frame):
    # chain references (Q3) and the slot-entraxe derivation reuse them
    # without double-consuming cotes.
    _sat_end_coords: dict[int, list[float]] = {0: [], 1: [], 2: []}

    # Hole / machining cylinder positioning check against part bounding box edges
    bbox_pos = model_geom.get("bounding_box") or {}
    bmin = bbox_pos.get("min_mm") or []
    bmax = bbox_pos.get("max_mm") or []
    if len(bmin) == 3 and len(bmax) == 3:
        # One position finding per diameter value (legacy behaviour: a bolt
        # pattern of 30 identical holes must not flood the report).
        checked_pos_diams: set[float] = set()
        # Deferred per-group results: direct evaluation first, then the
        # chain fixpoint (Q3), then one emission per diameter (Q4).
        _pending: list[dict[str, Any]] = []
        # Per-axis AVAILABLE cote instances (multiset): a cote value is
        # consumed only once per axis, so a 30 mm cote that positions a hole
        # on X can never silently also position a slot on Y-of-another-feature
        # — while two features that both sit e.g. 100 mm from the same edge
        # are each satisfied when the plan holds TWO 100 mm cotes. Independent
        # per axis: a cote consumed on X stays available on Y.
        avail_by_axis: dict[int, list[float]] = {
            i: list(linear_only_by_axis[i]) + list(axisless_linear_values_mm)
            for i in range(3)
        }
        # Distances already satisfied per axis (frame + value): a cote
        # legitimately positions EVERY feature lying on the same reference
        # line (collinear holes, seed + circular-pattern instances) —
        # sharing prevents 'the plan HAS the cote' false positives when one
        # physical dimension is claimed by several feature groups.
        satisfied_dist_by_axis: dict[int, list[tuple[str, float]]] = {
            0: [], 1: [], 2: []
        }
        # Group cylinders by feature: a slot has two cylindrical ends but is
        # ONE feature — it must be checked once, not once per end.
        _feat_groups: dict[str, list[dict[str, Any]]] = {}
        _axis_group_reps: list[tuple[str, dict[str, Any]]] = []
        for c in model_geom.get("cylindrical_faces") or []:
            if c.get("is_from_profile_feature"):
                continue
            src_t = str(c.get("source_feature_type") or "")
            if "Fillet" in src_t or "Round" in src_t:
                continue
            d_mm = c.get("diameter_mm")
            orig = c.get("origin_mm") or []
            ax = c.get("axis") or []
            if not isinstance(d_mm, (int, float)) or len(orig) != 3 or len(ax) != 3:
                continue
            # One group per FEATURE (unique name): a counterbore stack shares
            # its position cotes. When the extraction predates
            # source_feature_name (null), fall back to COAXIAL grouping so
            # the faces of one hole stack still share their cotes, while
            # unrelated parallel holes are never merged.
            _fname = str(c.get("source_feature_name") or "").strip()
            if _fname:
                _gkey = _fname
            else:
                _gkey = None
                for _gk, _rep in _axis_group_reps:
                    try:
                        if _axes_coaxial(_rep, c):
                            _gkey = _gk
                            break
                    except Exception:
                        pass
                if _gkey is None:
                    _gkey = f"_axis_{len(_axis_group_reps)}"
                    _axis_group_reps.append((_gkey, c))
            _feat_groups.setdefault(_gkey, []).append(c)
        for _gkey, group in _feat_groups.items():
            c0 = group[0]
            d_mm = c0.get("diameter_mm")
            src_t = str(c0.get("source_feature_type") or "")
            d_key = round(float(d_mm), 2)
            if d_key in checked_pos_diams:
                continue
            # A real hole (HoleWzd) sitting on a bbox edge is legitimately
            # positioned by that edge → no dimension needed on that axis.
            # A slot / pocket / cut-extrude can sit ANYWHERE on the part →
            # both perpendicular axes always require an explicit dimension.
            is_hole = (src_t == "HoleWzd")
            # Axes to check = union of perpendicular axes across all ends.
            # For each such axis, the feature is positioned if ANY end has a
            # matching cote (the two ends of a slot share the same cotes).
            axes_to_check: set[int] = set()
            for c in group:
                ax = c.get("axis") or []
                for i in range(3):
                    if abs(float(ax[i])) <= 0.9:
                        axes_to_check.add(i)
            if _POS_TRACE:
                print(f" GRP {_gkey} Ø{d_mm} type={src_t} ends={len(group)}")
            _axis_res: dict[int, dict[str, Any]] = {}
            _axis_end_coords: dict[int, list[float]] = {}
            # --- Bolt-circle / pitch-circle reference (Fix B): the plan
            # positions such features by a DIAMETRIC cote (4x M8 on Ø88,
            # Ø60 pitch circles, ...) instead of linear distances. If a
            # feature end sits at radius ≈ Ø/2 (or ≈ R) from the bbox
            # centre in the plane perpendicular to its axis, both axes
            # pass and NO linear cote is consumed (linear dims stay
            # available for the features that really need them).
            _bolt_ok = False
            _ax0 = group[0].get("axis") or [0.0, 0.0, 1.0]
            _perp = [k for k in range(3) if abs(float(_ax0[k])) <= 0.9]
            if len(_perp) == 2:
                _ctr = tuple(
                    (float(bmin[k]) + float(bmax[k])) / 2.0 for k in range(3)
                )
                for _cc in group:
                    _o = _cc.get("origin_mm") or []
                    if len(_o) != 3:
                        continue
                    _rad = math.hypot(
                        float(_o[_perp[0]]) - _ctr[_perp[0]],
                        float(_o[_perp[1]]) - _ctr[_perp[1]],
                    )
                    if any(
                        abs(_rad - _v / 2.0) <= TOL_MM for _v in _hoist_diam_mm
                    ) or any(abs(_rad - _v) <= TOL_MM for _v in _hoist_radius_mm):
                        _bolt_ok = True
                        break
                if not _bolt_ok:
                    # §315 (terrain run-312, 4111 : pitch Ø59,1/120°
                    # de centre décalé du centre de la boîte englobante —
                    # « position en Y manquante » sur les DEUX plans) :
                    # centre du motif lui-même — extrémités équiradiales
                    # adossées à une cote Ø/R du plan.
                    _mpts315 = []
                    for _cc315 in group:
                        _o315 = _cc315.get("origin_mm") or []
                        if len(_o315) == 3:
                            _mpts315.append((float(_o315[_perp[0]]),
                                             float(_o315[_perp[1]])))
                    _ctr315 = None
                    if len(_mpts315) == 2:
                        _ctr315 = ((_mpts315[0][0] + _mpts315[1][0]) / 2.0,
                                   (_mpts315[0][1] + _mpts315[1][1]) / 2.0)
                    elif len(_mpts315) >= 3:
                        _tri315 = False
                        for _ia315 in range(len(_mpts315)):
                            for _ib315 in range(_ia315 + 1, len(_mpts315)):
                                for _ic315 in range(_ib315 + 1, len(_mpts315)):
                                    _p1315 = _mpts315[_ia315]
                                    _p2315 = _mpts315[_ib315]
                                    _p3315 = _mpts315[_ic315]
                                    _d315 = 2.0 * (
                                        _p1315[0] * (_p2315[1] - _p3315[1])
                                        + _p2315[0] * (_p3315[1] - _p1315[1])
                                        + _p3315[0] * (_p1315[1] - _p2315[1]))
                                    if abs(_d315) < 1e-9:
                                        continue
                                    _s1315 = _p1315[0] ** 2 + _p1315[1] ** 2
                                    _s2315 = _p2315[0] ** 2 + _p2315[1] ** 2
                                    _s3315 = _p3315[0] ** 2 + _p3315[1] ** 2
                                    _ctr315 = (
                                        (_s1315 * (_p2315[1] - _p3315[1])
                                         + _s2315 * (_p3315[1] - _p1315[1])
                                         + _s3315 * (_p1315[1] - _p2315[1])) / _d315,
                                        (_s1315 * (_p3315[0] - _p2315[0])
                                         + _s2315 * (_p1315[0] - _p3315[0])
                                         + _s3315 * (_p2315[0] - _p1315[0])) / _d315)
                                    _tri315 = True
                                    break
                                if _tri315:
                                    break
                            if _tri315:
                                break
                    if _ctr315 is not None and _mpts315:
                        _rads315 = [math.hypot(_x315 - _ctr315[0],
                                               _y315 - _ctr315[1])
                                    for _x315, _y315 in _mpts315]
                        if (min(_rads315) > TOL_MM
                                and max(_rads315) - min(_rads315) <= 2.0 * TOL_MM):
                            _r315 = sum(_rads315) / len(_rads315)
                            if any(abs(2.0 * _r315 - _v) <= TOL_MM
                                   for _v in _hoist_diam_mm) or any(
                                    abs(_r315 - _v) <= TOL_MM
                                    for _v in _hoist_radius_mm):
                                _bolt_ok = True
            # Arc / circular-pattern definition (Q2a): the plan positions
            # these features by an angle cote (dimension code 3) around a
            # circle centred on the bbox centre — every end sits at the same
            # radius, so the angle IS the position and no linear distance is
            # coted (4121 slots Ø43, 4122 6×Ø5.5 at 60°, …).
            _arc_ok = False
            if _has_angle_dims and len(_perp) == 2:
                _ctr = tuple(
                    (float(bmin[k]) + float(bmax[k])) / 2.0 for k in range(3)
                )
                _ctr_set: set[tuple[float, float]] = set()
                _rads: list[float] = []
                for _cc in group:
                    _o = _cc.get("origin_mm") or []
                    if len(_o) != 3:
                        continue
                    _ctr_set.add(
                        (round(float(_o[_perp[0]]), 2),
                         round(float(_o[_perp[1]]), 2))
                    )
                    _rads.append(math.hypot(
                        float(_o[_perp[0]]) - _ctr[_perp[0]],
                        float(_o[_perp[1]]) - _ctr[_perp[1]],
                    ))
                if (
                    len(_ctr_set) >= 2
                    and len(_rads) >= 2
                    and max(_rads) - min(_rads) <= 0.5
                    and max(_rads) > 1.0
                ):
                    _arc_ok = True
            for i in sorted(axes_to_check):
                axis_ok = _bolt_ok or _arc_ok
                _axis_res.setdefault(i, {"ok": False, "nearest": float("inf")})
                _axis_end_coords[i] = [
                    float((c.get("origin_mm") or [0, 0, 0])[i])
                    for c in group
                    if len(c.get("origin_mm") or []) == 3
                    and abs(float((c.get("axis") or [0.0, 0.0, 1.0])[i])) <= 0.9
                ]
                nearest = float("inf")
                # Already positioned (bolt circle / arc / …): do NOT walk
                # the ends — a needless match would consume a cote that a
                # later group needs for its own (chain) position.
                if not axis_ok:
                    for c in group:
                        orig = c.get("origin_mm") or []
                        ax = c.get("axis") or []
                        if abs(float(ax[i])) > 0.9:
                            continue
                        dist_min = abs(float(orig[i]) - float(bmin[i]))
                        dist_max = abs(float(bmax[i]) - float(orig[i]))
                        # Many plans are dimensioned from a CENTERLINE datum
                        # (0 at the middle of the part: cotes 56.5 / 112.5 / 135
                        # from centre) → also accept the distance to the bbox
                        # centre as a position match.
                        dist_ctr = abs(
                            float(orig[i]) - (float(bmin[i]) + float(bmax[i])) / 2.0
                        )
                        # Suggest the FIRST end's distance (deterministic, matches
                        # the legacy per-cylinder message).
                        if _POS_TRACE:
                            print(f"    end org={[round(x,2) for x in orig]} ax{i} dmin={dist_min:.2f} dmax={dist_max:.2f} dctr={dist_ctr:.2f}")
                        if nearest == float("inf"):
                            # Never suggest a meaningless on-edge "0.00 mm":
                            # fall back to the opposite side's distance.
                            nearest = min(dist_min, dist_max)
                            if nearest < 0.2:
                                nearest = max(dist_min, dist_max)
                        # A hole — and since the Q1 ruling ("le bord
                        # suffit") any machining — sitting ON a bbox edge is
                        # positioned by that edge itself: the plan cotes
                        # only the other axis (open notch / edge opening,
                        # e.g. 4162 encoche Ø15).
                        if dist_min < 0.2 or dist_max < 0.2:
                            axis_ok = True
                            break
                        # Centreline / symmetry (Fix A): feature exactly on
                        # the bbox centre plane (turned coaxial parts,
                        # centred patterns) — the plan positions it by the
                        # centreline, no linear cote exists or is needed →
                        # pass this axis WITHOUT consuming any cote.
                        if dist_ctr <= TOL_MM:
                            axis_ok = True
                            break
                        # Model-origin datum frame: many plans dimension
                        # from the SolidWorks origin (datum 0 chains) which
                        # is NOT the bbox centre on asymmetric parts.
                        dist_org = abs(float(orig[i]))
                        _frames = (
                            ("min", dist_min), ("max", dist_max),
                            ("ctr", dist_ctr), ("org", dist_org),
                        )
                        # Same reference line already satisfied (same frame
                        # + value): share the cote instead of demanding a
                        # duplicate instance for every feature on that line.
                        if any(
                            any(sf == f and abs(sd - dv) <= TOL_MM
                                for sf, sd in satisfied_dist_by_axis[i])
                            for f, dv in _frames
                        ):
                            axis_ok = True
                            break
                        _avail = avail_by_axis[i]
                        _matched = next(
                            (v for v in _avail
                             if any(abs(v - dv) <= TOL_MM for _, dv in _frames)),
                            None,
                        )
                        if _matched is not None:
                            _avail.remove(_matched)  # consume ONE cote instance
                            for f, dv in _frames:
                                if abs(dv - _matched) <= TOL_MM:
                                    satisfied_dist_by_axis[i].append((f, dv))
                            axis_ok = True
                            break
                        # Tangency + radius (Q2b): the plan positions the
                        # feature with R touching the edge — a concentric
                        # face of radius r reaches this edge and r is coted
                        # (4171 encoches Ø8/Ø15 R7.5, 4141 fraisage R23).
                        if not axis_ok:
                            # Fillets/Rounds count here: the R cote of the
                            # plan IS the tangent radius (4141 Congé5 R23
                            # touches the edge at the boss position).
                            for _tf in model_geom.get("cylindrical_faces") or []:
                                if _tf.get("is_from_profile_feature"):
                                    continue
                                _to = _tf.get("origin_mm") or []
                                _td = _tf.get("diameter_mm")
                                if (
                                    len(_to) != 3
                                    or not isinstance(_td, (int, float))
                                    or float(_td) <= 0
                                ):
                                    continue
                                # Same position on the checked axis: the
                                # tangent face and the feature sit at the
                                # same distance from the edge.
                                if abs(float(_to[i]) - float(orig[i])) > 0.1:
                                    continue
                                _tr = float(_td) / 2.0
                                if (
                                    abs(dist_min - _tr) > 0.2
                                    and abs(dist_max - _tr) > 0.2
                                ):
                                    continue
                                if any(
                                    abs(_tr - _rv) <= TOL_MM
                                    for _rv in _hoist_radius_mm
                                ) or any(
                                    abs(float(_td) - _dv2) <= TOL_MM
                                    for _dv2 in _hoist_diam_mm
                                ):
                                    axis_ok = True
                                    break
                if _POS_TRACE:
                    print(f"  axis {i}: ok={axis_ok} bolt={_bolt_ok} arc={_arc_ok} nearest={nearest:.2f}")
                _axis_res[i] = {"ok": bool(axis_ok), "nearest": nearest}
                if axis_ok:
                    # Every end coordinate of this group becomes a usable
                    # chain reference on this axis (Q3).
                    _sat_end_coords[i].extend(_axis_end_coords.get(i) or [])
            _pending.append({
                "d_mm": d_mm,
                "src_t": src_t,
                "is_hole": is_hole,
                "axes": _axis_res,
                "coords": _axis_end_coords,
                "group": group,
            })

        # Q4 first: when the plan DOES carry a cote within 0.5 mm of the
        # required distance, the plan positions the feature directly —
        # report the écart as an incohérence and keep a derived chain (Q3)
        # from masking it. The bound is STRICT: a cote exactly 0.5 mm away
        # (4161: model 20.5 vs plan 20) is not this feature's cote — its
        # position then legitimately comes from the chain.
        def _near_best(_it: dict[str, Any], _i: int):
            _b = None
            for _c in _it["group"]:
                _o = _c.get("origin_mm") or []
                _axv = _c.get("axis") or []
                if len(_o) != 3 or abs(float(_axv[_i])) > 0.9:
                    continue
                _dm = abs(float(_o[_i]) - float(bmin[_i]))
                _dM = abs(float(bmax[_i]) - float(_o[_i]))
                _dc = abs(
                    float(_o[_i]) - (float(bmin[_i]) + float(bmax[_i])) / 2.0
                )
                _do = abs(float(_o[_i]))
                for _dv3 in (_dm, _dM, _dc, _do):
                    # §83 (ref test4 : perçage Ø6 « 25 » vs 24,75) : ne
                    # viser que les cotes ENCORE LIBRES — la cote 25
                    # appartient à la rainure (consommée par son groupe,
                    # ex. cyl_0011 x=25) et ne prouve aucune incohérence
                    # du perçage ; _avail est l'état après consommation.
                    for _pv in avail_by_axis[_i]:
                        _gap = abs(_dv3 - _pv)
                        if TOL_MM < _gap < 0.5 and (
                            _b is None or _gap < _b[0]
                        ):
                            _b = (_gap, _dv3, _pv)
            return _b

        for _it in _pending:
            for _i, _res in _it["axes"].items():
                if _res["ok"]:
                    continue
                _b = _near_best(_it, _i)
                if _b is not None:
                    _res["near"] = _b

        # Position by chain (Q3): a feature whose distance to a reference
        # differs from an already-positioned feature by a cote of the plan
        # (sum / difference of cotes) is positioned as well. Fixpoint: one
        # chain can unlock the next one (4114 12.5+27, 4161 8+48.5/60.5,
        # 4141 40+10, 4132 88+117.5…).
        _chain_changed = True
        while _chain_changed:
            _chain_changed = False
            for _it in _pending:
                for _i, _res in _it["axes"].items():
                    if _res["ok"] or "near" in _res:
                        continue
                    for _cv in _it["coords"].get(_i) or []:
                        for _sv in _sat_end_coords.get(_i) or []:
                            _delta = abs(float(_cv) - float(_sv))
                            if _delta < 0.05:
                                continue
                            # The delta-cote is SHARED, never consumed: a
                            # chain must not steal the instance another
                            # feature matches directly (legacy behaviour
                            # keeps every direct cote available).
                            if not any(
                                abs(v - _delta) <= TOL_MM
                                for v in avail_by_axis[_i]
                            ):
                                continue
                            satisfied_dist_by_axis[_i].append(("chain", _delta))
                            _res["ok"] = True
                            # Provenance (§56) : seule la coordonnée
                            # appariée devient une référence saturée — les
                            # autres extrémités du groupe ne le sont que si
                            # la chaîne les atteint à leur tour (sinon
                            # l'entraxe d'une rainure paraissait dérivable
                            # alors que la cote d'espacement manquait).
                            _sat_end_coords[_i].append(float(_cv))
                            _chain_changed = True
                            break
                        if _res["ok"]:
                            break

        # Emit one finding per diameter: the legacy "manque" for genuinely
        # uncoted distances; an incohérence (plan cote ≠ model distance —
        # the plan rounds its cotes for display) when the plan DOES carry a
        # near cote within 0.5 mm — the Q4 ruling.
        for _it in _pending:
            _missing_axes: list[int] = []
            _near: list[str] = []
            for _i in sorted(_it["axes"]):
                _res = _it["axes"][_i]
                if _res["ok"]:
                    continue
                _best = _res.get("near")  # (gap, model_dist, plan_cote)
                if _best is not None:
                    _gap, _mv, _pv = _best
                    _near.append(
                        f"le plan indique {float(_pv):.2f} mm mais le modèle "
                        f"mesure {float(_mv):.2f} mm (écart {float(_gap):.2f} mm)"
                    )
                else:
                    _missing_axes.append(_i)
            if not _missing_axes and not _near:
                continue
            _d_key = round(float(_it["d_mm"]), 2)
            if _d_key in checked_pos_diams:
                continue
            checked_pos_diams.add(_d_key)
            # §77 (tôlerie) : la « position » d'un pli (son axe) n'est pas
            # une cote de fabrication — ne rien réclamer pour les groupes
            # dont toutes les faces viennent d'un pli (SketchBend/
            # OneBend/BreakCorner ou nom pli/bend).
            def _face_pli77(_f77):
                _t77 = str(_f77.get("source_feature_type") or "")
                _n77 = str(_f77.get("source_feature_name") or "").lower()
                return (_t77 in ("SketchBend", "OneBend", "BreakCorner")
                        or "pli" in _n77 or "bend" in _n77)
            _pli_only77 = bool(_it["group"]) and all(
                _face_pli77(_f77) for _f77 in _it["group"])
            if _missing_axes and not _pli_only77 \
                    and not _table_pos_covers314(float(_it["d_mm"])):  # §314 : positions en tableau (gabarits)
                # X/Y/Z reporting style (user ruling): label + local frame,
                # never the missing cote values.
                _fname_it = ""
                for _gc in _it["group"] or []:
                    _fname_it = str(
                        _gc.get("source_feature_name") or ""
                    ).strip()
                    if _fname_it:
                        break
                _lbl = _feat_label(
                    _it["d_mm"],
                    _fname_it,
                    _it["src_t"],
                    _it["is_hole"],
                    _thread_lbl,
                )
                _pl = _pos_axis_labels(
                    _depth_axis_index(_it["group"]), _missing_axes
                )
                report["findings"].append({
                    "severity": "error",
                    "rule": "HOLE_POSITION_MISSING",
                    "message": (
                        f"Pour {_lbl} il manque la position en "
                        f"{' et en '.join(_pl)}."
                    ),
                    "_feature": _lbl,
                    "_pos": _pl,
                })
            elif not _pli_only77:
                # Incohérence (Q4): the values ARE the finding — keep them.
                # (§77 : jamais pour un groupe de pli — le R coté au plan
                # se compare au rayon, pas au Ø du cylindre de pli.)
                # "usinage" only when we KNOW the feature is not HoleWzd;
                # unknown type (old extraction) keeps the legacy "perçage".
                _src_t = _it["src_t"]
                _is_hole = _it["is_hole"]
                _noun = "usinage" if (_src_t and not _is_hole) else "perçage"
                # French elision: "L'usinage", but "Le perçage".
                _article = "L'" if _noun == "usinage" else "Le "
                report["findings"].append({
                    "severity": "warning",
                    "rule": "DIM_VALUE_MISMATCH",
                    "message": (
                        f"Incohérence de position pour {_article}{_noun} "
                        f"Ø{float(_it['d_mm']):.2f} mm : "
                        f"{'; '.join(_near)}."
                    ),
                })

    # Segment chain analysis (user ruling) — placed after the position
    # block: an undercotated segment gap also suppresses the duplicate
    # "profondeur" message the depth block below would emit for the same
    # non-hole feature length (canonical case: total20 seul).
    _under_gaps: dict[int, set[float]] = {}
    for _f in _check_segment_chaining(model_geom, dims, _under_gaps):
        report["findings"].append(_f)

    # Geometric blind-hole depth check via IFace2.GetBox() (100% read-only, no AccessSelections)
    part_xyz = bbox_pos.get("size_xyz_mm") or []
    # Features whose end condition defines depth by geometry (ThroughAll,
    # ThroughNext « jusqu'à la prochaine surface », UpToSurface « jusqu'à la
    # surface » …) need NO depth cote on the plan.
    through_feats = {
        str(n) for n in model_geom.get("through_machining_features") or [] if n
    }
    if len(part_xyz) == 3:
        # Composite through: coaxial faces of ONE feature that add up to the
        # full part thickness (spot + bore meeting the opposite side, e.g.
        # 4131: ↧3.4 + 6.6 = 10 = plate) are a through hole, not a blind
        # depth to demand on the plan.
        _feat_line_len: dict[tuple[str, int, tuple], float] = {}
        for c in model_geom.get("cylindrical_faces") or []:
            if c.get("is_from_profile_feature"):
                continue
            _st = str(c.get("source_feature_type") or "")
            if "Fillet" in _st or "Round" in _st or _st.startswith("Rev"):
                continue
            _fn2 = str(c.get("source_feature_name") or "")
            _fb2 = c.get("face_box_size_mm") or []
            _ax2 = c.get("axis") or []
            _o2 = c.get("origin_mm") or []
            if not _fn2 or len(_fb2) != 3 or len(_ax2) != 3 or len(_o2) != 3:
                continue
            _ai2 = max(range(3), key=lambda k: abs(float(_ax2[k])))
            if abs(float(_ax2[_ai2])) < 0.9 or float(_fb2[_ai2]) <= 0.1:
                continue
            _perp2 = tuple(round(float(_o2[k]), 2) for k in range(3) if k != _ai2)
            _key2 = (_fn2, _ai2, _perp2)
            _feat_line_len[_key2] = _feat_line_len.get(_key2, 0.0) + float(_fb2[_ai2])
        checked_depth_diams: set[float] = set()
        for c in model_geom.get("cylindrical_faces") or []:
            if c.get("is_from_profile_feature"):
                continue
            src_t = str(c.get("source_feature_type") or "")
            if "Fillet" in src_t or "Round" in src_t:
                continue
            # Turned features (Revolution/RevCut): axial extents are profile
            # chain dimensions (15/17/70…), and face boxes inflate on tapers
            # and chamfers — never a reliable 'blind depth' to demand.
            if src_t.startswith("Rev"):
                continue
            _fname_c = str(c.get("source_feature_name") or "")
            # Bosses add material: their extrusion height is a shape
            # dimension (4122 Ø420 boss, total plate 5 already coted), never
            # a 'profondeur de perçage'.
            if _fname_c.lower().startswith("boss"):
                continue
            if _fname_c in through_feats:
                continue
            fbox = c.get("face_box_size_mm") or []
            ax = c.get("axis") or []
            d_mm = c.get("diameter_mm")
            if len(fbox) != 3 or len(ax) != 3 or not isinstance(d_mm, (int, float)):
                continue
            # Find dominant axis of cylinder
            ai = max(range(3), key=lambda k: abs(float(ax[k])))
            if abs(float(ax[ai])) < 0.9:
                continue
            cyl_len = float(fbox[ai])
            part_len = float(part_xyz[ai])
            if cyl_len <= 0.1 or cyl_len >= part_len - 0.5:
                continue  # Through-all hole
            _o_now = c.get("origin_mm") or []
            if len(_o_now) == 3:
                _perp_now = tuple(round(float(_o_now[k]), 2) for k in range(3) if k != ai)
                # Composite through (spot+bore summing to the thickness).
                if _feat_line_len.get((_fname_c, ai, _perp_now), 0.0) >= part_len - 0.5:
                    continue
            # A pattern/symmetry replicates its seed's end condition: if the
            # same diameter exists on a non-pattern feature that IS through,
            # these copies are through too (4113 CirPattern of a through ICE
            # pocket; 4122 circular pattern of a through fraisage).
            if _fname_c and re.search(
                r"répétition|repétition|pattern|symétrie|symetrie",
                _fname_c,
                re.IGNORECASE,
            ):
                if any(
                    str(c2.get("source_feature_name") or "") in through_feats
                    and isinstance(c2.get("diameter_mm"), (int, float))
                    and abs(float(c2["diameter_mm"]) - float(d_mm)) <= 0.02
                    for c2 in model_geom.get("cylindrical_faces") or []
                ):
                    continue
            d_key = round(float(d_mm), 2)
            if d_key in checked_depth_diams:
                continue
            if not _value_present(cyl_len, linear_only_values_mm):
                # Also accept depth written in a hole callout text (e.g. '↧ 1' or 'prof 1.0')
                found_depth_txt = False
                for _d in dims:
                    _tp = _d.get("display_text_parts") or {}
                    _joined = " ".join(str(_tp.get(k) or "") for k in ("prefix", "suffix", "callout_above", "callout_below"))
                    if re.search(rf"(?:<HOLE-DEPTH>|<MOD-DEEP>|↧|prof|depth|deep)\s*{re.escape(f'{cyl_len:g}')}", _joined, re.IGNORECASE):
                        found_depth_txt = True
                        break
                if not found_depth_txt:
                    # A callout for THIS diameter may carry a depth spec
                    # different from the model face box (thread ↧10 vs
                    # drill14, cbore ↧3.4 vs hole6.6): the plan DOES
                    # specify a depth → not a missing depth.
                    for _d in dims:
                        _dv = _dim_value_mm(_d)
                        if _dv is None or abs(_dv - float(d_mm)) > 0.02:
                            continue
                        _tp = _d.get("display_text_parts") or {}
                        _joined = " ".join(
                            str(_tp.get(k) or "")
                            for k in ("prefix", "suffix", "callout_above", "callout_below")
                        )
                        if re.search(
                            r"(?:<HOLE-DEPTH>|<MOD-DEEP>|↧|prof|depth|deep)",
                            _joined, re.IGNORECASE,
                        ):
                            found_depth_txt = True
                            break
                if not found_depth_txt:  # §118 : note « M4x0.7, prof. 8 » du nominal de CETTE face
                    _mmn118 = re.search(r"M\d+(?:[.,]\d+)?", _fname_c or "")
                    _nomn118 = _norm_thread_nominal(_mmn118.group(0)) if _mmn118 else None
                    if _nomn118 and _note_profs118.get(_nomn118):
                        found_depth_txt = True
                    elif any(
                        abs(_pv118 - float(cyl_len)) <= TOL_MM
                        for _pv118 in _note_profs_all118
                    ):
                        found_depth_txt = True
                if not found_depth_txt and re.search(
                    r"taraud|\btap", _fname_c, re.IGNORECASE
                ):
                    # Q5 ruling: the plan cotes the THREAD depth attached to
                    # the cosmetic thread (↧10 / plain 10) while the model
                    # stores the deeper drill (12.4 / 12.5) — the M
                    # designation plus the thread depth suffice
                    # (4133/4143/4163).
                    if any(
                        0.0 <= cyl_len - _tdv <= 3.0
                        for _tdv in thread_depth_values_mm
                    ):
                        found_depth_txt = True
                    if not found_depth_txt:
                        # Modèle : blind depth du filetage cosmétique de CE
                        # taraudage (« pièce test 2-4 »: blind 8.0 = RD2
                        # 8±0.9 coté sur le plan, foret 11.5 hors de la
                        # fenêtre Q5 de 3.0). La cote du plan à la valeur
                        # du modèle suffit.
                        _face_nom_q5 = None
                        _mm_q5 = re.search(r"M\d+(?:[.,]\d+)?", _fname_c)
                        if _mm_q5:
                            _nq5 = _norm_thread_nominal(_mm_q5.group(0))
                            if _nq5:
                                _face_nom_q5 = float(_nq5[1:])
                        if _face_nom_q5 is None:
                            _gq5 = _g_thread_designation(_fname_c)
                            if _gq5 and _gq5 in _G_MAJOR_DIAMETER_MM:
                                _face_nom_q5 = _G_MAJOR_DIAMETER_MM[_gq5]
                        if _face_nom_q5 is not None and any(
                            isinstance(_ct.get("blind_depth_mm"), (int, float))
                            and _ct["blind_depth_mm"] > 0
                            and (_ctn := _thread_nominal_mm(_ct)) is not None
                            and abs(_ctn - _face_nom_q5) <= 0.05
                            and _value_present(float(_ct["blind_depth_mm"]), thread_depth_values_mm)
                            for _ct in model_threads
                        ):
                            found_depth_txt = True
                    if not found_depth_txt and _face_nom_q5 is not None and any(
                        isinstance(_ct.get("blind_depth_mm"), (int, float))
                        and _ct["blind_depth_mm"] > 0
                        and (_ctn := _thread_nominal_mm(_ct)) is not None
                        and abs(_ctn - _face_nom_q5) <= 0.05
                        and _value_present(float(_ct["blind_depth_mm"]), linear_only_values_mm)
                        and any(
                            # §316 (crash terrain : la garde §314 rend
                            # None pour les angles/chanfreins — ce
                            # consommateur ne testait pas le None)
                            (_dv4 := _dim_value_mm(_d4)) is not None
                            and abs(_dv4 - float(d_mm)) <= 0.02
                            and _plan_has_thread_cote(
                                _thread_designation_from_entry(_ct), _ctn, [_d4])
                            for _d4 in dims
                        )
                        for _ct in model_threads
                    ):
                        # Coupe §61 : Ø du perçage portant la désignation
                        # + cote de longueur simple à la profondeur filetée.
                        found_depth_txt = True
                if not found_depth_txt:
                    checked_depth_diams.add(d_key)
                    # Duplicate suppression: a non-hole feature length
                    # already reported as an undercotated chain segment
                    # (« segments non cotés ») — the chain message wins.
                    _skip_depth_dup = False
                    if src_t != "HoleWzd" and _under_gaps:
                        _cax = c.get("axis") or []
                        if len(_cax) == 3:
                            _dax = max(
                                range(3),
                                key=lambda k: abs(float(_cax[k])),
                            )
                            _skip_depth_dup = any(
                                abs(float(cyl_len) - _g) <= TOL_MM
                                for _g in _under_gaps.get(_dax, ())
                            )
                    if not _skip_depth_dup:
                        _lbl_d = _feat_label(
                            d_mm,
                            _fname_c,
                            src_t,
                            src_t == "HoleWzd",
                            _thread_lbl,
                        )
                        report["findings"].append({
                            "severity": "error",
                            "rule": "MACHINING_DEPTH_MISSING",
                            "message": (
                                f"Pour {_lbl_d} il manque la profondeur Z."
                            ),
                            "_feature": _lbl_d,
                        })

    # Slot / elongated cut length check: group parallel equal-diameter cylinder ends
    # originating from the same machining feature (source_feature_name).
    by_feat: dict[str, list[dict[str, Any]]] = {}
    for c in model_geom.get("cylindrical_faces") or []:
        if c.get("is_from_profile_feature"):
            continue
        src_t = str(c.get("source_feature_type") or "")
        if src_t == "HoleWzd" or "Fillet" in src_t or "Round" in src_t:
            continue
        fname = str(c.get("source_feature_name") or "").strip()
        if fname:
            by_feat.setdefault(fname, []).append(c)

    for fname, grp in by_feat.items():
        if len(grp) < 2:
            continue
        # Circular/linear pattern features are never slots: their instances
        # are separate holes sharing one feature name.
        if re.search(r"répétition|repétition|pattern", fname, re.IGNORECASE):
            continue
        c0 = grp[0]
        d0 = c0.get("diameter_mm")
        o0 = c0.get("origin_mm") or []
        ax0 = c0.get("axis") or []
        if not isinstance(d0, (int, float)) or len(o0) != 3 or len(ax0) != 3:
            continue
        # More than 2 distinct centres = several separate holes sharing one
        # feature name (e.g. an extrude containing a row of holes), not the
        # two ends of one slot.
        _centers = {
            tuple(round(float(x), 2) for x in (c.get("origin_mm") or [0, 0, 0]))
            for c in grp
            if isinstance(c.get("diameter_mm"), (int, float))
            and abs(float(c["diameter_mm"]) - float(d0)) <= 0.05
            and len(c.get("origin_mm") or []) == 3
        }
        if len(_centers) > 2:
            continue
        # Two same-Ø faces with DIFFERENT cross-sections (face boxes) are
        # separate pockets sharing one feature, not the two caps of a slot
        # (caps always mirror each other).
        _fb = [
            tuple(round(float(x), 2) for x in (c.get("face_box_size_mm") or []))
            for c in grp
            if isinstance(c.get("diameter_mm"), (int, float))
            and abs(float(c["diameter_mm"]) - float(d0)) <= 0.05
            and len(c.get("face_box_size_mm") or []) == 3
        ]
        if len(_fb) >= 2 and len(set(_fb)) > 1:
            continue
        max_cc = 0.0
        _best_pair: tuple[list[float], list[float]] | None = None
        for c1 in grp[1:]:
            d1 = c1.get("diameter_mm")
            o1 = c1.get("origin_mm") or []
            if not isinstance(d1, (int, float)) or abs(float(d1) - float(d0)) > 0.05 or len(o1) != 3:
                continue
            dx, dy, dz = float(o1[0]) - float(o0[0]), float(o1[1]) - float(o0[1]), float(o1[2]) - float(o0[2])
            proj = dx * float(ax0[0]) + dy * float(ax0[1]) + dz * float(ax0[2])
            px, py, pz = dx - proj * float(ax0[0]), dy - proj * float(ax0[1]), dz - proj * float(ax0[2])
            dist = math.sqrt(px * px + py * py + pz * pz)
            if dist > max_cc:
                max_cc = dist
                _best_pair = (list(o0), list(o1))
        if max_cc > 0.5:
            total_len = max_cc + float(d0)
            if not _value_present(max_cc, linear_only_values_mm) and not _value_present(total_len, linear_only_values_mm):
                # Q3: both ends positioned by the plan → the entraxe is the
                # difference of their cotes (sum / difference of cotes):
                # derivable, not missing (4132 88+117.5, 4122 37+191).
                if _best_pair is not None:
                    _dd = [
                        abs(float(_best_pair[1][k]) - float(_best_pair[0][k]))
                        for k in range(3)
                    ]
                    _la = max(range(3), key=lambda k: _dd[k])
                    _satl = _sat_end_coords.get(_la) or []
                    _e0 = float(_best_pair[0][_la])
                    _e1 = float(_best_pair[1][_la])
                    if any(abs(_e0 - s) <= 0.05 for s in _satl) and any(
                        abs(_e1 - s) <= 0.05 for s in _satl
                    ):
                        continue
                report["findings"].append({
                    "severity": "error",
                    "rule": "SLOT_LENGTH_MISSING",
                    "message": (
                        f"Il manque la longueur de l'usinage "
                        f"({max_cc:.2f} mm entraxe ou {total_len:.2f} mm hors-tout)."
                    ),
                })
    # Cross-view exact duplicate non-reference dimensions (same attached edge pair on 2 different views)
    seen_dim_pairs: dict[tuple[str, str], tuple[str, float]] = {}
    _dup_same_view_done: set[tuple[str, str]] = set()
    seen_dim_objs: dict[tuple[str, str], dict[str, Any]] = {}
    _dup_aids: set[str] = set()

    def _nom_ann(_x: dict) -> str:
        # §70 : nom d'annotation (GetName, ex. « RD7 ») pour la passe de
        # nettoyage pose — vide si l'extraction ne le fournit pas.
        return str(_x.get("annotation_name") or "")

    def _same_view_duplicate_confirmed(d1: dict, d2: dict) -> bool:
        """Strong physical identity between two same-key dimensions.

        True only if at least one matched entity pair is confirmed
        identical — located endpoints equal, or (diametral cote) a shared
        adjacent cylindrical face fingerprint — and no pair contradicts
        (both located but different geometry). Fingerprint equality alone
        is NOT enough: older extractions reuse one fingerprint for
        distinct entities (pattern holes), which must never be flagged
        as duplicates (corpus Rapport-Alice guard).
        """
        def _by_fp(dim: dict) -> dict[str, dict]:
            out: dict[str, dict] = {}
            for e in dim.get("attached_entities") or []:
                fp = e.get("reference_fingerprint_sha256")
                if fp:
                    out[str(fp)] = e
            return out

        def _located(e: dict):
            s_, t_ = e.get("start_mm"), e.get("end_mm")
            if (
                isinstance(s_, (list, tuple)) and isinstance(t_, (list, tuple))
                and len(s_) == 3 and len(t_) == 3
            ):
                try:
                    return (
                        (float(s_[0]), float(s_[1]), float(s_[2])),
                        (float(t_[0]), float(t_[1]), float(t_[2])),
                    )
                except (TypeError, ValueError):
                    return None
            return None

        def _cyl_face_fps(e: dict) -> set[str]:
            return {
                str(f.get("reference_fingerprint_sha256"))
                for f in (e.get("adjacent_faces") or [])
                if isinstance(f, dict)
                and f.get("is_cylindrical")
                and f.get("reference_fingerprint_sha256")
            }

        _parts2 = d2.get("display_text_parts") or {}
        _pfx2 = str(_parts2.get("prefix") or "") if isinstance(_parts2, dict) else ""
        _diametral = (
            bool(d2.get("diametric"))
            or d2.get("dimension_type_code") == 5
            or "<MOD-DIAM>" in _pfx2
            or "Ø" in _pfx2
            or "⌀" in _pfx2
        )
        m1, m2 = _by_fp(d1), _by_fp(d2)
        strong = False
        for fp_key in set(m1) & set(m2):
            e1, e2 = m1[fp_key], m2[fp_key]
            l1, l2 = _located(e1), _located(e2)
            if l1 is not None and l2 is not None:
                same_fwd = all(
                    abs(l1[0][k] - l2[0][k]) <= 0.001
                    and abs(l1[1][k] - l2[1][k]) <= 0.001
                    for k in range(3)
                )
                same_rev = all(
                    abs(l1[0][k] - l2[1][k]) <= 0.001
                    and abs(l1[1][k] - l2[0][k]) <= 0.001
                    for k in range(3)
                )
                if same_fwd or same_rev:
                    strong = True
                else:
                    return False
            elif _diametral and (_cyl_face_fps(e1) & _cyl_face_fps(e2)):
                # Ambiguity veto: another cylinder of the same diameter
                # exists — the second cote may legitimately target that
                # one (4132 corpus: two distinct Ø5.5 holes sharing an
                # old-schema face fingerprint, each coted once).
                _dv = _dim_value_mm(d2)
                if _dv is not None:
                    _same_diam = sum(
                        1 for _c in cylinders
                        if isinstance(_c.get("diameter_mm"), (int, float))
                        and abs(float(_c["diameter_mm"]) - float(_dv)) <= TOL_MM
                    )
                    if _same_diam <= 1:
                        strong = True
        return strong
    for d in dims:
        parts = d.get("display_text_parts") or {}
        prefix = str(parts.get("prefix") or "")
        suffix = str(parts.get("suffix") or "")
        disp_text = str(d.get("display_text") or "").strip()
        is_paren = (
            bool(d.get("is_parenthesized") or d.get("parenthesized") or d.get("show_parenthesis"))
            or ("(" in prefix and ")" in suffix)
            or (disp_text.startswith("(") and disp_text.endswith(")"))
        )
        if d.get("is_reference_dimension") or is_paren:
            continue
        ae = d.get("attached_entities") or []
        if len(ae) not in (1, 2):
            continue
        fps = [
            str(e.get("reference_fingerprint_sha256") or "")
            for e in ae
        ]
        fps = [f for f in fps if f]
        if not fps or len(set(fps)) != len(fps):
            continue
        key = tuple(sorted(set(fps)))
        vkey = f"{d.get('sheet') or ''}/{d.get('view') or ''}"
        v = _dim_value_mm(d)
        if v is None:
            continue
        if key in seen_dim_pairs and seen_dim_pairs[key][0] != vkey:
            other_view, other_val = seen_dim_pairs[key]
            if abs(other_val - v) <= TOL_MM:
                _first_of_key = seen_dim_objs.get(key)
                if _first_of_key is not None:
                    _dup_aids.add(str(_first_of_key.get("annotation_id") or _first_of_key.get("annotation_name") or "?"))
                _dup_aids.add(str(d.get("annotation_id") or d.get("annotation_name") or "?"))
                report["findings"].append({
                    "severity": "warning",
                    "rule": "DUPLICATE_DIM_ACROSS_VIEWS",
                    "message": (
                        f"La cote {v:.2f} mm est cotée en double entre '{other_view}' et '{vkey}' "
                        "(sans parenthèses de référence)."
                    ),
                    # §70 : nettoyage automatique (doublon exact) — garder
                    # la premiere occurrence, supprimer la suivante.
                    "a_conserver": _nom_ann(_first_of_key) if _first_of_key else "",
                    "a_supprimer": [_nom_ann(d)],
                })
        elif key in seen_dim_pairs and seen_dim_pairs[key][0] == vkey:
            # Same-view exact duplicate: same attached entities, same value,
            # drawn twice on the SAME view (« pièce test » UPE140 : Ø30 coté
            # deux fois et position 50 deux fois sur la vue de face). The
            # cross-view rule above deliberately excludes same-view pairs —
            # this branch is exactly that case.
            other_view, other_val = seen_dim_pairs[key]
            _first_dim = seen_dim_objs.get(key)
            if (
                v > TOL_MM
                and abs(other_val - v) <= TOL_MM
                and key not in _dup_same_view_done
                and _first_dim is not None
                and _same_view_duplicate_confirmed(_first_dim, d)
            ):
                _dup_same_view_done.add(key)
                if _first_dim is not None:
                    _dup_aids.add(str(_first_dim.get("annotation_id") or _first_dim.get("annotation_name") or "?"))
                _dup_aids.add(str(d.get("annotation_id") or d.get("annotation_name") or "?"))
                report["findings"].append({
                    "severity": "warning",
                    "rule": "DUPLICATE_DIM",
                    "message": (
                        f"La cote {v:.2f} mm est cotée en double sur la vue '{vkey}' "
                        "(mêmes références, sans parenthèses de référence)."
                    ),
                    "a_conserver": _nom_ann(_first_dim) if _first_dim else "",
                    "a_supprimer": [_nom_ann(d)],
                })
        else:
            seen_dim_pairs[key] = (vkey, v)
            seen_dim_objs[key] = d

    # Cross-view diametral duplicate on the SAME cylinder (« pièce test »
    # UPE140 : le Ø30 coté deux fois sur la vue de face est répété dans la
    # coupe A-A sur une arête différente — les empreintes ne relient pas
    # les deux vues). A diametral-marked cote is attributed to a cylinder
    # only when the model holds exactly one cylindrical surface of that
    # diameter (ambiguity veto: distinct holes of the same diameter, each
    # coted once, stay legitimate). Dims already reported by the
    # fingerprint rules above are not reported twice.
    def _aid_of(_x: dict) -> str:
        return str(_x.get("annotation_id") or _x.get("annotation_name") or "?")

    def _is_diametral_marked(_d: dict) -> bool:
        if _d.get("diametric"):
            return True
        _pp = _d.get("display_text_parts") or {}
        _pfx = str(_pp.get("prefix") or "") if isinstance(_pp, dict) else ""
        if _d.get("dimension_type_code") == 5 and "R" not in _pfx:
            return True
        return "<MOD-DIAM>" in _pfx or "Ø" in _pfx or "⌀" in _pfx

    _diam_groups: list[tuple[float, list[dict]]] = []
    for _d in dims:
        _pp = _d.get("display_text_parts") or {}
        _pfx = str(_pp.get("prefix") or "") if isinstance(_pp, dict) else ""
        _sfx = str(_pp.get("suffix") or "") if isinstance(_pp, dict) else ""
        _dtxt = str(_d.get("display_text") or "").strip()
        _paren_d = (
            bool(_d.get("is_parenthesized") or _d.get("parenthesized") or _d.get("show_parenthesis"))
            or ("(" in _pfx and ")" in _sfx)
            or (_dtxt.startswith("(") and _dtxt.endswith(")"))
        )
        if _d.get("is_reference_dimension") or _paren_d:
            continue
        if not _is_diametral_marked(_d):
            continue
        _vv = _dim_value_mm(_d)
        if _vv is None or _vv <= TOL_MM:
            continue
        _match_groups = [
            _g for _g in coaxial_groups
            if any(
                isinstance(_c.get("diameter_mm"), (int, float))
                and abs(float(_c["diameter_mm"]) - float(_vv)) <= TOL_MM
                for _c in _g
            )
        ]
        if len(_match_groups) != 1:
            continue
        _hits = [
            _c for _c in _match_groups[0]
            if isinstance(_c.get("diameter_mm"), (int, float))
            and abs(float(_c["diameter_mm"]) - float(_vv)) <= TOL_MM
        ]
        # Exactly one cylindrical FACE of this diameter in the model.
        # Revolution journals share the profile axis origin (4113: two
        # distinct Ø70 shaft segments, both origin [0,0,0]) — origin
        # equality must NOT merge them; each may legitimately be coted.
        _unique_surface = len(_hits) == 1
        if not _unique_surface:
            continue
        _placed = False
        for _gv0, _gdl in _diam_groups:
            if abs(_gv0 - float(_vv)) <= TOL_MM:
                _gdl.append(_d)
                _placed = True
                break
        if not _placed:
            _diam_groups.append((float(_vv), [_d]))
    for _gvv, _gdl in _diam_groups:
        if len(_gdl) < 2:
            continue
        _fresh = [_d for _d in _gdl if _aid_of(_d) not in _dup_aids]
        _flagged = [_d for _d in _gdl if _aid_of(_d) in _dup_aids]
        _vkey_of = lambda _x: f"{_x.get('sheet') or ''}/{_x.get('view') or ''}"  # noqa: E731
        _pair = None
        if len(_fresh) >= 2:
            _pair = (_fresh[0], _fresh[1])
        elif len(_fresh) == 1 and _flagged:
            _other = next(
                (_d for _d in _flagged if _vkey_of(_d) != _vkey_of(_fresh[0])),
                _flagged[0],
            )
            _pair = (_other, _fresh[0])
        if _pair is None:
            continue
        _va, _vb = _vkey_of(_pair[0]), _vkey_of(_pair[1])
        # §70 : garder la premiere occurrence fraiche, supprimer les
        # autres cotes du groupe (meme cylindre), dans l'ordre du releve.
        _keeper70 = _fresh[0] if _fresh else _gdl[0]
        _a_suppr70 = [_nom_ann(_x) for _x in _gdl if _x is not _keeper70]
        if _va != _vb:
            report["findings"].append({
                "severity": "warning",
                "rule": "DUPLICATE_DIM_ACROSS_VIEWS",
                "message": (
                    f"Le diamètre {_gvv:.2f} mm est coté en double entre '{_va}' et '{_vb}' "
                    "(même cylindre, sans parenthèses de référence)."
                ),
                "a_conserver": _nom_ann(_keeper70),
                "a_supprimer": _a_suppr70,
            })
        else:
            report["findings"].append({
                "severity": "warning",
                "rule": "DUPLICATE_DIM",
                "message": (
                    f"Le diamètre {_gvv:.2f} mm est coté en double sur la vue '{_va}' "
                    "(même cylindre, sans parenthèses de référence)."
                ),
                "a_conserver": _nom_ann(_keeper70),
                "a_supprimer": _a_suppr70,
            })
        for _d in _gdl:
            _dup_aids.add(_aid_of(_d))

    # --- Formes planaires exhaustives (§54, dégel utilisateur) -------------
    # Poche, largeur de rainure, chanfrein plat, épaulements : détectés
    # géométriquement (faces planes sans nom de feature), présence par
    # valeur linéaire. Pièces de révolution exclues (hors rainure).
    _bb54 = model_geom.get("bounding_box") or {}
    _min54 = [float(x or 0.0) for x in (_bb54.get("min_mm") or [0.0, 0.0, 0.0])]
    _max54 = [float(x or 0.0) for x in (_bb54.get("max_mm") or [0.0, 0.0, 0.0])]
    _size54 = [float(x or 0.0) for x in (_bb54.get("size_xyz_mm") or [0.0, 0.0, 0.0])]
    _lin54: list[float] = []
    for _d54 in dims:
        _v54 = _dim_value_mm(_d54)
        if _v54 is not None and not _d54.get("diametric") and _d54.get("dimension_type_code") not in (3, 4):
            _lin54.append(_v54)

    def _lin54_present(target, axis=None):
        # Couverture par axe (§56) : une cote ne couvre une mesure §54 que
        # si sa géométrie la rattache au même axe ; les cotes sans
        # géométrie exploitable restent disponibles sur tous les axes
        # (anciennes extractions). Le pool global historique (toutes
        # valeurs linéaires mélangées, rayons inclus) masquait les absences
        # par coïncidence numérique (terrain §55 : profondeur 5 « couverte »
        # par le R5, chanfrein 10 par la largeur de rainure...).
        if axis is not None:
            return _value_present(float(target), _lin54_by_axis[int(axis)])
        return _value_present(float(target), _lin54)

    _lin54_by_axis = [
        list(linear_only_by_axis[i]) + list(axisless_linear_values_mm)
        for i in range(3)
    ]
    # Cotes angulaires (code 3) : valeur en radians, lue directement
    # (§314 : _dim_value_mm refuse les angles — plus de passage x1000).
    _angles54: list[float] = []
    for _d54 in dims:
        if _d54.get("dimension_type_code") in (3, 10):  # §315 : + chanfrein (angle système = supplément)
            _v54a = _d54.get("system_value")
            if isinstance(_v54a, (int, float)):
                _angles54.append(float(_v54a) * 180.0 / math.pi)
    # Faces planes référencées par des cotes (adjacent_faces non
    # cylindriques) : index dans planar_faces -> valeurs des cotes.
    _pln_refs54: dict[int, list[float]] = {}
    _pln_ref54_dims: dict[int, list] = {}  # §81 : objets cotes (notation)
    for _d54 in dims:
        if _d54.get("diametric") or _d54.get("dimension_type_code") in (3, 4, 5):
            continue
        _v54r = _dim_value_mm(_d54)
        if not isinstance(_v54r, (int, float)):
            continue
        for _ae54 in (_d54.get("attached_entities") or []):
            for _adj54 in (_ae54.get("adjacent_faces") or []):
                if _adj54.get("is_cylindrical") is False and isinstance(
                    _adj54.get("adjacent_face_index"), int
                ):
                    _pln_refs54.setdefault(
                        int(_adj54["adjacent_face_index"]), []
                    ).append(float(_v54r))
                    _pln_ref54_dims.setdefault(
                        int(_adj54["adjacent_face_index"]), []
                    ).append(_d54)  # §81

    # Libellés d'axes LOCAUX (X = plus grande dimension bbox) pour les
    # messages §54 — jamais les axes modèle bruts.
    _lab54 = _local_axis_labels(_size54) if len(_size54) == 3 else {}

    def _ax54(idx):
        return _lab54.get(idx, "XYZ"[idx])

    # Note générale "casser les arêtes vives" : couvre les micro-chanfreins
    # d'arête (≤ 2 mm), jamais une grande découpe d'angle (test 3 : 10 mm).
    _edge_note54 = any(
        re.search(r"no sharp edges|sharp edges|casser|arr[êe]tes?|break.*edges", str(_n.get("text") or ""), re.IGNORECASE)
        for _n in (notes or []) if isinstance(_n, dict)
    )

    _plan54 = model_geom.get("planar_faces") or []
    _off_excl54: dict[int, set] = {0: set(), 1: set(), 2: set()}
    for _sl54 in _slots54:
        _w54 = 2.0 * _sl54["r"]
        _lw54 = _ax54(_sl54["w_idx"])
        # Largeur définie par : cote linéaire de largeur, Ø des extrémités
        # ou R des extrémités (pratique des plans corpus 4122/4132/4171 :
        # rainure dimensionnée par ses demi-cylindres). Plan vierge : aucun.
        _couverte54 = (
            _lin54_present(_w54, _sl54["w_idx"])
            or _value_present(_w54, _hoist_diam_mm)
            or _value_present(float(_sl54["r"]), _hoist_radius_mm)
        )
        if not _couverte54:
            report["findings"].append({
                "severity": "error", "rule": "SLOT_WIDTH_MISSING",
                "message": f"Il manque la largeur de la rainure \u00ab {_sl54['feat']} \u00bb : {_w54:.2f} mm (en {_lw54})",
            })
        _o54 = _orig54(_sl54["faces"][0])
        _off_excl54[_sl54["w_idx"]].add(round(_o54[_sl54["w_idx"]] - _sl54["r"], 3))
        _off_excl54[_sl54["w_idx"]].add(round(_o54[_sl54["w_idx"]] + _sl54["r"], 3))

    _tournee54 = any(str(_c54.get("source_feature_type") or "").startswith("Rev") for _c54 in cylinders)
    if not _tournee54 and not is_weldment:
        # --- Poche : coins = groupe de congés cylindriques parallèles ------
        _par_conge54: dict[str, list] = {}
        for _f54 in cylinders:
            _t54 = str(_f54.get("source_feature_type") or "").lower()
            if ("fillet" in _t54 or "round" in _t54) and _f54.get("source_feature_name"):
                _par_conge54.setdefault(str(_f54["source_feature_name"]), []).append(_f54)
        for _nom54, _faces54 in _par_conge54.items():
            if len(_faces54) < 2:
                continue
            _axes54 = [_norm54(_f54.get("axis") or [0.0, 0.0, 0.0]) for _f54 in _faces54]
            if any(_a54 is None for _a54 in _axes54):
                continue
            _A54 = max(range(3), key=lambda k: abs(_axes54[0][k]))
            if any(abs(abs(sum(_axes54[0][k] * _a54[k] for k in range(3))) - 1.0) > 0.01 for _a54 in _axes54):
                continue
            _B54, _C54 = [k for k in range(3) if k != _A54]
            _ray54 = [float(_f54["radius_mm"]) for _f54 in _faces54 if isinstance(_f54.get("radius_mm"), (int, float))]
            if not _ray54 or max(_ray54) - min(_ray54) > 0.01:
                continue
            _r54 = _ray54[0]
            _cent54 = [_orig54(_f54) for _f54 in _faces54]
            # Coins d'une poche rectangulaire : exactement 2 coordonnées
            # distinctes sur chaque axe transverse (les congés de bord
            # de tôle, eux, alignent des centres quelconques).
            if len({round(_c54[_B54], 2) for _c54 in _cent54}) != 2 \
                    or len({round(_c54[_C54], 2) for _c54 in _cent54}) != 2:
                continue
            _bmin54 = min(_c54[_B54] for _c54 in _cent54) - _r54
            _bmax54 = max(_c54[_B54] for _c54 in _cent54) + _r54
            _cmin54 = min(_c54[_C54] for _c54 in _cent54) - _r54
            _cmax54 = max(_c54[_C54] for _c54 in _cent54) + _r54
            if _bmax54 - _bmin54 < 0.05 or _cmax54 - _cmin54 < 0.05:
                continue
            _moyA54 = sum(_c54[_A54] for _c54 in _cent54) / len(_cent54)
            _fond54 = None
            for _pl54 in _plan54:
                _n54 = _norm54(_pl54.get("normal") or [0.0, 0.0, 0.0])
                if _n54 is None or abs(abs(_n54[_A54]) - 1.0) > 0.01:
                    continue
                _off54 = _orig54(_pl54)[_A54]
                if not (_min54[_A54] + 0.01 < _off54 < _max54[_A54] - 0.01):
                    continue
                _dist54 = abs(_off54 - _moyA54)
                if _fond54 is None or _dist54 < _fond54[0]:
                    _fond54 = (_dist54, _off54, _pl54)
            if _fond54 is None:
                continue
            _fondA54 = _fond54[1]
            _aire_fond54 = _fond54[2].get("area_m2")
            _rect54 = (_bmax54 - _bmin54) * (_cmax54 - _cmin54)
            if not isinstance(_aire_fond54, (int, float)) or _rect54 <= 0 \
                    or float(_aire_fond54) * 1e6 < 0.5 * _rect54:
                continue
            _extA54 = _max54[_A54] if _fondA54 >= (_min54[_A54] + _max54[_A54]) / 2.0 else _min54[_A54]
            _prof54 = abs(_extA54 - _fondA54)
            _LA54, _LB54, _LC54 = _ax54(_A54), _ax54(_B54), _ax54(_C54)
            if _prof54 > 0.05 and not _lin54_present(_prof54, _A54):
                report["findings"].append({
                    "severity": "error", "rule": "POCKET_DEPTH_MISSING",
                    "message": f"Pour la poche \u00ab {_nom54} \u00bb (fond en {_LA54} à {_fondA54 - _min54[_A54]:.2f}) il manque la profondeur : {_prof54:.2f} mm",
                })
            _szB54, _szC54 = _bmax54 - _bmin54, _cmax54 - _cmin54
            if not _lin54_present(_szB54, _B54):
                report["findings"].append({
                    "severity": "error", "rule": "POCKET_SIZE_MISSING",
                    "message": f"Pour la poche \u00ab {_nom54} \u00bb il manque le côté en {_LB54} : {_szB54:.2f} mm",
                })
            if not _lin54_present(_szC54, _C54):
                report["findings"].append({
                    "severity": "error", "rule": "POCKET_SIZE_MISSING",
                    "message": f"Pour la poche \u00ab {_nom54} \u00bb il manque le côté en {_LC54} : {_szC54:.2f} mm",
                })
            _gapB54, _gapC54 = _bmin54 - _min54[_B54], _cmin54 - _min54[_C54]
            if _gapB54 > 0.05 and not _lin54_present(_gapB54, _B54):
                report["findings"].append({
                    "severity": "error", "rule": "POCKET_POSITION_MISSING",
                    "message": f"Pour la poche \u00ab {_nom54} \u00bb il manque la position en {_LB54} : {_gapB54:.2f} mm",
                })
            if _gapC54 > 0.05 and not _lin54_present(_gapC54, _C54):
                report["findings"].append({
                    "severity": "error", "rule": "POCKET_POSITION_MISSING",
                    "message": f"Pour la poche \u00ab {_nom54} \u00bb il manque la position en {_LC54} : {_gapC54:.2f} mm",
                })
            _off_excl54[_A54].add(round(_fondA54, 3))
            _off_excl54[_B54].update((round(_bmin54, 3), round(_bmax54, 3)))
            _off_excl54[_C54].update((round(_cmin54, 3), round(_cmax54, 3)))

        # --- Chanfrein d'angle plat ------------------------------------------
        _cham_vus54: set = set()
        for _plidx54, _pl54 in enumerate(_plan54):
            _n54 = _norm54(_pl54.get("normal") or [0.0, 0.0, 0.0])
            if _n54 is None:
                continue
            _comps54 = [k for k in range(3) if abs(_n54[k]) > 0.3]
            if len(_comps54) != 2:
                continue
            _a54, _b54 = _comps54
            if abs(abs(_n54[_a54]) - abs(_n54[_b54])) > 0.02:
                continue
            _o54 = _orig54(_pl54)
            _off54 = sum(_n54[i] * _o54[i] for i in range(3))
            _ca54 = _min54[_a54] if _n54[_a54] > 0 else _max54[_a54]
            _cb54 = _min54[_b54] if _n54[_b54] > 0 else _max54[_b54]
            _ya54 = (_off54 - _n54[_a54] * _ca54) / _n54[_b54]
            _xb54 = (_off54 - _n54[_b54] * _cb54) / _n54[_a54]
            _lega54, _legb54 = abs(_ca54 - _xb54), abs(_cb54 - _ya54)
            if _lega54 < 0.05 or _legb54 < 0.05:
                continue
            # Un chanfrein est local : jamb bornée à 30 % de la bbox sur
            # chaque axe (les coupes d'onglet de profilés dépassent).
            if _lega54 > 0.30 * _size54[_a54] or _legb54 > 0.30 * _size54[_b54]:
                continue
            # Découpe d'angle TRAVERSANTE : la surface réelle doit être au
            # moins la moitié de celle de la découpe pleine (diagonale ×
            # 3e axe) — sinon les intercepts bbox ne sont pas les
            # extrémités réelles de la face (faces locales de profil).
            _k54 = 3 - _a54 - _b54
            _aire_ch54 = _pl54.get("area_m2")
            _exp_ch54 = math.hypot(_lega54, _legb54) * _size54[_k54]
            if not isinstance(_aire_ch54, (int, float)) or _exp_ch54 <= 0 \
                    or float(_aire_ch54) * 1e6 < 0.5 * _exp_ch54:
                continue
            # Micro-chanfrein d'arête couvert par la note générale.
            if _edge_note54 and _lega54 <= 2.0 and _legb54 <= 2.0:
                continue
            _cle_ch54 = (_a54, _b54, round(_lega54, 2), round(_legb54, 2))
            if _cle_ch54 in _cham_vus54:
                continue
            _cham_vus54.add(_cle_ch54)
            _ang54 = math.degrees(math.atan2(_legb54, _lega54))
            # Couvert si la jambe a est cotée sur son axe ET (jambe b cotée
            # sur son axe, ou cote angulaire de l'angle, ou cote rattachée
            # à la face du chanfrein avec la valeur d'une jambe) — une
            # largeur de rainure du même nombre ne suffit plus (§56).
            # §81 terrain test3 : la jambe seule (« 10 » nu, sans angle
            # ni préfixe C) passait pour couverte — l'atelier ne peut
            # pas fabriquer un chanfrein ainsi noté : il faut en plus
            # la jambe b, un angle, ou une notation « C<jambe> » /
            # « <jambe> × <angle>° » dans le texte de la cote rattachée.
            _jambe54 = _lin54_present(_lega54, _a54) or any(
                abs(_rv54 - _lega54) <= TOL_MM
                or abs(_rv54 - _legb54) <= TOL_MM
                for _rv54 in _pln_refs54.get(_plidx54, ())
            )
            _angle54 = any(abs(_av54 - _ang54) <= 0.6
                           or abs(_av54 - (180.0 - _ang54)) <= 0.6
                           for _av54 in _angles54)  # §315 : supplément chanfrein
            _not54 = False
            # §81 : notation cherchée sur TOUTES les cotes de valeur
            # jambe (les rattachements face sont souvent absents des
            # extractions), textes lus = parties + preuves du probe.
            # Limite relevé : le probe ne lit pas le texte entier
            # (partie 0) — un « ×45° » en valeur surchargée reste
            # invisible (plan de référence test3 : « 10 ×45° » au PNG,
            # absent du JSON) : d'où le maintien de la couverture par
            # les deux jambes en pool sans axe (§56).
            _cands54 = list(_pln_ref54_dims.get(_plidx54, ()))
            for _dd54 in dims:
                _vv54 = _dim_value_mm(_dd54)
                if _vv54 is not None and (
                        abs(float(_vv54) - _lega54) <= TOL_MM
                        or abs(float(_vv54) - _legb54) <= TOL_MM):
                    if _dd54 not in _cands54:
                        _cands54.append(_dd54)
            for _dd54 in _cands54:
                _tp54 = _dd54.get("display_text_parts") or {}
                _jt54 = " ".join(str(_tp54.get(_k54) or "")
                                 for _k54 in ("prefix", "suffix",
                                              "callout_above", "callout_below",
                                              "text"))  # §315 : partie 0
                _ev54 = _dd54.get("display_text_part_evidence") or {}
                if isinstance(_ev54, dict):
                    for _evv54 in _ev54.values():
                        if isinstance(_evv54, dict) and isinstance(_evv54.get("text"), str):
                            _jt54 += " " + _evv54["text"]
                if re.search(r"C\s*\d", _jt54):
                    _not54 = True
                    break
                for _m54 in re.finditer(r"(\d+(?:[.,]\d+)?)\s*°", _jt54):
                    if abs(float(_m54.group(1).replace(",", ".")) - _ang54) <= 0.6:
                        _not54 = True
                        break
                if _not54:
                    break
            # §315 (terrain run-312, 4192/4195/4198 : la cote chanfrein
            # type10 créée porte jambe×angle dans son texte — partie 0
            # désormais lue) : jambe ET angle lus dans ce texte = coté.
            _t10couv54 = False
            for _dd54 in _cands54:
                if _dd54.get("dimension_type_code") != 10:
                    continue
                _sv54 = _dd54.get("system_value")
                if not isinstance(_sv54, (int, float)):
                    continue
                _a54deg = float(_sv54) * 180.0 / math.pi
                if (abs(_a54deg - _ang54) > 0.6
                        and abs(_a54deg - (180.0 - _ang54)) > 0.6):
                    continue
                _tp54 = _dd54.get("display_text_parts") or {}
                _jt54 = " ".join(str(_tp54.get(_k54) or "")
                                 for _k54 in ("prefix", "suffix",
                                              "callout_above", "callout_below",
                                              "text"))
                _ev54 = _dd54.get("display_text_part_evidence") or {}
                if isinstance(_ev54, dict):
                    for _evv54 in _ev54.values():
                        if isinstance(_evv54, dict) and isinstance(_evv54.get("text"), str):
                            _jt54 += " " + _evv54["text"]
                _leg_txt54 = any(
                    abs(float(_mn54.group(1).replace(",", ".")) - _lega54) <= TOL_MM
                    for _mn54 in re.finditer(r"(?<![0-9])(\d+(?:[.,]\d+)?)", _jt54))
                if _leg_txt54:
                    _t10couv54 = True
                    break
            _couv54 = _t10couv54 or (_jambe54 and (
                _lin54_present(_legb54, _b54) or _angle54 or _not54))
            if not _couv54:
                if _jambe54:
                    _msg54 = (
                        f"Chanfrein d'angle mal noté : jambe {_lega54:.2f} mm "
                        f"seule, sans angle ni préfixe « C » — noter "
                        f"« C{_lega54:g} × {_ang54:.0f}° » "
                        f"(en {_ax54(_a54)} et {_ax54(_b54)}).")
                else:
                    _msg54 = f"Il manque la cote du chanfrein d'angle : {_lega54:.2f} mm \u00d7 {_ang54:.2f}\u00b0 (en {_ax54(_a54)} et {_ax54(_b54)})"
                report["findings"].append({
                    "severity": "error", "rule": "FLAT_CHAMFER_MISSING",
                    "message": _msg54,
                })

        # --- Épaulements ------------------------------------------------------
        _epau_vus54: set = set()
        for _pl54 in _plan54:
            _n54 = _norm54(_pl54.get("normal") or [0.0, 0.0, 0.0])
            if _n54 is None:
                continue
            _A54 = max(range(3), key=lambda i: abs(_n54[i]))
            if abs(abs(_n54[_A54]) - 1.0) > 0.01:
                continue
            _off54 = _orig54(_pl54)[_A54]
            if not (_min54[_A54] + 0.01 < _off54 < _max54[_A54] - 0.01):
                continue
            if round(_off54, 3) in _off_excl54.get(_A54, set()):
                continue
            _cle54 = (_A54, round(_off54, 3))
            if _cle54 in _epau_vus54:
                continue
            _cross54 = _size54[(_A54 + 1) % 3] * _size54[(_A54 + 2) % 3]
            _aire54 = _pl54.get("area_m2")
            # Épaulement d'analyse = MARCHE MAJEURE (≥ 45 % de la section
            # bbox) : les faces plus petites sont des parois de découpe,
            # fonds de perçage ou flancs de rainure, déjà définis par la
            # feature qui les porte (corpus : aucun faux positif).
            if not isinstance(_aire54, (int, float)) or _cross54 <= 0 or float(_aire54) * 1e6 < 0.45 * _cross54:
                continue
            _epau_vus54.add(_cle54)
            _val54 = _off54 - _min54[_A54]
            _comp54 = _max54[_A54] - _off54
            # Définie si sa distance à l'un OU l'autre bord bbox est cotée.
            if not _lin54_present(_val54, _A54) and not _lin54_present(_comp54, _A54):
                report["findings"].append({
                    "severity": "error", "rule": "SHOULDER_POSITION_MISSING",
                    "message": f"Il manque la position de l'épaulement en {_ax54(_A54)} : {_val54:.2f} mm",
                })

    # Fusion position + profondeur par feature (demande utilisateur) :
    # « Pour le taraudage M8x1.00 il manque la profondeur Z et une cote en X. »
    _feat_idx: dict[str, list[int]] = {}
    for _fi, _f in enumerate(report["findings"]):
        _fk = _f.get("_feature")
        if _fk and _f.get("rule") in (
            "HOLE_POSITION_MISSING",
            "MACHINING_DEPTH_MISSING",
        ):
            _feat_idx.setdefault(str(_fk), []).append(_fi)
    _drop: set[int] = set()
    for _fk, _idxs in _feat_idx.items():
        _fs = [report["findings"][_i] for _i in _idxs]
        _poss = [f for f in _fs if f.get("rule") == "HOLE_POSITION_MISSING"]
        _deps = [f for f in _fs if f.get("rule") == "MACHINING_DEPTH_MISSING"]
        if _poss and _deps:
            _pl = sorted(
                {a for f in _poss for a in (f.get("_pos") or [])}
            )
            _parts = ["la profondeur Z"]
            if len(_pl) == 1:
                _parts.append(f"une cote en {_pl[0]}")
            elif _pl:
                _parts.append(f"la position en {' et en '.join(_pl)}")
            report["findings"][_idxs[0]] = {
                "severity": "error",
                "rule": "HOLE_POSITION_MISSING",
                "message": f"Pour {_fk} il manque {' et '.join(_parts)}.",
            }
            _drop.update(_idxs[1:])
    if _drop:
        report["findings"] = [
            f for _i, f in enumerate(report["findings"]) if _i not in _drop
        ]
    # Strip internal keys; collapse exact duplicates of the new-style
    # manque findings (same label emitted for several same-class groups).
    _seen: set[tuple[str, str]] = set()
    _uniq: list[dict[str, Any]] = []
    for _f in report["findings"]:
        _f.pop("_feature", None)
        _f.pop("_pos", None)
        _f.pop("_sk", None)
        if _f.get("rule") in (
            "HOLE_POSITION_MISSING",
            "MACHINING_DEPTH_MISSING",
        ):
            _k = (str(_f.get("rule")), str(_f.get("message")))
            if _k in _seen:
                continue
            _seen.add(_k)
        _uniq.append(_f)
    report["findings"] = _uniq

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze SOLIDWORKS extractor JSON (Phases 1+2).")
    parser.add_argument("input_json", type=Path, help="Path to extractor JSON file.")
    parser.add_argument("--out", type=Path, default=None, help="Optional output JSON report path.")
    args = parser.parse_args(argv)

    with args.input_json.open("r", encoding="utf-8") as f:
        data = json.load(f)

    report = analyze_drawing(data)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out is not None:
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"Report written to {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
