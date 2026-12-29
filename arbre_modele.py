"""Alice — lecture de l'arbre de création du modèle (§136, Phase B du
workflow « arbre de création » validé par l'utilisateur).

Source : ``feature_tree`` du JSON d'extraction (§134/§135, lecture
seule) — les fonctions du modèle lié au plan, leurs définitions,
leurs cotes affichées et les cotes de leurs esquisses. Ce module en
extrait des FAITS plats et JSON-sérialisables :

- filetages / taraudages : désignation parsée (M/G + nominal + pas),
  profondeur filetée (ThreadDepth HoleWizard / BlindDepth cosmétique),
  foret Ø/profondeur/pointe pour les taraudages, interne/externe ;
- chanfreins : intention distance × angle (C0,8 × 45°) ;
- congés : rayon ;
- cotes d'esquisses par esquisse (valeur mm + Type2 + driven).

Aucune écriture SolidWorks, aucune dépendance COM : pur Python sur le
JSON. Arbre absent ou pauvre (STEP, importé, ancien JSON) -> faits
vides ; le planner B-Rep reste alors seul maître (repli inchangé).
"""

from __future__ import annotations

import math
import re

_RE_DESIG = re.compile(
    r"\b([MG])\s*(\d+(?:[.,]\d+)?)\s*(?:[x×]\s*(\d+(?:[.,]\d+)?))?", re.I)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _si_mm(v):
    """Valeur SI (mètres) d'une cote brute -> mm arrondi."""
    f = _num(v)
    return round(f * 1000.0, 4) if f is not None else None


def _angle_deg(v):
    """Angle brut : radians si <= 2π (118° tourne en 2,059), sinon degrés."""
    f = _num(v)
    if f is None:
        return None
    return round(math.degrees(f) if abs(f) <= 2.0 * math.pi + 0.01 else f, 4)


def parse_designation(texte):
    """'M6x1.0' / 'Trou taraudé M4x0.7' -> dict(kind, nominal_mm,
    pitch_mm, designation). La désignation conserve les sous-chaînes
    source ('1.0' reste '1.0', comme l'appel natif du modèle)."""
    if not texte:
        return {}
    m = _RE_DESIG.search(str(texte))
    if not m:
        return {}
    nominal = float(m.group(2).replace(",", "."))
    pitch_txt = m.group(3).replace(",", ".") if m.group(3) else None
    designation = f"{m.group(1).upper()}{m.group(2).replace(',', '.')}"
    if pitch_txt:
        designation += f"x{pitch_txt}"
    return {
        "kind": m.group(1).upper(),
        "nominal_mm": nominal,
        "pitch_mm": float(pitch_txt) if pitch_txt else None,
        "designation": designation,
    }


def _cosmetique_sain(v, depth, nominal):
    """§144 : le Diameter_mm lu sur les paramètres de définition d'un filetage
    cosmétique vaut en fait la profondeur aveugle (terrain V143 : M6 3,0 =
    profondeur, M4 8,0 = profondeur — l'extraction lit la mauvaise propriété).
    Écarter cette valeur fausse ; le repli formule du mineur ISO prend le
    relais à la pose. Un Ø cosmétique interne crédible vaut le nominal."""
    if v is None:
        return None
    if depth is not None and abs(v - depth) <= 0.01 and (nominal is None or abs(v - nominal) > 0.05):
        return None
    return v


def _params(frec):
    return frec.get("params") or {}


def _disp_values_mm(frec):
    """Valeurs SI brutes des cotes affichées d'une feature."""
    out = []
    for d in frec.get("display_dimensions") or []:
        v = _num((d or {}).get("system_value"))
        if v is not None:
            out.append((str((d or {}).get("full_name") or (d or {}).get("name") or ""), v))
    return out


