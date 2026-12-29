# -*- coding: utf-8 -*-
"""Moteur de pose « façon DimXpert » (§146 — reconstruction complète du
moteur de pose, demandée par l'utilisateur (« repartir entièrement de 0,
se calquer exactement sur la manière de fonctionner de DimXpert ») après
les échecs répétés des moteurs §§127-145).

Workflow reproduit de DimXpert (documentation Dassault, API swdimxpert
et aide « DimXpert ») :

1. SCHÉMA PAR FONCTION — les cotes du plan sont regroupées par fonction
   du modèle (boss fileté, trou taraudé, chanfrein, congé, tronçons
   tournés), l'équivalent des DimXpertFeatures d'un schéma. On
   dimensionne une fonction à la fois, complètement.
2. ENTITÉS MODÈLE DES VUES — pour chaque vue, les arêtes/silhouettes/
   sommets MODÈLE visibles sont récoltés (IView.GetVisibleComponents +
   GetVisibleEntities2) et mesurés en espace modèle (params de courbe).
   Aucun point inventé : les candidats sont ces entités réelles, comme
   DimXpert qui sélectionne l'entité modèle dans la vue.
3. SÉLECTION DOCUMENTÉE — IView.SelectEntity(entité modèle, append)
   (la voie officielle pour dimensionner des entités du modèle dans une
   vue), création par type de fonction (AddDiameterDimension2 pour un
   alésage/boss, AddRadialDimension2 pour un congé, linéaire H/V pour
   les longueurs), texte porté par les parties de la DisplayDimension
   (appel de trou taraudé = désignation littérale sur les génératrices
   du foret, comme le hole callout DimXpert).

Écarts assumés, tracés au journal :
- plomberie COM bas niveau importée de cotation_pose (connexion,
  matrices de vues, suppression vérifiée §145) — l'infrastructure, pas
  le moteur ;
- repli de sélection typé (ISilhouetteEdge.Select2, documenté pour les
  silhouettes) quand SelectEntity reste muet (constat terrain §143) ;
- longueur de filetage COSMÉTIQUE : aucune entité réelle à son
  extrémité — double picking d'arête aux stations exactes du modèle
  (DimXpert dimensionne la profondeur d'un trou sur l'arête réelle du
  foret ; ici l'extrémité filetée n'existe qu'en trait dessiné) ;
- profondeur axiale des taraudages internes NON dimensionnée
  (demande utilisateur §145 : le « 8 ») ;
- jamais de cote laissée sans relecture conforme (±0,05 mm) ni texte
  vérifié : suppression vérifiée par nom (§145), on passe au candidat
  suivant. Aucune note de repli : cote réelle ou [non posée].
"""
import json
import math
import re
import sys
import time
from pathlib import Path

from cotation_pose import (
    _ALICE_POSE_VERSION, _callout_vide, _cast, _clear, _com_get, _connecter,
    _document_ouvert, _dot, _items, _late, _nb_selectionnes,
    _notes_objets_vue83, _pause, _print_sur, _supprime_annotation,
    _supprime_dimension, _unitaire, _valeurs, _vues_plan, vers_feuille,
    _active_le_plan, _bbox, _documents_ouverts, _faces_par_id,
    _flag_members, _ouvre_plan, calibre_vues,  # §147 : ouverture/calibration éprouvées (run V146 : plan non ouvert -> arrêt)
    _extremites_silh85, _force_lineaire138, _set_text_litteral138,  # §148 : extrémités silhouettes + texte littéral éprouvés (run V146 : silhouettes sans courbe perdues, SetText(0) muet sans DisplayAsLinear) ; §150 : _pose_chamfer_natif RETIRÉE du nouveau moteur (run V149 : refusée sur les 2 vues + cote orpheline laissée en coupe malgré les suppressions — jambe entités seule)
)

_TOL = 0.06       # appariement entité <-> valeur du schéma (mm)
_TOL_LEC = 0.05   # relecture de la cote créée (mm)


class _JournalDX(list):
    """Journal imprimé au fil de l'eau (flush), comme l'ancien moteur."""

    def append(self, item):
        super().append(item)
        try:
            _print_sur(item)
        except Exception:
            pass
        try:
            sys.stdout.flush()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Petites géométries (mm, espace modèle)
# --------------------------------------------------------------------------

def _sub(a, b):
    return tuple(a[k] - b[k] for k in range(3))


def _add(a, b):
    return tuple(a[k] + b[k] for k in range(3))


def _mul(a, s):
    return tuple(float(x) * s for x in a)


def _mm3(vals):
    return (float(vals[0]) * 1000.0, float(vals[1]) * 1000.0, float(vals[2]) * 1000.0)


def _est_coupe(vue):
    nom = str((vue or {}).get("nom") or "").lower()
    return "coupe" in nom or "section" in nom


def _active_dx(model, vue):
    try:
        _late(model).ActivateView(str((vue or {}).get("nom") or ""))
    except Exception:
        pass
    _pause(0.25)


def _sauve(model):
    try:
        _late(model).Save()
    except Exception:
        pass


def _fmt_fr(v):
    return ("%g" % float(v)).replace(".", ",")


# --------------------------------------------------------------------------
# Récolte des entités modèle d'une vue (étape DimXpert « vues »)
# --------------------------------------------------------------------------

def _courbe_dx(ent, silh):
    cr, _ = _com_get(ent, "GetCurve")
    if cr is None and silh:
        s = _cast(ent, "ISilhouetteEdge")
        if s is not None:
            cr, _ = _com_get(s, "GetCurve")
    return cr


def _ends_dx(ent):
    """Extrémités modèle (mm) d'une arête réelle via ses sommets, ou None."""
    pts = []
    for nom in ("GetStartVertex", "GetEndVertex"):
        try:
            v = getattr(ent, nom)()
            vals = _valeurs(_com_get(v, "GetPoint")[0]) if v is not None else None
            if vals and len(vals) >= 3:
                pts.append(_mm3(vals))
        except Exception:
            return None
    return tuple(pts) if len(pts) == 2 else None


