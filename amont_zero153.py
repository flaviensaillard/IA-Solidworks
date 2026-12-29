# -*- coding: utf-8 -*-
"""§153 — Amont Cotation 1 réécrit ENTIÈREMENT de zéro.

Extraction du modèle + schéma DimXpert maison, dans CE fichier seul,
sans importer aucun module amont préexistant (ni lecture de géométrie,
ni planification, ni lecteur d'arbre, ni schéma antérieur). Imports :
bibliothèque standard + win32com uniquement.

Chaîne (même procédure que DimXpert en dessin, côté modèle) :
1. `--extract <plan.sldrw> <extraction.json>` : retrouve le modèle
   référencé par les vues du plan, lit les faces B-Rep du modèle
   (cylindriques / coniques / toriques / planaires : paramètres de
   surface, boîtes, fonction source) et l'arbre de création (features,
   définitions par interfaces autorisées, cotes affichées, cotes
   d'esquisses, sous-features filetage cosmétique).
2. `build_plan_zero(extraction)` : reconstruit les fonctions
   manufacturières tournées (tronçons le long de l'axe principal,
   filetages, chanfreins, congés) et émet UNE cote par item de schéma :
   longueur totale, longueur+diamètre par tronçon, désignation par
   filetage (+ longueur filetée externe), jambe×angle par chanfrein
   (+ Ø d'embouchure), R par congé. Aucune cote inventée : un item
   sans géométrie d'appui est noté au rapport, jamais dimensionné.

Périmètre assumé : pièces tournées (axe principal dominant). Hors
périmètre, le plan sort vide avec des notes explicites plutôt que des
cotes devinées.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Petite géométrie vectorielle (réécrite pour ce fichier)
# ---------------------------------------------------------------------------

def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(v):
    n = math.sqrt(_dot(v, v))
    if n <= 0:
        return None
    return (v[0] / n, v[1] / n, v[2] / n)


def _station(p, axe):
    return _dot(p, axe)


def _point_sur_axe(axe, ref, s):
    """Point de la droite d'axe repéré par `ref`, à la station s."""
    d = s - _dot(ref, axe)
    return tuple(ref[k] + axe[k] * d for k in range(3))


def _fmt(v):
    return ("%g" % float(v)).replace(".", ",")


# ---------------------------------------------------------------------------
# Lecture COM défensive (liaison tardive ; jamais d'appel d'un objet COM
# déjà obtenu — parade pywin32 documentée dans le projet)
# ---------------------------------------------------------------------------

def _val(obj, nom, defaut=None):
    """Propriété ou méthode sans argument, en une seule lecture sûre."""
    if obj is None:
        return defaut
    try:
        v = getattr(obj, nom)
    except Exception:
        return defaut
    if hasattr(v, "_oleobj_"):
        return v
    if callable(v):
        try:
            return v()
        except Exception:
            return defaut
    return v


def _call(obj, nom, *args, defaut=None):
    if obj is None:
        return defaut
    try:
        m = getattr(obj, nom)
    except Exception:
        return defaut
    try:
        return m(*args)
    except Exception:
        return defaut