def _thread_cosmetic(frec, parent_name):
    """Filetage cosmétique (sous-feature ou top-level) -> fait."""
    p = _params(frec)
    callout = p.get("ThreadCallout") or p.get("Size") or ""
    des = parse_designation(callout)
    nominal = des.get("nominal_mm")
    diam_cos = _num(p.get("Diameter_mm"))
    if nominal is None and diam_cos is not None:
        nominal = diam_cos  # non métrique : Ø cosmétique du modèle
    depth = _num(p.get("BlindDepth_mm"))
    endc = p.get("EndCondition")
    traversant = endc == 1
    if traversant:
        depth = None
    interne = None
    if nominal is not None and diam_cos is not None:
        # Cosmétique ext. : Diameter = mineur (< nominal) ; taraudage :
        # Diameter = nominal (terrain test2 : 4,891 vs M6 ; 4,0 vs M4).
        if diam_cos < nominal - 0.05:
            interne = False
        elif abs(diam_cos - nominal) <= 0.05:
            interne = True
    return {
        "designation": des.get("designation") or (str(callout).strip() or None),
        "nominal_mm": nominal,
        "pitch_mm": des.get("pitch_mm"),
        "depth_mm": depth,
        "traversant": bool(traversant),
        "interne": interne,
        "drill_diameter_mm": None,
        "drill_depth_mm": None,
        "drill_point_deg": None,
        "cosmetic_diameter_mm": _cosmetique_sain(diam_cos, depth, nominal),
        "callout_raw": str(callout) if callout else None,
        "feature_name": frec.get("name") or parent_name or "?",
        "parent_feature_name": parent_name,
        "source": "cosmetic",
    }


def _dims_esquisse_de(frec):
    """Cotes d'une sous-feature esquisse : bloc sketch sinon cotes affichées."""
    sk = frec.get("sketch") or {}
    if sk.get("dimensions"):
        return sk["dimensions"]
    return frec.get("display_dimensions") or []


def _thread_wizard(frec):
    """Trou taraudé/perçage HoleWizard -> fait complet (désignation,
    profondeur filetée, foret Ø/profondeur/pointe lus dans l'esquisse
    du wizard). Taraudage = interne par construction."""
    p = _params(frec)
    sub_cos = None
    drill_diam = drill_depth = drill_point = None
    for sub in frec.get("subfeatures") or []:
        st = str(sub.get("type") or "").lower()
        if "cosmetic" in st and sub_cos is None:
            sub_cos = sub
        for d in _dims_esquisse_de(sub):
            nom = str((d or {}).get("full_name") or (d or {}).get("name") or "").lower()
            v = _num((d or {}).get("system_value"))
            if v is None:
                continue
            if drill_diam is None and ("diamètre du trou" in nom or "drill diameter" in nom
                                       or ("diamètre" in nom and "trou" in nom)):
                drill_diam = _si_mm(v)
            elif drill_depth is None and ("profondeur du trou" in nom or "drill depth" in nom
                                          or ("profondeur" in nom and "trou" in nom)):
                drill_depth = _si_mm(v)
            elif drill_point is None and ("pointe" in nom or "point angle" in nom):
                drill_point = _angle_deg(v)
    callout = ""
    depth = _num(p.get("ThreadDepth_mm"))
    if sub_cos is not None:
        sp = _params(sub_cos)
        callout = sp.get("ThreadCallout") or sp.get("Size") or ""
        if depth is None:
            depth = _num(sp.get("BlindDepth_mm"))
    des = parse_designation(callout) or parse_designation(frec.get("name") or "")
    endc = p.get("EndCondition")
    if sub_cos is not None and _params(sub_cos).get("EndCondition") == 1:
        endc = 1
    traversant = endc == 1
    if traversant:
        depth = None
    return {
        "designation": des.get("designation"),
        "nominal_mm": des.get("nominal_mm"),
        "pitch_mm": des.get("pitch_mm"),
        "depth_mm": depth,
        "traversant": bool(traversant),
        "interne": True,
        "drill_diameter_mm": drill_diam,
        "drill_depth_mm": drill_depth,
        "drill_point_deg": drill_point,
        "cosmetic_diameter_mm": _cosmetique_sain(_num(_params(sub_cos).get("Diameter_mm")), depth, des.get("nominal_mm")) if sub_cos else None,
        "callout_raw": str(callout) if callout else None,
        "feature_name": frec.get("name") or "?",
        "parent_feature_name": frec.get("name"),
        "source": "holewizard",
    }