def _recolte_vue(model, vue):
    """Entités MODÈLE visibles de la vue : cercles, lignes, sommets,
    mesurés en espace modèle depuis les params de courbe (m -> mm).
    Types GetVisibleEntities2 : 1 arêtes, 2 sommets, 4 silhouettes.
    §148 : compteurs BRUTS retournés par SW journalisés ; silhouette sans
    courbe synthétisée par ses extrémités (GetStartPoint/GetEndPoint,
    voie éprouvée §131) — sinon perdue (run V146 : silhouette +Z du boss
    absente, paire Ø6 impossible en face)."""
    obj = vue.get("objet") if isinstance(vue, dict) else None
    cercles, lignes, sommets = [], [], []
    brut = {1: 0, 2: 0, 4: 0}
    if obj is None:
        return {"cercles": cercles, "lignes": lignes, "sommets": sommets, "_brut": brut, "_silh_sans": 0}  # §150
    comps = _items(_com_get(obj, "GetVisibleComponents")[0]) or [None]
    vus = set()
    vus_refs = []  # §150 : références VIVANTES des enveloppes COM vues — sans elles, Python libère les wrappers entre types et réutilise leurs id() sur les suivantes (run V149 : 12 silhouettes brutes SW, 11 récoltées)
    silh_sans = 0  # §150 : silhouettes ni courbe ni extrémités (diagnostic journal, was invisible)
    cache_silh = {}
    for comp in comps:
        for typ, cle in ((1, "e"), (2, "v"), (4, "s")):
            try:
                ents = list(_items(_late(obj).GetVisibleEntities2(comp, typ)))
            except Exception:
                ents = []
            brut[typ] += len([e for e in ents if e is not None])
            for ent in ents:
                if ent is None or id(ent) in vus:
                    continue
                vus.add(id(ent))
                vus_refs.append(ent)  # §150 : garde l'enveloppe en vie pendant toute la récolte
                silh = typ == 4
                if cle == "v":
                    vals = _valeurs(_com_get(ent, "GetPoint")[0])
                    if vals and len(vals) >= 3:
                        sommets.append({"ent": ent, "point": _mm3(vals)})
                    continue
                ends_mm = None
                if silh:
                    _ends148 = _extremites_silh85(ent, cache_silh)
                    if _ends148:
                        ends_mm = (_mm3(_ends148[0]), _mm3(_ends148[1]))
                cr = _courbe_dx(ent, silh)
                if cr is None:
                    if silh and not ends_mm:
                        silh_sans += 1  # §150 : silhouette perdue — comptée et journalisée, plus jamais silencieuse
                    if ends_mm:
                        d148 = _unitaire(_sub(ends_mm[1], ends_mm[0]))
                        if d148 is not None:
                            lignes.append({"ent": ent, "point": ends_mm[0], "dir": d148,
                                           "ends": ends_mm, "silh": True})
                    continue
                try:
                    if _com_get(cr, "IsCircle")[0]:
                        par = _valeurs(_com_get(cr, "CircleParams")[0])
                        if par and len(par) >= 7 and par[6] > 0:
                            cercles.append({
                                "ent": ent, "centre": _mm3(par[:3]),
                                "axe": _unitaire(par[3:6]),
                                "rayon": float(par[6]) * 1000.0, "silh": silh})
                    elif _com_get(cr, "IsLine")[0]:
                        par = _valeurs(_com_get(cr, "LineParams")[0])
                        if par and len(par) >= 6:
                            d = _unitaire(par[3:6])
                            if d is not None:
                                lignes.append({
                                    "ent": ent, "point": _mm3(par[:3]), "dir": d,
                                    "ends": ends_mm if silh else _ends_dx(ent),
                                    "silh": silh})
                except Exception:
                    continue
    return {"cercles": cercles, "lignes": lignes, "sommets": sommets, "_brut": brut, "_silh_sans": silh_sans}  # §150


# --------------------------------------------------------------------------
# Schéma : regroupement des cotes du plan par fonction
# --------------------------------------------------------------------------

def _faces_extraction(extraction):
    faces = {}

    def walk(x):
        if isinstance(x, dict):
            fid = x.get("face_id")
            if fid and ("diameter_mm" in x or "radius_mm" in x or "axis" in x):
                faces[str(fid)] = x
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(extraction)
    return faces


def _bbox_extraction(extraction):
    trouve = {}

    def walk(x):
        if isinstance(x, dict):
            for cle in ("bbox_min_mm", "bbox_max_mm"):
                if cle in x and cle not in trouve and isinstance(x[cle], (list, tuple)) and len(x[cle]) >= 3:
                    trouve[cle] = tuple(float(v) for v in x[cle][:3])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(extraction)
    return trouve.get("bbox_min_mm"), trouve.get("bbox_max_mm")


_RE_DIAM_LABEL = re.compile(r"Ø\s*([0-9]+(?:[.,][0-9]+)?)")


def _diam_label(spec):
    m = _RE_DIAM_LABEL.search(str(spec.get("label") or ""))
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except Exception:
            return None
    return None


def _features_du_plan(plan):
    """[(cle, [specs])] dans l'ordre du plan : une fonction = un groupe.
    La longueur de filetage rejoint sa fonction de filetage (nominal)."""
    groupes = []
    index = {}

    def groupe(cle):
        if cle not in index:
            index[cle] = []
            groupes.append((cle, index[cle]))
        return index[cle]

    for i, spec in enumerate(plan.get("dimensions") or []):
        if not isinstance(spec, dict):
            continue
        kind = str(spec.get("kind") or "")
        val = spec.get("value_mm")
        axe = str(spec.get("axis") or "")
        if kind == "thread":
            cle = ("filetage", str(spec.get("designation") or ""), round(float(spec.get("nominal_mm") or 0), 2))
        elif kind == "thread_length":
            cle = ("filetage-longueur", round(float(spec.get("nominal_mm") or 0), 2), axe)
        elif kind == "turned_segment":
            cle = ("troncon", axe, _diam_label(spec))
        elif kind == "diameter_profil" or (kind == "overall" and _diam_label(spec) is not None):
            cle = ("cylindre", round(float(val or 0), 2))
        elif kind == "chamfer":
            cle = ("chanfrein", round(float(val or 0), 2))
        elif kind == "radius":
            cle = ("conge", round(float(val or 0), 2))
        elif kind == "overall":
            cle = ("encombrement", axe, round(float(val or 0), 2))
        else:
            cle = ("divers", i)
        groupe(cle).append(spec)
    # Rattachement longueur filetage -> fonction filetage de même nominal
    fusion = []
    for cle, specs in groupes:
        if cle[0] == "filetage-longueur":
            cible = None
            for _c2, specs2 in groupes:
                if _c2[0] == "filetage" and abs(_c2[2] - cle[1]) < 0.01:
                    cible = specs2
                    break
            if cible is not None:
                cible.extend(specs)
                continue
        fusion.append((cle, specs))
    return fusion


def _face_spec(spec, faces, diam_attendu=None):
    """Face modèle de la fonction (extraction) : celle des entités du
    plan dont le diamètre correspond le mieux."""
    cands = []
    for fid in spec.get("entities") or []:
        f = faces.get(str(fid))
        if f is not None:
            cands.append(f)
    if not cands:
        return None
    cible = diam_attendu
    if cible is None:
        cible = spec.get("nominal_mm") or spec.get("value_mm")
    if cible:
        return min(cands, key=lambda f: abs(float(f.get("diameter_mm") or 0) - float(cible)))
    return cands[0]


def _axe_spec(spec, face):
    if face is not None:
        a = _unitaire(face.get("axis") or [])
        if a is not None:
            return a
    lettre = str(spec.get("axis") or "X").upper()
    idx = {"X": 0, "Y": 1, "Z": 2}.get(lettre, 0)
    v = [0.0, 0.0, 0.0]
    v[idx] = 1.0
    return tuple(v)


def _origine_spec(spec, face):
    if face is not None and face.get("origin_mm"):
        return tuple(float(x) for x in face["origin_mm"][:3])
    pts = spec.get("points_mm") or []
    if pts and pts[0] is not None:
        return tuple(float(x) for x in pts[0][:3])
    return (0.0, 0.0, 0.0)


def _ordre_vues(vues, interne):
    prof = [v for v in vues if _est_coupe(v)]
    elev = [v for v in vues if not _est_coupe(v)]
    return (prof + elev) if interne else (elev + prof)


