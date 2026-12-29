# -*- coding: utf-8 -*-
"""§123 : module « schéma DimXpert maison » pour Alice (pièces tournées).

Principe copié de DimXpert (recherche §122) : on ne dimensionne pas
des valeurs abstraites, on dimensionne des FEATURES manufacturières
reconnuues, chacune définie exactement une fois par un schéma de
cotes non redondant :

1. Reconnaissance : les tronçons tournés sont reconstruits depuis les
   cotes ``turned_segment`` du plan (stations le long de l'axe +
   entités faces) et les cylindres de l'évidence modèle (rayons).
2. Schéma requis : chaque tronçon exige UNE longueur axiale et UN
   diamètre ; chaque chanfrein/filetage une seule cote.
3. Réconciliation : les cotes du plan sont appariées aux items du
   schéma. Une seconde cote appariée au même item est un doublon →
   retirée. Un item sans cote est un manque → la cote est synthétisée
   quand la géométrie le permet (points opposés présents dans les
   variantes du tronçon), sinon signalée dans le rapport — jamais
   inventée au jugé.
"""
from __future__ import annotations

import math
import re
from typing import Any

_TOL_VAL = 0.06


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _stations(cote: dict) -> tuple[float, float] | None:
    """(s0, s1) le long de measure_dir des deux points extrêmes."""
    axe = cote.get("measure_dir_mm") or []
    pts = cote.get("points_mm") or []
    if len(axe) != 3 or len(pts) < 2:
        return None
    try:
        s = sorted(_dot([float(x) for x in p], [float(x) for x in axe]) for p in pts[:2])
    except Exception:
        return None
    return (s[0], s[1])


def _rayon_feature(cote: dict, cylindres_par_id: dict) -> float | None:
    for eid in cote.get("entities") or []:
        f = cylindres_par_id.get(eid) or {}
        d = f.get("diameter_mm")
        if isinstance(d, (int, float)) and float(d) > 0:
            return float(d) / 2.0
    return None


def _paires_opposees(cote: dict, rayon: float) -> list[list]:
    """Paires de points opposés (même station, distance ≈ 2r) trouvées
    dans les variantes du tronçon — matière première d'un Ø en profil
    synthétisé, jamais de géométrie inventée."""
    axe = cote.get("measure_dir_mm") or []
    if len(axe) != 3:
        return []
    axe = [float(x) for x in axe]
    points = []
    for var in cote.get("points_variantes_mm") or []:
        for p in var or []:
            if isinstance(p, (list, tuple)) and len(p) == 3:
                points.append(tuple(float(x) for x in p))
    if not points:
        for p in cote.get("points_mm") or []:
            if isinstance(p, (list, tuple)) and len(p) == 3:
                points.append(tuple(float(x) for x in p))
    paires = []
    vus = set()
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            a, b = points[i], points[j]
            if abs(_dot(a, axe) - _dot(b, axe)) > 0.05:
                continue  # stations différentes : pas une paire de Ø
            if abs(math.dist(a, b) - 2.0 * rayon) > 0.1:
                continue
            cle = (tuple(round(x, 3) for x in a), tuple(round(x, 3) for x in b))
            if cle in vus:
                continue
            vus.add(cle)
            paires.append([list(a), list(b)])
    return paires