def _chamfer_fait(frec):
    """Chanfrein : intention (distance × angle) depuis la définition
    (§135 listes blanches) ; repli cotes affichées (distance = plus
    petite valeur, angle = la plus grande si < π rad) pour les JSON
    §134 où la définition brute ne portait pas Distance/Angle."""
    p = _params(frec)
    dist = _num(p.get("Distance_mm"))
    ang = _num(p.get("Angle_deg"))
    if dist is None or ang is None:
        vals = [v for _n, v in _disp_values_mm(frec) if v > 0]
        if dist is None and vals:
            dist = round(min(vals) * 1000.0, 4)
        if ang is None and vals:
            _mx = max(vals)
            if 0.05 < _mx < math.pi:
                ang = round(math.degrees(_mx), 4)
    if dist is None and ang is None:
        return None
    return {"distance_mm": dist, "angle_deg": ang,
            "feature_name": frec.get("name") or "?"}


def _fillet_fait(frec):
    """Congé : rayon depuis la définition sinon cote affichée."""
    p = _params(frec)
    r = _num(p.get("Radius_mm"))
    if r is None:
        vals = [v for _n, v in _disp_values_mm(frec) if v > 0]
        if vals:
            r = round(vals[0] * 1000.0, 4)
    if r is None:
        return None
    return {"radius_mm": r, "feature_name": frec.get("name") or "?"}


def _index_esquisse(sketches, frec):
    sk = frec.get("sketch") or {}
    dims = sk.get("dimensions") or []
    if not dims:
        return
    nom = frec.get("name") or "?"
    lst = []
    for d in dims:
        if not isinstance(d, dict):
            continue
        lst.append({
            "name": d.get("name") or "",
            "full_name": d.get("full_name") or "",
            "value_mm": _si_mm(d.get("system_value")),
            "system_value": _num(d.get("system_value")),
            "type2": d.get("type2") if isinstance(d.get("type2"), int) else None,
            "driven_state": d.get("driven_state") if isinstance(d.get("driven_state"), int) else None,
        })
    if lst:
        sketches[nom] = lst


def _richesse_thread(t):
    n = 0
    for k in ("designation", "nominal_mm", "pitch_mm", "depth_mm",
              "drill_diameter_mm", "drill_depth_mm", "drill_point_deg"):
        if t.get(k) is not None:
            n += 1
    return n


def faits_arbre(data):
    """Faits de l'arbre de création : threads, chamfers, fillets,
    sketches (+ compteurs). Arbre absent -> listes vides (repli total
    sur le planner B-Rep, comportement §117 inchangé)."""
    mge = (data or {}).get("model_geometry_evidence") or {}
    tree = mge.get("feature_tree") or []
    threads: list[dict] = []
    chamfers: list[dict] = []
    fillets: list[dict] = []
    sketches: dict[str, list] = {}
    for f in tree:
        if not isinstance(f, dict):
            continue
        _index_esquisse(sketches, f)
        for sub in f.get("subfeatures") or []:
            if isinstance(sub, dict):
                _index_esquisse(sketches, sub)
        tl = str(f.get("type") or "").lower()
        if "holewzd" in tl:
            threads.append(_thread_wizard(f))  # cosmétique incluse, pas de double scan
        else:
            if "cosmetic" in tl:
                threads.append(_thread_cosmetic(f, None))
            for sub in f.get("subfeatures") or []:
                if isinstance(sub, dict) and "cosmetic" in str(sub.get("type") or "").lower():
                    threads.append(_thread_cosmetic(sub, f.get("name")))
        if "chamfer" in tl:
            ch = _chamfer_fait(f)
            if ch:
                chamfers.append(ch)
        if "fillet" in tl:
            fi = _fillet_fait(f)
            if fi:
                fillets.append(fi)
    # Dédoublonnage filetages (cosmétique vue en top-level ET sous-feature)
    dedup: dict[tuple, dict] = {}
    for t in threads:
        cle = (t.get("designation"), t.get("nominal_mm"), t.get("depth_mm"))
        if cle == (None, None, None):
            continue
        if cle not in dedup or _richesse_thread(t) > _richesse_thread(dedup[cle]):
            dedup[cle] = t
    return {
        "present": bool(tree),
        "feature_count": len(tree),
        "threads": list(dedup.values()),
        "chamfers": chamfers,
        "fillets": fillets,
        "sketches": sketches,
    }