# --------------------------------------------------------------------------
# Candidats (fonction -> entités réelles d'une vue)
# --------------------------------------------------------------------------

def _foot_sur_axe(point, origine, axe):
    rel = _sub(point, origine)
    return _add(origine, _mul(axe, _dot(rel, axe)))


def _dist_pt_droite(point, origine, axe):
    rel = _sub(point, origine)
    s = _dot(rel, axe)
    rad = _sub(rel, _mul(axe, s))
    return math.sqrt(max(0.0, _dot(rad, rad)))


def _cands_diametre(spec, face, vues, geoms, valeur):
    """Candidats diamètre, par vue dans l'ordre DimXpert : paire de
    génératrices parallèles (profil), cercle vrai (vue d'axe), silhouette
    seule (profil), cercle de profil. Rend (type, vue, [ents], [reps mm])."""
    axe = _axe_spec(spec, face)
    orig = _origine_spec(spec, face)
    diam = float(valeur)
    interne = bool(spec.get("interne"))
    for vue in _ordre_vues(vues, interne):
        g = geoms.get(id(vue))
        if not g:
            continue
        vdir = vue.get("dir")
        lignes_ax = [L for L in g["lignes"]
                     if L.get("dir") is not None and abs(_dot(L["dir"], axe)) > 0.998]
        # (1) paire de génératrices parallèles à distance Ø
        for i in range(len(lignes_ax)):
            for j in range(i + 1, len(lignes_ax)):
                L1, L2 = lignes_ax[i], lignes_ax[j]
                sep = _dist_pt_droite(L2["point"], L1["point"], axe)
                if abs(sep - diam) <= _TOL:
                    yield ("paire", vue, [L1["ent"], L2["ent"]],
                           [_foot_sur_axe(L1["point"], orig, axe),
                            _foot_sur_axe(L2["point"], orig, axe)])
        # (2) cercle vrai (plan normal à la direction de vue)
        if vdir is not None:
            for C in g["cercles"]:
                if C.get("axe") is None:
                    continue
                if abs(_dot(C["axe"], vdir)) > 0.99 and abs(2.0 * C["rayon"] - diam) <= _TOL:
                    yield ("cercle", vue, [C["ent"]], [C["centre"]])
        # (3) silhouette seule à Ø/2 de l'axe du cylindre
        for L in lignes_ax:
            if abs(_dist_pt_droite(L["point"], orig, axe) - diam / 2.0) <= _TOL:
                yield ("silh1", vue, [L["ent"]], [_foot_sur_axe(L["point"], orig, axe)])
        # (4) cercle de profil (vue de chant)
        for C in g["cercles"]:
            if abs(2.0 * C["rayon"] - diam) <= _TOL and (vdir is None or abs(_dot(C["axe"], vdir)) <= 0.99):
                yield ("profil", vue, [C["ent"]], [C["centre"]])


def _cands_rayon(spec, vues, geoms, valeur):
    interne = bool(spec.get("interne"))
    for vue in _ordre_vues(vues, interne):
        g = geoms.get(id(vue))
        if not g:
            continue
        arcs = [C for C in g["cercles"] if abs(C["rayon"] - float(valeur)) <= _TOL]
        arcs.sort(key=lambda C: (0 if C.get("silh") else 1))
        for C in arcs:
            yield ("rayon", vue, [C["ent"]], [C["centre"]])


def _items_station(g, axe):
    """(coordonnée axiale, entité, point modèle) des repères de station."""
    items = []
    for S in g["sommets"]:
        items.append((_dot(S["point"], axe), S["ent"], S["point"]))
    for C in g["cercles"]:
        items.append((_dot(C["centre"], axe), C["ent"], C["centre"]))
    for L in g["lignes"]:
        if L.get("ends"):
            for e in L["ends"]:
                items.append((_dot(e, axe), L["ent"], e))
        elif L.get("dir") is not None and abs(_dot(L["dir"], axe)) < 0.3:
            items.append((_dot(L["point"], axe), L["ent"], L["point"]))
    return items


def _cands_axial(spec, face, vues, geoms, valeur):
    axe = _axe_spec(spec, face)
    hint_mid = None
    pts = spec.get("points_mm") or []
    if len(pts) >= 2 and pts[0] is not None and pts[1] is not None:
        mid = tuple((float(pts[0][k]) + float(pts[1][k])) / 2.0 for k in range(3))
        hint_mid = _dot(mid, axe)
    interne = bool(spec.get("interne"))
    for vue in _ordre_vues(vues, interne):
        g = geoms.get(id(vue))
        if not g:
            continue
        items = _items_station(g, axe)
        cands = []
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if items[i][1] is items[j][1]:
                    continue
                if abs(abs(items[j][0] - items[i][0]) - float(valeur)) > _TOL:
                    continue
                score = 0.0
                if hint_mid is not None:
                    score = abs((items[i][0] + items[j][0]) / 2.0 - hint_mid)
                cands.append((score, [items[i][1], items[j][1]],
                              [items[i][2], items[j][2]]))
        cands.sort(key=lambda c: c[0])
        for _score, ents, reps in cands[:3]:
            yield ("axial", vue, ents, reps)