def _seq(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return list(v)
    try:
        return list(v)
    except Exception:
        return [v]


def _floats(v, n=None):
    out = []
    for x in _seq(v):
        try:
            out.append(float(x))
        except Exception:
            return None
    if n is not None and len(out) < n:
        return None
    return out


def _texte(v):
    return str(v) if isinstance(v, str) and v.strip() else None


# Fabrique de casts typés (module makepy du TLB SolidWorks). Un cast qui
# échoue lève : les listes blanches de propriétés par interface exigent
# une vraie interface, sinon les lectures parasites réapparaissent.
_TLB_SW = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_MODULE_SW = None
_MODULE_SW_TENTE = False


def _dispatch_propre(obj):
    ole = getattr(obj, "_oleobj_", obj)
    if hasattr(ole, "InvokeTypes"):
        return ole
    qi = getattr(ole, "QueryInterface", None)
    if not callable(qi):
        return obj
    try:
        import pythoncom

        return qi(pythoncom.IID_IDispatch)
    except Exception:
        return obj


def _fabrique_cast():
    global _MODULE_SW, _MODULE_SW_TENTE
    if _MODULE_SW_TENTE:
        module = _MODULE_SW
    else:
        _MODULE_SW_TENTE = True
        try:
            from win32com.client import gencache

            _MODULE_SW = gencache.EnsureModule(*_TLB_SW)
        except Exception:
            _MODULE_SW = None
        module = _MODULE_SW
    if module is None:
        return None

    def cast(obj, interface):
        if obj is None:
            return None
        cls = getattr(module, interface, None)
        if cls is None:
            raise AttributeError(interface)
        return cls(_dispatch_propre(obj))

    return cast


def _cast_ou_raw(cast, obj, interface):
    if obj is None or cast is None:
        return obj
    try:
        return cast(obj, interface)
    except Exception:
        return obj


# ---------------------------------------------------------------------------
# Extraction des faces B-Rep du modèle
# ---------------------------------------------------------------------------

def _boite_face(face):
    """(min_mm, max_mm, taille_mm) depuis IFace2.GetBox, ou None."""
    b = _floats(_call(face, "GetBox"), 6)
    if b is None:
        return None
    mn = tuple(b[k] * 1000.0 for k in range(3))
    mx = tuple(b[k + 3] * 1000.0 for k in range(3))
    taille = tuple(abs(mx[k] - mn[k]) for k in range(3))
    return mn, mx, taille


def _feature_source(face, cast):
    f = _cast_ou_raw(cast, _call(face, "GetFeature"), "IFeature")
    if f is None:
        return None, None
    nom = _texte(_val(f, "Name"))
    typ = _texte(_call(f, "GetTypeName2")) or _texte(_val(f, "GetTypeName2"))
    return nom, typ


def read_faces(part_doc, cast=None):
    """Faces du modèle : cylindres, plans, cônes, tores + boîte globale.

    Paramètres de surface lues via les propriétés officielles
    CylinderParams / PlaneParams / ConeParams / TorusParams.
    Retourne (faces_par_type, bbox_min_mm, bbox_max_mm, avertissements).
    """
    faces = {"cylindrical_faces": [], "planar_faces": [],
             "conical_faces": [], "toroidal_faces": []}
    avert = []
    corps = _seq(_call(part_doc, "GetBodies2", 0, True))
    if not corps:
        corps = _seq(_call(part_doc, "GetBodies2", 0, False))
    if not corps:
        avert.append("GetBodies2 n'a rendu aucun corps solide")
        return faces, None, None, avert
    gmin = [math.inf] * 3
    gmax = [-math.inf] * 3
    compteurs = {"cylindrical_faces": 0, "planar_faces": 0,
                 "conical_faces": 0, "toroidal_faces": 0}

    def etend_boite(boite):
        if not boite:
            return
        mn, mx, _t = boite
        for k in range(3):
            gmin[k] = min(gmin[k], mn[k])
            gmax[k] = max(gmax[k], mx[k])

    for corps_i, corps_obj in enumerate(corps):
        for face_raw in _seq(_call(corps_obj, "GetFaces")):
            face = face_raw
            surf = _cast_ou_raw(cast, _call(face, "GetSurface"), "ISurface")
            if surf is None:
                continue

            def drapeau(nom):
                v = _val(surf, nom)
                return bool(v) if v is not None else False

            boite = _boite_face(face)
            src_nom, src_type = _feature_source(face, cast)
            aire = None
            try:
                aire = float(_call(face, "GetArea"))
            except Exception:
                aire = None
            base = {
                "source_feature_name": src_nom,
                "source_feature_type": src_type,
            }
            if boite:
                base["box_min_mm"] = [round(x, 6) for x in boite[0]]
                base["box_max_mm"] = [round(x, 6) for x in boite[1]]
                base["face_box_size_mm"] = [round(x, 6) for x in boite[2]]
            if aire is not None:
                base["area_m2"] = aire
            etend_boite(boite)

            if drapeau("IsCylinder"):
                p = _floats(_val(surf, "CylinderParams"), 7)
                if p is None:
                    continue
                compteurs["cylindrical_faces"] += 1
                faces["cylindrical_faces"].append({
                    "face_id": f"cyl_{compteurs['cylindrical_faces']:04d}",
                    "origin_mm": [round(p[k] * 1000.0, 6) for k in range(3)],
                    "axis": [round(p[3 + k], 8) for k in range(3)],
                    "radius_mm": round(p[6] * 2000.0 / 2.0, 6),
                    "diameter_mm": round(p[6] * 2000.0, 6),
                    **base,
                })
            elif drapeau("IsPlane"):
                p = _floats(_val(surf, "PlaneParams"), 6)
                if p is None:
                    continue
                normale = _unit(tuple(p[0:3])) or (0.0, 0.0, 0.0)
                origine = tuple(p[3 + k] * 1000.0 for k in range(3))
                compteurs["planar_faces"] += 1
                faces["planar_faces"].append({
                    "face_id": f"pln_{compteurs['planar_faces']:04d}",
                    "normal": [round(x, 8) for x in normale],
                    "origin_mm": [round(x, 6) for x in origine],
                    "signed_offset_mm": round(_dot(normale, origine), 6),
                    **base,
                })
            elif drapeau("IsCone"):
                p = _floats(_val(surf, "ConeParams"), 7)
                compteurs["conical_faces"] += 1
                rec = {
                    "face_id": f"con_{compteurs['conical_faces']:04d}",
                    **base,
                }
                if p is not None:
                    rec["origin_mm"] = [round(p[k] * 1000.0, 6) for k in range(3)]
                    rec["axis"] = [round(p[3 + k], 8) for k in range(3)]
                    rec["reference_radius_mm"] = round(p[6] * 1000.0, 6)
                    rec["half_angle_rad"] = round(p[7], 8) if len(p) >= 8 else None
                faces["conical_faces"].append(rec)
            elif drapeau("IsToroid") or drapeau("IsToroidal") or drapeau("IsTorus"):
                p = _floats(_val(surf, "TorusParams"), 8)
                compteurs["toroidal_faces"] += 1
                rec = {
                    "face_id": f"tor_{compteurs['toroidal_faces']:04d}",
                    "minor_radius_mm": round(p[7] * 1000.0, 6) if p else None,
                    **base,
                }
                if p is not None:
                    rec["origin_mm"] = [round(p[k] * 1000.0, 6) for k in range(3)]
                    rec["axis"] = [round(p[3 + k], 8) for k in range(3)]
                    rec["major_radius_mm"] = round(p[6] * 1000.0, 6)
                faces["toroidal_faces"].append(rec)
            else:
                avert.append(f"face de type non lu (corps {corps_i})")
    if gmin[0] == math.inf:
        return faces, None, None, avert
    return faces, [round(x, 6) for x in gmin], [round(x, 6) for x in gmax], avert


# ---------------------------------------------------------------------------
# Arbre de création du modèle
# ---------------------------------------------------------------------------

# Propriétés (listes blanches par interface de définition). Les longueurs
# arrivent en mètres SI : conversion *_mm explicite, jamais devinée.
_DEFS_PAR_INTERFACE = {
    "IChamferFeatureData": ("Distance", "Distance2", "Angle", "ChamferType"),
    "ICosmeticThreadFeatureData": ("ThreadCallout", "Size", "Diameter",
                                    "BlindDepth", "EndCondition", "DiameterType"),
    "IWizardHoleFeatureData2": ("ThreadDepth", "HoleDepth", "Diameter",
                                  "EndCondition", "ThreadCallout", "DiameterType"),
    "IFilletFeatureData": ("Radius", "ConstantRadiusType", "FilletType"),
    "IRevolveFeatureData": ("Angle", "ReversedDirection"),
    "IExtrudeFeatureData": ("Depth", "EndCondition", "Type"),
}
_CLES_MM = {"Distance", "Distance2", "Diameter", "BlindDepth", "ThreadDepth",
            "HoleDepth", "Radius", "Depth"}


def _params_definition(feat, cast):
    """Paramètres de définition SI convertis, via une vraie interface."""
    raw = _call(feat, "GetDefinition")
    if raw is None:
        return {}
    for interface, cles in _DEFS_PAR_INTERFACE.items():
        try:
            obj = cast(raw, interface) if cast is not None else raw
        except Exception:
            continue
        sorts = {}
        for cle in cles:
            v = _val(obj, cle)
            if v is None:
                continue
            if isinstance(v, str):
                if v.strip():
                    sorts[cle] = v
            elif cle in _CLES_MM and isinstance(v, (int, float)):
                sorts[f"{cle}_mm"] = round(float(v) * 1000.0, 6)
            elif isinstance(v, (int, float, bool)):
                sorts[cle] = v
        if sorts:
            return sorts
        if cast is None:
            # Sans fabrique typée : premier jeu non vide lu ci-dessus.
            continue
    return {}


def _enreg_dim(dim):
    if dim is None:
        return None
    return {
        "name": _texte(_val(dim, "Name")),
        "full_name": _texte(_val(dim, "FullName")),
        "system_value": _val(dim, "SystemValue"),
        "type2": _val(dim, "Type2"),
        "driven_state": _val(dim, "DrivenState"),
    }


def _cotes_affichees(feat):
    out = []
    dd = _call(feat, "GetFirstDisplayDimension")
    garde = 0
    while dd is not None and garde < 80:
        garde += 1
        dim = _call(dd, "GetDimension2", 0)
        rec = _enreg_dim(dim)
        if rec:
            out.append(rec)
        suiv = _call(feat, "GetNextDisplayDimension", dd)
        if suiv is dd:
            break
        dd = suiv
    return out


def _cotes_esquisse(feat, cast):
    sk = _cast_ou_raw(cast, _call(feat, "GetSpecificFeature2"), "ISketch")
    if sk is None:
        return []
    out = []
    for dim in _seq(_call(sk, "GetDimensions")):
        rec = _enreg_dim(dim)
        if rec:
            out.append(rec)
    return out


def _enreg_feature(feat, cast, profondeur=0):
    if feat is None:
        return None
    rec = {
        "name": _texte(_val(feat, "Name")),
        "type": _texte(_call(feat, "GetTypeName2")) or _texte(_val(feat, "GetTypeName2")),
        "params": _params_definition(feat, cast),
        "display_dimensions": _cotes_affichees(feat),
        "sketch_dimensions": _cotes_esquisse(feat, cast),
        "subfeatures": [],
    }
    if profondeur < 2:
        sous = _call(feat, "GetFirstSubFeature")
        garde = 0
        while sous is not None and garde < 40:
            garde += 1
            rec_s = _enreg_feature(sous, cast, profondeur + 1)
            if rec_s:
                rec["subfeatures"].append(rec_s)
            suiv = _call(feat, "GetNextSubFeature", sous)
            if suiv is sous:
                break
            sous = suiv
    return rec


def read_feature_tree(doc, cast=None):
    """Chaîne des features du modèle (FirstFeature/GetNextFeature)."""
    arbre = []
    feat = _val(doc, "FirstFeature")
    if feat is None:
        feat = _call(doc, "GetFirstFeature")
    garde = 0
    while feat is not None and garde < 500:
        garde += 1
        rec = _enreg_feature(feat, cast)
        if rec:
            arbre.append(rec)
        suiv = _call(feat, "GetNextFeature")
        if suiv is feat:
            break
        feat = suiv
    return arbre


# ---------------------------------------------------------------------------
# Faits manufacturiers lus dans l'arbre (désignations, intentions)
# ---------------------------------------------------------------------------

_RE_DESIG = re.compile(r"\b([MG])\s*(\d+(?:[.,]\d+)?)\s*(?:[x×]\s*(\d+(?:[.,]\d+)?))?", re.I)


def _nombre(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _designation(texte):
    """« M6x1.0 » / « Trou taraudé M4x0.7 » -> (désignation, nominal, pas)."""
    if not texte:
        return None, None, None
    m = _RE_DESIG.search(str(texte))
    if not m:
        return None, None, None
    nominal = float(m.group(2).replace(",", "."))
    pas_txt = m.group(3).replace(",", ".") if m.group(3) else None
    des = m.group(1).upper() + m.group(2).replace(",", ".")
    if pas_txt:
        des += "x" + pas_txt
    return des, nominal, (float(pas_txt) if pas_txt else None)


def _angle_depuis_brut(v):
    """Angle SI brut (radians si <= 2π) -> degrés."""
    f = _nombre(v)
    if f is None:
        return None
    return math.degrees(f) if abs(f) <= 2.0 * math.pi + 0.01 else f


def _valeur_cote_mm(rec_dim):
    v = _nombre((rec_dim or {}).get("system_value"))
    return round(v * 1000.0, 6) if v is not None else None


def faits_arbre_zero(arbre):
    """Filetages / chanfreins / congés déduits de l'arbre de création.

    Règle apprise au terrain et réappliquée ici : le Diameter lu sur la
    définition d'un filetage cosmétique vaut la profondeur (parasite) —
    il n'est donc JAMAIS utilisé pour dimensionner. Le nominal vient de
    la désignation ; le foret, de la définition du trou / de son esquisse.
    """
    threads, chamfers, fillets = [], [], []

    def ajouter_thread(entree):
        cle = (entree.get("designation"), entree.get("source_feature"))
        for t in threads:
            if (t.get("designation"), t.get("source_feature")) == cle:
                for k, v in entree.items():
                    if t.get(k) is None and v is not None:
                        t[k] = v
                return
        threads.append(entree)

    def visite(rec, parent=None):
        typ = str(rec.get("type") or "")
        nom = str(rec.get("name") or "")
        params = rec.get("params") or {}
        if typ == "CosmeticThread":
            txt = _texte(params.get("ThreadCallout")) or _texte(params.get("Size")) \
                or (parent or {}).get("name")
            des, nominal, pas = _designation(txt)
            if des:
                parent_type = str((parent or {}).get("type") or "")
                nom_parent = str((parent or {}).get("name") or "")
                interne = parent_type == "HoleWzd" or "trou" in nom_parent.lower() \
                    or "tap" in nom_parent.lower()
                ajouter_thread({
                    "designation": des,
                    "nominal_mm": nominal,
                    "pitch_mm": pas,
                    "depth_mm": _nombre(params.get("BlindDepth_mm")),
                    "interne": interne,
                    "drill_diameter_mm": _nombre((parent or {}).get("params", {}).get("Diameter_mm"))
                    if parent_type == "HoleWzd" else None,
                    "drill_depth_mm": _nombre((parent or {}).get("params", {}).get("HoleDepth_mm"))
                    if parent_type == "HoleWzd" else None,
                    "source_feature": nom_parent,
                    "parent_type": parent_type,
                })
        elif typ == "HoleWzd":
            # Le nom SW colle un compteur (« …M4x0.71 ») : la désignation
            # fait foi depuis le ThreadCallout du cosmétique fils, jamais
            # depuis le nom seul (repli seulement).
            txt = _texte(params.get("ThreadCallout"))
            if not txt:
                for sous in rec.get("subfeatures") or []:
                    if str(sous.get("type") or "") == "CosmeticThread":
                        txt = _texte((sous.get("params") or {}).get("ThreadCallout")) \
                            or _texte((sous.get("params") or {}).get("Size"))
                        if txt:
                            break
            if not txt:
                txt = nom
            des, nominal, pas = _designation(txt)
            if des:
                forage = _nombre(params.get("Diameter_mm"))
                prof_forage = _nombre(params.get("HoleDepth_mm"))
                # Cotes de l'esquisse du trou (foret) des sous-features.
                for sous in rec.get("subfeatures") or []:
                    for d in sous.get("sketch_dimensions") or []:
                        label = str(d.get("name") or "").lower()
                        if "taraud" not in label and "tap" not in label:
                            continue
                        if "diam" in label and forage is None:
                            forage = _valeur_cote_mm(d)
                        elif "prof" in label and prof_forage is None:
                            prof_forage = _valeur_cote_mm(d)
                ajouter_thread({
                    "designation": des,
                    "nominal_mm": nominal,
                    "pitch_mm": pas,
                    "depth_mm": _nombre(params.get("ThreadDepth_mm")),
                    "interne": True,
                    "drill_diameter_mm": forage,
                    "drill_depth_mm": prof_forage,
                    "source_feature": nom,
                    "parent_type": typ,
                })
        elif typ == "Chamfer":
            dist = _nombre(params.get("Distance_mm"))
            ang = _angle_depuis_brut(params.get("Angle"))
            dims = rec.get("display_dimensions") or []
            if dist is None and dims:
                dist = _valeur_cote_mm(dims[0])
            if ang is None and len(dims) > 1:
                ang = _angle_depuis_brut(_nombre(dims[1].get("system_value")))
            chamfers.append({
                "distance_mm": dist,
                "angle_deg": ang,
                "source_feature": nom,
            })
        elif typ == "Fillet":
            rayon = _nombre(params.get("Radius_mm"))
            dims = rec.get("display_dimensions") or []
            if rayon is None and dims:
                rayon = _valeur_cote_mm(dims[0])
            fillets.append({"radius_mm": rayon, "source_feature": nom})
        for sous in rec.get("subfeatures") or []:
            visite(sous, rec)

    for rec in arbre or []:
        visite(rec)
    return {"threads": threads, "chamfers": chamfers, "fillets": fillets}


# ---------------------------------------------------------------------------
# Schéma par fonction manufacturière tournée -> plan de cotation
# ---------------------------------------------------------------------------

def _intervalle_axial(face, axe):
    """(s_min, s_max) de la boîte de la face le long de l'axe principal."""
    mn, mx = face.get("box_min_mm"), face.get("box_max_mm")
    if not mn or not mx:
        origine = face.get("origin_mm") or [0.0, 0.0, 0.0]
        s = _station(tuple(float(x) for x in origine), axe)
        return s, s
    coins = [(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
    sts = [_station(c, axe) for c in coins]
    return min(sts), max(sts)


def build_plan_zero(extraction):
    """Construit le plan de cotation (dimensions par fonction) à zéro.

    Entrée : le JSON produit par ce même fichier (`--extract`).
    Sortie : {"dimensions": [...], "notes": [...], "faits": {...}} —
    format directement consommable par le moteur de pose séparé.
    """
    extraction = extraction or {}
    mg = extraction.get("model_geometry_evidence") or extraction
    cylindres = list(mg.get("cylindrical_faces") or [])
    cones = list(mg.get("conical_faces") or [])
    tores = list(mg.get("toroidal_faces") or [])
    plans = list(mg.get("planar_faces") or [])
    arbre = list(mg.get("feature_tree") or [])
    faits = faits_arbre_zero(arbre)
    notes = []

    bbox_min = extraction.get("bbox_min_mm") or (mg.get("bounding_box") or {}).get("min_mm")
    bbox_max = extraction.get("bbox_max_mm") or (mg.get("bounding_box") or {}).get("max_mm")
    if not cylindres or not bbox_min or not bbox_max:
        notes.append("géométrie tournée absente (aucun cylindre ou boîte) : plan vide, rien n'est inventé")
        return {"dimensions": [], "notes": notes, "faits": faits,
                "source": "amont_zero153 (§153)"}

    # Axe principal : celui du plus gros cylindre (aire), signe canonique.
    def _aire(f):
        a = _nombre(f.get("area_m2"))
        return a if a is not None else -1.0

    gros = max(cylindres, key=_aire)
    axe_brut = _unit(tuple(float(x) for x in (gros.get("axis") or [0, 0, 1])))
    if axe_brut is None:
        notes.append("axe du plus gros cylindre illisible : plan vide")
        return {"dimensions": [], "notes": notes, "faits": faits,
                "source": "amont_zero153 (§153)"}
    k_max = max(range(3), key=lambda k: abs(axe_brut[k]))
    if axe_brut[k_max] < 0:
        axe_brut = tuple(-x for x in axe_brut)
    axe = axe_brut

    def sur_axe_principal(f):
        a = _unit(tuple(float(x) for x in (f.get("axis") or [0, 0, 0])))
        return a is not None and abs(_dot(a, axe)) > 0.999

    # Filetages internes : leurs cylindres de foret ne sont pas des tronçons.
    desig_internes = [t for t in faits["threads"] if t.get("interne")]
    forets = {round(float(t["drill_diameter_mm"]), 3)
              for t in desig_internes if t.get("drill_diameter_mm")}

    def est_foret(f):
        src = str(f.get("source_feature_name") or "")
        styp = str(f.get("source_feature_type") or "")
        if styp == "HoleWzd" or "trou" in src.lower():
            return True
        d = _nombre(f.get("diameter_mm"))
        return d is not None and round(d, 3) in forets and "trou" in src.lower()

    cyl_axe = [f for f in cylindres if sur_axe_principal(f)]
    cyl_ext = [f for f in cyl_axe if not est_foret(f)]
    if not cyl_ext:
        notes.append("aucun tronçon externe sur l'axe principal : plan vide")
        return {"dimensions": [], "notes": notes, "faits": faits,
                "source": "amont_zero153 (§153)"}

    coins_bbox = [(x, y, z) for x in (bbox_min[0], bbox_max[0])
                  for y in (bbox_min[1], bbox_max[1]) for z in (bbox_min[2], bbox_max[2])]
    sts_bbox = [_station(c, axe) for c in coins_bbox]
    s_glob_min, s_glob_max = min(sts_bbox), max(sts_bbox)
    ref = tuple(float(x) for x in (gros.get("origin_mm") or [0.0, 0.0, 0.0]))

    def pt_station(s):
        return [round(x, 6) for x in _point_sur_axe(axe, ref, s)]

    # Bornes de tronçons : plans d'épaulement perpendiculaires à l'axe.
    bornes = {round(s_glob_min, 4), round(s_glob_max, 4)}
    for p in plans:
        n = _unit(tuple(float(x) for x in (p.get("normal") or [0, 0, 0])))
        if n is not None and abs(_dot(n, axe)) > 0.999 and p.get("origin_mm"):
            s = _station(tuple(float(x) for x in p["origin_mm"]), axe)
            if s_glob_min - 0.02 <= s <= s_glob_max + 0.02:
                bornes.add(round(s, 4))
    if len(bornes) < 3:
        for f in cyl_ext:
            a, b = _intervalle_axial(f, axe)
            bornes.add(round(a, 4))
            bornes.add(round(b, 4))
    bornes = sorted(bornes)

    # Intervalles des cylindres externes pour l'affectation aux tronçons.
    intervalles = []
    for f in cyl_ext:
        a, b = _intervalle_axial(f, axe)
        intervalles.append((a, b, f))

    dimensions = []

    def ajouter(spec):
        dimensions.append(spec)

    ajouter({
        "kind": "overall",
        "value_mm": round(s_glob_max - s_glob_min, 6),
        "label": _fmt(s_glob_max - s_glob_min),
        "axis": "XYZ"[k_max],
        "entities": [str(gros.get("face_id"))] if gros.get("face_id") else [],
        "points_mm": [pt_station(s_glob_min), pt_station(s_glob_max)],
        "source": "amont_zero153: longueur totale (boîte du modèle)",
    })

    troncons = []  # (cylindre, longueur, s0, s1)
    for s0, s1 in zip(bornes, bornes[1:]):
        if s1 - s0 <= 0.01:
            continue
        smid = (s0 + s1) / 2.0
        candidat = None
        for a, b, f in intervalles:
            if a - 0.02 <= smid <= b + 0.02:
                candidat = f
                break
        if candidat is None:
            notes.append(f"tronçon {s0:g}..{s1:g} sans cylindre externe d'appui : ignoré")
            continue
        troncons.append((candidat, s1 - s0, s0, s1))

    # Filetages externes appariés par nominal = diamètre du cylindre.
    faits_ext = [t for t in faits["threads"] if not t.get("interne")]
    dia_filetes = set()
    for t in faits_ext:
        if t.get("nominal_mm"):
            dia_filetes.add(round(float(t["nominal_mm"]), 3))

    vus_dia = set()
    for f, longueur, s0, s1 in troncons:
        ajouter({
            "kind": "turned_segment",
            "value_mm": round(longueur, 6),
            "label": _fmt(longueur),
            "axis": "XYZ"[k_max],
            "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
            "points_mm": [pt_station(s0), pt_station(s1)],
            "source": "amont_zero153: tronçon tourné (longueur)",
        })
        fid = str(f.get("face_id") or "")
        dia = _nombre(f.get("diameter_mm"))
        if fid in vus_dia or dia is None:
            continue
        vus_dia.add(fid)
        if round(dia, 3) in dia_filetes:
            continue  # la désignation du filetage fait office de diamètre
        ajouter({
            "kind": "diameter_profil",
            "value_mm": round(dia, 6),
            "label": "Ø" + _fmt(dia),
            "axis": "XYZ"[k_max],
            "entities": [fid],
            "source": "amont_zero153: diamètre de tronçon",
        })

    # Filetages : une désignation par fonction ; longueur externe seulement.
    cyl_par_dia = {}
    for f in cyl_axe:
        d = _nombre(f.get("diameter_mm"))
        if d is not None:
            cyl_par_dia.setdefault(round(d, 3), f)
    for t in faits["threads"]:
        des = t.get("designation")
        if not des:
            continue
        if not t.get("interne"):
            f = cyl_par_dia.get(round(float(t.get("nominal_mm") or -1), 3))
            if f is None:
                notes.append(f"filetage externe {des} sans cylindre au nominal : non émis")
                continue
            ajouter({
                "kind": "thread",
                "value_mm": round(float(t["nominal_mm"]), 6),
                "nominal_mm": round(float(t["nominal_mm"]), 6),
                "pitch_mm": t.get("pitch_mm"),
                "designation": des,
                "label": des,
                "interne": False,
                "depth_mm": t.get("depth_mm"),
                "axis": "XYZ"[k_max],
                "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
                "source": "amont_zero153: filetage externe (arbre)",
            })
            prof = _nombre(t.get("depth_mm"))
            if prof:
                ajouter({
                    "kind": "thread_length",
                    "value_mm": round(prof, 6),
                    "nominal_mm": round(float(t["nominal_mm"]), 6),
                    "pitch_mm": t.get("pitch_mm"),
                    "cosmetic_diameter_mm": None,
                    "label": f"Longueur filetage {des} {_fmt(prof)}",
                    "axis": "XYZ"[k_max],
                    "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
                    "source": "amont_zero153: longueur filetée externe (arbre)",
                })
        else:
            cible = _nombre(t.get("drill_diameter_mm"))
            f = None
            if cible is not None:
                f = cyl_par_dia.get(round(cible, 3))
            if f is None:
                for cand in cyl_axe:
                    if str(cand.get("source_feature_name") or "") == str(t.get("source_feature") or ""):
                        f = cand
                        break
            if f is None:
                notes.append(f"taraudage interne {des} sans cylindre de foret : non émis")
                continue
            ajouter({
                "kind": "thread",
                "value_mm": round(float(t.get("nominal_mm") or cible or 0), 6),
                "nominal_mm": _nombre(t.get("nominal_mm")),
                "pitch_mm": t.get("pitch_mm"),
                "designation": des,
                "label": des,
                "interne": True,
                "drill_diameter_mm": cible,
                "depth_mm": t.get("depth_mm"),
                "axis": "XYZ"[k_max],
                "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
                "source": "amont_zero153: taraudage interne (arbre) — profondeur jamais dimensionnée",
            })

    # Chanfreins : cônes de l'axe principal ; jambe × angle (+ Ø embouchure).
    iax = k_max
    for cone in cones:
        a_cone = _unit(tuple(float(x) for x in (cone.get("axis") or [0, 0, 0])))
        if a_cone is None or abs(_dot(a_cone, axe)) <= 0.999:
            continue
        taille = cone.get("face_box_size_mm") or [0.0, 0.0, 0.0]
        ax_len = float(taille[iax]) if len(taille) == 3 else 0.0
        transverses = [float(taille[k]) for k in range(3) if k != iax] if len(taille) == 3 else []
        if ax_len <= 0.01 or not transverses:
            notes.append(f"cône {cone.get('face_id')} sans boîte exploitable : ignoré")
            continue
        rmax = max(transverses) / 2.0
        demi = _nombre(cone.get("half_angle_rad"))
        fait = None
        for ch in faits["chamfers"]:
            if ch.get("source_feature") and ch.get("source_feature") == cone.get("source_feature_name"):
                fait = ch
                break
        if fait is None and faits["chamfers"]:
            fait = faits["chamfers"][0]
        jambe = _nombre((fait or {}).get("distance_mm")) or ax_len
        angle = _nombre((fait or {}).get("angle_deg"))
        if angle is None and demi is not None:
            angle = math.degrees(demi)
        if demi is not None:
            rmin = max(0.0, rmax - ax_len * math.tan(demi))
        elif angle:
            rmin = max(0.0, rmax - ax_len * math.tan(math.radians(angle)))
        else:
            rmin = rmax - jambe
        # Cylindre adjacent au rayon rmax (rayon de base du cône).
        s0c, s1c = _intervalle_axial(cone, axe)
        adj = None
        for a, b, f in intervalles:
            dia = _nombre(f.get("diameter_mm"))
            if dia is None:
                continue
            if abs(dia / 2.0 - rmax) <= 0.02 and b >= s0c - 0.02 and a <= s1c + 0.02:
                adj = f
                break
        embouchure = round(2.0 * rmin, 6)
        entites = [str(x) for x in (cone.get("face_id"), (adj or {}).get("face_id")) if x]
        ajouter({
            "kind": "chamfer",
            "value_mm": embouchure,
            "mouth_diameter_mm": embouchure,
            "leg_mm": round(jambe, 6),
            "axial_mm": round(jambe, 6),
            "angle_deg": round(angle, 6) if angle else None,
            "label": f"{_fmt(jambe)} × {_fmt(angle)}°" if angle else _fmt(jambe),
            "axis": "XYZ"[iax],
            "entities": entites,
            "source": "amont_zero153: chanfrein conique (jambe×angle)",
        })
        if embouchure > 0.01:
            ajouter({
                "kind": "diameter_profil",
                "value_mm": embouchure,
                "label": "Ø" + _fmt(embouchure),
                "axis": "XYZ"[iax],
                "entities": entites,
                "source": "amont_zero153: diamètre d'embouchure du chanfrein",
            })

    # Congés : rayons mineurs des tores.
    for tor in tores:
        r = _nombre(tor.get("minor_radius_mm"))
        if r:
            ajouter({
                "kind": "radius",
                "value_mm": round(r, 6),
                "label": "R" + _fmt(r),
                "axis": "XYZ"[k_max],
                "entities": [str(tor.get("face_id"))] if tor.get("face_id") else [],
                "source": "amont_zero153: congé (mineur du tore)",
            })

    return {
        "dimensions": dimensions,
        "notes": notes,
        "faits": faits,
        "compteurs": {
            "troncons": len(troncons),
            "cylindres": len(cylindres),
            "cones": len(cones),
            "tores": len(tores),
        },
        "source": "amont_zero153 (§153) — extraction + schéma réécrits de zéro",
    }


# ---------------------------------------------------------------------------
# Connexion SolidWorks + récupération du modèle référencé par le plan
# ---------------------------------------------------------------------------

def _connecter_sw():
    try:
        import pythoncom

        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        except Exception:
            pass
    except Exception:
        pass
    try:
        import win32com.client as w32

        raw = w32.GetActiveObject("SldWorks.Application")
    except Exception:
        try:
            import win32com.client as w32

            raw = w32.Dispatch("SldWorks.Application")
        except Exception as exc:
            print(f"[amont zero §153] SolidWorks injoignable ({type(exc).__name__} : {exc}).", flush=True)
            return None
    sw = None
    try:
        import win32com.client as w32

        sw = w32.dynamic.Dispatch(raw)
    except Exception:
        sw = raw
    for _ in range(10):
        if _val(sw, "RevisionNumber"):
            break
        time.sleep(0.5)
    return sw


def _norm_chemin(p):
    return str(p or "").replace("\\", "/").lower()


def _docs_ouverts(sw):
    docs = []
    for d in _seq(_call(sw, "GetDocuments")):
        titre = _texte(_val(d, "GetTitle")) or _texte(_val(d, "GetTitle"))
        chemin = _texte(_val(d, "GetPathName")) or _texte(_val(d, "GetPathName"))
        docs.append((d, titre, chemin))
    return docs


def _trouver_doc(sw, chemin):
    cible = _norm_chemin(chemin)
    nom = Path(str(chemin)).name.lower()
    for d, titre, ch in _docs_ouverts(sw):
        if ch and _norm_chemin(ch) == cible:
            return d
        if titre and titre.lower() == nom and not ch:
            return d
    ouvert = _call(sw, "GetOpenDocumentByName", str(chemin))
    if ouvert is not None:
        return ouvert
    return None


def _ouvrir_doc(sw, chemin, type_doc):
    import ctypes

    for byref in (True, False):
        try:
            if byref:
                e1, e2 = ctypes.c_int(0), ctypes.c_int(0)
                res = sw.OpenDoc6(str(chemin), type_doc, 1, "", ctypes.byref(e1), ctypes.byref(e2))
            else:
                res = sw.OpenDoc6(str(chemin), type_doc, 1, "", 0, 0)
        except Exception:
            continue
        doc = res[0] if isinstance(res, (tuple, list)) else res
        if doc is not None:
            return doc
    return None


def _modele_depuis_plan(doc_plan):
    """Premier modèle référencé par les vues du plan (chemin + doc si ouvert)."""
    vue = _call(doc_plan, "GetFirstView")
    garde = 0
    while vue is not None and garde < 100:
        garde += 1
        ref = _val(vue, "ReferencedDocument")
        if ref is not None:
            chemin = _texte(_val(ref, "GetPathName")) or _texte(_val(ref, "GetPathName"))
            if chemin:
                return chemin, ref
        suiv = _call(vue, "GetNextView")
        if suiv is vue:
            break
        vue = suiv
    return "", None


def extraire_depuis_plan(chemin_plan):
    """Lit le modèle du plan et retourne le dict d'extraction (§153)."""
    sw = _connecter_sw()
    if sw is None:
        return None
    titres_avant = {t for _d, t, _c in _docs_ouverts(sw) if t}
    doc_plan = _trouver_doc(sw, chemin_plan)
    ferme_titres = []
    if doc_plan is None:
        print(f"[amont zero §153] plan pas ouvert : ouverture ({Path(str(chemin_plan)).name})...", flush=True)
        doc_plan = _ouvrir_doc(sw, chemin_plan, 2)
        if doc_plan is None:
            print("[amont zero §153] ouverture du plan impossible.", flush=True)
            return None
        t = _texte(_val(doc_plan, "GetTitle"))
        if t and t not in titres_avant:
            ferme_titres.append(t)
    try:
        chemin_modele, ref_doc = _modele_depuis_plan(doc_plan)
        if not chemin_modele:
            print("[amont zero §153] aucun modèle référencé dans les vues du plan : abandon.", flush=True)
            return None
        print(f"[amont zero §153] modèle référencé : {chemin_modele}", flush=True)
        doc_modele = ref_doc
        if doc_modele is None or _texte(_val(doc_modele, "GetPathName")) is None:
            doc_modele = _trouver_doc(sw, chemin_modele)
        ouvre_modele = False
        if doc_modele is None:
            type_doc = 2 if chemin_modele.lower().endswith(".sldasm") else 1
            doc_modele = _ouvrir_doc(sw, chemin_modele, type_doc)
            if doc_modele is None:
                print("[amont zero §153] ouverture du modèle impossible.", flush=True)
                return None
            ouvre_modele = True
            time.sleep(0.5)
        if chemin_modele.lower().endswith(".sldasm"):
            print("[amont zero §153] assemblage : extraction de pièce seule non applicable (§153 tournées).", flush=True)
            return None
        try:
            _call(doc_modele, "ForceRebuild3", False)
        except Exception:
            pass
        cast = _fabrique_cast()
        part = _cast_ou_raw(cast, doc_modele, "IPartDoc")
        faces, bbox_min, bbox_max, avert = read_faces(part, cast)
        arbre = read_feature_tree(_cast_ou_raw(cast, doc_modele, "IModelDoc2"), cast)
        if ouvre_modele:
            t = _texte(_val(doc_modele, "GetTitle"))
            if t and t not in titres_avant:
                ferme_titres.append(t)
        if bbox_min is None:
            print("[amont zero §153] boîte du modèle illisible : extraction abandonnée.", flush=True)
            return None
        taille = [round(bbox_max[k] - bbox_min[k], 6) for k in range(3)]
        data = {
            "drawing_file_name": Path(str(chemin_plan)).name,
            "model_file_name": Path(chemin_modele).name,
            "bbox_min_mm": bbox_min,
            "bbox_max_mm": bbox_max,
            "bounding_box": {"min_mm": bbox_min, "max_mm": bbox_max, "size_xyz_mm": taille},
            "cylindrical_faces": faces["cylindrical_faces"],
            "planar_faces": faces["planar_faces"],
            "conical_faces": faces["conical_faces"],
            "toroidal_faces": faces["toroidal_faces"],
            "feature_tree": arbre,
            "avertissements": avert,
            "source": "amont_zero153 (§153) — extraction réécrite de zéro (faces B-Rep + arbre)",
        }
        print(f"[amont zero §153] lu : {len(faces['cylindrical_faces'])} cylindrique(s), "
              f"{len(faces['conical_faces'])} conique(s), {len(faces['toroidal_faces'])} torique(s), "
              f"{len(faces['planar_faces'])} planaire(s), {len(arbre)} feature(s).", flush=True)
        return data
    finally:
        for t in ferme_titres:
            try:
                _call(sw, "CloseDoc", t)
            except Exception:
                pass


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("Usage : amont_zero153.py --extract <plan.sldrw> <extraction.json>", flush=True)
        print("        amont_zero153.py --plan <extraction.json> <plan.json>", flush=True)
        return 2
    mode = argv[0]
    if mode == "--plan":
        if len(argv) < 3:
            print("Usage : amont_zero153.py --plan <extraction.json> <plan.json>", flush=True)
            return 2
        try:
            data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[amont zero §153] extraction illisible : {exc}", flush=True)
            return 1
        plan = build_plan_zero(data)
        Path(argv[2]).write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[amont zero §153] plan : {len(plan['dimensions'])} cote(s), "
              f"{len(plan.get('notes') or [])} note(s).", flush=True)
        return 0
    if mode == "--extract":
        if len(argv) < 3:
            print("Usage : amont_zero153.py --extract <plan.sldrw> <extraction.json>", flush=True)
            return 2
        data = extraire_depuis_plan(argv[1])
        if data is None:
            return 1
        Path(argv[2]).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[amont zero §153] extraction écrite : {argv[2]}", flush=True)
        return 0
    print(f"[amont zero §153] mode inconnu : {mode}", flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