def reconcilie(dimensions: list[dict], cylindres_par_id: dict | None = None) -> dict:
    """Applique le schéma §123 au plan. Retourne
    {'dimensions': [...], 'rapport': {...}, 'notes': [...]}."""
    cylindres_par_id = cylindres_par_id or {}
    dims = list(dimensions or [])
    rapport: dict[str, Any] = {
        "features_troncons": 0,
        "doublons_retires": [],
        "cotes_ajoutees": [],
        "features_sans_geometrie": [],
    }

    # --- 1) Features reconstruites depuis les tronçons du plan ---------
    features = []
    for d in dims:
        if d.get("kind") != "turned_segment":
            continue
        st = _stations(d)
        if st is None:
            continue
        features.append({
            "cote": d,
            "s0": st[0], "s1": st[1],
            "rayon": _rayon_feature(d, cylindres_par_id),
            "entities": set(d.get("entities") or []),
            "interieur": bool(d.get("section_only")),
        })
    rapport["features_troncons"] = len(features)

    # --- 2) Dédoublonnage par item de schéma ---------------------------
    def _cle(item):
        kind = item.get("kind")
        ents = frozenset(item.get("entities") or [])
        val = item.get("value_mm")
        valr = round(float(val), 2) if isinstance(val, (int, float)) else None
        if kind == "turned_segment":
            st = _stations(item)
            return (kind, valr, ents, bool(item.get("section_only")),
                    (round(st[0], 2), round(st[1], 2)) if st else None)
        if kind == "diameter_profil":
            return (kind, valr, ents, bool(item.get("section_only")))
        if kind == "chamfer":
            return (kind, valr, ents)
        if kind == "thread":
            return (kind, str(item.get("designation") or item.get("label") or ""), ents)
        return None  # kinds hors schéma §123 : jamais touchés

    vus_cles: dict = {}
    gardees = []
    for d in dims:
        cle = _cle(d)
        if cle is None:
            gardees.append(d)
            continue
        if cle in vus_cles:
            rapport["doublons_retires"].append(str(d.get("label") or d.get("kind")))
            continue
        vus_cles[cle] = d
        gardees.append(d)
    dims = gardees

    # --- 2bis) Tronçons intérieurs couverts par un taraudage (§127,
    # plan de référence test2 : en coupe, seul l'appel M4 + la
    # profondeur 8 définissent le trou — Ø3,3/Ø6/Ø4,4 intérieurs n'ont
    # pas de cote de longueur propre). On retire la cote de longueur
    # du tronçon intérieur dont les faces appartiennent au filetage
    # (l'appel + la profondeur portent l'information).
    _threads127 = [d for d in dims if d.get("kind") == "thread"]
    if _threads127:
        _gardees127 = []
        for d in dims:
            if d.get("kind") == "turned_segment" and d.get("section_only"):
                _ents127 = set(d.get("entities") or [])
                _cov127 = any(_ents127 & set(t.get("entities") or []) for t in _threads127)
                if _cov127 and _ents127:
                    rapport["doublons_retires"].append(
                        f"{d.get('label')} (longueur couverte par l'appel de taraudage + profondeur, schéma §127)")
                    continue
            _gardees127.append(d)
        dims = _gardees127
        features = [f for f in features
                    if not (f["interieur"] and f["entities"]
                            and any(f["entities"] & set(t.get("entities") or []) for t in _threads127))]

    # --- 3) Manques : un Ø par tronçon ----------------------------------
    def _a_diametre(feat):
        if feat["rayon"] is None:
            return None
        for d in dims:
            if d.get("kind") != "diameter_profil":
                continue
            if bool(d.get("section_only")) != feat["interieur"]:
                continue
            v = d.get("value_mm")
            if not isinstance(v, (int, float)) or abs(float(v) - 2.0 * feat["rayon"]) > _TOL_VAL:
                continue
            if feat["entities"] & set(d.get("entities") or []):
                return d
        return None

    def _couvert_filetage(feat):
        # §124 (terrain journal-13 : Ø6 synthétisé sur le M6 déjà coté —
        # même références RD2/RD11 — et Ø3.3 synthétisé alors que
        # l'appel M4 le couvre, doctrine §111) : un tronçon dont le Ø
        # est déjà défini par une cote de filetage n'exige pas de Ø
        # séparé. Extérieur : Ø ≈ nominal. Intérieur : Ø (perçage)
        # <= nominal (avant taraudage couvert par l'appel, §57/§111).
        if feat["rayon"] is None:
            return False
        diametre = 2.0 * feat["rayon"]
        for d in dims:
            if d.get("kind") != "thread":
                continue
            nom = d.get("nominal_mm")
            if not isinstance(nom, (int, float)):
                des = str(d.get("designation") or d.get("label") or "")
                m123 = re.search(r"[Mm]\s*(\d+(?:[.,]\d+)?)", des)
                nom = float(m123.group(1).replace(",", ".")) if m123 else None
            if nom is None:
                continue
            ents_d = set(d.get("entities") or [])
            if ents_d and feat["entities"] and not (ents_d & feat["entities"]):
                continue
            if feat["interieur"]:
                if diametre <= float(nom) + _TOL_VAL:
                    return True
            elif abs(diametre - float(nom)) <= _TOL_VAL:
                return True
        return False

    def _couvert_par_overall(feat):
        # §64/§123 : un tronçon extérieur dont le Ø égale l'encombrement
        # radial (overall perpendiculaire à l'axe) est DÉJÀ défini par
        # cet encombrement — pas de Ø séparé (anti-surcotation).
        if feat["interieur"] or feat["rayon"] is None:
            return False
        axe_feat = feat["cote"].get("axis")
        for d in dims:
            if d.get("kind") != "overall":
                continue
            if d.get("axis") == axe_feat:
                continue
            v = d.get("value_mm")
            if isinstance(v, (int, float)) and abs(float(v) - 2.0 * feat["rayon"]) <= _TOL_VAL:
                return True
        return False

    for feat in features:
        if _couvert_par_overall(feat) or _couvert_filetage(feat):
            continue  # couvert par l'encombrement radial ou l'appel de filetage (§64/§124) : rien à ajouter (ni à signaler)
        if feat["rayon"] is None:
            rapport["features_sans_geometrie"].append(
                f"tronçon {feat['cote'].get('label')} : rayon inconnu (face absente de l'évidence)")
            continue
        if _a_diametre(feat) is not None:
            continue
        paires = _paires_opposees(feat["cote"], feat["rayon"])
        if not paires:
            rapport["features_sans_geometrie"].append(
                f"tronçon {feat['cote'].get('label')} : Ø{2.0 * feat['rayon']:g} "
                "sans paire de génératrices opposées dans les variantes — non synthétisé")
            continue
        val = round(2.0 * feat["rayon"], 4)
        nouvelle = {
            "kind": "diameter_profil",
            "axis": feat["cote"].get("axis"),
            "value_mm": val,
            "designation": f"Ø{val:g}",
            "entities": list(feat["cote"].get("entities") or []),
            "label": f"Ø{val:g} (schéma §123)",
            "points_mm": paires[0],
            "points_variantes_mm": paires,
            "measure_dir_mm": feat["cote"].get("measure_dir_mm"),
        }
        if feat["interieur"]:
            nouvelle["section_only"] = True
        dims.append(nouvelle)
        rapport["cotes_ajoutees"].append(str(nouvelle["label"]))

    notes = []
    if rapport["doublons_retires"]:
        notes.append("Schéma §123 (DimXpert maison) : " +
                     f"{len(rapport['doublons_retires'])} cote(s) en double retirée(s) du plan : " +
                     " · ".join(rapport["doublons_retires"]))
    if rapport["cotes_ajoutees"]:
        notes.append("Schéma §123 (DimXpert maison) : cote(s) manquante(s) ajoutée(s) au plan : " +
                     " · ".join(rapport["cotes_ajoutees"]))
    for msg in rapport["features_sans_geometrie"]:
        notes.append("Schéma §123 : " + msg)
    return {"dimensions": dims, "rapport": rapport, "notes": notes}