def _cands_chanfrein(spec, face, vues, geoms, valeur, jambe=None):
    """§149 : le chanfrein DimXpert est une cote distance × angle — la
    vraie cote native est tentée par l'appelant (_pose_spec_dx).
    Replis entités, dans l'ordre doctrine des vues :
    (1) JAMBE : paire de cercles d'embouchure/base coaxiaux en vue de
        profil (direction ⟂ axe), centres à `jambe` axial — la cote
        créée relit la jambe (0,8 test2), texte « 0,8 × 45° » naturel.
    (2) EMBOUCHURE (§148) : extrémités des génératrices au rayon
        Ø/2 des deux côtés, même station — la cote relit le Ø
        d'embouchure, texte littéral jambe × angle côté appelant.
    La chaîne axiale §148 (qui mesurait l'embouchure en longueur)
    est retirée : candidate parasite sans sémantique chanfrein."""
    axe = _axe_spec(spec, face)
    orig = _origine_spec(spec, face)
    diam = float(valeur)
    if jambe is None:
        jambe = spec.get("leg_mm") or spec.get("axial_mm")
    _ang = spec.get("angle_deg")
    if not isinstance(_ang, (int, float)) and face is not None and isinstance(face.get("half_angle_rad"), (int, float)):
        _ang = math.degrees(float(face["half_angle_rad"]))
    _tan = math.tan(math.radians(float(_ang))) if isinstance(_ang, (int, float)) and float(_ang) > 0 else 1.0
    _paire_rayons = None
    if face is not None:
        _box = face.get("face_box_size_mm") or []
        _iax = max(range(3), key=lambda kk: abs(axe[kk]))
        if len(_box) == 3 and isinstance(_box[_iax], (int, float)) and float(_box[_iax]) > 0.02:
            _trans = [float(_box[kk]) for kk in range(3) if kk != _iax]
            if _trans and max(_trans) > 0.05:
                _rmax_f = max(_trans) / 2.0
                _rmin_f = max(0.0, _rmax_f - float(_box[_iax]) * _tan)
                if _rmax_f - _rmin_f > 0.05:
                    _paire_rayons = (_rmin_f, _rmax_f)
    if _paire_rayons is None and isinstance(jambe, (int, float)) and float(jambe) > 0:
        _r_mouth = diam / 2.0
        _r_autre = _r_mouth - float(jambe) * _tan if spec.get("interne") else _r_mouth + float(jambe) * _tan
        if _r_autre > 0.05:
            _paire_rayons = tuple(sorted((_r_mouth, _r_autre)))
    if isinstance(jambe, (int, float)) and float(jambe) > 0 and _paire_rayons:
        for vue in _ordre_vues(vues, bool(spec.get("interne"))):
            _g = geoms.get(id(vue))
            if not _g:
                continue
            _vdir = vue.get("dir")
            if _vdir is not None and abs(_dot(_vdir, axe)) > 0.3:
                continue  # vue d'axe : cercles concentriques, pas d'écart axial lisible
            _cerc = [C for C in _g["cercles"]
                     if C.get("axe") is not None and abs(_dot(C["axe"], axe)) > 0.99
                     and _dist_pt_droite(C["centre"], orig, axe) <= 0.1]
            for i in range(len(_cerc)):
                for j in range(i + 1, len(_cerc)):
                    _rayons = sorted((float(_cerc[i]["rayon"]), float(_cerc[j]["rayon"])))
                    if abs(_rayons[0] - _paire_rayons[0]) > _TOL or abs(_rayons[1] - _paire_rayons[1]) > _TOL:
                        continue
                    if abs(abs(_dot(_cerc[j]["centre"], axe) - _dot(_cerc[i]["centre"], axe)) - float(jambe)) > _TOL:
                        continue
                    yield ("chanfrein-jambe", vue, [_cerc[i]["ent"], _cerc[j]["ent"]],
                           [_cerc[i]["centre"], _cerc[j]["centre"]])
    for vue in _ordre_vues(vues, bool(spec.get("interne"))):
        g = geoms.get(id(vue))
        if not g:
            continue
        items = [(S["point"], S["ent"]) for S in g["sommets"]]
        for L in g["lignes"]:
            if L.get("ends"):
                for e in L["ends"]:
                    items.append((e, L["ent"]))
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if items[i][1] is items[j][1]:
                    continue
                pi, pj = items[i][0], items[j][0]
                if abs(_dot(pi, axe) - _dot(pj, axe)) > 0.06:
                    continue
                if abs(_dist_pt_droite(pi, orig, axe) - diam / 2.0) > _TOL:
                    continue
                if abs(_dist_pt_droite(pj, orig, axe) - diam / 2.0) > _TOL:
                    continue
                rel = _sub(pj, pi)
                perp = _sub(rel, _mul(axe, _dot(rel, axe)))
                if abs(math.sqrt(max(0.0, _dot(perp, perp))) - diam) > _TOL:
                    continue
                yield ("chanfrein-emb", vue, [items[i][1], items[j][1]], [pi, pj])


# --------------------------------------------------------------------------
# Sélection + création (voie DimXpert : SelectEntity, puis replis typés)
# --------------------------------------------------------------------------

def _seldata_dx(model, obj_vue):
    try:
        sm, _ = _com_get(_late(model), "SelectionManager")
        if sm is None:
            return None
        sd = _com_get(sm, "CreateSelectData")[0]
        try:
            sd.View = obj_vue
        except Exception:
            pass
        return sd
    except Exception:
        return None


def _essaie_sel(model, appel):
    avant = _nb_selectionnes(model)
    try:
        ret = appel()
    except Exception:
        ret = False
    apres = _nb_selectionnes(model)
    return bool(ret) or (apres is not None and avant is not None and apres > avant)


def _select_ent_dx(model, obj_vue, ent, append, est_silh):
    """Sélection d'UNE entité modèle dans la vue : IView.SelectEntity
    (voie DimXpert documentée) puis replis typés journalisés par l'appelant."""
    if _essaie_sel(model, lambda: obj_vue.SelectEntity(ent, append)):
        return "SelectEntity"
    sd = _seldata_dx(model, obj_vue)
    sil = _cast(ent, "ISilhouetteEdge") if est_silh else None
    if sil is not None:
        for nom in ("Select2", "Select"):
            fn = getattr(sil, nom, None)
            if callable(fn) and _essaie_sel(model, lambda f=fn: f(append, sd)):
                return f"Silhouette.{nom}"
    if sd is not None and _essaie_sel(model, lambda: ent.Select4(append, sd)):
        return "Select4+View"
    if _essaie_sel(model, lambda: ent.Select4(append, None)):
        return "Select4"
    return None


def _pos_texte_dx(vue, pts_f, type_dim, rang):
    """Position du texte (m, feuille) : milieu des repères écarté vers
    l'extérieur de la vue, en rangs successifs (empilage façon DimXpert)."""
    if not pts_f:
        return (0.0, 0.0)
    mx = sum(p[0] for p in pts_f) / len(pts_f)
    my = sum(p[1] for p in pts_f) / len(pts_f)
    cx = cy = None
    out = vue.get("outline_mm")
    if out and len(out) >= 4:
        cx, cy = (out[0] + out[2]) / 2000.0, (out[1] + out[3]) / 2000.0
    elif vue.get("pos_mm"):
        cx, cy = vue["pos_mm"][0] / 1000.0, vue["pos_mm"][1] / 1000.0
    pas = 0.012 + 0.006 * int(rang or 0)
    if len(pts_f) == 1 or type_dim in ("rayon",):
        return (mx + pas, my + pas)
    dx = pts_f[-1][0] - pts_f[0][0]
    dy = pts_f[-1][1] - pts_f[0][1]
    if abs(dx) >= abs(dy):  # cote horizontale : texte au-dessus/dessous
        side = 1.0 if (cy is None or my >= cy) else -1.0
        return (mx, my + side * pas)
    side = 1.0 if (cx is None or mx >= cx) else -1.0
    return (mx + side * pas, my)


def _valeur_dim(res):
    try:
        dim = res.GetDimension2(0)
        val, _ = _com_get(dim, "SystemValue")
        if isinstance(val, (int, float)):
            return float(val) * 1000.0
    except Exception:
        pass
    return None


def _cree_dx(model, vue, ents, reps_mm, type_dim, est_silh, radial=False, axe_modele=None):  # §150 : radial = linéaire ⟂ axe d'abord (filetages)
    """Sélectionne les entités dans la vue puis crée la cote par type.
    Retourne (ok, détail, valeur relue mm, objet créé)."""
    obj = vue.get("objet")
    _clear(model)
    _active_dx(model, vue)
    voies = []
    for j, ent in enumerate(ents):
        voie = _select_ent_dx(model, obj, ent, j > 0, est_silh)
        if voie is None:
            return (False, "sélection entité refusée", None, None)
        voies.append(voie)
    nb = _nb_selectionnes(model)
    if nb is not None and nb < len(ents):
        return (False, f"nb sélection {nb}<{len(ents)}", None, None)
    pts_f = []
    for p in reps_mm:
        pf = vers_feuille(vue, p)
        if pf is None:
            return (False, "projection repère refusée", None, None)
        pts_f.append((float(pf[0]), float(pf[1])))
    rang = int(vue.get("_rang_dx") or 0)
    cx, cy = _pos_texte_dx(vue, pts_f, type_dim, rang)
    if len(pts_f) >= 2:
        dx = pts_f[-1][0] - pts_f[0][0]
        dy = pts_f[-1][1] - pts_f[0][1]
        hv = ["AddHorizontalDimension2", "AddVerticalDimension2"] if abs(dx) >= abs(dy) \
            else ["AddVerticalDimension2", "AddHorizontalDimension2"]
    else:
        hv = ["AddHorizontalDimension2", "AddVerticalDimension2"]
    if type_dim == "diametre":
        if radial and axe_modele is not None:
            # §150 : filetage = cote LINÉAIRE radiale entre génératrices
            # d'abord (voie éprouvée §138 ancien moteur : SetText(0)
            # muet sur une cote diamètre — run V149 M4/M6 rejetés au
            # texte littéral sur paires pourtant à la bonne valeur).
            _dirs150 = _dirs_feuille_dx(vue, axe_modele)
            if _dirs150:
                _hv_rad150 = ["AddHorizontalDimension2", "AddVerticalDimension2"] if abs(_dirs150[0][0]) >= abs(_dirs150[0][1]) else ["AddVerticalDimension2", "AddHorizontalDimension2"]
                methodes = _hv_rad150 + ["AddDiameterDimension2", "AddDimension2"]
            else:
                methodes = ["AddDiameterDimension2"] + hv + ["AddDimension2"]
        else:
            methodes = ["AddDiameterDimension2"] + hv + ["AddDimension2"]
    elif type_dim == "rayon":
        methodes = ["AddRadialDimension2"] + hv + ["AddDimension2"]
    elif type_dim == "chanfrein":
        methodes = hv + ["AddDiameterDimension2", "AddDimension2"]
    else:
        methodes = hv + ["AddDimension2"]
    mlate = _late(model)
    dernier = "création refusée (retour vide)"
    for nom_m in methodes:
        fn = getattr(mlate, nom_m, None)
        if not callable(fn):
            continue
        try:
            res = fn(float(cx), float(cy), 0.0)
        except Exception:
            continue
        if res is None or res is False:
            continue
        t2, _ = _com_get(res, "Type2")
        if t2 == 3:  # angulaire parasite (§87) : supprimée (vérifié), méthode suivante
            try:
                _supprime_dimension(model, res)
            except Exception:
                pass
            dernier = f"{nom_m}: angulaire écartée"
            continue
        return (True, f"{nom_m} ; {'+'.join(sorted(set(voies)))}", _valeur_dim(res), res)
    return (False, dernier, None, None)


# --------------------------------------------------------------------------
# Texte des cotes (parties de la DisplayDimension, vérifié par relecture)
# --------------------------------------------------------------------------

def _texte_dx(res, spec, type_dim, vue=None, jambe_litterale=False):  # §148 : vue pour _force_lineaire138 ; §149 : jambe littérale si repli embouchure
    disp = _cast(res, "IDisplayDimension") or _late(res)

    def gt(i):
        try:
            return disp.GetText(i) or ""
        except Exception:
            return "?"

    def st(i, t):
        try:
            disp.SetText(i, t)
            return True
        except Exception:
            return False

    def lit_verifie151(texte, attendu_force):
        # §151 : l'ancien moteur (validé terrain V138-V144) posait le
        # littéral DIRECTEMENT (SetText(0) sans force préalable —
        # _applique_texte_pose141, branche litteral en tête). Le
        # nouveau moteur forçait DisplayAsLinear AVANT (§148, sur
        # l'hypothèse « muet sans lui » tirée d'une cote DIAMÈTRE) :
        # séquence inversée par rapport à la seule preuve terrain.
        # §151 : direct d'abord (vérifié par relecture Gt(0)), force
        # + retry seulement si le direct reste muet.
        _tx151 = str(texte).replace(" ", "")
        if _set_text_litteral138(res, texte) and _tx151 and _tx151 in gt(0).replace(" ", ""):
            return (True, "littéral direct vérifié")
        _force_lineaire138(res, vue, attendu_force)
        if _set_text_litteral138(res, texte) and _tx151 and _tx151 in gt(0).replace(" ", ""):
            return (True, "littéral vérifié après DisplayAsLinear")
        return (False, f"texte littéral NON vérifié ({gt(0)!r})")

    kind = str(spec.get("kind") or "")
    if kind == "thread":
        des = str(spec.get("designation") or "").strip()
        if not des:
            return (False, "désignation absente")
        ok, det_lit151 = lit_verifie151(des, spec.get("value_mm") or spec.get("nominal_mm"))  # §151 : direct d'abord (§138), force en retry
        t1 = gt(1)
        if "Ø" in t1 or "<MOD" in t1:
            st(1, "")
        return (ok, det_lit151)
    if type_dim == "diametre":
        t1 = gt(1)
        if "Ø" in t1 or "<MOD-DIAM>" in t1:
            return (True, "Ø présent")
        st(1, "Ø")
        t1b = gt(1)
        ok = "Ø" in t1b or "<MOD-DIAM>" in t1b
        return (ok, "Ø forcé et relu" if ok else "Ø NON obtenu")
    if type_dim == "chanfrein":  # §149 : DimXpert distance × angle — JAMAIS "Ø<embouchure> × angle" (le Ø4,4 du test2 est le col, coïncidence)
        ang = spec.get("angle_deg")
        if not isinstance(ang, (int, float)):
            m = re.search(r"×\s*([0-9]+(?:[.,][0-9]+)?)\s*°", str(spec.get("label") or ""))
            ang = float(m.group(1).replace(",", ".")) if m else None
        jamb = spec.get("leg_mm") or spec.get("axial_mm")
        if jambe_litterale and isinstance(jamb, (int, float)) and isinstance(ang, (int, float)):
            # Repli embouchure : la cote créée mesure le Ø, le texte
            # affiché est la jambe × angle du cône (littéral §138
            # éprouvé sur les filetages) — revendiqué seulement relu.
            txt149 = f"{_fmt_fr(jamb)} × {_fmt_fr(ang)}°"
            ok, det_lit151 = lit_verifie151(txt149, spec.get("value_mm"))  # §151 : direct d'abord, force en retry
            return (ok, f"texte littéral jambe×angle vérifié (cote Ø embouchure masquée ; {det_lit151})" if ok else f"texte littéral jambe NON vérifié ({gt(0)!r})")
        t1 = gt(1)
        if "Ø" in t1 or "<MOD-DIAM>" in t1:
            st(1, "")  # §149 : plus de Ø parasite sur une jambe
        if isinstance(ang, (int, float)):
            sfx = f" × {_fmt_fr(ang)}°"
            t2 = gt(2)
            if "°" not in t2:
                st(2, t2 + sfx)
        ok = ("°" in (gt(2) or "") or "×" in (gt(2) or "")) and "Ø" not in gt(1)
        return (ok, "jambe sans Ø, angle lu" if ok else "angle/Ø parasite NON conforme")
    if type_dim == "rayon":
        if "Ø" in gt(1):
            st(1, "R")
        ok = "Ø" not in gt(1)
        return (ok, "R sans Ø" if ok else "Ø parasite non retiré")
    # linéaire : aucun préfixe Ø parasite
    t1 = gt(1)
    if "Ø" in t1 or "<MOD-DIAM>" in t1:
        st(1, "")
    ok = "Ø" not in gt(1) and "<MOD-DIAM>" not in gt(1)
    return (ok, "numéro nu" if ok else "Ø parasite non retiré")


# --------------------------------------------------------------------------
# Pose d'une cote du schéma
# --------------------------------------------------------------------------

def _label_spec(spec):
    lab = str(spec.get("label") or "").strip()
    if lab:
        return lab
    if spec.get("designation"):
        return str(spec["designation"])
    return f"{spec.get('kind')} {spec.get('value_mm')}"


def _pose_spec_dx(model, spec, face, vues, geoms, journal, bbox_min=None, bbox_max=None):  # §149 : bbox pour la cote de chanfrein native
    """Retourne (posée, vue_posée). Journalise [posée]/[non posée]."""
    kind = str(spec.get("kind") or "")
    jambe = None  # §149 : rempli par la branche chamfer
    valeur = spec.get("value_mm")
    label = _label_spec(spec)
    if kind == "thread":
        if spec.get("interne") and isinstance(spec.get("drill_diameter_mm"), (int, float)) and spec.get("nominal_mm"):
            valeur = float(spec["drill_diameter_mm"])  # callout DimXpert : cote sur le foret, texte = désignation
        elif spec.get("nominal_mm"):
            valeur = float(spec["nominal_mm"])
        type_dim = "diametre"
        cands = _cands_diametre(spec, face, vues, geoms, valeur)
    elif kind == "diameter_profil" or (kind == "overall" and _diam_label(spec) is not None):
        type_dim = "diametre"
        cands = _cands_diametre(spec, face, vues, geoms, valeur)
    elif kind == "radius":
        type_dim = "rayon"
        cands = _cands_rayon(spec, vues, geoms, valeur)
    elif kind == "chamfer":
        type_dim = "chanfrein"
        jambe = spec.get("leg_mm") or spec.get("axial_mm")  # §149 : jambe axiale affichée (0,8 test2)
        valeur = float(spec.get("mouth_diameter_mm") or valeur) if valeur is not None else valeur  # Ø d'embouchure (candidats/repli)
        cands = _cands_chanfrein(spec, face, vues, geoms, valeur, jambe)  # §149 jambe, §150 : native retirée (orphelin V149)
    elif kind in ("turned_segment", "overall"):
        type_dim = "lineaire"
        cands = _cands_axial(spec, face, vues, geoms, valeur)
    else:
        journal.append(f"[non posée] {label} : type « {kind} » non géré par le moteur dimxpert")
        return (False, None)
    refus = []
    essais = 0
    for _type_c, vue, ents, reps in cands:
        if essais >= 8:
            break
        essais += 1
        est_silh = _type_c in ("paire", "silh1")
        ok, det, val, res = _cree_dx(model, vue, ents, reps, type_dim, est_silh,
                                     radial=(kind == "thread"),  # §150 : filetages en linéaire radial d'abord (texte littéral §138)
                                     axe_modele=(_axe_spec(spec, face) if kind == "thread" else None))
        if not ok:
            refus.append(f"{vue.get('nom')}[{_type_c}]: {det}")
            continue
        _attendu149 = float(jambe) if (_type_c == "chanfrein-jambe" and isinstance(jambe, (int, float))) else valeur  # §149 : jambe relue sur candidat jambe, Ø sur embouchure
        if val is None or _attendu149 is None or abs(val - float(_attendu149)) > _TOL_LEC + 1e-9:  # §148 : epsilon flottant (3.35 vs 3.3 refusé à 5e-14 près, V146)
            _supprime_dimension(model, res)
            _clear(model)
            refus.append(f"{vue.get('nom')}[{_type_c} via {det}]: valeur relue {val} != {_attendu149}")  # §151 : méthode journalisée (run V150 illisible sinon)
            continue
        ok_t, det_t = _texte_dx(res, spec, type_dim, vue, jambe_litterale=(_type_c == "chanfrein-emb"))  # §149
        if not ok_t:
            _supprime_dimension(model, res)
            _clear(model)
            refus.append(f"{vue.get('nom')}[{_type_c} via {det}]: {det_t}")  # §151
            continue
        vue["_rang_dx"] = int(vue.get("_rang_dx") or 0) + 1
        _clear(model)
        journal.append(f"[posée] {label} dans « {vue.get('nom')} » "
                       f"[{det}, {val:.2f} mm relue ; {det_t} ; entités modèle (SelectEntity)]")
        if refus:  # §148 : les échecs d'essai restent lisibles même si un autre candidat a valué
            journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:4])})")
        return (True, vue)
    journal.append(f"[non posée] {label} : aucun candidat entité modèle conforme "
                   f"({'; '.join(refus[:8]) if refus else 'aucune entité mesurée à la valeur'})")  # §150 : refus complets (V149 tronquait à 3, coupe invisible)
    return (False, None)


def _dirs_feuille_dx(vue, axe):
    mtv = (vue or {}).get("mtv") or []
    out = []
    if len(mtv) < 6:
        return out
    for row in (mtv[0:3], mtv[3:6]):
        w = _unitaire([float(x) for x in row])
        if w is None:
            continue
        perp = _sub(w, _mul(axe, _dot(w, axe)))
        u = _unitaire(perp)
        if u is not None and all(abs(_dot(u, x)) < 0.999 for x in out):
            out.append(u)
    return out


def _pick_cosmetique150(ext, x_m, y_m, append):
        """§150 : picking sur trait cosmétique — point exact EDGE, puis
        VERTEX (extrémité du trait), puis décalages ±0,8 mm feuille
        (même famille que l'ancien _selectionne §83 éprouvé terrain :
        le point exact seul ratait systématiquement l'extrémité du
        trait cosmétique, runs V146-V149)."""
        _pts150 = [(float(x_m), float(y_m))]
        for _dx150, _dy150 in ((0.0008, 0.0), (-0.0008, 0.0), (0.0, 0.0008), (0.0, -0.0008)):
            _pts150.append((float(x_m) + _dx150, float(y_m) + _dy150))
        for _kind150 in ("EDGE", "VERTEX"):
            for _px150, _py150 in _pts150:
                try:
                    if bool(ext.SelectByID2("", _kind150, _px150, _py150, 0.0, bool(append), 0, _callout_vide(), 0)):
                        return True
                except Exception:
                    continue
        return False


def _pose_thread_length_dx(model, spec, face, vues, geoms, bbox_min, bbox_max, journal, vue_pref=None):
    """Longueur filetée cosmétique : extrémités aux stations du modèle
    (face libre -> fond fileté) au rayon cosmétique représenté, double
    picking d'arête (aucune entité réelle à la fin filetée)."""
    label = _label_spec(spec)
    depth = spec.get("value_mm")
    if face is None or not isinstance(depth, (int, float)) or not depth:
        journal.append(f"[non posée] {label} : face ou profondeur absente")
        return (False, None)
    cos = spec.get("cosmetic_diameter_mm")
    if not (isinstance(cos, (int, float)) and cos > 0):
        nom = spec.get("nominal_mm")
        pitch = spec.get("pitch_mm")
        if isinstance(nom, (int, float)) and isinstance(pitch, (int, float)) and pitch > 0 and nom > pitch:
            cos = float(nom) - 1.08253 * float(pitch)
    if not (isinstance(cos, (int, float)) and cos > 0):
        journal.append(f"[non posée] {label} : rayon cosmétique indéterminé")
        return (False, None)
    rayon = float(cos) / 2.0
    axe = _axe_spec(spec, face)
    orig = _origine_spec(spec, face)
    box = face.get("face_box_size_mm") or []
    iax = max(range(3), key=lambda k: abs(axe[k]))
    lax = float(box[iax]) if len(box) == 3 and isinstance(box[iax], (int, float)) else 0.0
    if bbox_min and bbox_max:
        s_b = [_dot(_sub(bbox_min, orig), axe), _dot(_sub(bbox_max, orig), axe)]
        lo, hi = min(s_b), max(s_b)
    else:
        lo, hi = -lax, lax
    f_lo, f_hi = max(lo, -lax), min(hi, lax)
    if f_hi < f_lo:
        f_lo = f_hi = 0.0
    entrees = []
    for sv in (f_lo, f_hi, 0.0):
        if all(abs(sv - e) > 0.05 for e in entrees):
            entrees.append(float(sv))
    entrees.sort(key=lambda sv: min(abs(sv - lo), abs(sv - hi)))  # extrémité libre d'abord
    vues_ord = []
    if vue_pref is not None:
        vues_ord.append(vue_pref)
    for v in _ordre_vues(vues, False):
        if v not in vues_ord:
            vues_ord.append(v)
    ext = None
    refus = []
    for vue in vues_ord:
        if vue.get("dir") is None or abs(_dot(axe, vue["dir"])) > 0.01:
            continue  # vue de profil uniquement
        if ext is None:
            ext, _ = _com_get(_late(model), "Extension")
            ext = _late(ext) if ext is not None else None
        if ext is None:
            break
        for u in _dirs_feuille_dx(vue, axe):
            for sgn in (1.0, -1.0):
                uu = _mul(u, sgn)
                for s_m in entrees:
                    sens = 1.0 if abs(s_m - lo) <= abs(s_m - hi) else -1.0
                    def _pt_cosmetic148(frac):
                        return _add(_add(orig, _mul(axe, s_m + sens * float(depth) * frac)), _mul(uu, rayon))

                    for _mode148, _fa, _fb in (("duo", 0.0, 1.0), ("mono", 0.5, None), ("duo", 0.5, 0.97), ("mono", 0.25, None)):  # §148 : échantillons LE LONG du trait cosmétique — le picking à l'extrémité exacte rate (run V146)
                        _clear(model)
                        _active_dx(model, vue)
                        _fa_f = vers_feuille(vue, _pt_cosmetic148(_fa))
                        if _fa_f is None:
                            continue
                        _ok_a = _pick_cosmetique150(ext, float(_fa_f[0]), float(_fa_f[1]), False)  # §150
                        if not _ok_a:
                            continue
                        if _mode148 == "duo":
                            _fb_f = vers_feuille(vue, _pt_cosmetic148(_fb))
                            if _fb_f is None:
                                continue
                            _ok_b = _pick_cosmetique150(ext, float(_fb_f[0]), float(_fb_f[1]), True)  # §150
                            if not _ok_b:
                                refus.append(f"{vue.get('nom')}[{_mode148}@{_fa:.2f}]: 2e picking refusé")
                                continue
                            _pts_f148 = [(float(_fa_f[0]), float(_fa_f[1])), (float(_fb_f[0]), float(_fb_f[1]))]
                        else:  # mono : la cote de l'arête cosmétique seule (= sa longueur axiale)
                            _pts_f148 = [(float(_fa_f[0]), float(_fa_f[1]))]
                        rang = int(vue.get("_rang_dx") or 0)
                        cx, cy = _pos_texte_dx(vue, _pts_f148, "lineaire", rang)
                        if len(_pts_f148) == 2:
                            dx, dy = _pts_f148[1][0] - _pts_f148[0][0], _pts_f148[1][1] - _pts_f148[0][1]
                            methodes = ["AddVerticalDimension2", "AddHorizontalDimension2", "AddDimension2"] if abs(dy) >= abs(dx) else ["AddHorizontalDimension2", "AddVerticalDimension2", "AddDimension2"]
                        else:
                            methodes = ["AddVerticalDimension2", "AddHorizontalDimension2", "AddDimension2"]
                        res = None
                        for nom_m in methodes:
                            fn = getattr(_late(model), nom_m, None)
                            if not callable(fn):
                                continue
                            try:
                                r = fn(float(cx), float(cy), 0.0)
                            except Exception:
                                r = None
                            if r is None or r is False:
                                continue
                            if _com_get(r, "Type2")[0] == 3:
                                _supprime_dimension(model, r)
                                continue
                            res = r
                            break
                        if res is None:
                            refus.append(f"{vue.get('nom')}[{_mode148}@{_fa:.2f}]: création refusée")
                            continue
                        val = _valeur_dim(res)
                        if val is None or abs(val - float(depth)) > _TOL_LEC + 1e-9:
                            _supprime_dimension(model, res)
                            _clear(model)
                            refus.append(f"{vue.get('nom')}[{_mode148}@{_fa:.2f}]: valeur relue {val} != {depth}")
                            continue
                        ok_t, _det_t = _texte_dx(res, spec, "lineaire", vue)
                        if not ok_t:
                            _supprime_dimension(model, res)
                            _clear(model)
                            refus.append(f"{vue.get('nom')}[{_mode148}@{_fa:.2f}]: Ø parasite non retiré")
                            continue
                        vue["_rang_dx"] = rang + 1
                        _clear(model)
                        journal.append(f"[posée] {label} dans « {vue.get('nom')} » "
                                       f"[arête cosmétique {_mode148} aux stations du modèle, rayon cosmétique {rayon:.3f} mm, {val:.2f} mm relue]")
                        return (True, vue)
                    refus.append(f"{vue.get('nom')}: aucun picking d'arête cosmétique aux stations échantillonnées")
    journal.append(f"[non posée] {label} : extrémités cosmétiques non sélectionnables "
                   f"aux stations du modèle ({'; '.join(refus[:8]) if refus else 'aucune vue de profil'})")  # §150 : refus complets
    return (False, None)


# --------------------------------------------------------------------------
# Repartir propre (suppression vérifiée §145)
# --------------------------------------------------------------------------

def _repartir_propre_dx(model, vues, journal):
    nd = nn = ne = 0
    for vue in vues:
        if not isinstance(vue, dict) or vue.get("objet") is None:
            continue
        _active_dx(model, vue)
        nd_v = nn_v = 0
        try:
            dims = list(_items(_com_get(vue["objet"], "GetDisplayDimensions")[0])) or []
        except Exception:
            dims = []
        for dd in dims:
            disp = _cast(dd, "IDisplayDimension") or dd
            if _supprime_dimension(model, disp):
                nd_v += 1
            else:
                ne += 1
        try:
            notes = list(_notes_objets_vue83(vue["objet"])) or []
        except Exception:
            notes = []
        for an in notes:
            if _supprime_annotation(model, an):
                nn_v += 1
            else:
                ne += 1
        nd += nd_v
        nn += nn_v
        if nd_v or nn_v:
            journal.append(f"[repartir propre] « {vue.get('nom')} » : {nd_v} cote(s) + {nn_v} note(s) supprimée(s)")
    journal.append(f"[repartir propre] feuille vierge : {nd} cote(s) et {nn} note(s) supprimée(s)"
                   + (f" ; {ne} échec(s) À RETIRER À LA MAIN" if ne else ""))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _mode_propre = "--repartir-propre" in argv
    argv = [a for a in argv if a not in ("--repartir-propre", "--planner-seul", "--natif-seul")]
    if "--llm-libre" in argv:
        _print_sur("[pose dimxpert] Cotation 3 (IA libre) : utiliser l'ancien moteur (cotation_pose.py).", flush=True)
        return 3
    if len(argv) < 3:
        _print_sur("Usage : pose_dimxpert.py <extraction.json> <plan_cotation.json> <plan.sldrw> [--repartir-propre]", flush=True)
        return 2
    try:
        extraction = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        plan = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        chemin_plan = Path(argv[2])
    except Exception as exc:
        _print_sur(f"Entrées illisibles : {exc}", flush=True)
        return 1

    journal = _JournalDX()
    _print_sur(f"[pose dimxpert §146] démarrage (Alice {_ALICE_POSE_VERSION}) — connexion à SolidWorks…", flush=True)
    journal.append(f"[version Alice {_ALICE_POSE_VERSION}] moteur dimxpert maison §146 "
                   f"(schéma par fonction, entités modèle des vues, SelectEntity) — "
                   f"si ce journal ne montre pas [dimxpert], l'exe est ancien")

    sw, err = _connecter()
    if sw is None:
        _print_sur(err, flush=True)
        return 1
    doc = _document_ouvert(sw, chemin_plan)
    plan_ouvert_par_alice = False
    if doc is None:  # §147 : _document_ouvert ne cherche que les documents OUVERTS — ouverture propre éprouvée sinon (run V146 : arrêt immédiat, plan vierge)
        _print_sur(f"Plan pas encore ouvert : Alice l'ouvre elle-même ({chemin_plan.name})...", flush=True)
        doc, err_open = _ouvre_plan(sw, chemin_plan)
        if doc is None:
            journal.append(f"[erreur] ouverture du plan par Alice impossible ({err_open})")
            visibles = [f"{t or '?'} ({c or 'sans chemin'})" for _d, t, c in _documents_ouverts(sw)]
            if visibles:
                journal.append("Documents ouverts vus par la pose : " + " ; ".join(visibles))
            return 1
        plan_ouvert_par_alice = True
    titre, _ = _com_get(doc, "GetTitle")
    journal.append(f"Document : {titre or chemin_plan.name}")
    doc = _cast(doc, "IModelDoc2")
    model = _late(doc)
    act_ok, act_detail = _active_le_plan(sw, sw, titre, chemin_plan)
    journal.append("Activation du plan : " + act_detail[:600])
    journal.append("Document actif après activation : " + ("oui" if act_ok else "NON"))
    pref_avant = None  # swInputDimValOnCreate (10) coupé pendant la pose (dialogue de valeur bloquant, pattern éprouvé)
    try:
        _flag_members(sw, "SetUserPreferenceToggle", "GetUserPreferenceToggle")
        _getter_pref = getattr(sw, "GetUserPreferenceToggle", None)
        if callable(_getter_pref):
            _val_pref = _getter_pref(10)
            if isinstance(_val_pref, bool):
                pref_avant = _val_pref
        sw.SetUserPreferenceToggle(10, False)
        _pause(0.25)
    except Exception:
        pass

    def _restaure_pref():
        try:
            sw.SetUserPreferenceToggle(10, True if pref_avant is None else pref_avant)
        except Exception:
            pass

    vues, erreurs_vues = _vues_plan(doc)
    vues_ok = [v for v in vues
               if v.get("mtv") is not None and (v.get("mtv_directe") or v.get("vue_xform") is not None)]
    for e in erreurs_vues:
        journal.append(f"[diag vues] {e}")
    if not vues_ok:
        journal.append("[arrêt] aucune vue avec matrice exploitable : pose impossible.")
        _restaure_pref()
        return 1
    vues = vues_ok
    journal.append(f"[dimxpert] {len(vues)} vue(s) : " + ", ".join(str(v.get("nom")) for v in vues))
    journal.append("[dimxpert] profondeurs axiales des taraudages internes non dimensionnées "
                   "(demande utilisateur §145 — désignation nue seule)")

    if _mode_propre:
        _repartir_propre_dx(model, vues, journal)
        _sauve(model)

    faces = _faces_par_id(extraction)  # §147 : lecture éprouvée des faces (clés extraction connues)
    bbox_min, bbox_max = _bbox(extraction)
    for _ligne_cal in calibre_vues(vues, bbox_min, bbox_max):  # §147 : repères de projection calibrés sur les contours réels (sans quoi vers_feuille part hors feuille, terrain §68)
        journal.append(_ligne_cal)
    try:  # vues tessellées avant énumération des entités visibles (terrain SW2026 : sinon récolte incomplète)
        model.ForceRebuild3(False)
    except Exception:
        pass
    geoms = {}
    for vue in vues:
        g = _recolte_vue(model, vue)
        geoms[id(vue)] = g
        vue["_rang_dx"] = 0
        journal.append(f"[diag entités dimxpert] « {vue.get('nom')} » : "
                       f"{len(g['cercles'])} cercles, {len(g['lignes'])} lignes "
                       f"({sum(1 for L in g['lignes'] if L.get('silh'))} silhouettes), "
                       f"{len(g['sommets'])} sommets (bruts retournés par SW : arêtes={g.get('_brut', {}).get(1)}, sommets={g.get('_brut', {}).get(2)}, silhouettes={g.get('_brut', {}).get(4)})"
                       + (f" ; {g.get('_silh_sans')} silhouette(s) SANS courbe ni extrémités (§150)" if g.get('_silh_sans') else "") + ")")  # §148 + §150 diag

    _dernier_save = time.monotonic()
    features = _features_du_plan(plan)
    journal.append(f"[dimxpert] schéma : {len(features)} fonction(s), "
                   f"{sum(len(s) for _c, s in features)} cote(s)")
    for cle, specs in features:
        vue_fonction = None
        for spec in specs:
            kind = str(spec.get("kind") or "")
            face = _face_spec(spec, faces)
            if kind == "thread_length":
                ok, vue_ok = _pose_thread_length_dx(
                    model, spec, face, vues, geoms, bbox_min, bbox_max, journal, vue_pref=vue_fonction)
            else:
                ok, vue_ok = _pose_spec_dx(model, spec, face, vues, geoms, journal, bbox_min=bbox_min, bbox_max=bbox_max)  # §149
            if ok and vue_ok is not None:
                if kind == "thread":
                    vue_fonction = vue_ok
                if time.monotonic() - _dernier_save >= 6.0:  # §139 : sauvegarde régulière (perte disque)
                    _sauve(model)
                    _dernier_save = time.monotonic()
    journal.append("[dimxpert] pose terminée")
    _sauve(model)
    _restaure_pref()
    if plan_ouvert_par_alice:  # §147 : on ne ferme que ce qu'Alice a ouvert
        try:
            _late(sw).CloseDoc(titre)
            journal.append("[fermé par Alice] plan fermé après enregistrement.")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
