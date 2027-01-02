# -*- coding: utf-8 -*-
"""Alice — Cotation par la procédure DimXpert réimplémentée (§164).

SolidWorks n'a pas d'add-in DimXpert sur la machine cible (le manager
officiel y rend None) : ce module recrée donc nous-mêmes, avec l'API
standard SolidWorks, la méthode exacte de l'outil interactif :

pour chaque fonction manufacturière du modèle (tronçon tourné,
filetage, chanfrein, congé), sélectionner son entité dans la vue du
plan puis appliquer ses cotes associées DANS CETTE VUE — une fonction
à la fois, valeur et texte relus après création, suppression vérifiée
par re-scan en cas de refus, plan enregistré au fil de l'eau.

Le modèle n'est jamais enregistré ; seul le plan est sauvegardé.

Usage : python dimxpert.py <plan.sldrw>
Journal sur stdout, préfixe [dimxpert maison].
"""
from __future__ import annotations

import math
import re
import sys
import time
from pathlib import Path


# ---------------------------------------------------------------------------
# Lecture COM défensive (liaison tardive)
# ---------------------------------------------------------------------------

def _est_mort(exc):
    """Vrai si l'exception signe la mort du processus SolidWorks.
    Signature fiable : RPC indisponible (-2147023173/74) — terrain
    §193 : crash pendant la récolte de la coupe, puis run zombie
    jusqu'au bout (0/14, enregistrement impossible).

    §195 : surtout PAS les AttributeError « <unknown>.X » — un
    proxy COM à coclasse inconnue lève <unknown>.Type2 pour un
    attribut simplement absent, serveur VIVANT (sonde Type2 de
    _enreg_dim, présente à tous les runs sains §§188-192 où
    l'exception était avalée) : le critère <unknown>. du §194
    a faussement avorté un run sain dès read_model."""
    txt = f"{type(exc).__name__}: {exc}"
    return ("2147023174" in txt or "2147023173" in txt
            or "serveur RPC" in txt)


class _SwMort(BaseException):
    """SolidWorks est mort (crash) : arrêt net du run. BaseException
    pour qu'aucun except Exception des sondes ne l'avale en douceur
    et ne transforme l'arrêt en boucle zombie sur serveur mort."""


def _val(obj, nom, defaut=None):
    """Propriété ou méthode sans argument, en une seule lecture sûre."""
    if obj is None:
        return defaut
    try:
        v = getattr(obj, nom)
    except Exception as exc:
        if _est_mort(exc):
            raise _SwMort(str(exc)[:160]) from exc
        return defaut
    if hasattr(v, "_oleobj_"):
        return v
    if callable(v):
        try:
            return v()
        except Exception as exc:
            if _est_mort(exc):
                raise _SwMort(str(exc)[:160]) from exc
            return defaut
    return v


def _call(obj, nom, *args, defaut=None):
    if obj is None:
        return defaut
    try:
        m = getattr(obj, nom)
    except Exception as exc:
        if _est_mort(exc):
            raise _SwMort(str(exc)[:160]) from exc
        return defaut
    try:
        return m(*args)
    except Exception as exc:
        if _est_mort(exc):
            raise _SwMort(str(exc)[:160]) from exc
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
    """Liste de flottants depuis un variant COM, ou None si illisible."""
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


def _nombre(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


class Journal:
    """Journal imprimé au fil de l'eau (streamé par l'UI)."""

    def __init__(self):
        self.lignes = []

    def append(self, texte):
        self.lignes.append(texte)
        # §304 (terrain §303, test 1 : crash cp1252 sur le symbole
        # ∅ du diag bulles) : journaliser ne doit JAMAIS faire
        # échouer la cotation — repli cp1252-replace si la sortie
        # gelée ne sait pas encoder un caractère.
        try:
            print(texte, flush=True)
        except UnicodeEncodeError:
            try:
                print(texte.encode("cp1252", "replace").decode("cp1252"),
                      flush=True)
            except Exception:
                pass

    def extend(self, textes):  # §223 : flush EXP (§222) — terrain : absent, crash fin de run
        for t in textes:
            self.append(t)


# ---------------------------------------------------------------------------
# Connexion / documents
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

        try:
            raw = w32.GetActiveObject("SldWorks.Application")
        except Exception:
            raw = w32.Dispatch("SldWorks.Application")
    except Exception as exc:
        print(f"[dimxpert officiel] SolidWorks injoignable ({type(exc).__name__} : {exc}).", flush=True)
        return None
    try:
        import win32com.client as w32

        sw = w32.dynamic.Dispatch(raw)
    except Exception:
        sw = raw
    _flag(sw, "OpenDoc6", "GetDocuments", "GetOpenDocumentByName", "CloseDoc")
    for _ in range(10):
        if _val(sw, "RevisionNumber"):
            break
        time.sleep(0.5)
    return sw


def _flag(obj, *noms):
    """Marque des méthodes sur un dispatch tardif (CDispatch._FlagAsMethod)."""
    f = getattr(obj, "_FlagAsMethod", None)
    if not callable(f):
        return
    for n in noms:
        try:
            f(n)
        except Exception:
            pass


def _byref_double():
    """Sortie byref double (GetSystemChamferValues) : même patron
    que _byref_int (§218)."""
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_R8, 0.0)
    except Exception:
        import ctypes

        return ctypes.byref(ctypes.c_double(0.0))


def _byref_val(v, kind="double"):
    """Lire la sortie d'un byref _byref_int/_byref_double :
    VARIANT.value sous Windows, pointeur ctypes sinon."""
    if v is None:
        return None
    val = _val(v, "value")
    if val is not None:
        return val
    try:
        import ctypes

        if kind == "int":
            return int(ctypes.cast(v, ctypes.POINTER(ctypes.c_int)).contents.value)
        return float(ctypes.cast(v, ctypes.POINTER(ctypes.c_double)).contents.value)
    except Exception:
        return None


def _byref_int():
    """Sortie byref COM sous liaison tardive : win32com.client.VARIANT
    (pythoncom.VARIANT direct -> « CArgObject » au terrain §156 ;
    les entiers simples -> DISP_E_TYPEMISMATCH)."""
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    except Exception:
        import ctypes

        return ctypes.byref(ctypes.c_int(0))


def _norm_chemin(p):
    return str(p or "").replace("\\", "/").lower()


def _docs_ouverts(sw):
    docs = []
    for d in _seq(_call(sw, "GetDocuments")):
        docs.append((d, _texte(_val(d, "GetTitle")), _texte(_val(d, "GetPathName"))))
    return docs


def _trouver_doc(sw, chemin):
    cible = _norm_chemin(chemin)
    nom = Path(_norm_chemin(chemin)).name.lower()
    docs = _docs_ouverts(sw)
    for d, titre, ch in docs:  # 1) chemin exact
        if ch and _norm_chemin(ch) == cible:
            return d
    for d, titre, ch in docs:  # 2) titre ou nom de fichier (copie ouverte ailleurs)
        if titre and titre.lower() == nom:
            return d
        if ch and Path(_norm_chemin(ch)).name == nom:
            return d
    actif = _val(sw, "ActiveDoc")  # 3) document actif
    if actif is not None:
        titre = _texte(_val(actif, "GetTitle"))
        ch = _texte(_val(actif, "GetPathName"))
        if (titre and titre.lower() == nom) or (ch and _norm_chemin(ch) == cible):
            return actif
    return _call(sw, "GetOpenDocumentByName", str(chemin))


_TLB_SW = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_MODULE_SW = None
_MODULE_SW_TENTE = False


def _module_sw():
    global _MODULE_SW, _MODULE_SW_TENTE
    if not _MODULE_SW_TENTE:
        _MODULE_SW_TENTE = True
        try:
            from win32com.client import gencache

            _MODULE_SW = gencache.EnsureModule(*_TLB_SW)
        except Exception:
            _MODULE_SW = None
    return _MODULE_SW


def _dispatch_propre(obj):
    ole = getattr(obj, "_oleobj_", obj)
    if hasattr(ole, "InvokeTypes"):
        return ole
    qi = getattr(ole, "QueryInterface", None)
    if callable(qi):
        try:
            import pythoncom

            return qi(pythoncom.IID_IDispatch)
        except Exception:
            pass
    return ole


def _cast_typed(obj, interface):
    """Cast typé vers une interface COM (None si indisponible).

    Pratique publique pywin32 : win32com.client.CastTo(obj, interface)
    lie l'objet COM à l'interface demandée ; repli sur l'instanciation
    directe du wrapper makepy (mécanisme équivalent de pywin32).
    Indispensable : un document rendu en IModelDoc2 typé n'expose pas
    les méthodes IDrawingDoc (GetFirstView…) — terrain V159 : 0 vue.
    Sources : aide API officielle SOLIDWORKS 2024 (ISurface, IPartDoc,
    IBody2) et documentation publique pywin32 (CastTo).
    """
    if obj is None:
        return None
    module = _module_sw()
    if module is None:
        return None
    disp = _dispatch_propre(obj)
    try:
        import win32com.client

        res = win32com.client.CastTo(disp, interface)
        if res is not None:
            return res
    except Exception:
        pass
    cls = getattr(module, interface, None)
    if cls is None:
        return None
    try:
        return cls(disp)
    except Exception:
        return None


def _dynamique(obj):
    """Enveloppe liaison tardive sur le même objet COM (repli cast)."""
    if obj is None:
        return None
    try:
        import win32com.client

        return win32com.client.dynamic.Dispatch(_dispatch_propre(obj))
    except Exception:
        return obj


def _app_typee(sw):
    """Enveloppe typée ISldWorks (makepy) — patron du backend Analyser :
    signature connue du wrapper, OpenDoc6 accepte les entiers simples
    là où la liaison tardive rend None ou DISP_E_TYPEMISMATCH (§158)."""
    return _cast_typed(sw, "ISldWorks")


def _ouvrir_doc(sw, chemin, type_doc, journal=None):
    tentatives = []
    # 1) Enveloppe typée d'abord (éprouvée terrain par l'analyseur).
    app = _app_typee(sw)
    if app is not None:
        try:
            res = app.OpenDoc6(str(chemin), type_doc, 1, "", 0, 0)
            doc = res[0] if isinstance(res, (tuple, list)) else res
            if doc is not None:
                return doc
            _errs = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else None
            _decode = {2097152: "réparation requise (propriétés non critiques)",
                       2: "fichier introuvable", 4194304: "données critiques corrompues",
                       8388608: "application occupée", 1048576: "ouverture interrompue"}
            tentatives.append(f"typé : erreurs={_errs} ({_decode.get(_errs, '?')}) retour {str(res)[:120]}")
        except Exception as exc:
            tentatives.append(f"typé : {type(exc).__name__} : {exc}")
    # 2) Liaison tardive, byref VARIANT client.
    try:
        res = sw.OpenDoc6(str(chemin), type_doc, 1, "", _byref_int(), _byref_int())
        doc = res[0] if isinstance(res, (tuple, list)) else res
        if doc is not None:
            return doc
        tentatives.append(f"byref : retour {str(res)[:120]}")
    except Exception as exc:
        tentatives.append(f"byref : {type(exc).__name__} : {exc}")
    # 3) Liaison tardive, entiers simples (repli).
    try:
        res = sw.OpenDoc6(str(chemin), type_doc, 1, "", 0, 0)
        doc = res[0] if isinstance(res, (tuple, list)) else res
        if doc is not None:
            return doc
        tentatives.append(f"simple : retour {str(res)[:120]}")
    except Exception as exc:
        tentatives.append(f"simple : {type(exc).__name__} : {exc}")
    if journal is not None:
        journal.append("[dimxpert officiel] OpenDoc6 refusé (" + " ; ".join(tentatives) + ")")
    return None


def _doc_dessin(doc_plan):
    """Le plan sous interface IDrawingDoc (cast typé, sinon dynamique)."""
    cast = _cast_typed(doc_plan, "IDrawingDoc")
    return cast if cast is not None else _dynamique(doc_plan)


def _essai(obj, nom, *args):
    """(résultat, erreur) d'un appel — pour les diagnostics de traversée."""
    if obj is None:
        return None, "objet None"
    try:
        m = getattr(obj, nom)
    except Exception as exc:
        if _est_mort(exc):
            raise _SwMort(str(exc)[:160]) from exc
        return None, f"{type(exc).__name__}: {exc}"
    try:
        return m(*args), None
    except Exception as exc:
        if _est_mort(exc):
            raise _SwMort(str(exc)[:160]) from exc
        return None, f"{type(exc).__name__}: {exc}"


def _ref_vue(vue):
    """Document modèle référencé : objet, ou chemin (GetReferencedModelName)."""
    ref = _val(vue, "ReferencedDocument")
    if ref is not None:
        return ref
    chemin = _texte(_call(vue, "GetReferencedModelName"))
    return chemin  # chaîne ou None


def _chaine_depuis_premiere(premiere, journal, etiquette):
    vues = []
    vue, err = premiere, None
    garde = 0
    while vue is not None and garde < 200:
        garde += 1
        nom = _texte(_val(vue, "GetName2")) or _texte(_call(vue, "GetName2")) or f"vue{garde}"
        ref = _ref_vue(vue)
        vues.append({"obj": vue, "nom": nom, "ref": ref, "rang": garde})
        suiv, err = _essai(vue, "GetNextView")
        if suiv is vue:
            break
        vue = suiv
    if journal is not None:
        detail = ", ".join(f"{v['nom']}(ref={'oui' if v['ref'] else 'non'})" for v in vues) or "(chaîne vide)"
        journal.append(f"[dimxpert officiel] vues[{etiquette}] : {len(vues)} élement(s) — {detail}"
                       + (f" ; GetNextView: {err}" if err and vues else ""))
    return vues


def _vues_du_plan(doc_plan, journal=None):
    """Vues modèle du plan, stratégies successives journalisées.

    La première vue retournée par GetFirstView est la feuille. Si la
    chaîne ne donne aucune vue référencée, repli sur GetViews (toutes
    les feuilles, tableaux imbriqués aplatis).
    """
    candidates = []
    dessin = _doc_dessin(doc_plan)
    if journal is not None:
        journal.append(f"[dimxpert officiel] vues : cast IDrawingDoc "
                       f"{'ok' if _cast_typed(doc_plan, 'IDrawingDoc') is not None else 'indisponible'}")
    premiere, err = _essai(dessin, "GetFirstView")
    if premiere is None and err:
        if journal is not None:
            journal.append(f"[dimxpert officiel] vues : GetFirstView(cast) -> {err}")
        premiere, err = _essai(doc_plan, "GetFirstView")
        if journal is not None and premiere is None:
            journal.append(f"[dimxpert officiel] vues : GetFirstView(brut) -> {err}")
    if premiere is not None:
        candidates.append(_chaine_depuis_premiere(premiere, journal, "GetFirstView"))
    vues_ref = [v for c in candidates for v in c if v.get("ref") is not None]
    if vues_ref:
        return vues_ref
    # Repli : GetViews sur toutes les feuilles (tableaux imbriqués).
    for etiquette, cible in (("GetViews cast", dessin), ("GetViews brut", doc_plan)):
        plat, err = _essai(cible, "GetViews")
        if plat is None:
            if journal is not None:
                journal.append(f"[dimxpert officiel] vues : {etiquette} -> {err}")
            continue
        objs = []

        def aplati(o, profondeur=0):
            if o is None or profondeur > 4:
                return
            if isinstance(o, (list, tuple)):
                for x in o:
                    aplati(x, profondeur + 1)
                return
            objs.append(o)

        aplati(plat)
        liste = []
        for i, o in enumerate(objs, start=1):
            nom = _texte(_val(o, "GetName2")) or _texte(_call(o, "GetName2")) or f"vue{i}"
            liste.append({"obj": o, "nom": nom, "ref": _ref_vue(o), "rang": i})
        if journal is not None:
            detail = ", ".join(f"{v['nom']}(ref={'oui' if v['ref'] else 'non'})" for v in liste) or "(vide)"
            journal.append(f"[dimxpert officiel] vues[{etiquette}] : {len(liste)} élément(s) — {detail}")
        candidates.append(liste)
        vues_ref = [v for v in liste if v.get("ref") is not None]
        if vues_ref:
            return vues_ref
    # Dernier recours : chaîne complète moins la feuille (premier élément).
    for c in candidates:
        if len(c) > 1:
            return c[1:]
    return candidates[0] if candidates else []


def _modele_depuis_vues(vues):
    for v in vues:
        ref = v.get("ref")
        if isinstance(ref, str) and ref.strip():
            return ref, None
        if ref is not None:
            chemin = _texte(_val(ref, "GetPathName"))
            if chemin:
                return chemin, ref
    return "", None


# ---------------------------------------------------------------------------
# Procédure DimXpert réimplémentée (§164) : lecture du modèle par
# fonctions manufacturières, puis — comme l'outil interactif — pour
# chaque fonction : sélection de son entité dans la vue et application
# de ses cotes dans cette vue, relues et vérifiées une à une.
# Aucun add-in DimXpert n'est requis (API standard SolidWorks seule).
# ---------------------------------------------------------------------------

def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(v):
    n = math.sqrt(_dot(v, v))
    if n <= 0:
        return None
    return (v[0] / n, v[1] / n, v[2] / n)


def _sub(a, b):
    return tuple(a[k] - b[k] for k in range(3))


def _station(p, axe):
    return _dot(p, axe)


def _point_sur_axe(axe, ref, s):
    d = s - _dot(ref, axe)
    return tuple(ref[k] + axe[k] * d for k in range(3))


def _dist_pt_axe(p, orig, axe):
    q = _point_sur_axe(axe, orig, _dot(p, axe))
    return math.sqrt(_dot(_sub(p, q), _sub(p, q)))


def _foot_on_axis(p, orig, axe):
    return _point_sur_axe(axe, orig, _dot(p, axe))


def _fmt(v):
    return ("%g" % float(v)).replace(".", ",")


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


# ---------------------------------------------------------------------------
# Lecture du modèle : faces B-Rep
# ---------------------------------------------------------------------------

def _boite_face(face):
    b = _floats(_call(face, "GetBox"), 6)
    if b is None:
        return None
    mn = tuple(b[k] * 1000.0 for k in range(3))
    mx = tuple(b[k + 3] * 1000.0 for k in range(3))
    return mn, mx, tuple(abs(mx[k] - mn[k]) for k in range(3))


def _feature_source(face):
    f = _cast_typed(_call(face, "GetFeature"), "IFeature") or _call(face, "GetFeature")
    if f is None:
        return None, None
    nom = _texte(_val(f, "Name"))
    typ = _texte(_call(f, "GetTypeName2")) or _texte(_val(f, "GetTypeName2"))
    return nom, typ


def read_faces(part_doc):
    """Faces du modèle par paramètres de surface officiels + boîte globale."""
    faces = {"cylindrical_faces": [], "planar_faces": [],
             "conical_faces": [], "toroidal_faces": []}
    avert = []
    part = _cast_typed(part_doc, "IPartDoc") or part_doc
    corps = _seq(_call(part, "GetBodies2", 0, True))
    if not corps:
        corps = _seq(_call(part, "GetBodies2", 0, False))
    if not corps:
        avert.append("GetBodies2 n'a rendu aucun corps solide")
        return faces, None, None, avert
    gmin = [math.inf] * 3
    gmax = [-math.inf] * 3
    compteurs = {"cylindrical_faces": 0, "planar_faces": 0,
                 "conical_faces": 0, "toroidal_faces": 0}

    def drapeau(surf, nom):
        v = _val(surf, nom)
        return bool(v) if v is not None else False

    nb_faces_brutes = 0
    for corps_i, corps_obj in enumerate(corps):
        corps_obj = _cast_typed(corps_obj, "IBody2") or corps_obj
        faces_corps = _seq(_call(corps_obj, "GetFaces"))
        nb_faces_brutes += len(faces_corps)
        for face_raw in faces_corps:
            face_raw = _cast_typed(face_raw, "IFace2") or face_raw
            surf_brute = _call(face_raw, "GetSurface")
            surf = _cast_typed(surf_brute, "ISurface") or surf_brute
            if surf is None:
                continue
            boite = _boite_face(face_raw)
            src_nom, src_type = _feature_source(face_raw)
            aire = _nombre(_call(face_raw, "GetArea"))
            base = {"source_feature_name": src_nom, "source_feature_type": src_type}
            if boite:
                base["box_min_mm"] = [round(x, 6) for x in boite[0]]
                base["box_max_mm"] = [round(x, 6) for x in boite[1]]
                base["face_box_size_mm"] = [round(x, 6) for x in boite[2]]
                for k in range(3):
                    gmin[k] = min(gmin[k], boite[0][k])
                    gmax[k] = max(gmax[k], boite[1][k])
            if aire is not None:
                base["area_m2"] = aire
            if drapeau(surf, "IsCylinder"):
                p = _floats(_val(surf, "CylinderParams"), 7)
                if p is None:
                    continue
                compteurs["cylindrical_faces"] += 1
                faces["cylindrical_faces"].append({
                    "face_id": f"cyl_{compteurs['cylindrical_faces']:04d}",
                    "origin_mm": [round(p[k] * 1000.0, 6) for k in range(3)],
                    "axis": [round(p[3 + k], 8) for k in range(3)],
                    "radius_mm": round(p[6] * 1000.0, 6),
                    "diameter_mm": round(p[6] * 2000.0, 6),
                    **base,
                })
            elif drapeau(surf, "IsPlane"):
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
            elif drapeau(surf, "IsCone"):
                p = _floats(_val(surf, "ConeParams2"), 8)
                if p is None:
                    p = _floats(_val(surf, "ConeParams"), 7)
                compteurs["conical_faces"] += 1
                rec = {"face_id": f"con_{compteurs['conical_faces']:04d}", **base}
                if p is not None:
                    rec["origin_mm"] = [round(p[k] * 1000.0, 6) for k in range(3)]
                    rec["axis"] = [round(p[3 + k], 8) for k in range(3)]
                    rec["reference_radius_mm"] = round(p[6] * 1000.0, 6)
                    rec["half_angle_rad"] = round(p[7], 8) if len(p) >= 8 else None
                faces["conical_faces"].append(rec)
            elif drapeau(surf, "IsToroid") or drapeau(surf, "IsToroidal") or drapeau(surf, "IsTorus"):
                p = _floats(_val(surf, "TorusParams"), 8)
                compteurs["toroidal_faces"] += 1
                rec = {"face_id": f"tor_{compteurs['toroidal_faces']:04d}",
                       "minor_radius_mm": round(p[7] * 1000.0, 6) if p else None, **base}
                if p is not None:
                    rec["origin_mm"] = [round(p[k] * 1000.0, 6) for k in range(3)]
                    rec["axis"] = [round(p[3 + k], 8) for k in range(3)]
                    rec["major_radius_mm"] = round(p[6] * 1000.0, 6)
                faces["toroidal_faces"].append(rec)
            else:
                avert.append(f"face de type non lu (corps {corps_i})")
    if sum(compteurs.values()) == 0 and corps:
        avert.append(
            f"diagnostic : {nb_faces_brutes} face(s) brute(s) sur {len(corps)} corps, "
            "aucune surface classée (cast IBody2/IFace2/ISurface à vérifier)")
    if gmin[0] == math.inf:
        return faces, None, None, avert
    return faces, [round(x, 6) for x in gmin], [round(x, 6) for x in gmax], avert


# ---------------------------------------------------------------------------
# Lecture du modèle : arbre de création
# ---------------------------------------------------------------------------

_DEFS_PAR_INTERFACE = {
    "IChamferFeatureData": ("Distance", "Distance2", "Angle", "ChamferType"),
    "ICosmeticThreadFeatureData": ("ThreadCallout", "Size", "Diameter",
                                    "BlindDepth", "EndCondition", "DiameterType"),
    "IWizardHoleFeatureData2": ("ThreadDepth", "HoleDepth", "Diameter",
                                  "EndCondition", "ThreadCallout", "DiameterType",
                                  "CounterBoreDiameter", "CounterBoreDepth",
                                  "CounterSinkDiameter", "CounterSinkAngle"),  # §256
    "IFilletFeatureData": ("Radius", "FilletType"),
    "IRevolveFeatureData": ("Angle", "ReversedDirection"),
    "IExtrudeFeatureData": ("Depth", "EndCondition", "Type"),
    # §281 (doc officielle IBreakCornerFeatureData) : BreakCorner/
    # CornerTrim -> Distance (jambe si BreakType=2 chanfrein,
    # rayon si BreakType=1 arrondi — swBreakCornerTypes_e).
    "IBreakCornerFeatureData": ("Distance", "BreakType"),
}
_CLES_MM = {"Distance", "Distance2", "Diameter", "BlindDepth", "ThreadDepth",
            "HoleDepth", "Radius", "Depth",
            "CounterBoreDiameter", "CounterBoreDepth", "CounterSinkDiameter"}  # §256
_DEFS_PAR_INTERFACE["IChamferFeatureData2"] = _DEFS_PAR_INTERFACE["IChamferFeatureData"]
_DEFS_PAR_INTERFACE["ISimpleFilletFeatureData2"] = _DEFS_PAR_INTERFACE["IFilletFeatureData"]
_DEFS_PAR_INTERFACE["IExtrudeFeatureData2"] = _DEFS_PAR_INTERFACE["IExtrudeFeatureData"]
# §191 : interface dirigée par le type de feature lu (GetTypeName2).
# La boucle générique laissait fuiter les clés d'une mauvaise
# interface (ex. cosmétique lisant Diameter sur un HoleWzd avant
# IWizardHoleFeatureData2 -> ThreadDepth jamais lu, terrain §190).
_TYPE_VERS_INTERFACE = {
    "HoleWzd": ("IWizardHoleFeatureData2",),
    "Chamfer": ("IChamferFeatureData2", "IChamferFeatureData"),
    "Fillet": ("ISimpleFilletFeatureData2", "IFilletFeatureData"),
    "Revolution": ("IRevolveFeatureData",),
    "Extrude": ("IExtrudeFeatureData2", "IExtrudeFeatureData"),
    "BreakCorner": ("IBreakCornerFeatureData",),  # §281 doc officielle
    "CornerTrim": ("IBreakCornerFeatureData",),  # §281 doc officielle
}


def _thread_edge_info(data_obj):
    """Arête d'attache d'un filetage cosmétique (aide officielle
    2024, exemple « Get Cosmetic Threads Features in a Part ») :
    après AccessSelections, CosmeticThreadFeatureData.Edge()
    donne l'arête circulaire sélectionnée à l'insertion
    (Insert > Annotations > Cosmetic Thread)."""
    # Edge est une propriété côté API (l'exemple VBA l'assigne) :
    # _val la lit directement ; repli méthode si elle rend un callable.
    edge = _val(data_obj, "Edge")
    if callable(edge):
        # §308 (terrain campagne §307, pièces 3512/3522 : l'appel nu
        # edge() levait com_error « Membre introuvable » dès que
        # _call rendait falsy — traceback NON rattrapé dans
        # read_model, pièce ENTIÈRE perdue avant toute cotation) :
        # un filetage cosmétique illisible ne tue jamais la lecture
        # du modèle — repli {} (attache inconnue), jamais propagé.
        _edge308 = _call(data_obj, "Edge")
        if _edge308:
            edge = _edge308
        else:
            try:
                edge = edge()
            except Exception:
                return {}
    if edge is None:
        return {}
    cur = _cast_typed(_call(edge, "GetCurve"), "ICurve") or _call(edge, "GetCurve")
    p = None
    if cur is not None and _val(cur, "IsCircle"):
        p = _floats(_val(cur, "CircleParams"), 7)
    if p is None:
        p = _floats(_call(edge, "GetCurveParams2"), 7)
    if p is None:
        return {}
    return {"EdgeCentre_mm": [round(p[k] * 1000.0, 6) for k in range(3)],
            "EdgeRadius_mm": round(p[6] * 1000.0, 6),
            "EdgeAxis": [round(p[3 + k], 8) for k in range(3)]}


def _params_cosmetique(feat, doc):
    """Lecture isolée d'un filetage cosmétique (§190 Terrain :
    appel=None taille=None diam=None malgré AccessSelections —
    la boucle multi-interfaces lisait d'abord des propriétés
    d'autres interfaces sur l'objet brut via des wrappers sans
    QueryInterface). Candidats : cast ICosmeticThreadFeatureData,
    enveloppe dynamique (noms), objet brut ; AccessSelections
    tolérant (None puis callout null), Edge après accès.

    §192 Terrain §191 : aucun probe au journal alors que les
    cosmétiques sont trouvés — le retour anticipé nu quand
    GetDefinition rend None avalait la sonde. La feature est
    d'abord castée IFeature (les cosmétiques du repli
    GetFeatures(False) §189 arrivent en dispatch brut) et la
    sonde est TOUJOURS produite, erreur comprise."""
    typed = _cast_typed(feat, "IFeature") or feat
    raw, err_def = None, None
    for obj_def in (typed, feat):
        raw, err_def = _essai(obj_def, "GetDefinition")
        if raw is not None:
            break
    if raw is None:
        return {"_probe": (f"getdef=None err={err_def!r:.80} "
                           f"feat={type(feat).__name__}/{_decrit(feat)} "
                           f"typed={_decrit(typed)}")}
    candidats = []
    casted = _cast_typed(raw, "ICosmeticThreadFeatureData")
    if casted is not None:
        candidats.append(casted)
    for cand in (_dynamique(raw), raw):
        if cand is not None and all(cand is not c for c in candidats):
            candidats.append(cand)
    sorts = {}
    # Sonde §191 : le journal doit dire/publier pourquoi chaque
    # candidat ne rend rien (erreur AccessSelections, valeurs).
    parties = [f"raw={type(raw).__name__}/{_decrit(raw)} cast={_decrit(casted)}"]
    for idx, obj in enumerate(candidats):
        acces = False
        err_acc = "doc=None"
        if doc is not None:
            for comp in (None, _callout_null()):
                r, err = _essai(obj, "AccessSelections", doc, comp)
                err_acc = err
                if err is None and r is not None:
                    acces = True
                    break
        lus = {}
        for cle in _DEFS_PAR_INTERFACE["ICosmeticThreadFeatureData"]:
            v = _val(obj, cle)
            if v is None:
                continue
            if isinstance(v, str):
                if v.strip():
                    lus[cle] = v
            elif cle in _CLES_MM and isinstance(v, (int, float)) and not isinstance(v, bool):
                lus[f"{cle}_mm"] = round(float(v) * 1000.0, 6)
            elif isinstance(v, (int, float, bool)):
                lus[cle] = v
        lus.update(_thread_edge_info(obj))
        if acces:
            _call(obj, "ReleaseSelectionAccess")
        parties.append(
            f"c{idx}:{type(obj).__name__} acc_err={err_acc!r:.64} "
            f"TC={_val(obj, 'ThreadCallout')!r:.40} Size={_val(obj, 'Size')!r:.40} "
            f"BD={_val(obj, 'BlindDepth')!r:.24} D={_val(obj, 'Diameter')!r:.24} "
            f"Edge={_decrit(_val(obj, 'Edge'))}")
        for k, v in lus.items():
            sorts.setdefault(k, v)
        if sorts.get("ThreadCallout") or sorts.get("Size"):
            break
    sorts["_probe"] = " | ".join(parties)[:300]
    return sorts


def _params_definition(feat, doc=None, feat_type=None):
    if feat_type == "CosmeticThread":
        return _params_cosmetique(feat, doc)
    raw = _call(feat, "GetDefinition")
    if raw is None:
        return {}
    module = _module_sw()
    interfaces_dirigees = _TYPE_VERS_INTERFACE.get(feat_type or "")
    if interfaces_dirigees:
        cles_dir = []
        boucle = []
        for _iface in interfaces_dirigees:
            if _iface in _DEFS_PAR_INTERFACE:
                boucle.append((_iface, _DEFS_PAR_INTERFACE[_iface]))
                cles_dir.extend(_DEFS_PAR_INTERFACE[_iface])
    else:
        cles_dir = []
        boucle = list(_DEFS_PAR_INTERFACE.items())
    for interface, cles in boucle:
        obj = _cast_typed(raw, interface)
        if obj is None:
            if module is not None:
                continue  # cast réel refusé : pas de lecture parasite
            obj = raw  # makepy indisponible : dynamique + liste blanche seule
        # Patron officiel 2024 : AccessSelections avant de lire
        # les données (et l'arête) d'un filetage cosmétique.
        if interface == "ICosmeticThreadFeatureData" and doc is not None:
            _call(obj, "AccessSelections", doc, None)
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
        if interface == "ICosmeticThreadFeatureData":
            sorts.update(_thread_edge_info(obj))
            if doc is not None:
                _call(obj, "ReleaseSelectionAccess")
        if sorts:
            return sorts
    if interfaces_dirigees:
        # Interface dirigée illisible en cast : lecture dynamique
        # par noms sur l'objet brut — sans retomber sur les autres
        # interfaces (lectures croisées §190).
        dyn = _dynamique(raw)
        if dyn is not None:
            sorts = {}
            for cle in cles_dir:
                v = _val(dyn, cle)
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
        return {}
    # Repli cosmétique : les champs texte lus en dynamique sur
    # l'objet brut (le cast typé peut ne rien rendre).
    dyn = _dynamique(raw)
    if dyn is not None:
        if doc is not None:
            _call(dyn, "AccessSelections", doc, None)
        sorts = {}
        for cle in _DEFS_PAR_INTERFACE["ICosmeticThreadFeatureData"]:
            v = _val(dyn, cle)
            if isinstance(v, str) and v.strip():
                sorts[cle] = v
            elif cle in _CLES_MM and isinstance(v, (int, float)) and not isinstance(v, bool):
                sorts[f"{cle}_mm"] = round(float(v) * 1000.0, 6)
        sorts.update(_thread_edge_info(dyn))
        if doc is not None:
            _call(dyn, "ReleaseSelectionAccess")
        if sorts.get("ThreadCallout") or sorts.get("Size") or sorts.get("EdgeRadius_mm"):
            return sorts
    return {}


def _diag_threads(arbre):
    """Features d'arbre de type filetage et leurs paramètres lus —
    diagnostic M6 externe (terrain §182 : seul le M4 interne est
    relevé, le cosmétique externe reste à prouver)."""
    out = []
    vus = []
    pile = list(arbre or [])
    while pile:
        rec = pile.pop(0)
        vus.append(f"{rec.get('type')}:{rec.get('name')}")
        if "thread" in str(rec.get("type") or "").lower():
            prm = rec.get("params") or {}
            ligne = (f"{rec.get('type')} nom={rec.get('name')} "
                     f"appel={prm.get('ThreadCallout')!r} taille={prm.get('Size')!r} "
                     f"diam_mm={prm.get('Diameter_mm')} prof_mm={prm.get('BlindDepth_mm')}")
            if prm.get("EdgeRadius_mm") is not None:
                ligne += (f" arête_r={prm.get('EdgeRadius_mm')} "
                          f"centre={prm.get('EdgeCentre_mm')}")
            if prm.get("_probe"):
                ligne += f" probe={prm.get('_probe')}"
            out.append(ligne)
        pile.extend(rec.get("subfeatures") or [])
    if not out and vus:
        # Terrain §185 : aucun type thread dans l'arbre lu (M6
        # toujours absent) — lister ce qui a été lu pour prouver
        # si les sous-features cosmétiques sont atteintes.
        out.append("aucun type thread ; features lues : " + ", ".join(vus[:60]))
    return out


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
        rec = _enreg_dim(_call(dd, "GetDimension2", 0))
        if rec:
            out.append(rec)
        suiv = _call(feat, "GetNextDisplayDimension", dd)
        if suiv is dd:
            break
        dd = suiv
    return out


def _cotes_esquisse(feat):
    sk = _cast_typed(_call(feat, "GetSpecificFeature2"), "ISketch") or _call(feat, "GetSpecificFeature2")
    if sk is None:
        return []
    out = []
    for dim in _seq(_call(sk, "GetDimensions")):
        rec = _enreg_dim(dim)
        if rec:
            out.append(rec)
    return out


def _enreg_feature(feat, profondeur=0, doc=None):
    if feat is None:
        return None
    # L'exemple officiel 2024 lit GetTypeName() pour repérer
    # les CosmeticThread ; GetTypeName2 en repli prioritaire.
    typ = (_texte(_call(feat, "GetTypeName2")) or _texte(_val(feat, "GetTypeName2"))
           or _texte(_call(feat, "GetTypeName")) or _texte(_val(feat, "GetTypeName")))
    rec = {
        "name": _texte(_val(feat, "Name")),
        "type": typ,
        "params": _params_definition(feat, doc, typ),
        "display_dimensions": _cotes_affichees(feat),
        "sketch_dimensions": _cotes_esquisse(feat),
        "subfeatures": [],
    }
    if profondeur < 2:
        sous = _call(feat, "GetFirstSubFeature")
        garde = 0
        while sous is not None and garde < 40:
            garde += 1
            rec_s = _enreg_feature(_cast_typed(sous, "IFeature") or sous,
                                   profondeur + 1, doc)
            if rec_s:
                rec["subfeatures"].append(rec_s)
            # Aide officielle : GetNextSubFeature() se lit SUR la
            # sous-feature, sans argument (« next sub-feature from
            # the owner of this sub-feature ») — l'appel sur le
            # parent avec argument rendait None et tronquait la
            # liste après la première sous-feature (terrain §186 :
            # le cosmétique M6, 2e sous-feature, jamais atteint).
            suiv = _call(sous, "GetNextSubFeature")
            if suiv is None:
                # Rejeu dynamique : les wrappers typés perdent
                # parfois la méthode (terrain §186 : aucun suivant
                # lu malgré l'appel officiel).
                suiv = _call(_dynamique(sous), "GetNextSubFeature")
            if suiv is None:
                suiv = _call(feat, "GetNextSubFeature", sous)
            if suiv is None or _dispatch_propre(suiv) is _dispatch_propre(sous):
                break
            sous = suiv
    return rec


def read_feature_tree(doc):
    arbre = []
    feat = _val(doc, "FirstFeature")
    if feat is None:
        feat = _call(doc, "GetFirstFeature")
    feat = _cast_typed(feat, "IFeature") or feat
    garde = 0
    while feat is not None and garde < 500:
        garde += 1
        rec = _enreg_feature(feat, 0, doc)
        if rec:
            arbre.append(rec)
        suiv = _call(feat, "GetNextFeature")
        if suiv is None or _dispatch_propre(suiv) is _dispatch_propre(feat):
            break
        feat = _cast_typed(suiv, "IFeature") or suiv
    # §189 Terrain : la chaîne des sous-features reste tronquée
    # sur les wrappers typés malgré l'appel officiel (§186) —
    # repli officiel GetFeatures(False) (aide API : top-level +
    # toutes les child features) pour les seuls cosmétiques,
    # propriétaire relu via GetOwnerFeature.
    def _vus(recs):
        vus = set()
        pile = list(recs)
        while pile:
            r = pile.pop(0)
            vus.add((r.get("name"), r.get("type")))
            pile.extend(r.get("subfeatures") or [])
        return vus

    if not any("thread" in str(t or "").lower() for _n, t in _vus(arbre)):
        fm_obj = _val(doc, "FeatureManager")
        fm = _cast_typed(fm_obj, "IFeatureManager") or fm_obj or _dynamique(fm_obj)
        vus = _vus(arbre)
        for f in _seq(_call(fm, "GetFeatures", False)):
            rec = _enreg_feature(f, 2, doc)
            if not rec or "thread" not in str(rec.get("type") or "").lower():
                continue
            if (rec.get("name"), rec.get("type")) in vus:
                continue
            own = _call(f, "GetOwnerFeature")
            rec["owner_name"] = _texte(_val(own, "Name"))
            rec["owner_type"] = (_texte(_call(own, "GetTypeName2"))
                                 or _texte(_call(own, "GetTypeName"))
                                 or _texte(_val(own, "GetTypeName2"))
                                 or _texte(_val(own, "GetTypeName")))
            rec["owner_params"] = _params_definition(own, doc) \
                if rec["owner_type"] == "HoleWzd" and own is not None else {}
            arbre.append(rec)
    return arbre


def read_model(doc_modele):
    part = _cast_typed(doc_modele, "IPartDoc") or doc_modele
    faces, bbox_min, bbox_max, avert = read_faces(part)
    arbre = read_feature_tree(doc_modele)
    if len(arbre) <= 1:
        avert.append(f"arbre de création tronqué ({len(arbre)} feature) — cast IFeature/GetNextFeature à vérifier")
    return {
        "cylindrical_faces": faces["cylindrical_faces"],
        "planar_faces": faces["planar_faces"],
        "conical_faces": faces["conical_faces"],
        "toroidal_faces": faces["toroidal_faces"],
        "bbox_min_mm": bbox_min,
        "bbox_max_mm": bbox_max,
        "feature_tree": arbre,
        "avertissements": avert,
    }


# ---------------------------------------------------------------------------
# Faits manufacturiers (arbre) — filetages, chanfreins, congés
# ---------------------------------------------------------------------------

_RE_DESIG = re.compile(r"\b([MG])\s*(\d+(?:[.,]\d+)?)\s*(?:[x×]\s*(\d+(?:[.,]\d+)?))?", re.I)


_PAS_GROS = {3.0: 0.5, 3.5: 0.6, 4.0: 0.7, 5.0: 0.8, 6.0: 1.0, 8.0: 1.25, 10.0: 1.5,
             12.0: 1.75, 16.0: 2.0, 20.0: 2.5}


def _designation(texte):
    if not texte:
        return None, None, None
    m = _RE_DESIG.search(str(texte))
    if not m:
        return None, None, None
    nominal = float(m.group(2).replace(",", "."))
    pas_txt = m.group(3).replace(",", ".") if m.group(3) else None
    pas = float(pas_txt) if pas_txt else None
    # Le pas lu « 0.71 » pour un M4 (terrain) est le pas standard 0,7
    # bruité par la source (Size/nom) : recaler sur le pas gros
    # standard si l'écart est faible, comme la désignation DimXpert.
    std = _PAS_GROS.get(round(nominal, 3))
    if pas is not None and std is not None and abs(pas - std) <= 0.06:
        pas = std
        pas_txt = ("%g" % pas) if pas != int(pas) else ("%.1f" % pas)
    elif pas is not None:
        # §219 Terrain §218 : pas « 0.61 » lu pour un M3.5x0.6 =
        # pas réel + chiffre de compteur collé (nom de fonction) ;
        # les pas manufacturiers sont sur grille de 0,05 mm.
        pas_r = round(pas * 20.0) / 20.0
        if abs(pas - pas_r) <= 0.011:
            pas = pas_r
            pas_txt = ("%.1f" % pas) if abs(pas * 10 - round(pas * 10)) < 1e-9 \
                else ("%g" % pas)
    des = m.group(1).upper() + m.group(2).replace(",", ".")
    if pas_txt:
        des += "x" + pas_txt
    return des, nominal, pas


def _angle_depuis_brut(v):
    f = _nombre(v)
    if f is None:
        return None
    return math.degrees(f) if abs(f) <= 2.0 * math.pi + 0.01 else f


def _valeur_cote_mm(rec_dim):
    v = _nombre((rec_dim or {}).get("system_value"))
    return round(v * 1000.0, 6) if v is not None else None


def _est_nom_enlevement(nom):
    """§253 : nom de fonction d'enlèvement de matière (FR
    « Enlèv. mat.-Extru. », EN « Cut-Extrude »), indépendant
    du type API renvoyé par GetTypeName2."""
    n = str(nom or "").lower()
    if n.startswith("enlèv") or "enlèvement" in n or "enlevement" in n \
            or n.startswith("pocket"):
        return True
    return "cut" in n and any(m in n for m in ("extru", "revol", "rév", "rev"))


def _est_type_enlevement(typ):
    """§253 : type API d'enlèvement (ExtrudeCut, CutExtrusion,
    RevolutionCut… — « cut » dans GetTypeName2)."""
    return "cut" in str(typ or "").lower()


def _est_esquisse(rec):
    """§253 : enregistrement d'esquisse profil (ProfileFeature,
    jamais l'origine OriginProfile)."""
    if not rec:
        return False
    t = str(rec.get("type") or "").lower()
    if t == "originprofile":
        return False
    n = str(rec.get("name") or "").lower()
    return "profile" in t or t == "sketch" \
        or n.startswith("esquisse") or n.startswith("sketch")


def _est_nom_esquisse(nom):
    """§255 : nom d'esquisse (FR Esquisse…, EN Sketch…)."""
    n = str(nom or "").lower()
    return n.startswith("esquisse") or n.startswith("sketch")


def _callouts_depuis_trous(holes, threads=None):
    """§256/§257 : signatures de callouts déduites des faits trous
    — matching des callouts IMPORTÉS (bit 1048576, doc officielle
    swInsertAnnotation_e : SolidWorks génère les callouts et
    étend les jetons <hw-…>). La création manuelle §256 est
    abandonnée (terrain test 4 : jetons bruts sur une cote
    ordinaire ; AddHoleCallout2 exige un clic OK humain).
    Une signature = (kind, Ø cible, désignation, fraisage,
    lamage) ; `valeurs` = valeurs de cote acceptées pour
    reconnaître le callout importé du trou. Taraudage :
    désignation métrique M cohérente avec le Ø cosmétique
    (tuyauterie G et faux « M41 » exclus) ; cible = Ø HoleWzd,
    sinon foret du fait filetage (terrain §256 : Ø HoleWzd lu
    absent sur les M6), sinon nominal − pas."""
    _par_foret = {}
    for _t257 in threads or []:
        _dr257 = _nombre(_t257.get("drill_diameter_mm"))
        if _dr257:
            for _k257 in (_t257.get("cosmetic_name"), _t257.get("source_feature")):
                if _k257:
                    _par_foret[str(_k257)] = float(_dr257)
    sigs, ordre = {}, []
    for h in holes or []:
        kind = cible = None
        valeurs = []
        des = str(h.get("designation") or "")
        dia_h = _nombre(h.get("diameter_mm"))
        if _nombre(h.get("cbore_diameter_mm")):
            kind, cible = "lamage", float(h["cbore_diameter_mm"])
            valeurs = [cible] + ([float(dia_h)] if dia_h else [])
        elif _nombre(h.get("csink_diameter_mm")):
            kind, cible = "fraise", float(h["csink_diameter_mm"])
            valeurs = [cible] + ([float(dia_h)] if dia_h else [])
        else:
            m = re.match(r"^M([0-9]+(?:[.,][0-9]+)?)(?:x[0-9]+(?:[.,][0-9]+)?)?$", des)
            nom_thr = _nombre(h.get("nominal_mm"))
            cos_thr = _nombre(h.get("cosmetic_diameter_mm"))
            if m and nom_thr \
                    and abs(float(m.group(1).replace(",", ".")) - float(nom_thr)) <= 0.01 \
                    and (cos_thr is None or abs(float(cos_thr) - float(nom_thr)) <= 0.05):
                cible = dia_h or _par_foret.get(str(h.get("cosmetic_name") or "")) \
                    or _par_foret.get(str(h.get("source_feature") or ""))
                if not cible and _nombre(h.get("pitch_mm")):
                    cible = float(nom_thr) - float(h["pitch_mm"])
                if cible and float(cible) > 0:
                    kind, cible = "taraudage", float(cible)
                    valeurs = [cible] if abs(cible - float(nom_thr)) <= 0.01 \
                        else [cible, float(nom_thr)]
            if kind is None and re.match(r"^(?:G|R|Rp|Rc|BSPT|BSP)[0-9]", des):
                # §258 (terrain §257 : le callout G1/4 importé est
                # gardé, son Ø simple remplacé — image référence) :
                # signature tuyauterie — foret du fait filetage si
                # lu (Ø11,8), sinon Ø HoleWzd, sinon nominal.
                nom_thr = _nombre(h.get("nominal_mm"))
                if nom_thr:
                    cible = _par_foret.get(str(h.get("cosmetic_name") or "")) \
                        or _par_foret.get(str(h.get("source_feature") or "")) \
                        or dia_h or float(nom_thr)
                    kind, cible = "tuyauterie", float(cible)
                    valeurs = sorted({float(cible), float(nom_thr)})
        if kind is None and dia_h:
            # §314 (terrain run-312, 4155 : perçages HoleWzd simples
            # Ø6.0/Ø9.0 lus par l'arbre mais sans signature -> leurs
            # callouts RD1/RD2 supprimés « hors signatures » (§257),
            # plan vidé à 2 cotes) : un fait trou HoleWzd simple a
            # pour cible son Ø de perçage ; le callout importé de
            # valeur égale (±0,06 §257) est alors conservé.
            kind, cible = "perçage", float(dia_h)
            valeurs = [float(dia_h)]
        if kind is None or not cible:
            continue
        cle = (kind, round(cible, 3),
               des if kind in ("taraudage", "tuyauterie") else "",
               round(float(h.get("csink_diameter_mm") or 0), 3),
               round(float(h.get("cbore_diameter_mm") or 0), 3))
        if cle not in sigs:
            sigs[cle] = {"kind": kind, "cible_mm": cible, "valeurs": valeurs,
                         "designation": des if kind in ("taraudage", "tuyauterie") else "",
                         "noms_simples": set(), "sources": []}
            ordre.append(cle)
        ent = sigs[cle]
        ent["sources"].append(str(h.get("source_feature") or ""))
        for _nm in (h.get("cosmetic_name"), h.get("source_feature")):
            if _nm:
                ent["noms_simples"].add(str(_nm))
    _sigs_out314 = [sigs[c] for c in ordre]
    # §314 : un perçage simple du MÊME trou qu'une signature
    # taraudage/tuyauterie/lamage/fraise est redondant (mêmes
    # sources) — la signature forte fait foi, on écarte le perçage.
    _sources_fortes314 = {
        str(_src314)
        for _s314 in _sigs_out314 if _s314["kind"] != "perçage"
        for _src314 in _s314.get("sources") or []
    }
    if _sources_fortes314:
        _sigs_out314 = [
            _s314 for _s314 in _sigs_out314
            if _s314["kind"] != "perçage"
            or any(str(_x314) not in _sources_fortes314
                   for _x314 in _s314.get("sources") or [])
        ]
    return _sigs_out314


def faits_arbre(arbre):
    """Filetages / chanfreins / congés déduits de l'arbre de création.

    Le Diameter d'un filetage cosmétique vaut sa profondeur (lu au
    terrain) : jamais utilisé pour dimensionner. La désignation d'un
    trou vient du ThreadCallout du cosmétique fils, jamais du seul nom
    de feature (compteur « …M4x0.71 » collé au pas).
    """
    threads, chamfers, fillets, sketches, holes = [], [], [], [], []  # §256 holes
    break_corners = []  # §272 : coins-brisés tôlerie (jambe lue)
    break_corner_notes = []  # §282 : décisions coin-brisé journalisées (schéma)
    angles = []  # §258 : angles cotés en esquisse (répétitions, D1@Esquisse8)

    def ajouter_thread(entree):
        # §193 Terrain §192 : le cosmétique M4 relu par
        # GetFeatures(False) (propriétaire ≠ le HoleWzd) doublait
        # le fait HoleWzd. Même désignation/nominal/pas/type
        # interne et foret compatible (None ou égal) => fusion ;
        # un boss M6 externe ne fusionne jamais avec un trou M6.
        for t in threads:
            _p_t, _p_e = t.get("pitch_mm"), entree.get("pitch_mm")
            _pitch_ok = (_p_t is None or _p_e is None
                         or abs(float(_p_t) - float(_p_e)) <= 0.011)  # §219
            if ((t.get("designation") == entree.get("designation")
                 or t.get("nominal_mm") == entree.get("nominal_mm"))
                    and t.get("nominal_mm") == entree.get("nominal_mm")
                    and _pitch_ok
                    and bool(t.get("interne")) == bool(entree.get("interne"))):
                d_t = t.get("drill_diameter_mm")
                d_e = entree.get("drill_diameter_mm")
                if d_t is None or d_e is None \
                        or abs(float(d_t) - float(d_e)) <= 0.001:
                    for k, v in entree.items():
                        if t.get(k) is None and v is not None:
                            t[k] = v
                    # §252 : deux cosmétiques identiques fusionnent
                    # (deux trous M6) — tous leurs noms sont gardés.
                    _cn252 = entree.get("cosmetic_name")
                    if _cn252:
                        _lst252 = t.setdefault("cosmetic_names", [])
                        if _cn252 not in _lst252:
                            _lst252.append(_cn252)
                    return
        if entree.get("cosmetic_name") and not entree.get("cosmetic_names"):
            entree["cosmetic_names"] = [entree["cosmetic_name"]]
        threads.append(entree)

    feature_names = set()  # §295 : tous les noms de l'arbre (profil externe)
    cutlists, weld_members = [], []  # §296 : listes de coupe + membres weldment

    def visite(rec, parent=None):
        typ = str(rec.get("type") or "")
        nom = str(rec.get("name") or "")
        if nom:  # §295 : feature du modèle (une esquisse de profil de
            feature_names.add(nom)  # bibliothèque, absente ici, n'y est pas)
        if typ == "CutListFolder" and nom:  # §296 : bulle profilé (désignation)
            cutlists.append(nom)
        elif typ == "WeldMemberFeat" and nom:  # §296 : membre profilé soudé
            weld_members.append(nom)
        if _est_esquisse(rec) and nom:  # §255 : vue d'attache (Q1/Q2)
            sketches.append(nom)
            for _d258 in rec.get("sketch_dimensions") or []:  # §258
                if _nombre(_d258.get("type2")) == 3:
                    _nm258 = str(_d258.get("full_name") or "")
                    if "@" not in _nm258:
                        _nm258 = f"{_d258.get('name') or ''}@{nom}"
                    angles.append({
                        "name": _nm258, "sketch": nom,
                        "value_deg": _angle_depuis_brut(
                            _nombre(_d258.get("system_value"))),
                    })
        params = rec.get("params") or {}
        if typ == "CosmeticThread":
            if parent is None and rec.get("owner_name"):
                # §189 : cosmétique relu par GetFeatures(False),
                # propriétaire porté par l'enregistrement.
                parent = {"name": rec.get("owner_name"),
                          "type": rec.get("owner_type") or "",
                          "params": rec.get("owner_params") or {}}
            txt = _texte(params.get("ThreadCallout")) or _texte(params.get("Size")) \
                or (parent or {}).get("name")
            des, nominal, pas = _designation(txt)
            if des:
                parent_type = str((parent or {}).get("type") or "")
                nom_parent = str((parent or {}).get("name") or "")
                # §193 : « Trou taraudé M4x0.7 » au callout suffit
                # (propriétaire du repli ≠ HoleWzd au terrain §192).
                interne = (parent_type == "HoleWzd" or "trou" in nom_parent.lower()
                           or "taraud" in txt.lower())
                ajouter_thread({
                    "designation": des, "nominal_mm": nominal, "pitch_mm": pas,
                    "depth_mm": _nombre(params.get("BlindDepth_mm")),
                    "cosmetic_diameter_mm": _nombre(params.get("Diameter_mm")),
                    "interne": interne,
                    "drill_diameter_mm": (_nombre((parent or {}).get("params", {}).get("Diameter_mm")) or None)
                    if parent_type == "HoleWzd" else None,
                    "drill_depth_mm": _nombre((parent or {}).get("params", {}).get("HoleDepth_mm"))
                    if parent_type == "HoleWzd" else None,
                    "centre_mm": params.get("EdgeCentre_mm"),  # §260
                    "source_feature": nom_parent, "parent_type": parent_type,
                    # §249 : nom du cosmétique lui-même — les cotes
                    # importées §247 portent CE nom (D@Filetage de
                    # perçage1@…), pas celui du parent HoleWzd.
                    "cosmetic_name": nom,
                })
            # §256 : trou HoleWzd relu par GetFeatures (§189) sans
            # enregistrement complet dans l'arbre — fait trou de
            # repli (dédupliqué par source_feature au retour).
            _pnom256 = str((parent or {}).get("name") or "")
            if str((parent or {}).get("type") or "") == "HoleWzd" and _pnom256 and \
                    not any(_h256.get("source_feature") == _pnom256 for _h256 in holes):
                _pp256 = (parent or {}).get("params") or {}
                holes.append({
                    "source_feature": _pnom256,
                    "diameter_mm": _nombre(_pp256.get("Diameter_mm")) or None,
                    "depth_mm": _nombre(_pp256.get("HoleDepth_mm")) or None,
                    "designation": des, "nominal_mm": nominal, "pitch_mm": pas,
                    "cosmetic_name": nom,
                    "cosmetic_diameter_mm": _nombre(params.get("Diameter_mm")),
                    "csink_diameter_mm": _nombre(_pp256.get("CounterSinkDiameter_mm")),
                    "csink_angle_deg": _angle_depuis_brut(_pp256.get("CounterSinkAngle")),
                    "cbore_diameter_mm": _nombre(_pp256.get("CounterBoreDiameter_mm")),
                    "cbore_depth_mm": _nombre(_pp256.get("CounterBoreDepth_mm")),
                })
        elif typ == "HoleWzd":
            # §256 : fait trou complet (callouts Q3) — trous simples
            # inclus, indépendant du fait filetage ci-dessous.
            _cos_nom256 = None
            _cos_dia256 = None
            _txt256 = _texte(params.get("ThreadCallout"))
            for _sous256 in rec.get("subfeatures") or []:
                if str(_sous256.get("type") or "") == "CosmeticThread":
                    if _cos_nom256 is None:
                        _cos_nom256 = str(_sous256.get("name") or "") or None
                        _cos_dia256 = _nombre((_sous256.get("params") or {}).get("Diameter_mm"))
                    if not _txt256:
                        _txt256 = _texte((_sous256.get("params") or {}).get("ThreadCallout")) \
                            or _texte((_sous256.get("params") or {}).get("Size"))
            _des256, _nom256, _pas256 = _designation(_txt256 or nom)
            holes.append({
                "source_feature": nom,
                "diameter_mm": _nombre(params.get("Diameter_mm")) or None,
                "depth_mm": _nombre(params.get("HoleDepth_mm")) or None,
                "designation": _des256, "nominal_mm": _nom256, "pitch_mm": _pas256,
                "cosmetic_name": _cos_nom256,
                "cosmetic_diameter_mm": _cos_dia256,
                "csink_diameter_mm": _nombre(params.get("CounterSinkDiameter_mm")),
                "csink_angle_deg": _angle_depuis_brut(params.get("CounterSinkAngle")),
                "cbore_diameter_mm": _nombre(params.get("CounterBoreDiameter_mm")),
                "cbore_depth_mm": _nombre(params.get("CounterBoreDepth_mm")),
            })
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
                # Diameter/HoleDepth HoleWzd rendent 0 quand non
                # pertinents (terrain §178 : foret lu 0,0, le repli
                # sketch ne jouait jamais car 0.0 n'est pas None).
                forage = _nombre(params.get("Diameter_mm")) or None
                prof_forage = _nombre(params.get("HoleDepth_mm")) or None
                _diam_cos_hole = None
                _nom_cos_hole = None
                _centre_hole260 = None
                for _sous_cos in rec.get("subfeatures") or []:
                    if str(_sous_cos.get("type") or "") == "CosmeticThread":
                        _nom_cos_hole = str(_sous_cos.get("name") or "") or None
                        _diam_cos_hole = _nombre(
                            (_sous_cos.get("params") or {}).get("Diameter_mm"))
                        _centre_hole260 = ((_sous_cos.get("params") or {})
                                           .get("EdgeCentre_mm") or _centre_hole260)
                        if _diam_cos_hole:
                            break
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
                    "designation": des, "nominal_mm": nominal, "pitch_mm": pas,
                    "depth_mm": _nombre(params.get("ThreadDepth_mm")),
                    "interne": True, "drill_diameter_mm": forage,
                    "drill_depth_mm": prof_forage,
                    "cosmetic_diameter_mm": _diam_cos_hole,
                    "centre_mm": _centre_hole260,  # §260
                    "source_feature": nom, "parent_type": typ,
                    "cosmetic_name": _nom_cos_hole,
                })
        elif typ == "Chamfer":
            dist = _nombre(params.get("Distance_mm"))
            ang = _angle_depuis_brut(params.get("Angle"))
            dims = rec.get("display_dimensions") or []
            if dist is None and dims:
                dist = _valeur_cote_mm(dims[0])
            if ang is None and len(dims) > 1:
                ang = _angle_depuis_brut(_nombre(dims[1].get("system_value")))
            chamfers.append({"distance_mm": dist, "angle_deg": ang, "source_feature": nom})
        elif typ == "BreakCorner":
            # §272 : coin-brisé tôlerie. §281 (doc officielle
            # IBreakCornerFeatureData) : GetDefinition rend
            # Distance = jambe si BreakType=2 (chanfrein), rayon si
            # BreakType=1 (arrondi, swBreakCornerTypes_e) ; pas de
            # propriété Angle — angle relu sur cote type3 si
            # présente, sinon 45° (coin 90°).
            # §282 (terrain §281 test 5 : Coin-brisé3 lu
            # BreakType=1 alors que sa cote propre est linéaire
            # type2 = 5 mm, aucun spec émis) : les COTES PROPRES
            # de la feature recoupent BreakType — type2 présent
            # -> chanfrein (jambe Distance_mm sinon valeur type2) ;
            # sinon BreakType=1 ou type5 -> arrondi (rayon
            # Distance_mm sinon valeur type5, aucun spec).
            _btype282 = _nombre(params.get("BreakType"))
            _dist_bc281 = _nombre(params.get("Distance_mm"))
            _ang_bc281 = _angle_depuis_brut(params.get("Angle"))
            _cands_bc272 = list(rec.get("display_dimensions") or [])
            for _sf_bc272 in rec.get("subfeatures") or []:  # §273 : esquisse de la feature
                _cands_bc272 += list(_sf_bc272.get("sketch_dimensions") or [])
                _cands_bc272 += list(_sf_bc272.get("display_dimensions") or [])
            _jambe_t2_282 = _rayon_t5_282 = _ang_t3_282 = None
            for _d_bc272 in _cands_bc272:
                _t2_bc282 = _nombre(_d_bc272.get("type2"))
                if _t2_bc282 == 2 and _jambe_t2_282 is None:
                    _jambe_t2_282 = _valeur_cote_mm(_d_bc272)
                elif _t2_bc282 == 5 and _rayon_t5_282 is None:
                    _rayon_t5_282 = _valeur_cote_mm(_d_bc272)
                elif _t2_bc282 == 3 and _ang_t3_282 is None:
                    _ang_t3_282 = _angle_depuis_brut(
                        _nombre(_d_bc272.get("system_value")))
            _types_bc282 = sorted({_nombre(_d.get("type2"))
                                   for _d in _cands_bc272} - {None})
            # §283 (terrain §282 test 5) : valeurs RÉELLES lues —
            # Coin-brisé1 arrondi R3 : BreakType=0.0 ; Coin-brisé2
            # chanfrein 3 mm : BreakType=1.0 ; cotes propres arbre
            # vides (« cotes=[] ») sur les deux. La doc .NET
            # annonce Fillet=1/Chamfer=2 — probablement un autre
            # membre lu en dynamique ; les faits terrain priment.
            # Règle : type2 propre -> chanfrein ; sinon BreakType
            # ∈ {1,2} -> chanfrein ; BreakType=0 -> arrondi ;
            # absent -> arrondi si type5 seul, sinon chanfrein
            # tenté (vérification système stricte à la pose).
            if _jambe_t2_282 is not None or _btype282 in (1.0, 2.0) \
                    or (_btype282 is None and _rayon_t5_282 is None):
                _dist_bc272 = _dist_bc281 if _dist_bc281 is not None \
                    else _jambe_t2_282
                _ang_bc272 = _ang_bc281 if _ang_bc281 is not None \
                    else _ang_t3_282
                _bc282 = {"distance_mm": _dist_bc272,
                          "angle_deg": _ang_bc272 if _ang_bc272 else 45.0,
                          "source_feature": nom}
                if _btype282 is not None:
                    _bc282["break_type"] = _btype282
                break_corners.append(_bc282)
                break_corner_notes.append(
                    f"§282 coin-brisé {nom} : BreakType={_btype282} "
                    f"Distance_mm={_dist_bc281} cotes={[int(_t) for _t in _types_bc282]} "
                    f"-> chanfrein jambe={_dist_bc272} (spec plan émis)")
            else:
                _rayon_bc282 = _dist_bc281 if _dist_bc281 is not None \
                    else _rayon_t5_282
                if _rayon_bc282 is not None:
                    fillets.append({"radius_mm": _rayon_bc282,
                                    "source_feature": nom})
                break_corner_notes.append(
                    f"§282 coin-brisé {nom} : BreakType={_btype282} "
                    f"Distance_mm={_dist_bc281} cotes={[int(_t) for _t in _types_bc282]} "
                    f"-> arrondi R={_rayon_bc282} (aucun spec chanfrein)")
        elif typ == "Fillet":
            rayon = _nombre(params.get("Radius_mm"))
            dims = rec.get("display_dimensions") or []
            if rayon is None and dims:
                rayon = _valeur_cote_mm(dims[0])
            fillets.append({"radius_mm": rayon, "source_feature": nom})
        _hay259 = (typ + " " + nom).lower()  # §259 : angles de motif
        if "pattern" in _hay259 or "répétition" in _hay259 or "repetition" in _hay259:
            for _dp259 in rec.get("display_dimensions") or []:
                if _nombre(_dp259.get("type2")) == 3:
                    _nm259 = str(_dp259.get("full_name") or "")
                    if "@" not in _nm259:
                        _nm259 = f"{_dp259.get('name') or ''}@{nom}"
                    angles.append({
                        "name": _nm259, "sketch": nom,
                        "value_deg": _angle_depuis_brut(
                            _nombre(_dp259.get("system_value"))),
                    })
        # §260 (terrain §259 : extraction vide sur le modèle réel —
        # ni l'esquisse 3D ni le motif n'avaient livré leur type3) :
        # scan des cotes type3 de TOUTE fonction (affichées +
        # esquisse), hors chanfreins ; déduplication au retour.
        _nom260 = nom.lower()
        if typ != "Chamfer" and "chanfrein" not in _nom260 \
                and "chamfer" not in _nom260:
            for _dp260 in (rec.get("display_dimensions") or []) \
                    + (rec.get("sketch_dimensions") or []):
                if _nombre(_dp260.get("type2")) == 3:
                    _nm260 = str(_dp260.get("full_name") or "")
                    if "@" not in _nm260:
                        _nm260 = f"{_dp260.get('name') or ''}@{nom}"
                    angles.append({
                        "name": _nm260, "sketch": nom,
                        "value_deg": _angle_depuis_brut(
                            _nombre(_dp260.get("system_value"))),
                    })
        for sous in rec.get("subfeatures") or []:
            visite(sous, rec)

    for rec in arbre or []:
        visite(rec)
    # §253 (règle utilisateur terrain pièce test 4) : un
    # enlèvement de matière se cote en coupe, systématiquement
    # (sa profondeur et la partie enlevée vivent dans le profil
    # coupé) — les faits gardent la fonction et son esquisse
    # profil : sous-feature directe de l'enregistrement, sinon
    # esquisse top-level consommée juste avant dans l'arbre.
    removals = []
    _esc_attente253 = None
    for rec in arbre or []:
        if _est_esquisse(rec):
            if rec.get("name"):
                _esc_attente253 = str(rec.get("name"))
            continue
        _nom253 = str(rec.get("name") or "")
        if _est_type_enlevement(rec.get("type")) or _est_nom_enlevement(_nom253):
            _profil253 = _esc_attente253
            for _sous253 in rec.get("subfeatures") or []:
                if _est_esquisse(_sous253) and _sous253.get("name"):
                    _profil253 = str(_sous253.get("name"))
                    break
            removals.append({"source_feature": _nom253,
                             "type": str(rec.get("type") or ""),
                             "profile_sketch": _profil253})
        _esc_attente253 = None
    _holes256, _vus256 = [], set()
    for _h256 in holes:
        _k256 = _h256.get("source_feature") or ""
        if _k256 and _k256 not in _vus256:
            _vus256.add(_k256)
            _holes256.append(_h256)
    _angles_uniq260, _vus260 = [], set()
    for _a260 in angles:  # §260 : déduplique (esquisse + fonction)
        if str(_a260.get("name") or "") not in _vus260:
            _vus260.add(str(_a260.get("name") or ""))
            _angles_uniq260.append(_a260)
    return {"threads": threads, "chamfers": chamfers, "fillets": fillets,
            "removals": removals,
            "sketches": list(dict.fromkeys(sketches)),
            "angles": _angles_uniq260,  # §258/§260
            "holes": _holes256,  # §256
            "break_corners": break_corners,  # §272
            "break_corner_notes": break_corner_notes,  # §282
            "feature_names": feature_names,  # §295 : noms de toutes les features
            "cutlists": cutlists,  # §296 : dossiers de liste de coupe
            "weld_members": weld_members}  # §296 : membres profilés weldment


# ---------------------------------------------------------------------------
# Schéma : fonctions manufacturières -> cotes à poser (procédure DimXpert)
# ---------------------------------------------------------------------------

def _pli90_272(nom_feat, typ, valeur_brute):
    """§272 (directive utilisateur, terrain test 5) : « par défaut
    un angle en tôlerie est de 90°, donc pas besoin de garder les
    angles de pliage à 90° » — True si cote type3 valant 90° sur
    une feature de pli tôlerie (Pli d'arête, Tôle de base pliée,
    dossier Tôlerie). Valeur brute au format _dim_value (rad×1000)."""
    if typ != 3:
        return False
    v = _nombre(valeur_brute)
    if v is None:
        return False
    deg = v / 1000.0 * 180.0 / math.pi
    hay = str(nom_feat or "").lower()
    return abs(deg - 90.0) <= 0.1 and (
        "pli" in hay or "tôlerie" in hay or "tolerie" in hay)


def _cand_chamfrein_plan274(lgvue, largeurs):
    """§275 : candidat arête de chanfrein plan dans une vue —
    longueur de segment (coordonnées du plan de vue, échelle 1)
    ≈ largeur de face attendue. Ni longueur feuille (échelle de
    vue quelconque : terrain §274 test 5, vues à 1:2) ni ratio ne
    tranchent ; la vérification système de la pose fait foi."""
    if lgvue is None or lgvue <= 0.01:
        return False
    return any(abs(lgvue - w) <= max(0.5, 0.06 * w) for w in largeurs)


def _specs_chanfrein_plan(faits, sources_couvertes):
    """§271 (terrain test 3 §270 : référence utilisateur « 10 x 45° »
    en plan1 absente du plan Alice) : specs chanfrein pour les
    features Chamfer NON couvertes par un cône — chanfrein
    prismatique = faces planes, jamais émis par la boucle conique.
    Retourne (specs, notes)."""
    specs_pl, notes_pl = [], []
    for ch in list((faits or {}).get("chamfers") or []) \
            + list((faits or {}).get("break_corners") or []):  # §272 : + coins-brisés
        src = ch.get("source_feature")
        if src and src in (sources_couvertes or set()):
            continue
        jambe = _nombre(ch.get("distance_mm"))
        if jambe is not None and jambe > 200.0:  # §275 : garde anti-unité fausse (terrain §274 : 1000)
            notes_pl.append(f"chanfrein plan {src} : jambe incohérente ({jambe} mm) ignorée (§275)")
            continue
        if jambe is None or jambe <= 0:
            notes_pl.append(f"chanfrein plan {src} sans distance exploitable : ignoré (§271)")
            continue
        ang = _nombre(ch.get("angle_deg"))
        specs_pl.append({
            "kind": "chamfer", "planar": True,
            "value_mm": round(jambe, 6), "leg_mm": round(jambe, 6),
            "angle_deg": round(ang, 6) if ang else None,
            "label": f"{_fmt(jambe)} × {_fmt(ang)}°" if ang else _fmt(jambe),
            "entities": [], "source_feature": src,
        })
    return specs_pl, notes_pl


def build_schema(data):
    """Reconstruit les fonctions tournées et leurs cotes associées.

    Une cote par item de schéma (méthode DimXpert) : longueur totale ;
    par tronçon : longueur + diamètre (sauf si la désignation du
    filetage externe le tient lieu) ; par filetage : désignation
    (+ longueur filetée en externe seulement) ; par chanfrein :
    jambe × angle — JAMAIS d'Ø en bout de chanfrein (§232) ;
    par congé : R. Item sans
    géométrie d'appui : note au rapport, jamais de cote inventée.
    """
    cylindres = list(data.get("cylindrical_faces") or [])
    cones = list(data.get("conical_faces") or [])
    tores = list(data.get("toroidal_faces") or [])
    plans = list(data.get("planar_faces") or [])
    faits = faits_arbre(data.get("feature_tree") or [])
    notes = []
    bbox_min = data.get("bbox_min_mm")
    bbox_max = data.get("bbox_max_mm")
    if not cylindres or not bbox_min or not bbox_max:
        notes.append("géométrie tournée absente (aucun cylindre ou boîte) : schéma vide, rien n'est inventé")
        return {"dimensions": [], "notes": notes, "faits": faits}

    def _aire(f):
        a = _nombre(f.get("area_m2"))
        return a if a is not None else -1.0

    gros = max(cylindres, key=_aire)
    axe_brut = _unit(tuple(float(x) for x in (gros.get("axis") or [0, 0, 1])))
    if axe_brut is None:
        notes.append("axe du plus gros cylindre illisible : schéma vide")
        return {"dimensions": [], "notes": notes, "faits": faits}
    k_max = max(range(3), key=lambda k: abs(axe_brut[k]))
    if axe_brut[k_max] < 0:
        axe_brut = tuple(-x for x in axe_brut)
    axe = axe_brut
    lettre = "XYZ"[k_max]

    def sur_axe_principal(f):
        a = _unit(tuple(float(x) for x in (f.get("axis") or [0, 0, 0])))
        return a is not None and abs(_dot(a, axe)) > 0.999

    def est_foret(f):
        src = str(f.get("source_feature_name") or "")
        styp = str(f.get("source_feature_type") or "")
        return styp == "HoleWzd" or "trou" in src.lower()

    cyl_axe = [f for f in cylindres if sur_axe_principal(f)]
    cyl_ext = [f for f in cyl_axe if not est_foret(f)]
    if not cyl_ext:
        notes.append("aucun tronçon externe sur l'axe principal : schéma vide")
        return {"dimensions": [], "notes": notes, "faits": faits}

    coins = [(x, y, z) for x in (bbox_min[0], bbox_max[0])
             for y in (bbox_min[1], bbox_max[1]) for z in (bbox_min[2], bbox_max[2])]
    sts = [_station(c, axe) for c in coins]
    s_min, s_max = min(sts), max(sts)
    ref = tuple(float(x) for x in (gros.get("origin_mm") or [0.0, 0.0, 0.0]))

    def pt_station(s):
        return [round(x, 6) for x in _point_sur_axe(axe, ref, s)]

    bornes = {round(s_min, 4), round(s_max, 4)}
    for p in plans:
        n = _unit(tuple(float(x) for x in (p.get("normal") or [0, 0, 0])))
        if n is not None and abs(_dot(n, axe)) > 0.999 and p.get("origin_mm"):
            s = _station(tuple(float(x) for x in p["origin_mm"]), axe)
            if s_min - 0.02 <= s <= s_max + 0.02:
                bornes.add(round(s, 4))
    intervalles = []
    for f in cyl_ext:
        a, b = _intervalle_axial(f, axe)
        intervalles.append((a, b, f))
    if len(bornes) < 3:
        for a, b, _f in intervalles:
            bornes.add(round(a, 4))
            bornes.add(round(b, 4))
    bornes = sorted(bornes)

    dimensions = [{
        "kind": "overall", "value_mm": round(s_max - s_min, 6),
        "label": _fmt(s_max - s_min), "axis": lettre,
        "entities": [str(gros.get("face_id"))] if gros.get("face_id") else [],
        "points_mm": [pt_station(s_min), pt_station(s_max)],
    }]

    dia_filetes = {round(float(t["nominal_mm"]), 3) for t in faits["threads"]
                   if not t.get("interne") and t.get("nominal_mm")}
    troncons = []
    blocs = []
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
    vus_dia = set()
    for _itr, (f, longueur, s0, s1) in enumerate(troncons):
        specs = [{
            "kind": "turned_segment", "value_mm": round(longueur, 6),
            "label": _fmt(longueur), "axis": lettre,
            "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
            "points_mm": [pt_station(s0), pt_station(s1)],
        }]
        fid = str(f.get("face_id") or "")
        dia = _nombre(f.get("diameter_mm"))
        # §232 (terrain §231, règle utilisateur) : pas d'Ø sur un
        # tronçon inférieur au nominal du filetage externe voisin
        # (gorge de relief du filetage, ex. col Ø4,4 devant le M6 :
        # « les deux cotes de Ø ne servent à rien » avec l'Ø
        # d'embouchure ci-dessous) — la désignation tient lieu.
        _gorge_filetage = False
        if dia is not None and dia_filetes:
            for _iv in (_itr - 1, _itr + 1):
                if 0 <= _iv < len(troncons):
                    _dia_v = _nombre(troncons[_iv][0].get("diameter_mm"))
                    if (_dia_v is not None
                            and round(_dia_v, 3) in dia_filetes
                            and dia < _dia_v - 0.01):
                        _gorge_filetage = True
        if _gorge_filetage:
            notes.append(f"tronçon Ø{dia:g} gorge de relief devant filetage "
                         f"externe : Ø non émis (§232)")
        if fid not in vus_dia and dia is not None and not _gorge_filetage:
            vus_dia.add(fid)
            if round(dia, 3) not in dia_filetes:
                specs.append({
                    "kind": "diameter_profil", "value_mm": round(dia, 6),
                    "label": "Ø" + _fmt(dia), "axis": lettre, "entities": [fid],
                })
        blocs.append((fid or f"tronçon-{s0:g}", specs))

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
            specs = [{
                "kind": "thread", "value_mm": round(float(t["nominal_mm"]), 6),
                "nominal_mm": round(float(t["nominal_mm"]), 6),
                "pitch_mm": t.get("pitch_mm"), "designation": des, "label": des,
                "interne": False, "axis": lettre,
                "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
            }]
            prof = _nombre(t.get("depth_mm"))
            if prof:
                a_f, b_f = _intervalle_axial(f, axe)
                specs.append({
                    "kind": "thread_length", "value_mm": round(prof, 6),
                    "nominal_mm": round(float(t["nominal_mm"]), 6),
                    "pitch_mm": t.get("pitch_mm"),
                    "cosmetic_diameter_mm": _nombre(t.get("cosmetic_diameter_mm")),
                    "label": f"Longueur filetage {des} {_fmt(prof)}", "axis": lettre,
                    "station_a_mm": round(a_f, 6), "station_b_mm": round(b_f, 6),
                    "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
                })
            blocs.append((des, specs))
        else:
            cible = _nombre(t.get("drill_diameter_mm"))
            if cible is not None and cible <= 0:
                cible = None
            if cible is None and t.get("nominal_mm") and t.get("pitch_mm"):
                # §219 Terrain §218 : propriété HoleWzd illisible —
                # le foret vaut nominal - pas (M4x0.7 -> Ø3,3).
                cible = round(float(t["nominal_mm"]) - float(t["pitch_mm"]), 6)
            f = cyl_par_dia.get(round(cible, 3)) if cible is not None else None
            if f is None:
                for cand in cyl_axe:
                    if str(cand.get("source_feature_name") or "") == str(t.get("source_feature") or ""):
                        f = cand
                        break
            if f is None:
                notes.append(f"taraudage interne {des} sans cylindre de foret : non émis")
                continue
            if cible is None:
                # La surface du trou EST le foret : son diamètre lu sur
                # la face remplace la propriété HoleWzd illisible (§180).
                dia_f = _nombre(f.get("diameter_mm"))
                if dia_f is not None and dia_f > 0:
                    cible = dia_f
            specs = [{
                "kind": "thread", "value_mm": round(float(t.get("nominal_mm") or cible or 0), 6),
                "nominal_mm": _nombre(t.get("nominal_mm")), "pitch_mm": t.get("pitch_mm"),
                "designation": des, "label": des, "interne": True,
                "drill_diameter_mm": cible, "axis": lettre,
                "depth_mm": _nombre(t.get("depth_mm")),
                "station_a_mm": round(_intervalle_axial(f, axe)[0], 6),
                "station_b_mm": round(_intervalle_axial(f, axe)[1], 6),
                "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
            }]
            # §202 : profondeur du taraudage — cote attendue par la
            # référence (terrain §201, correction utilisateur : le
            # plan est à 15 cotes, pas 14). Segment bouche->fond au
            # Ø majeur nominal (cosmétique), bouche = extrémité de
            # la face du foret proche d'un extrême de la boîte.
            _prof_int = _nombre(t.get("depth_mm"))
            if _prof_int:
                _a_i, _b_i = _intervalle_axial(f, axe)
                _coins_bb = [(x, y, z) for x in (bbox_min[0], bbox_max[0])
                             for y in (bbox_min[1], bbox_max[1])
                             for z in (bbox_min[2], bbox_max[2])]
                _sts_bb = [_station(c, axe) for c in _coins_bb]
                _smin_bb, _smax_bb = min(_sts_bb), max(_sts_bb)
                _bouche = _a_i if min(abs(_a_i - _smin_bb), abs(_a_i - _smax_bb)) \
                    <= min(abs(_b_i - _smin_bb), abs(_b_i - _smax_bb)) else _b_i
                _seg_int = (_bouche, _bouche + _prof_int) if _bouche == _a_i \
                    else (_bouche - _prof_int, _bouche)
                specs.append({
                    "kind": "thread_depth", "value_mm": round(float(_prof_int), 6),
                    "nominal_mm": _nombre(t.get("nominal_mm")),
                    "pitch_mm": t.get("pitch_mm"),
                    "cosmetic_diameter_mm": _nombre(t.get("cosmetic_diameter_mm")) or _nombre(t.get("nominal_mm")),
                    "designation": des,
                    "label": f"Profondeur taraudage {des} {_fmt(_prof_int)}",
                    "axis": lettre, "interne": True,
                    "depth_mm": round(float(_prof_int), 6),
                    "station_a_mm": round(_seg_int[0], 6),
                    "station_b_mm": round(_seg_int[1], 6),
                    "entities": [str(f.get("face_id"))] if f.get("face_id") else [],
                })
            blocs.append((des, specs))

    iax = k_max
    _srcs_cones271 = set()  # §271 : features Chamfer couvertes par un spec conique
    for cone in cones:
        if str(cone.get("source_feature_type") or "") == "HoleWzd":
            continue  # pointe de foret, pas un chanfrein
        a_cone = _unit(tuple(float(x) for x in (cone.get("axis") or [0, 0, 0])))
        if a_cone is None or abs(_dot(a_cone, axe)) <= 0.999:
            continue
        taille = cone.get("face_box_size_mm") or [0.0, 0.0, 0.0]
        if len(taille) != 3:
            notes.append(f"cône {cone.get('face_id')} sans boîte exploitable : ignoré")
            continue
        ax_len = float(taille[iax])
        transverses = [float(taille[k]) for k in range(3) if k != iax]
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
        if fait is not None:
            _srcs_cones271.add(fait.get("source_feature"))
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
        s0c, s1c = _intervalle_axial(cone, axe)
        adj = None
        for a, b, f in intervalles:
            dia = _nombre(f.get("diameter_mm"))
            if dia is not None and abs(dia / 2.0 - rmax) <= 0.02 and b >= s0c - 0.02 and a <= s1c + 0.02:
                adj = f
                break
        embouchure = round(2.0 * rmin, 6)
        entites = [str(x) for x in (cone.get("face_id"), (adj or {}).get("face_id")) if x]
        _spec_ch245 = {
            "kind": "chamfer", "value_mm": embouchure, "mouth_diameter_mm": embouchure,
            "leg_mm": round(jambe, 6), "axial_mm": round(jambe, 6),
            "angle_deg": round(angle, 6) if angle else None,
            "label": f"{_fmt(jambe)} × {_fmt(angle)}°" if angle else _fmt(jambe),
            "axis": lettre, "entities": entites,
        }
        # §245 (postanalyse de référence utilisateur : DEUX cotes
        # type10 à 45° en vue principale, RD10 + RD30 — « c'est ça
        # qui fonctionne ») : la seconde copie est posée par
        # AddChamferDim (patron EXP §228 prouvé, try_addchamferdim),
        # jamais par les replis jambe/embouchure absents de la
        # référence.
        specs = [_spec_ch245, dict(_spec_ch245, double_chamfer=True)]
        # §232 (règle utilisateur, terrain §231) : « on ne cote
        # jamais le diamètre en bout de chanfrein » — l'embouchure
        # Ø4 n'est plus émise ; le chanfrein se cote jambe × angle
        # (natif §220), son Ø nominal est celui du tronçon adjacent.
        blocs.append((f"chanfrein {cone.get('face_id')}", specs))
        _srcs_cones271.add(cone.get("source_feature_name"))

    # §271 : chanfreins prismatiques (faces planes) non couverts
    # par la boucle conique — spec émis depuis la feature Chamfer
    # (distance/angle lus en faits), posé en natif plan (§271).
    _specs_pl271, _notes271 = _specs_chanfrein_plan(faits, _srcs_cones271)
    notes.extend(_notes271)
    notes.extend(faits.get("break_corner_notes") or [])  # §282 : décisions coin-brisé
    for _sp271 in _specs_pl271:
        blocs.append((f"chanfrein plan {_sp271.get('source_feature')}", [_sp271]))

    for tor in tores:
        r = _nombre(tor.get("minor_radius_mm"))
        if r:
            blocs.append((f"congé {tor.get('face_id')}", [{
                "kind": "radius", "value_mm": round(r, 6), "label": "R" + _fmt(r),
                "axis": lettre,
                "entities": [str(tor.get("face_id"))] if tor.get("face_id") else [],
            }]))

    for _cle, specs in blocs:
        dimensions.extend(specs)
    # §208 Terrain §206 (retour utilisateur : pièce sur-cotée,
    # Ø4,4 émis deux fois) : aucune cote redondante au schéma —
    # (a) overall écarté quand les tronçons couvrent
    # [s_min, s_max] sans trou (overall = somme des tronçons,
    # chaîne fermée) ; (b) diameter_profil dédupliqué par
    # valeur+axe (Ø4,4 du col vs embouchure de chanfrein).
    _couvre = False
    if troncons:
        _tr = sorted(troncons, key=lambda t: t[2])
        _couvre = abs(_tr[0][2] - s_min) <= 0.02 and abs(_tr[-1][3] - s_max) <= 0.02
        if _couvre:
            _couvre = all(abs(_tr[i + 1][2] - _tr[i][3]) <= 0.02
                          for i in range(len(_tr) - 1))
    _vus_dia = set()
    _gardees = []
    for _d in dimensions:
        if _d.get("kind") == "overall" and _couvre:
            continue
        if _d.get("kind") == "diameter_profil":
            _cle_d = (round(float(_d.get("value_mm") or -1.0), 3), _d.get("axis"))
            if _cle_d in _vus_dia:
                continue
            _vus_dia.add(_cle_d)
        _gardees.append(_d)
    dimensions = _gardees
    return {"dimensions": dimensions, "notes": notes, "faits": faits,
            "troncons": len(troncons)}


# ---------------------------------------------------------------------------
# Enregistrement du plan (jamais le modèle)
# ---------------------------------------------------------------------------

def _enregistrer(doc, chemin, journal):
    if doc is None:
        journal.append("[dimxpert maison] ENREGISTREMENT DU PLAN IMPOSSIBLE : document absent.")
        return False
    voies = []
    doc_t = _cast_typed(doc, "IModelDoc2") or doc
    doc_dyn = _dynamique(doc)
    # Journal terrain §171 : sur wrapper typé, Save3 refuse les VARIANT
    # byref (« int() argument ... not 'VARIANT' ») — les entiers simples
    # passent (même patron que l'OpenDoc6 typé, prouvé §§158-159).
    tentatives = [
        ("Save3 entiers via doc typé", lambda: doc_t.Save3(1, 0, 0)),
        ("Save3 entiers via doc", lambda: doc.Save3(1, 0, 0)),
        ("Save3 byref via doc dynamique", lambda: doc_dyn.Save3(1, _byref_int(), _byref_int())),
        ("Save via doc typé", lambda: doc_t.Save()),
        ("Save via doc", lambda: doc.Save()),
        ("Save via doc dynamique", lambda: doc_dyn.Save()),
    ]
    ext_brute = _val(doc, "Extension")
    ext_t = _cast_typed(ext_brute, "IModelDocExtension") or ext_brute
    ext_dyn = _dynamique(ext_brute)
    tentatives.append(("Extension.SaveAs entiers via extension typée",
                       lambda: ext_t.SaveAs(str(chemin), 0, 1, "", 0, 0)))
    tentatives.append(("Extension.SaveAs byref via extension dynamique",
                       lambda: ext_dyn.SaveAs(str(chemin), 0, 1, "", _byref_int(), _byref_int())))
    for etiquette, appel in tentatives:
        try:
            res = appel()
            detail = f"{etiquette} -> {_decrit(res)}"
        except Exception as exc:
            res = None
            detail = f"{etiquette} -> exception {type(exc).__name__}: {str(exc)[:100]}"
        voies.append(detail)
        if res not in (None, False):
            journal.append(f"[dimxpert maison] plan enregistré ({detail}).")
            # §196 Terrain §195 : SolidWorks « gelé » jusqu'au passage
            # de souris (paint en attente) — redox immédiat après save.
            _call(doc_t, "GraphicsRedraw2")
            return True
    journal.append("[dimxpert maison] ENREGISTREMENT DU PLAN IMPOSSIBLE par les voies API tentées.")
    for v in voies:
        journal.append(f"[dimxpert maison] enregistrement : {v}")
    return False


# ---------------------------------------------------------------------------
# Projection modèle->feuille auto-vérifiée par le contour de la vue
# ---------------------------------------------------------------------------

def _decrit(v):
    """Description courte d'une valeur COM pour diagnostics de journal."""
    if v is None:
        return "None"
    try:
        n = len(v)
    except Exception:
        return type(v).__name__
    return f"{type(v).__name__}[{n}]"


def build_projection(vue, bbox_min, bbox_max):
    """Choisit la variante de transform dont la boîte projetée épouse
    le contour (GetOutline) ; si le contour est illisible, repli sur
    le centre de la vue (Position) ; écart > seuil => vue écartée."""
    obj = vue["obj"]
    outline_brut, outline_exc = None, None
    try:
        outline_brut = obj.GetOutline()
    except Exception as exc:
        outline_exc = f"{type(exc).__name__}: {str(exc)[:120]}"
    outline = _floats(outline_brut, 4)
    mt_brut = _val(obj, "ModelToViewTransform")
    mt = _cast_typed(mt_brut, "IMathTransform") or mt_brut
    arr_brut = _val(mt, "ArrayData") if mt is not None else None
    arr = _floats(arr_brut, 16)
    xf_brut = _call(obj, "GetXform")
    xf3 = _floats(xf_brut, 3)
    pos_brute = _val(obj, "Position")
    viewpos = _floats(pos_brute, 2)
    # Candidats feuille (sources publiques : aide officielle 2024
    # IMathTransform.ArrayData + exemple « Dimension Edge in Drawing »,
    # overviews/forums publics des transformations de vues) :
    # - ModelToViewTransform seul (l'exemple officiel dimensionne
    #   directement avec ses coordonnées transformées, sans ajout) ;
    # - ModelToViewTransform + Position (décalage du centre) ;
    # - rotation de ModelToView avec position+échelle de GetXform
    #   (3 doubles publics : position x/y de la vue, échelle de la vue).
    candidats = []
    if arr is not None:
        mat_r = [[arr[0], arr[1], arr[2]], [arr[3], arr[4], arr[5]], [arr[6], arr[7], arr[8]]]
        mat_rt = [[mat_r[0][0], mat_r[1][0], mat_r[2][0]],
                  [mat_r[0][1], mat_r[1][1], mat_r[2][1]],
                  [mat_r[0][2], mat_r[1][2], mat_r[2][2]]]
        scl_arr = arr[12] if arr[12] else 1.0
        decal_pos = (viewpos[0], viewpos[1]) if viewpos is not None else (0.0, 0.0)
        for etiquette, mat_c in (("R", mat_r), ("Rt", mat_rt)):
            candidats.append((f"ModelToView/{etiquette}", mat_c, (arr[9], arr[10]), scl_arr))
            candidats.append((f"ModelToView+Position/{etiquette}", mat_c,
                              (arr[9] + decal_pos[0], arr[10] + decal_pos[1]), scl_arr))
            if xf3 is not None:
                scl_xf = xf3[2] if xf3[2] else scl_arr
                candidats.append((f"GetXformPos/{etiquette}", mat_c, (xf3[0], xf3[1]), scl_xf))
    if not candidats and outline is not None:
        return False, ("projection non vérifiable : transform illisible "
                       f"(ModelToViewTransform -> {_decrit(mt_brut)}, ArrayData -> {_decrit(arr_brut)} ; "
                       f"GetXform -> {_decrit(xf_brut)})")
    if outline is None and (not candidats or viewpos is None):
        morceaux = [f"GetOutline -> {_decrit(outline_brut)}"]
        if outline_exc:
            morceaux.append(f"exception {outline_exc}")
        if not candidats:
            morceaux.append(f"transform illisible (ArrayData -> {_decrit(arr_brut)} ; GetXform -> {_decrit(xf_brut)})")
        if viewpos is None:
            morceaux.append(f"position illisible (Position -> {_decrit(pos_brute)})")
        return False, "projection non vérifiable : contour illisible (" + " ; ".join(morceaux) + ")"
    o_min = (outline[0] * 1000.0, outline[1] * 1000.0) if outline is not None else None
    o_max = (outline[2] * 1000.0, outline[3] * 1000.0) if outline is not None else None
    coins = [(x, y, z) for x in (bbox_min[0], bbox_max[0])
             for y in (bbox_min[1], bbox_max[1]) for z in (bbox_min[2], bbox_max[2])]

    def fabrique(mat, t, scl, swap):
        def proj(p_mm):
            m = (p_mm[0] / 1000.0, p_mm[1] / 1000.0, p_mm[2] / 1000.0)
            sx = scl * _dot(mat[0], m) + t[0]
            sy = scl * _dot(mat[1], m) + t[1]
            return (sy, sx) if swap else (sx, sy)
        return proj

    meilleure = None
    for etiquette, mat, t, scl in candidats:
        for swap in (False, True):
            proj = fabrique(mat, t, scl, swap)
            pts = [proj(c) for c in coins]
            xs = [p[0] * 1000.0 for p in pts]
            ys = [p[1] * 1000.0 for p in pts]
            if outline is not None:
                err = (abs(min(xs) - o_min[0]) + abs(max(xs) - o_max[0])
                       + abs(min(ys) - o_min[1]) + abs(max(ys) - o_max[1]))
            else:
                err = (abs((min(xs) + max(xs)) / 2.0 - viewpos[0] * 1000.0)
                       + abs((min(ys) + max(ys)) / 2.0 - viewpos[1] * 1000.0))
            vue.setdefault("proj_candidats", []).append(
                (etiquette + ("/swap" if swap else ""), mat, t, scl, swap))  # §237
            if meilleure is None or err < meilleure[0]:
                meilleure = (err, proj, mat, etiquette + ("/swap" if swap else ""), t, scl, swap)
    err, proj, mat, source_ok, _t_ok, _scl_ok, _swap_ok = meilleure
    if outline is not None:
        if err > 40.0:  # somme des 4 écarts de bornes : ~10 mm par borne
            return False, (f"projection non vérifiable : écart contour {err:.1f} mm > seuil "
                           f"(meilleure source {source_ok})")
        detail_ok = f"projection vérifiée, écart contour {err:.2f} mm (somme bornes, source {source_ok})"
    else:
        if err > 10.0:
            return False, (f"projection non vérifiable : écart centre {err:.1f} mm > seuil "
                           f"(contour illisible ; meilleure source {source_ok})")
        detail_ok = (f"projection vérifiée par centre (contour illisible), "
                     f"écart centre {err:.2f} mm (source {source_ok})")
    vue["proj"] = proj
    vue["mat"] = mat
    vue["proj_params"] = (mat, _t_ok, _scl_ok, _swap_ok)  # §236 : inverse feuille->modèle
    vdir = _unit(tuple(mat[2]))
    vue["dir"] = vdir
    vue["coupe"] = "coupe" in str(vue.get("nom") or "").lower()
    return True, detail_ok


def _proj_point(mat, t, scl, swap, p_mm):
    """§237 : projection modèle (mm) -> feuille (m), formule de
    fabrique ci-dessous — factorisée pour le re-choix (§237)."""
    m = (p_mm[0] / 1000.0, p_mm[1] / 1000.0, p_mm[2] / 1000.0)
    sx = scl * _dot(mat[0], m) + t[0]
    sy = scl * _dot(mat[1], m) + t[1]
    return (sy, sx) if swap else (sx, sy)


def _lignes_rotation(vue):
    """§238 : les 2 lignes de rotation modèle->repère brut d'un
    sommet de dessin (lignes de la matrice de projection, permutées
    si swap) — le repère brut est à l'échelle 1 : raw = R*m + t_raw
    (terrain §237 : stations converties = 0,2*réel-10 quand on
    inversait avec l'échelle feuille de la vue)."""
    params = vue.get("proj_params") if isinstance(vue, dict) else None
    if params is None:
        return None
    mat, _t, _scl, swap = params
    return [mat[1], mat[0]] if swap else [mat[0], mat[1]]


def _estime_t_raw(vue, lignes):
    """§238 : translation (m) du repère brut des sommets, par moindres
    carrés : pour chaque ligne récoltée, R*point_modèle + t_raw doit
    tomber sur le segment des extrémités brutes. None si indécidable."""
    rows = _lignes_rotation(vue)
    if rows is None:
        return None
    _a11 = _a12 = _a22 = _b1 = _b2 = 0.0
    _n = 0
    for L in lignes or []:
        if not L.get("_ends_feuille") or not L.get("ends") or not L.get("point"):
            continue
        pm = tuple(L["point"][k] / 1000.0 for k in range(3))
        rp = (_dot(rows[0], pm), _dot(rows[1], pm))
        e1 = (L["ends"][0][0] / 1000.0, L["ends"][0][1] / 1000.0)
        e2 = (L["ends"][1][0] / 1000.0, L["ends"][1][1] / 1000.0)
        dx, dy = e2[0] - e1[0], e2[1] - e1[1]
        norme = (dx * dx + dy * dy) ** 0.5
        if norme <= 0:
            continue
        nx, ny = -dy / norme, dx / norme
        b = nx * (e1[0] - rp[0]) + ny * (e1[1] - rp[1])
        _a11 += nx * nx; _a12 += nx * ny; _a22 += ny * ny
        _b1 += nx * b; _b2 += ny * b; _n += 1
    if _n < 2:
        return None
    det = _a11 * _a22 - _a12 * _a12
    if abs(det) < 1e-12:
        return None
    return ((_b1 * _a22 - _b2 * _a12) / det, (_a11 * _b2 - _a12 * _b1) / det)


def _modele_depuis_raw(vue, p_mm, t_raw):
    """§238 : point brut (mm, échelle 1) -> modèle (mm) via R et
    t_raw estimé ; composante normale perdue (vues de côté)."""
    rows = _lignes_rotation(vue)
    if rows is None or t_raw is None or p_mm is None:
        return p_mm
    u0 = p_mm[0] / 1000.0 - t_raw[0]
    u1 = p_mm[1] / 1000.0 - t_raw[1]
    return tuple((u0 * rows[0][k] + u1 * rows[1][k]) * 1000.0 for k in range(3))

def sheet_point_m(vue, p_mm):
    proj = vue.get("proj")
    if proj is None:
        return None
    return proj(tuple(float(x) for x in p_mm))


def _modele_depuis_feuille(vue, p_mm):
    """§236 : inverse de sheet_point_m — un point FEUILLE (mm,
    adressage dessin) vers le modèle (mm), composante le long de
    la normale de vue perdue (les vues sont de côté : stations et
    rayons dans le plan sont exacts). Sans paramètres : inchangé.
    Terrain §234 : les sommets de dessin (IVertex.GetPoint) rendent
    des coordonnées feuille (extrémités@109,93 pour la station
    -20) alors que les courbes (CircleParams/LineParams) rendent
    le modèle — d'où des stations à 0 candidat depuis §193."""
    params = vue.get("proj_params") if isinstance(vue, dict) else None
    if params is None or p_mm is None:
        return p_mm
    mat, t, scl, swap = params
    if not scl:
        return p_mm
    sx, sy = float(p_mm[0]) / 1000.0, float(p_mm[1]) / 1000.0
    if swap:
        sx, sy = sy, sx
    u0, u1 = (sx - t[0]) / scl, (sy - t[1]) / scl
    return tuple((u0 * mat[0][k] + u1 * mat[1][k]) * 1000.0 for k in range(3))


# ---------------------------------------------------------------------------
# Récolte des entités visibles des vues (coordonnées modèle)
# ---------------------------------------------------------------------------

def _vertex_point(v, vue=None):
    if v is None:
        return None
    v = _cast_typed(v, "IVertex") or v
    pts = _floats(_call(v, "GetPoint"), 3)
    if pts is None:
        pts = _floats(_val(v, "Point"), 3)
    if pts is None:
        return None
    pt = tuple(pts[k] * 1000.0 for k in range(3))
    # §236 : IVertex d'une vue de dessin -> coordonnées FEUILLE ;
    # convertir en modèle (les silhouettes, elles, passent par
    # _mathpoint_mm déjà en modèle — inchangées).
    return _modele_depuis_feuille(vue, pt) if vue is not None else pt


def _mathpoint_mm(pt):
    """IMathPoint (ArrayData ou X/Y/Z, en mètres) -> tuple mm, ou None."""
    if pt is None:
        return None
    pts = _floats(_val(pt, "ArrayData"), 3)
    if pts is None:
        xyz = [_nombre(_val(pt, k)) for k in ("X", "Y", "Z")]
        if any(v is None for v in xyz):
            return None
        pts = xyz
    return tuple(pts[k] * 1000.0 for k in range(3))


# Aide officielle 2024 (swViewEntityType_e) : Edge=1, Vertex=2,
# Face=3, SilhouetteEdge=4.
_TYPES_VUE = (("aretes", 1), ("sommets", 2), ("silhouettes", 4))


def _recolte_degradee(g):
    """Récolte sans courbes de silhouettes lisibles (terrain §196 :
    12/12 « sans courbe » + fautes serveur -2147417851 à la
    première récolte, vue pas encore repeinte — l'utilisateur
    débloquait au passage de souris) : à retenter après
    redraw plutôt que de coter sur une récolte vide."""
    brut = (g or {}).get("_brut") or {}
    n_silh = brut.get("silhouettes") or 0
    return bool(n_silh) and (g.get("_silh_sans") or 0) >= n_silh


def _harvest_ok(par_type):
    """Récolte exploitable (terrain §197 : crash SolidWorks pendant
    la 1re récolte). L'ancien critère exigeait arêtes+sommets+
    silhouettes : la vue principale n'a légitimement aucun sommet,
    on épuisait donc les 5 représentations, une 2e passe et le
    legacy — silhouettes répétées, appels les plus fragiles.
    Suffit : des arêtes, plus sommets OU silhouettes (§196 : la
    principale donne arêtes+silhouettes, la coupe arêtes+sommets)."""
    if not par_type:
        return False
    return bool(par_type.get("aretes")) and bool(
        par_type.get("sommets") or par_type.get("silhouettes"))


def harvest(vue, model=None, jalon=None):
    obj_brut = vue["obj"]
    obj = _cast_typed(obj_brut, "IView") or obj_brut
    diag = []

    def _avant(etape):
        # §198 : jalon AVANT l'appel risqué — si SolidWorks meurt
        # pendant l'appel, la dernière ligne du journal streamé
        # nomme l'étape fautive (les _diag ne sortent qu'en fin
        # de récolte et seraient perdus dans le crash, §197).
        if jalon is not None:
            try:
                jalon(etape)
            except Exception:
                pass

    obj_sel = obj
    if model is not None:
        nom_vue = str(vue.get("nom") or "")
        for etiquette, cible in (("doc", model), ("doc dynamique", _dynamique(model))):
            _avant(f"ActivateView via {etiquette}…")
            try:
                res_act = cible.ActivateView(nom_vue)
                diag.append(f"ActivateView via {etiquette} -> {res_act!r}"[:110])
                break
            except Exception as exc:
                diag.append(f"ActivateView via {etiquette} -> exception "
                            f"{type(exc).__name__}: {str(exc)[:80]}")
        # Patron officiel (exemples VBA/VB.NET 2024-2025 « Hide and Show
        # All Edges ») : sélectionner la vue (SelectByID2 DRAWINGVIEW),
        # la relire via GetSelectedObject6, puis le composant racine par
        # RootDrawingComponent.Component pour GetVisibleEntities2.
        ext_obj = _val(model, "Extension")
        ext = _cast_typed(ext_obj, "IModelDocExtension") or ext_obj or _dynamique(ext_obj)
        try:
            model.ClearSelection2(True)
        except Exception:
            pass
        if ext is not None:
            res_sel = None
            try:
                res_sel = ext.SelectByID2(nom_vue, "DRAWINGVIEW", 0.0, 0.0, 0.0, True, 0, None, 0)
                diag.append(f"SelectByID2 vue -> {res_sel!r}"[:110])
            except Exception as exc:
                diag.append(f"SelectByID2 vue -> exception {type(exc).__name__}: {str(exc)[:80]}")
            if res_sel:
                selmgr_obj = _val(model, "SelectionManager")
                selmgr = _cast_typed(selmgr_obj, "ISelectionMgr") or selmgr_obj
                sel_obj = None
                try:
                    if selmgr is not None:
                        sel_obj = selmgr.GetSelectedObject6(1, -1)
                except Exception as exc:
                    diag.append(f"GetSelectedObject6 -> exception {type(exc).__name__}: {str(exc)[:80]}")
                if sel_obj is not None:
                    obj_sel = _cast_typed(sel_obj, "IView") or sel_obj
                    diag.append(f"vue sélectionnée -> {_decrit(sel_obj)} nom={_call(obj_sel, 'GetName2')}")
        else:
            diag.append("SelectByID2 vue -> extension illisible")
        _avant("GraphicsRedraw2…")
        try:
            res_red = model.GraphicsRedraw2()
            diag.append(f"GraphicsRedraw2 -> {res_red!r}"[:110])
        except Exception as exc:
            diag.append(f"GraphicsRedraw2 -> exception {type(exc).__name__}: {str(exc)[:80]}")
        time.sleep(1.0)
        # §198 : « UpdateViewDisplayGeometry » (aide IView officielle :
        # met à jour la géométrie affichée de la vue) — c'est l'équivalent
        # API du clic/passage de souris qui « pose » la vue après
        # ouverture (terrain §§196-197), sans rebuild complet.
        _avant("UpdateViewDisplayGeometry…")
        _res_upd, _err_upd = None, "aucune cible"
        for _cible_upd in (obj_sel, obj, _dynamique(obj_brut)):
            if _cible_upd is None:
                continue
            _res_upd, _err_upd = _essai(_cible_upd, "UpdateViewDisplayGeometry")
            if _err_upd is None:
                break
        diag.append(f"UpdateViewDisplayGeometry -> {_res_upd!r}"
                    + (f" exception {_err_upd}" if _err_upd else ""))
    comp_racine = None
    comp_racine_brut = None
    for etiquette_vue, cible_vue in (("vue sélectionnée", obj_sel), ("vue d'origine", obj),
                                     ("vue dynamique", _dynamique(obj_brut))):
        if cible_vue is None:
            continue
        dc_brut = _val(cible_vue, "RootDrawingComponent")
        dc = _cast_typed(dc_brut, "IDrawingComponent") or dc_brut
        comp_brut = _val(dc, "Component")
        diag.append(f"RootDrawingComponent via {etiquette_vue} -> dc {_decrit(dc_brut)} composant {_decrit(comp_brut)}")
        if comp_brut is not None and comp_racine is None:
            comp_racine_brut = comp_brut
            comp_racine = _cast_typed(comp_brut, "IComponent2") or comp_brut
    for etiquette, cible in (("vue sélectionnée", obj_sel), ("vue dynamique", _dynamique(obj_brut))):
        try:
            nb_c = cible.GetVisibleComponentCount()
            diag.append(f"GetVisibleComponentCount via {etiquette} -> {nb_c!r}"[:110])
            if isinstance(nb_c, int):
                break
        except Exception as exc:
            diag.append(f"GetVisibleComponentCount via {etiquette} -> exception "
                        f"{type(exc).__name__}: {str(exc)[:80]}")
    if comp_racine is not None:
        for cle, typ in _TYPES_VUE:
            try:
                nb_e = obj_sel.GetVisibleEntityCount2(comp_racine, typ)
                diag.append(f"GetVisibleEntityCount2(racine, {cle}={typ}) -> {nb_e!r}"[:110])
            except Exception as exc:
                diag.append(f"GetVisibleEntityCount2(racine, {cle}={typ}) -> exception "
                            f"{type(exc).__name__}: {str(exc)[:80]}")
    comps = []
    for etiquette, cible in (("vue typée", obj_sel), ("vue d'origine", obj),
                             ("vue dynamique", _dynamique(obj_brut))):
        try:
            brut_v = cible.GetVisibleComponents()
            diag.append(f"GetVisibleComponents via {etiquette} -> {_decrit(brut_v)}")
            comps = _seq(brut_v)
            if comps:
                break
        except Exception as exc:
            diag.append(f"GetVisibleComponents via {etiquette} -> exception "
                        f"{type(exc).__name__}: {str(exc)[:80]}")
    comp = None
    if comps:
        comp = _cast_typed(comps[0], "IComponent2") or comps[0]
    if not comps and comp_racine is None:
        # §295 (terrain §294 pièce test 1 mécano-soudée : récoltes
        # vides, GetVisibleComponents=None partout, count=0 —
        # la vue référence pourtant le modèle) : diagnostic borné
        # des enveloppes + une tentative sur l'enveloppe dynamique
        # de l'objet typé. N'actif que si la résolution a échoué.
        diag.append("§295 vue sans composant résolu : "
                    f"obj={type(obj).__name__} brut={type(obj_brut).__name__} "
                    f"sel={type(obj_sel).__name__}"[:300])
        _dyn295 = _dynamique(obj)
        if _dyn295 is not None and _dyn295 is not obj:
            try:
                _brut295 = _dyn295.GetVisibleComponents()
                diag.append(f"GetVisibleComponents via vue dynamique(obj) "
                            f"-> {_decrit(_brut295)}")
                comps = _seq(_brut295)
                if comps:
                    comp = _cast_typed(comps[0], "IComponent2") or comps[0]
            except Exception as _exc295:
                diag.append(f"GetVisibleComponents via vue dynamique(obj) "
                            f"-> exception {type(_exc295).__name__}: "
                            f"{str(_exc295)[:80]}")

    def lire(cible, comp_arg, methode, etiquette):
        listes = {}
        for cle, typ in _TYPES_VUE:
            # §198 : _essai plutôt qu'un except Exception local — une
            # mort RPC ici lève _SwMort tout de suite au lieu d'être
            # avalée et de relancer la sonde sur un serveur mort.
            _avant(f"{methode}({etiquette}, {cle}={typ})…")
            brut_v, err_l = _essai(cible, methode, comp_arg, typ)
            if err_l is not None:
                lst = []
                diag.append(f"{methode}({etiquette}, {cle}={typ}) -> exception {err_l}"[:160])
            else:
                lst = _seq(brut_v)
                diag.append(f"{methode}({etiquette}, {cle}={typ}) -> {_decrit(brut_v)}")
            listes[cle] = lst
        return listes

    plans = [
        (obj_sel, comp_racine, "sélectionnée/racine"),
        (obj, comp_racine, "typée/racine"),
        (obj, comp, "typée/composants"),
        (_dynamique(obj_brut), comp_racine_brut, "dynamique/racinebrute"),
        (_dynamique(obj_brut), None, "dynamique/None"),
    ]
    par_type = {cle: [] for cle, _t in _TYPES_VUE}

    def fusionner(res_lire):
        for cle in par_type:
            if res_lire.get(cle) and not par_type[cle]:
                par_type[cle] = res_lire[cle]

    for cible, comp_arg, etiquette in plans:
        if cible is None:
            continue
        fusionner(lire(cible, comp_arg, "GetVisibleEntities2", etiquette))
        if _harvest_ok(par_type):
            break
    if not _harvest_ok(par_type):
        # Terrain §175 : récolte partielle (silhouettes seules) selon
        # l'état d'activation ; un redraw + une pause débloquent le HLR.
        if model is not None:
            _avant("GraphicsRedraw2 (2e passe)…")
            try:
                model.GraphicsRedraw2()
            except Exception:
                pass
        time.sleep(1.0)
        for cible, comp_arg, etiquette in plans[:3]:
            if cible is None:
                continue
            fusionner(lire(cible, comp_arg, "GetVisibleEntities2",
                           etiquette + " (2e passe)"))
            if _harvest_ok(par_type):
                break
    if not _harvest_ok(par_type):
        fusionner(lire(obj_sel, comp_racine, "GetVisibleEntities", "legacy"))
    _avant("décodage des entités…")
    brut = {cle: len(par_type.get(cle, [])) for cle, _t in _TYPES_VUE}
    cercles, lignes, sommets = [], [], []
    refs = []
    silh_sans = 0
    silh_muets = []

    def courbe_de(ent):
        c = _call(ent, "GetCurve")
        if c is None:
            c = _call(ent, "GetCurve2")
        if c is None:
            return None
        return _cast_typed(c, "ICurve") or c

    def ligne_de(ent, silh, ent_silh=None):
        cur = courbe_de(ent)
        if cur is None and ent_silh is not None:
            cur = courbe_de(ent_silh)
        if cur is not None and _val(cur, "IsLine"):
            prm = _floats(_val(cur, "LineParams"), 6)
            if prm is not None:
                point = tuple(prm[k] * 1000.0 for k in range(3))
                direc = _unit(tuple(prm[3 + k] for k in range(3)))
                ends = None
                p1 = _vertex_point(_call(ent, "GetStartVertex"))
                p2 = _vertex_point(_call(ent, "GetEndVertex"))
                _ef = p1 is not None and p2 is not None  # §237 : extrémités feuille brutes
                if p1 is None and ent_silh is not None:
                    p1 = _mathpoint_mm(_call(ent_silh, "GetStartPoint"))
                    p2 = _mathpoint_mm(_call(ent_silh, "GetEndPoint"))
                    _ef = False
                if p1 is not None and p2 is not None:
                    ends = (p1, p2)
                return {"ent": ent, "point": point, "dir": direc, "ends": ends, "silh": silh,
                        "_ends_feuille": _ef}
        if ent_silh is not None:
            # ISilhouetteEdge (aide officielle) : GetStartPoint/GetEndPoint
            # donnent les extrémités ; la génératrice d'un cylindre est
            # droite, donc la corde = la génératrice.
            p1 = _mathpoint_mm(_call(ent_silh, "GetStartPoint"))
            p2 = _mathpoint_mm(_call(ent_silh, "GetEndPoint"))
            if p1 is not None and p2 is not None:
                direc = _unit(tuple(p2[k] - p1[k] for k in range(3)))
                if direc is not None:
                    return {"ent": ent, "point": p1, "dir": direc,
                            "ends": (p1, p2), "silh": silh}
        return None

    for ent_brute in par_type.get("aretes", []):
        ent = _cast_typed(ent_brute, "IEdge") or ent_brute
        refs.append(ent)
        cur = courbe_de(ent)
        if cur is not None and _val(cur, "IsCircle"):
            prm = _floats(_val(cur, "CircleParams"), 7)
            if prm is not None:
                cercles.append({
                    "ent": ent,
                    "centre": tuple(prm[k] * 1000.0 for k in range(3)),
                    "axe": _unit(tuple(prm[3 + k] for k in range(3))),
                    "rayon": prm[6] * 1000.0,
                    "silh": False,
                })
                continue
        rec = ligne_de(ent, False)
        if rec:
            lignes.append(rec)
    for ent_brute in par_type.get("silhouettes", []):
        ent = _cast_typed(ent_brute, "IEdge") or ent_brute
        refs.append(ent)
        ent_silh = _cast_typed(ent_brute, "ISilhouetteEdge") or ent_brute
        # L'enregistrement de sélection garde l'objet brut retourné par
        # GetVisibleEntities2 : le cast IEdge perd Select2/Select4 des
        # silhouettes à la sélection (terrain §176-§178).
        rec = ligne_de(ent_brute, True, ent_silh)
        if rec:
            lignes.append(rec)
            continue
        pt = _vertex_point(ent)
        if pt is not None:
            lignes.append({"ent": ent, "point": pt, "dir": None, "ends": None, "silh": True,
                           "_pt_feuille": True})  # §237 : point feuille brut
        else:
            silh_sans += 1
            # §203 : entité brute conservée — les lignes cosmétiques
            # sont probablement parmi ces silhouettes non décodées
            # (terrain §202 : 6/12 en principale, rayons absents) ;
            # la voie « muettes » les dimensionnera à l'aveugle
            # contrôlé (valeur relue exigée).
            silh_muets.append(ent_brute)
    for ent_brute in par_type.get("sommets", []):
        ent = _cast_typed(ent_brute, "IVertex") or ent_brute
        refs.append(ent)
        pt = _vertex_point(ent)
        if pt is not None:
            sommets.append({"ent": ent, "point": pt})
    # §238 : translation du repère brut estimée sur les lignes
    # récoltées, puis conversion des seuls points bruts (§236/237).
    _t_raw = _estime_t_raw(vue, lignes)
    if _t_raw is not None:
        diag.append(f"repère brut (§238) : t_raw=({_t_raw[0] * 1000:.2f},{_t_raw[1] * 1000:.2f}) mm")

    def _conv_brut(p):
        if _t_raw is not None:
            return _modele_depuis_raw(vue, p, _t_raw)
        return _modele_depuis_feuille(vue, p)  # repli §236

    for L in lignes:
        if L.get("_ends_feuille") and L.get("ends"):
            L["ends"] = (_conv_brut(L["ends"][0]), _conv_brut(L["ends"][1]))
        L.pop("_ends_feuille", None)
        if L.get("_pt_feuille") and L.get("point") is not None:
            L["point"] = _conv_brut(L["point"])
        L.pop("_pt_feuille", None)
    for S in sommets:
        if S.get("point") is not None:
            S["point"] = _conv_brut(S["point"])
    return {"cercles": cercles, "lignes": lignes, "sommets": sommets,
            "_brut": brut, "_silh_sans": silh_sans, "_refs": refs, "_diag": diag,
            "_silh_muets": silh_muets}


# ---------------------------------------------------------------------------
# Sélection d'entité, création, texte, suppression vérifiée
# ---------------------------------------------------------------------------

TOL_LEC = 0.05
TOL_ENT = 0.06


class PoseStop(Exception):
    pass


class PoseAbort(Exception):
    """Cote fausse NON supprimable : arrêt global du run, le plan
    n'est pas enregistré par ce run (une fausse cote ne doit jamais
    être sauvegardée en silence)."""


def _callout_null():
    try:
        import pythoncom

        return pythoncom.VARIANT(pythoncom.VT_DISPATCH, None)
    except Exception:
        return None


def _clear_sel(model):
    _call(model, "ClearSelection2", True)


def _seldata_vue(smgr, vobj, model=None):
    """ISelectData réel (terrain §216 : le wrapper typé du
    SelectionManager n'expose pas CreateSelectData — membre
    introuvable — le seldata était None partout). Repli
    enveloppe dynamique ; View posée si vobj fourni."""
    if smgr is None:
        return None
    sd = _call(smgr, "CreateSelectData")
    if sd is None:
        sd = _essai(_dynamique(smgr), "CreateSelectData")[0]
    if sd is None and model is not None:
        # §220 Terrain §219 : absent des deux enveloppes du
        # SelectionManager obtenu par _val — tenter celui du
        # modèle en enveloppe dynamique (sonde sdDM au diag).
        sd = _essai(_call(_dynamique(model), "SelectionManager"),
                    "CreateSelectData")[0]
    if sd is not None and vobj is not None:
        try:
            sd.View = vobj
        except Exception:
            pass
    return sd


def _activate_view(model, nom):
    """ActivateView sur le document, enveloppes typée puis dynamique.
    Le wrapper typé IModelDoc2 (TLB 2023) ne l'expose pas (terrain
    §171) : la vue restait inactive et les silhouettes irrécusables."""
    for cand in (model, _dynamique(model)):
        r = _call(cand, "ActivateView", nom)
        if bool(r):
            return True
    return False


def _select_ent(vue, ent, append, model=None):
    if bool(_call(vue["obj"], "SelectEntity", ent, bool(append))):
        return True
    # Patron officiel (exemples « Get Visible Components and Entities ») :
    # SelectData.View = la vue, puis Select4 — indispensable pour les
    # silhouettes, refusées par SelectEntity/`Select2(append, 0)` (§175).
    seldata = _call(_val(model, "SelectionManager"), "CreateSelectData")
    if seldata is not None:
        try:
            seldata.View = vue.get("obj")
        except Exception:
            pass
    if bool(_call(ent, "Select4", bool(append), seldata)):
        return True
    if seldata is not None and bool(_call(ent, "Select4", bool(append), None)):
        return True
    if bool(_call(ent, "Select2", bool(append), seldata)):
        return True
    if bool(_call(ent, "Select2", bool(append), 0)):
        return True
    if bool(_call(ent, "Select4", bool(append), None)):
        return True
    ent_s = _cast_typed(ent, "ISilhouetteEdge")
    if ent_s is not None and bool(_call(ent_s, "Select2", bool(append), seldata)):
        return True
    # Rejeu en liaison dynamique : les wrappers castés IEdge perdent
    # Select2/Select4 des silhouettes (terrain §176, refus en vue
    # principale) ; l'objet COM brut les expose par nom.
    dyn = _dynamique(ent)
    if dyn is not None and dyn is not ent:
        if bool(_call(dyn, "Select4", bool(append), seldata)):
            return True
        if bool(_call(dyn, "Select2", bool(append), seldata)):
            return True
        if bool(_call(_dynamique(vue.get("obj")), "SelectEntity", dyn, bool(append))):
            return True
    return False


def _flex_dim(res):
    """Retour typé pywin32 en tuple (objet + sorties byref) -> la cote.

    Terrain §181 : AddSpecificDimension via l'Extension typée rend
    tuple[2] ; la cote est l'élément qui expose GetDimension2.
    Terrain §185 : quand la création est refusée, le tuple vaut
    (code_erreur, None) — aucun élément n'expose la cote et le
    repli « premier élément » prenait l'entier pour une cote
    insupprimable (PoseAbort à tort, alors que le re-scan de la
    vue montrait qu'aucune cote n'avait été créée). Seul un
    élément exposant la cote (GetDimension2, nom de sélection ou
    annotation) est retenu ; sinon None = création refusée."""
    if isinstance(res, (list, tuple)):
        for el in res:
            if el is None or isinstance(el, (int, float, bool, str)):
                continue
            if _call(el, "GetDimension2", 0) is not None:
                return el
        for el in res:
            if el is None or isinstance(el, (int, float, bool, str)):
                continue
            if _texte(_call(el, "GetNameForSelection")) or \
                    _call(el, "GetAnnotation") is not None:
                return el
        return None
    if isinstance(res, (int, float, bool, str)):
        return None
    return res


def _dim_value(res):
    if res is None:
        return None
    d = _call(res, "GetDimension2", 0)
    v = _nombre(_val(d, "SystemValue"))
    return v * 1000.0 if v is not None else None


def _dim_text(res, i):
    if res is None:
        return ""
    t = _call(res, "GetText", i)
    return str(t) if isinstance(t, str) else ""


def _set_dim_text(res, i, txt):
    if res is not None:
        _call(res, "SetText", i, txt)


def _dim_name(res):
    if res is None:
        return None
    for cand in (res, _cast_typed(res, "IDisplayDimension"), _dynamique(res)):
        n = _texte(_call(cand, "GetNameForSelection"))
        if n:
            return n
    return None


def _dim_sources(vue):
    """(noms, total) des cotes de la vue, par enveloppe (dynamique,
    typée, cast IView). Terrain §175 : l'enveloppe typée rendait un
    re-scan vide alors que 9 cotes étaient posées dans la vue."""
    sources = []
    vus = []
    for cand in (_dynamique(vue.get("obj")), vue.get("obj"),
                 _cast_typed(vue.get("obj"), "IView")):
        if cand is None or any(cand is v for v in vus):
            continue
        vus.append(cand)
        dims = _seq(_call(cand, "GetDisplayDimensions"))
        noms = [n for n in (_dim_name(d) for d in dims) if n]
        sources.append((noms, len(dims)))
    return sources or [([], 0)]


def _view_dim_names(vue):
    best = []
    for noms, _total in _dim_sources(vue):
        if len(noms) > len(best):
            best = noms
    return best


POSE_TOUT = False  # §222 : mode expérimental « tout poser »

# §311 (audit terrain §309 : voies d'extraction utilisées mais dont
# le produit n'est JAMAIS gardé — mises en sommeil réversibles, le
# code reste, un drapeau le réveille ; chaque sommeil est journalisé
# « §311 ... en sommeil » une fois par pièce) :
#   "show_named_view2"    : pré-affichage §302B de la vue dans le
#     modèle — 0 succès sur 720 essais au terrain §309, et la
#     création de la vue temporaire aboutit sans lui dans 120/120
#     cas -> sommeil ADAPTATIF par pièce (tenté sur la 1re
#     orientation ; échec complet -> plus de tentatives ensuite).
#   "rotation_vues302B"   : correspondance des vues standards par
#     matrice de rotation (§308) — rotations nommées lues toutes
#     nulles via CDispatch sur install FR (diag §309), le repli
#     littéral localisé pose 120/120 -> sommeil par SONDE : la 1re
#     rotation nommée muette (None/zéros) saute le balayage complet.
#   Volontairement ACTIFS (produits gardés au terrain, ou verdict
#   en attente) : vues temporaires §268E (89 attach=True au terrain
#   §309, cotes retrouvées en « import gardé ») ; capture attaches
#   §302 et ses essais (0 pose §305->§309, mais picking bord §310
#   en attente de rejeu terrain) ; listage des bulles §303
#   (nettoyage pré-cotation §300 des copies).
#   Déjà inertes de fait (rien à endormir) : exploration EXP §226
#   (exploration_auto gardée par POSE_TOUT=False, 0 ligne au
#   journal §309).
SOMMEIL_EXTRACTIONS = {
    "show_named_view2": True,    # §302B : adaptatif par pièce (§311)
    "rotation_vues302B": True,   # §308  : sonde rotation muette (§311)
}
_EXP_GARDEES = []  # §222 : cotes gardées en EXP (flush journal en fin de run)


def delete_dim(model, vue, res):
    # §222 EXP : aucune cote créée n'est supprimée — l'utilisateur
    # trie à la main, la postanalyse liste les survivantes.
    if POSE_TOUT:
        _nom_exp = _texte(_call(res, "GetNameForSelection")) or "?"
        _EXP_GARDEES.append(
            f"[dimxpert maison] EXP-POSE-TOUT (§222) : cote « {_nom_exp} » "
            f"valeur={_dim_value(res)!r} gardée (non supprimée, tri manuel)")
        return (True, "EXP-POSE-TOUT gardée (non supprimée, §222)")
    """Supprime et REVÉRIFIE par re-scan des cotes de la vue.

    Voies officielles (aide 2012-2024, forum SOLIDWORKS) :
    IAnnotation::Select3(Append, SelectData) — Select2 est obsolète ;
    sélection par nom via SelectByID2(..., "DIMENSION", ...) ;
    suppression par IModelDocExtension::DeleteSelection2(0).
    Le retour de DeleteSelection2 est non probant à lui seul :
    seul le re-scan des noms de cotes de la vue fait foi.
    Retourne (ok, détail des voies tentées)."""
    if isinstance(res, (int, float, bool, str)):
        return (False, f"res scalaire {res!r} : aucune cote à supprimer "
                       f"(création refusée, pas une fausse cote)")
    diag = []
    nom = _dim_name(res)
    ext = _val(model, "Extension")
    sm = _val(model, "SelectionManager")
    avant = _dim_sources(vue)
    _activate_view(model, vue.get("nom"))
    _clear_sel(model)
    seldata = _call(sm, "CreateSelectData")
    if seldata is not None:
        try:
            seldata.View = vue.get("obj")
        except Exception:
            pass
    ann = None
    for cand in (res, _cast_typed(res, "IDisplayDimension"), _dynamique(res)):
        ann = _call(cand, "GetAnnotation")
        if ann is not None:
            break
    if ann is None and res is not None:
        ann = _cast_typed(res, "IAnnotation")
    # La cote DisplayDimension EST une annotation côté COM : à défaut
    # d'objet annotation séparé, Select3 se tente aussi sur la cote.
    cibles_ann = []
    for cand in (ann, _cast_typed(ann, "IAnnotation") if ann is not None else None,
                 _cast_typed(res, "IAnnotation") if res is not None else None, res):
        if cand is not None and all(cand is not c for c in cibles_ann):
            cibles_ann.append(cand)
    # Select3 sans SelectData d'abord (exemple officiel forum :
    # l'annotation se sélectionne directement) ; le SelectData typé
    # passé à une annotation dynamique faisait échouer l'appel
    # (None terrain §180). SelectByID2 : callout None d'abord
    # (patron éprouvé terrain à la récolte §173-§174).
    choisi = False
    for cible in cibles_ann:
        for data_label, data in (("None", None), ("data", seldata)):
            r = _call(cible, "Select3", False, data)
            diag.append(f"Select3({data_label}) sur {_decrit(cible)} -> {r!r}")
            if bool(r):
                choisi = True
                break
        if choisi:
            break
    ext_sel = None
    if not choisi and nom and ext is not None:
        # §187 Terrain : le retour None masquait les exceptions de
        # marshaling (« via extension(None) -> None » là où le run
        # §182 donnait True) — _essai distingue exception et False,
        # et l'Extension du document dynamique est aussi tentée.
        # §204 : la forme typée en tête (terrain §203 : toutes les
        # formes dynamiques en type mismatch arg callout -> fausse
        # cote insupprimable, arrêt global).
        ext_dyn_doc = _val(_dynamique(model), "Extension")
        _cands_ext = []
        for _lab, _c in (("extension typée", _ext_typee(ext)), ("extension", ext),
                         ("extension dynamique", _dynamique(ext)),
                         ("extension doc dynamique", ext_dyn_doc),
                         ("extension doc typée", _ext_typee(ext_dyn_doc))):
            if _c is not None and all(_c is not _cc for _l2, _cc in _cands_ext):
                _cands_ext.append((_lab, _c))
        for ext_label, ext_c in _cands_ext:
            if choisi:
                break
            for co_label, co in (("None", None), ("callout", _callout_null())):
                r, err = _essai(ext_c, "SelectByID2", nom, "DIMENSION", 0.0, 0.0, 0.0,
                                False, 0, co, 0)
                diag.append(f"SelectByID2 DIMENSION {nom!r} via {ext_label}({co_label}) -> {r!r}"
                            + (f" exc={err}" if err else ""))
                if bool(r):
                    choisi = True
                    ext_sel = ext_c
                    break
    if not choisi and ann is not None:
        r = _call(ann, "Select2", False, seldata)
        diag.append(f"annotation Select2(data) -> {r!r}")
        choisi = bool(r)
    if not choisi and ann is not None:
        r = _call(ann, "Select2", seldata, 0)
        diag.append(f"annotation Select2(data,0) -> {r!r}")
        choisi = bool(r)
    if not choisi and res is not None:
        r = _call(res, "Select3", False, seldata)
        diag.append(f"cote Select3(data) -> {r!r}")
        choisi = bool(r)
    if choisi and (ext_sel or ext) is not None:
        r = _call(ext_sel or _ext_typee(ext), "DeleteSelection2", 0)
        diag.append(f"DeleteSelection2(0) -> {r!r}")
    _clear_sel(model)
    apres = _dim_sources(vue)
    if nom:
        ok = (any(nom in a_n and nom not in b_n
                  for (a_n, _ta), (b_n, _tb) in zip(avant, apres))
              or (any(nom in a_n for a_n, _ta in avant)
                  and all(nom not in b_n for b_n, _tb in apres)))
    else:
        ok = any(tb < ta for (_na, ta), (_nb, tb) in zip(avant, apres))
    diag.append(f"re-scan sources avant={[(len(a), t) for a, t in avant]} "
                f"après={[(len(b), t) for b, t in apres]} ; nom {nom!r}")
    entete = f"res={_decrit(res)} ann={_decrit(ann)} nom={nom!r}"
    return (bool(ok), entete + " ; " + "; ".join(diag))

def _linear_fn(model, vue, reps):
    p0 = sheet_point_m(vue, reps[0]) if reps else None
    p1 = sheet_point_m(vue, reps[1]) if reps and len(reps) > 1 else None
    if p0 is not None and p1 is not None:
        dx, dy = abs(p1[0] - p0[0]), abs(p1[1] - p0[1])
        return "AddVerticalDimension2" if dy >= dx else "AddHorizontalDimension2"
    return "AddVerticalDimension2"


def _creation_variantes(model, vue, pt, mode, reps, n_ents):
    """§225 (demande utilisateur : TOUTES les possibilités d'appel
    de cote) — inventaire aide officielle 2023 :
    IModelDoc2.Add{Horizontal,Vertical,Diameter,Radial,}Dimension2 ;
    IModelDocExtension.AddDimension(x,y,z,direction)
    (swSmartDimensionDirection : Right=0, Up=1, Left=2, Down=3) et
    AddSpecificDimension(x,y,z,type,err) — swDimensionType :
    Ordinate=1, Angular=3, Radial=5, Diameter=6, Chamfer=10
    (ancre terrain), HorLinear=11, VertLinear=12,
    RadialLinear=14, DiametricLinear=15 (ordre de déclaration).
    Ordre : voie prouvée du mode d'abord. Hors EXP : arrêt au 1er
    succès. EXP libre : CHAQUE variante qui crée est exécutée et
    gardée (tri manuel ensuite), y compris les voies EXP-only
    (AddSymmetricDimension, Specific Ordinate)."""
    x, y = pt[0], pt[1]
    ext = _val(model, "Extension")

    def _spec(_t, _dyn=False):
        _env = _dynamique(ext) if _dyn else _ext_typee(ext)
        return _flex_dim(_call(_env, "AddSpecificDimension", x, y, 0.0,
                               _t, _byref_int()))

    def _fn(_nom):
        return lambda: _flex_dim(_call(model, _nom, x, y, 0.0))

    def _ext_add(_d):
        return lambda: _flex_dim(_call(ext, "AddDimension", x, y, 0.0, _d))

    def _spec_th(_t):
        return lambda: _spec(_t)

    def _spec_dyn_th(_t):
        return lambda: _spec(_t, True)

    _lin = _linear_fn(model, vue, reps)
    _vert = _lin == "AddVerticalDimension2"
    _spec_lin = 12 if _vert else 11
    _dir_lin = 1 if _vert else 0
    _seq = []  # (label, thunk, exp_only)
    if mode == "diametre" and n_ents == 1:
        _seq += [("AddDiameterDimension2", _fn("AddDiameterDimension2"), False),
                 ("AddSpecificDimension(6)", _spec_th(6), False),
                 ("AddSpecificDimension(6,dyn)", _spec_dyn_th(6), False),
                 ("AddDimensionExt(0)", _ext_add(0), False),
                 ("AddSpecificDimension(15)", _spec_th(15), False)]
    elif mode == "rayon":
        _seq += [("AddRadialDimension2", _fn("AddRadialDimension2"), False),
                 ("AddSpecificDimension(5)", _spec_th(5), False),
                 ("AddDimensionExt(0)", _ext_add(0), False),
                 ("AddSpecificDimension(14)", _spec_th(14), False)]
    else:
        _seq += [(_lin, _fn(_lin), False),
                 (f"AddSpecificDimension({_spec_lin})", _spec_th(_spec_lin), False),
                 (f"AddDimensionExt({_dir_lin})", _ext_add(_dir_lin), False)]
    _seq.append(("AddDimension2", _fn("AddDimension2"), False))
    if POSE_TOUT:  # §225 EXP : le reste de la surface API
        _seq += [("AddSymmetricDimensionExt",
                  lambda: _flex_dim(_call(ext, "AddSymmetricDimension",
                                          x, y, 0.0)), True),
                 ("AddSpecificDimension(1=Ordinate)", _spec_th(1), True)]
    _out = []
    for _lbl, _th, _exp_only in _seq:
        if _exp_only and not POSE_TOUT:
            continue
        _r = _th()
        if _r is not None:
            _out.append((_lbl, _r))
            if not POSE_TOUT:
                break
    return _out


def _essais_creation(model, x, y, fn_c, fn_c2=None):
    """§225 : chaîne de création segment/CThread (1er succès) —
    fn_c, fn_c2, Specific Hor/VertLinear, AddDimensionExt,
    AddDimension2. Rend (res, label)."""
    res = _flex_dim(_call(model, fn_c, x, y, 0.0))
    if res is not None:
        return res, fn_c
    if fn_c2:
        res = _flex_dim(_call(model, fn_c2, x, y, 0.0))
        if res is not None:
            return res, fn_c2
    _vert = fn_c == "AddVerticalDimension2"
    _t = 12 if _vert else 11
    _d = 1 if _vert else 0
    ext = _val(model, "Extension")
    res = _flex_dim(_call(_ext_typee(ext), "AddSpecificDimension",
                          x, y, 0.0, _t, _byref_int()))
    if res is not None:
        return res, f"AddSpecificDimension({_t})"
    res = _flex_dim(_call(ext, "AddDimension", x, y, 0.0, _d))
    if res is not None:
        return res, f"AddDimensionExt({_d})"
    res = _flex_dim(_call(model, "AddDimension2", x, y, 0.0))
    return res, "AddDimension2"


def create_dim(model, vue, ents, reps, mode):
    """Sélectionne les entités dans la vue puis crée la cote du type
    (§225 : toutes les variantes de création, cf. _creation_variantes)."""
    _activate_view(model, vue.get("nom"))
    _clear_sel(model)
    for i, ent in enumerate(ents):
        if not _select_ent(vue, ent, i > 0, model):
            return (False, "sélection d'entité refusée dans la vue", None, None)
    pt = sheet_point_m(vue, reps[0]) if reps else None
    if pt is None:
        return (False, "projection absente pour le point de pose", None, None)
    _vars = _creation_variantes(model, vue, pt, mode, reps, len(ents))
    if not _vars:
        return (False, "toutes les variantes de création ont rendu None (§225)",
                None, None)
    _fn = "+".join(_l for _l, _r in _vars) if POSE_TOUT else _vars[0][0]
    return (True, _fn, _dim_value(_vars[0][1]), _vars[0][1])


def set_literal_verified(res, txt):
    """Texte littéral direct, relu ; retry forcé seulement si muet.
    Cibles tentées : la cote elle-même, son Dimension2, l'annotation
    spécifique — terrain §175 le SetText sur la cote seule restait muet."""
    cibles = [res]
    dim = _call(res, "GetDimension2", 0)
    if dim is not None:
        cibles.append(dim)
    ann = _call(res, "GetAnnotation")
    sa = _call(ann, "GetSpecificAnnotation") if ann is not None else None
    if sa is not None:
        cibles.append(sa)
    # Aide officielle IDisplayDimension.SetText : l'index 0
    # (swDimensionTextAll) place le texte dans le préfixe et est
    # réservé à l'écriture ; la relecture se fait donc à l'index 1
    # (préfixe) — GetText(0) rend toujours "" (terrain §180).
    def _relu():
        return _dim_text(res, 0).strip() or _dim_text(res, 1).strip()

    for cible in cibles:
        _set_dim_text(cible, 0, txt)
        if _relu() == txt:
            return True, "littéral direct vérifié"
    for cible in cibles:
        try:
            setattr(cible, "DisplayAsLinear", False)
        except Exception:
            pass
    for cible in cibles:
        _set_dim_text(cible, 0, txt)
        if _relu() == txt:
            return True, "littéral forcé et relu"
    return False, (f"littéral NON vérifié (texte={_dim_text(res, 0)!r}, "
                   f"préfixe={_dim_text(res, 1)!r})")


def apply_text(res, spec, cand):
    kind = str(spec.get("kind") or "")
    tag = cand.get("tag") or ""
    if kind == "thread":
        des = str(spec.get("designation") or "").strip()
        if not des:
            return (False, "désignation absente")
        # §245 (postanalyse de référence utilisateur — « c'est ça
        # qui fonctionne ») : désignation au nominal = valeur NUE
        # pilotée <DIM> seule, préfixe/suffixe vides (RD9 M6 :
        # 6.0 relue, slots vides) ; hors nominal (foret Ø3,3) =
        # désignation complète en préfixe (« M4x0.7 », RD2 coupe).
        # Fini les préfixe « M »/suffixe « x<pas> » forcés (§§221-
        # 243) qui produisaient « M<MOD-DIAM><DIM>x1.0 ».
        _m_des = re.match(r"^([A-Z]+)([0-9]+(?:[.,][0-9]+)?)"
                          r"(?:x([0-9]+(?:[.,][0-9]+)?))?$", des)
        _nom_des = _nombre(spec.get("nominal_mm"))
        _val_des = _dim_value(res)
        _dim_ok = (_m_des and _nom_des and _val_des is not None
                   and abs(_val_des - _nom_des) <= TOL_LEC + 1e-9)
        if _m_des and (_dim_ok or POSE_TOUT):
            # §224 EXP libre : on tente le <DIM> même valeur != nominal
            # (repli foret) — aucun littéral imposé, l'utilisateur trie.
            # §243 (terrain §242 : « pas bon pour le M6, regarde
            # tout est la » — bloc EXP : la cote M6 naît en
            # AddHorizontalDimension2 sur le cercle Ø6, donc en
            # type DIAMÈTRE, d'où le <MOD-DIAM> forcé) : le levier
            # documenté pour afficher une cote diamètre en
            # linéaire est DisplayAsLinear=True (IDisplayDimension)
            # — Diametric=False (§242) bascule diamètre/rayon, pas
            # diamètre/linéaire. Posé AVANT les textes pour que le
            # préfixe stocké soit propre dès l'écriture.
            for _cible243 in (res, _cast_typed(res, "IDisplayDimension"),
                              _call(res, "GetDimension2", 0),
                              _call(res, "GetAnnotation")):
                if _cible243 is not None:
                    try:
                        setattr(_cible243, "DisplayAsLinear", True)
                    except Exception:
                        pass
            if _dim_ok:
                _set_dim_text(res, 1, "")
                _set_dim_text(res, 2, "")
            else:  # POSE_TOUT hors nominal (§224 EXP libre)
                _set_dim_text(res, 1, des)
                _set_dim_text(res, 2, "")
            # §242 (terrain §241, retour utilisateur : « toi tu le
            # force M<MOD-DIAM><DIM>x1.0 au lieu de <DIM> » — déjà
            # visible en postanalyse §225 : préfixe « M<MOD-DIAM> »)
            # : une désignation M6x1.0 pilotée ne contient AUCUN
            # symbole Ø. On force l'affichage linéaire
            # (Diametric=False sur cote, Dimension2, annotation),
            # on purge tout <MOD-DIAM>/Ø du préfixe, on REVÉRIFIE
            # préfixe+texte — MOD-DIAM restant = refus (cote
            # supprimée, candidat suivant), jamais accepté en force.
            # §243 : DisplayAsLinear=True posé ci-dessus avant les
            # textes ; purge + revérification §242 inchangées.
            _t1_242 = _dim_text(res, 1)
            if "<MOD-DIAM>" in _t1_242 or "Ø" in _t1_242:
                _set_dim_text(res, 1, _t1_242.replace("<MOD-DIAM>", "")
                              .replace("Ø", ""))
                _t1_242 = _dim_text(res, 1)
            _t0_242 = _dim_text(res, 0)
            _mont242 = ("MOD-DIAM" in _t1_242 or "MOD-DIAM" in _t0_242)
            if _dim_ok:
                if _t1_242.strip() == "" and not _mont242:
                    return (True, "valeur nue pilotée <DIM> seule, sans MOD-DIAM (§242) (§245 référence RD9 : slots vides)")
            elif _t1_242.strip() == des and not _mont242:
                return (True, "EXP libre (§224/§245 référence M4) : désignation "
                              "en préfixe piloté autour de la valeur relue "
                              f"{_val_des!r} != nominal {_nom_des!r}")
            if POSE_TOUT:
                return (True, "EXP libre (§224) : préfixe <DIM> non relu, "
                              "cote numérique gardée sans texte")
            return (False, "préfixe <DIM> non relu ou MOD-DIAM parasite (§242)")
        if POSE_TOUT:
            return (True, "EXP libre (§224) : désignation non décomposable, "
                          "aucun texte écrit, cote numérique gardée")
        # §245 (référence M4 : préfixe « M4x0.7 », valeur foret
        # pilotée relue) — fini le littéral figé en override (§218).
        _set_dim_text(res, 1, des)
        _set_dim_text(res, 2, "")
        ok = _dim_text(res, 1) == des
        return (ok, "désignation en préfixe piloté, valeur foret pilotée "
                    "(§245 référence M4)" if ok
                else "préfixe désignation non relu (§245)")
    if tag == "chanfrein-emb":
        leg = spec.get("leg_mm") or spec.get("axial_mm")
        ang = spec.get("angle_deg")
        if POSE_TOUT:  # §224 EXP libre : pas de littéral imposé
            t1 = _dim_text(res, 1)
            if "Ø" in t1 or "<MOD-DIAM>" in t1:
                _set_dim_text(res, 1, "")
            return (True, "EXP libre (§224) : chanfrein sans texte écrit, "
                          "valeur pilotée seule gardée")
        if isinstance(leg, (int, float)) and isinstance(ang, (int, float)):
            ok, det = set_literal_verified(res, f"{_fmt(leg)} × {_fmt(ang)}°")
            return (ok, f"littéral jambe×angle intégralement FIGÉ ({det})" if ok else det)
        return (False, "jambe/angle absents pour le littéral")
    if cand.get("mode") == "diametre" or (tag in ("cercle", "profil", "paire", "silh1") and kind != "chamfer"):
        t1 = _dim_text(res, 1)
        if "Ø" in t1 or "<MOD-DIAM>" in t1:
            return (True, "Ø présent")
        # §245 (référence RD4/RD6 : préfixe « <MOD-DIAM> », token)
        _set_dim_text(res, 1, "<MOD-DIAM>")
        ok = "Ø" in _dim_text(res, 1) or "<MOD-DIAM>" in _dim_text(res, 1)
        _det_dia = "Ø forcé et relu (§245 token <MOD-DIAM>)" if ok else "Ø NON obtenu"
        if POSE_TOUT:  # §225 EXP : bascule d'affichage diamètre/rayon
            try:
                setattr(res, "Diametric", True)
                _det_dia += " ; Diametric=True tenté EXP (§225)"
            except Exception:
                _det_dia += " ; Diametric non posé (prop. absente)"
        return (ok, _det_dia)
    if tag == "chanfrein-jambe" or kind == "chamfer":
        t1 = _dim_text(res, 1)
        if "Ø" in t1 or "<MOD-DIAM>" in t1:
            _set_dim_text(res, 1, "")
        if POSE_TOUT:  # §224 EXP libre : jambe pilotée, angle non écrit
            return (True, "EXP libre (§224) : jambe pilotée, angle non "
                          "écrit (aucun texte figé imposé)")
        ang = spec.get("angle_deg")
        if isinstance(ang, (int, float)):
            t2 = _dim_text(res, 2)
            if "°" not in t2:
                _set_dim_text(res, 2, t2 + f" × {_fmt(ang)}°")
        ok = ("°" in _dim_text(res, 2) or "×" in _dim_text(res, 2)) and "Ø" not in _dim_text(res, 1)
        return (ok, "jambe sans Ø, angle lu mais suffixe FIGÉ (§218)"
                if ok else "angle/Ø parasite NON conforme")
    if cand.get("mode") == "rayon":
        t1 = _dim_text(res, 1)
        # §245 (référence RD11 : préfixe « R » toujours écrit)
        if "Ø" in t1 or t1.strip() != "R":
            _set_dim_text(res, 1, "R")
        ok = "Ø" not in _dim_text(res, 1) and "R" in _dim_text(res, 1)
        return (ok, "R sans Ø (§245)" if ok else "Ø parasite non retiré")
    t1 = _dim_text(res, 1)
    if "Ø" in t1 or "<MOD-DIAM>" in t1:
        _set_dim_text(res, 1, "")
    ok = "Ø" not in _dim_text(res, 1) and "<MOD-DIAM>" not in _dim_text(res, 1)
    return (ok, "numéro nu" if ok else "Ø parasite non retiré")


# ---------------------------------------------------------------------------
# Candidats entités par type de fonction (géométrie modèle uniquement)
# ---------------------------------------------------------------------------

def _axis_of(spec, face):
    if face is not None:
        _ax = face.get("axis") or face.get("normal") or []  # §228 : plans
        if len(_ax) == 3:
            a = _unit(tuple(float(x) for x in _ax))
            if a is not None:
                return a
    idx = {"X": 0, "Y": 1, "Z": 2}.get(str(spec.get("axis") or "X").upper(), 0)
    v = [0.0, 0.0, 0.0]
    v[idx] = 1.0
    return tuple(v)


def _axe_signe_schema(axe):
    """§200 : les stations du schéma sont calculées par build_schema
    avec un axe normalisé (composante dominante positive), mais
    l'axe brut d'une face peut être orienté à l'opposé (terrain
    §199 : face Ø6 en -X -> paires cherchées en négatif, cercles
    récoltés en positif, _ents_station muet et points de picking
    calculés à l'envers). Ramène l'axe de pose dans la convention
    du schéma avant de le croiser avec les stations."""
    if not axe:
        return axe
    k = max(range(3), key=lambda i: abs(axe[i]))
    return tuple(-x for x in axe) if axe[k] < 0 else tuple(axe)


def _origin_of(face):
    if face is not None and face.get("origin_mm"):
        try:
            return tuple(float(x) for x in face["origin_mm"][:3])
        except Exception:
            pass
    return (0.0, 0.0, 0.0)


def _label_of(spec):
    lab = str(spec.get("label") or "").strip()
    if lab:
        return lab
    if spec.get("designation"):
        return str(spec["designation"])
    return f"{spec.get('kind')} {spec.get('value_mm')}"


def _view_order(vues, interne, axe=None, faceon=False):
    def key(v):
        pref_classe = 0 if bool(v.get("coupe")) == bool(interne) else 1
        pref_face = 0
        if faceon and axe is not None and v.get("dir") is not None:
            pref_face = 0 if abs(_dot(v["dir"], axe)) > 0.9 else 1
        return (pref_classe, pref_face)
    return sorted(vues, key=key)


def _lignes_axiales(g, axe):
    return [L for L in g["lignes"] if L.get("dir") is not None and abs(_dot(L["dir"], axe)) > 0.998]


def _paire_ok(li, lj, orig, axe, diam):
    """Vraie paire diamétrale (§184) : chaque génératrice à Ø/2 de
    l'axe, offsets opposés, recouvrement axial si bornées."""
    if abs(_dist_pt_axe(li["point"], orig, axe) - diam / 2.0) > TOL_ENT:
        return False
    if abs(_dist_pt_axe(lj["point"], orig, axe) - diam / 2.0) > TOL_ENT:
        return False
    oi = _sub(li["point"], _foot_on_axis(li["point"], orig, axe))
    oj = _sub(lj["point"], _foot_on_axis(lj["point"], orig, axe))
    if _dot(oi, oj) >= 0:
        return False
    if li.get("ends") and lj.get("ends"):
        si = [_station(e, axe) for e in li["ends"]]
        sj = [_station(e, axe) for e in lj["ends"]]
        if min(max(si), max(sj)) - max(min(si), min(sj)) < -TOL_ENT:
            return False
    return abs(_dist_pt_axe(lj["point"], li["point"], axe) - diam) <= TOL_ENT


def _cands_diametre(spec, face, vues, geoms, valeur, mode, diag=None):
    """Paliers de fiabilité décroissante, toutes vues confondues :
    1. cercle face-on -> vraie cote diamètre (AddDiameterDimension2) ;
    2. paire de génératrices axiales -> cotation linéaire + préfixe Ø
       (pratique DimXpert en vue profil) ;
    3. cercle vu de profil (segment de longueur = diamètre) -> linéaire ;
    4. génératrice seule à r = Ø/2 (dernier recours, valeur revérifiée).
    Terrain §174 : le palier profil en AddDiameterDimension2 rendait
    une valeur fausse non supprimable par l'ancien delete_dim."""
    axe = _axis_of(spec, face)
    orig = _origin_of(face)
    diam = float(valeur)
    interne = bool(spec.get("interne"))
    mode_profil = "lineaire_radial" if mode == "diametre" else mode
    tiers = {"cercle": [], "paire": [], "profil": [], "silh1": []}
    for vue in _view_order(vues, interne, axe, faceon=True):
        g = geoms.get(id(vue))
        if not g:
            continue
        la = _lignes_axiales(g, axe)
        vdir = vue.get("dir")
        if diag is not None:
            vdir_d = vue.get("dir")
            if vdir_d is not None:
                t1 = _unit((axe[1] * vdir_d[2] - axe[2] * vdir_d[1],
                            axe[2] * vdir_d[0] - axe[0] * vdir_d[2],
                            axe[0] * vdir_d[1] - axe[1] * vdir_d[0]))
            else:
                t1 = None
            if t1 is None:
                ref_t = (1.0, 0.0, 0.0) if abs(axe[0]) < 0.9 else (0.0, 1.0, 0.0)
                t1 = _unit((axe[1] * ref_t[2] - axe[2] * ref_t[1],
                            axe[2] * ref_t[0] - axe[0] * ref_t[2],
                            axe[0] * ref_t[1] - axe[1] * ref_t[0])) or (0.0, 0.0, 0.0)
            offsets = sorted(round(_dot(_sub(L["point"],
                                              _foot_on_axis(L["point"], orig, axe)), t1), 2)
                             for L in la)
            cercles = sorted({round(2.0 * C["rayon"], 2) for C in g["cercles"]})
            diag.append(f"{vue.get('nom')}: diam={diam} axiales={len(la)} "
                        f"offsets={offsets} cercles2R={cercles}")
        vdir = vue.get("dir")
        for i in range(len(la)):
            for j in range(i + 1, len(la)):
                # §184 Terrain : la distance entre les deux lignes ne
                # suffit pas ((Ø10-Ø3,3)/2 = 3,35 a couplé deux
                # cylindres) — vraie paire exigée par _paire_ok.
                if _paire_ok(la[i], la[j], orig, axe, diam):
                    tiers["paire"].append({"tag": "paire", "vue": vue,
                                           "ents": [la[i]["ent"], la[j]["ent"]],
                                           "silh": [bool(la[i].get("silh")), bool(la[j].get("silh"))],
                                           "reps": [_foot_on_axis(la[i]["point"], orig, axe),
                                                    _foot_on_axis(la[j]["point"], orig, axe)],
                                           "mode": mode_profil})
        if vdir is not None:
            for C in g["cercles"]:
                if C.get("axe") is None:
                    continue
                if abs(_dot(C["axe"], vdir)) > 0.99 and abs(2.0 * C["rayon"] - diam) <= TOL_ENT:
                    tiers["cercle"].append({"tag": "cercle", "vue": vue, "ents": [C["ent"]],
                                            "silh": [bool(C.get("silh"))], "reps": [C["centre"]],
                                            "mode": mode})
        for C in g["cercles"]:
            if C.get("axe") is None or abs(2.0 * C["rayon"] - diam) > TOL_ENT:
                continue
            if vdir is not None and abs(_dot(C["axe"], vdir)) > 0.99:
                continue
            reps = [C["centre"]]
            if vdir is not None:
                # Segment vu de profil : extrémités centre ± r * d, où d est
                # perpendiculaire à l'axe du cercle et à la direction de vue.
                d = _unit((axe[1] * vdir[2] - axe[2] * vdir[1],
                           axe[2] * vdir[0] - axe[0] * vdir[2],
                           axe[0] * vdir[1] - axe[1] * vdir[0]))
                if d is not None:
                    r = C["rayon"]
                    reps = [tuple(C["centre"][k] - r * d[k] for k in range(3)),
                            tuple(C["centre"][k] + r * d[k] for k in range(3))]
            tiers["profil"].append({"tag": "profil", "vue": vue, "ents": [C["ent"]],
                                    "silh": [bool(C.get("silh"))], "reps": reps,
                                    "mode": mode_profil})
        for L in la:
            if abs(_dist_pt_axe(L["point"], orig, axe) - diam / 2.0) <= TOL_ENT:
                tiers["silh1"].append({"tag": "silh1", "vue": vue, "ents": [L["ent"]],
                                       "silh": [bool(L.get("silh"))],
                                       "reps": [_foot_on_axis(L["point"], orig, axe)],
                                       "mode": mode_profil})
    for tag in ("cercle", "paire", "profil", "silh1"):
        for cand in tiers[tag]:
            yield cand

def _cands_rayon(vues, geoms, valeur, interne=False):
    for vue in _view_order(vues, interne):
        g = geoms.get(id(vue))
        if not g:
            continue
        arcs = [C for C in g["cercles"] if abs(C["rayon"] - float(valeur)) <= TOL_ENT]
        arcs.sort(key=lambda C: (0 if C.get("silh") else 1))
        for C in arcs:
            yield {"tag": "rayon", "vue": vue, "ents": [C["ent"]],
                   "silh": [bool(C.get("silh"))], "reps": [C["centre"]], "mode": "rayon"}
        # §188 (vue principale d'abord) : l'arc de silhouette du
        # congé (quart de cercle cylindre<->face : corde = R*√2)
        # récolté comme ligne à extrémités ; la valeur relue de
        # AddRadialDimension2 fait foi (arc réel) ou rejette.
        for L in g["lignes"]:
            if not L.get("silh") or not L.get("ends"):
                continue
            d = _sub(L["ends"][1], L["ends"][0])
            if abs(math.sqrt(_dot(d, d)) - float(valeur) * math.sqrt(2.0)) > TOL_ENT:
                continue
            mid = tuple((L["ends"][0][k] + L["ends"][1][k]) / 2.0 for k in range(3))
            yield {"tag": "rayon-arc", "vue": vue, "ents": [L["ent"]],
                   "silh": [True], "reps": [mid], "mode": "rayon"}


def _coupe_autorisee(spec):
    """§188 (choix utilisateur) : la vue en coupe ne reçoit que ce
    qui n'y est visible qu'en coupe — taraudage interne (parois du
    trou) ; le rayon de congé garde l'arc de section en repli
    après tentative en vue principale (palier rayon-arc).
    §226 EXP libre : allocation levée — TOUTES les vues reçoivent
    toutes les cotes (tri manuel ensuite)."""
    if POSE_TOUT:
        return True
    return bool(spec.get("interne")) or str(spec.get("kind") or "") == "radius"


def _cands_thread_cosmetic(spec, face, vues, geoms):
    """Taraudage interne appuyé sur la représentation cosmétique
    (aide officielle 2024 : sur un trou, le cosmétique représente
    le Ø MAJEUR du filetage ; on cote les côtés linéaires de la
    représentation en plan). Paires de génératrices cosmétiques à
    r = nominal/2, valeur attendue = nominal (le littéral
    remplace ensuite le numéro), repli sur le foret ensuite."""
    nominal = _nombre(spec.get("nominal_mm")) or _nombre(spec.get("value_mm"))
    if not nominal:
        return []
    axe = _axis_of(spec, face)
    orig = _origin_of(face)
    out = []
    for vue in _view_order(vues, True, axe):
        g = geoms.get(id(vue))
        if not g:
            continue
        la = _lignes_axiales(g, axe)
        for i in range(len(la)):
            for j in range(i + 1, len(la)):
                if not _paire_ok(la[i], la[j], orig, axe, float(nominal)):
                    continue
                out.append({"tag": "cosmetique", "vue": vue,
                            "ents": [la[i]["ent"], la[j]["ent"]],
                            "silh": [bool(la[i].get("silh")), bool(la[j].get("silh"))],
                            "reps": [_foot_on_axis(la[i]["point"], orig, axe),
                                     _foot_on_axis(la[j]["point"], orig, axe)],
                            "mode": "lineaire_radial", "attendu": float(nominal)})
    return out


def _items_station(g, axe):
    items = []
    for S in g["sommets"]:
        items.append((_station(S["point"], axe), S["ent"], S["point"], False))
    for C in g["cercles"]:
        items.append((_station(C["centre"], axe), C["ent"], C["centre"], bool(C.get("silh"))))
    for L in g["lignes"]:
        if L.get("ends"):
            # §187 Terrain : les extrémités d'une génératrice axiale
            # (ou diagonale) ne sont pas des appuis de longueur —
            # l'entité sélectionnée serait la ligne elle-même et la
            # cote linéaire mesurerait ligne-à-ligne (2356 mm relue
            # sur le 20, récolte sans cercles en vue principale).
            # Seules les lignes transverses (faces d'extrémité en
            # coupe) gardent leurs extrémités comme appuis.
            if L.get("dir") is not None and abs(_dot(L["dir"], axe)) > 0.3:
                continue
            for e in L["ends"]:
                items.append((_station(e, axe), L["ent"], e, bool(L.get("silh"))))
        elif L.get("dir") is not None and abs(_dot(L["dir"], axe)) < 0.3:
            items.append((_station(L["point"], axe), L["ent"], L["point"], bool(L.get("silh"))))
    return items


def _cands_axial(spec, face, vues, geoms, valeur):
    axe = _axis_of(spec, face)
    hint = None
    pts = spec.get("points_mm") or []
    if len(pts) >= 2 and pts[0] is not None and pts[1] is not None:
        mid = tuple((float(pts[0][k]) + float(pts[1][k])) / 2.0 for k in range(3))
        hint = _dot(mid, axe)
    for vue in _view_order(vues, bool(spec.get("interne")), axe):
        g = geoms.get(id(vue))
        if not g:
            continue
        items = _items_station(g, axe)
        cands = []
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if items[i][1] is items[j][1]:
                    continue
                if abs(abs(items[j][0] - items[i][0]) - float(valeur)) > TOL_ENT:
                    continue
                score = abs((items[i][0] + items[j][0]) / 2.0 - hint) if hint is not None else 0.0
                cands.append((score, [items[i][1], items[j][1]],
                              [bool(items[i][3]), bool(items[j][3])],
                              [items[i][2], items[j][2]]))
        cands.sort(key=lambda c: c[0])
        for _sc, ents, silh, reps in cands[:3]:
            yield {"tag": "axial", "vue": vue, "ents": ents, "silh": silh,
                   "reps": reps, "mode": "lineaire_axial"}


def _cone_band(spec, face, axe):
    """(rmin, rmax, jambe_axiale) de la bande conique."""
    mouth = spec.get("mouth_diameter_mm") or spec.get("value_mm")
    leg_ax = spec.get("leg_mm") or spec.get("axial_mm")
    ang = spec.get("angle_deg")
    rmin = rmax = None
    if face is not None:
        box = face.get("face_box_size_mm") or []
        iax = max(range(3), key=lambda k: abs(axe[k]))
        if len(box) == 3 and isinstance(box[iax], (int, float)) and float(box[iax]) > 0.02:
            trans = [float(box[k]) for k in range(3) if k != iax]
            if trans and max(trans) > 0.05:
                rmax = max(trans) / 2.0
                if leg_ax is None:
                    leg_ax = float(box[iax])
                half = face.get("half_angle_rad")
                tan_a = math.tan(float(half)) if isinstance(half, (int, float)) else (
                    math.tan(math.radians(float(ang))) if isinstance(ang, (int, float)) else 1.0)
                rmin = max(0.0, rmax - float(box[iax]) * tan_a)
    if rmin is None and mouth and leg_ax:
        tan_a = math.tan(math.radians(float(ang))) if isinstance(ang, (int, float)) else 1.0
        dra = float(leg_ax) * tan_a
        rm = float(mouth) / 2.0
        rmin, rmax = (rm - dra, rm) if spec.get("interne") else (rm, rm + dra)
    return rmin, rmax, leg_ax


def _cands_chanfrein_fallback(spec, face, vues, geoms):
    """Replis : (1) jambe axiale entre cercles d'embouchure/base en
    profil ; (2) embouchure en littéral jambe×angle."""
    axe = _axis_of(spec, face)
    orig = _origin_of(face)
    rmin, rmax, leg_ax = _cone_band(spec, face, axe)
    if rmin is None or not leg_ax:
        return []
    out = []

    def silh1(L):
        return {"tag": tag, "vue": vue, "ents": ents, "silh": silh, "reps": reps,
                "mode": mode, "attendu": attendu}

    for vue in _view_order(vues, bool(spec.get("interne")), axe):
        g = geoms.get(id(vue))
        if not g:
            continue
        # (1) jambe entre cercles profil
        profils = [C for C in g["cercles"] if C.get("axe") is not None
                   and (vue.get("dir") is None or abs(_dot(C["axe"], vue["dir"])) <= 0.99)]
        for i in range(len(profils)):
            for j in range(i + 1, len(profils)):
                ra, rb = profils[i]["rayon"], profils[j]["rayon"]
                if {round(ra, 1), round(rb, 1)} != {round(rmin, 1), round(rmax, 1)}:
                    continue
                d = abs(_station(profils[j]["centre"], axe) - _station(profils[i]["centre"], axe))
                if abs(d - float(leg_ax)) <= TOL_ENT:
                    tag, ents = "chanfrein-jambe", [profils[i]["ent"], profils[j]["ent"]]
                    silh = [bool(profils[i].get("silh")), bool(profils[j].get("silh"))]
                    reps = [profils[i]["centre"], profils[j]["centre"]]
                    mode = "lineaire_axial"
                    attendu = float(leg_ax)
                    out.append(silh1(None))
        # (2) embouchure entre génératrices
        mouth = 2.0 * (rmin if not spec.get("interne") else rmax)
        gen = []
        for L in _lignes_axiales(g, axe):
            r = _dist_pt_axe(L["point"], orig, axe)
            if abs(r - mouth / 2.0) <= TOL_ENT:
                gen.append(L)
        for i in range(len(gen)):
            for j in range(i + 1, len(gen)):
                if abs(_dist_pt_axe(gen[j]["point"], gen[i]["point"], axe) - mouth) <= TOL_ENT:
                    tag, ents = "chanfrein-emb", [gen[i]["ent"], gen[j]["ent"]]
                    silh = [bool(gen[i].get("silh")), bool(gen[j].get("silh"))]
                    reps = [_foot_on_axis(gen[i]["point"], orig, axe),
                            _foot_on_axis(gen[j]["point"], orig, axe)]
                    mode = "lineaire_radial"
                    attendu = float(mouth)
                    out.append(silh1(None))
    return out


# ---------------------------------------------------------------------------
# Chanfrein natif sur entités sélectionnées (garde stricte)
# ---------------------------------------------------------------------------

def _numbers_in_text(res):
    nums = []
    for i in (0, 1, 2):
        for m in re.findall(r"[0-9]+(?:[.,][0-9]+)?", _dim_text(res, i)):
            try:
                nums.append(float(m.replace(",", ".")))
            except Exception:
                pass
    return nums


def try_native_chamfer(model, spec, face, vues, geoms, journal, label):
    """Vraie cote chanfrein : sélection entités (génératrice + arête
    adjacente) puis AddSpecificDimension(10), vérifiée valeur+texte,
    suppression revérifiée sinon. Sauvegarde du plan avant l'essai."""
    if face is None:
        return (False, None, [])
    axe = _axis_of(spec, face)
    orig = _origin_of(face)
    rmin, rmax, leg_ax = _cone_band(spec, face, axe)
    if rmin is None or not leg_ax:
        return (False, None, [])
    ang = spec.get("angle_deg")
    if not isinstance(ang, (int, float)) and isinstance(face.get("half_angle_rad"), (int, float)):
        ang = math.degrees(float(face["half_angle_rad"]))
    refus = []
    _call(model, "Save3", 1, _byref_int(), _byref_int())
    journal.append(f"[dimxpert maison] chanfrein {label} : sauvegarde du plan avant essai natif")
    cos_h = math.cos(math.radians(float(ang))) if isinstance(ang, (int, float)) else None

    def _radio(L):
        # Le point LineParams d'une arête de section peut être son
        # origine infinie (apex du cône, rayon 0 terrain §179) :
        # le rayon juste est celui du milieu du segment réel.
        if L.get("ends"):
            return sum(_dist_pt_axe(e, orig, axe) for e in L["ends"]) / len(L["ends"])
        return _dist_pt_axe(L["point"], orig, axe)
    s0c, s1c = _intervalle_axial(face, axe)
    for vue in _view_order(vues, bool(spec.get("interne")), axe):
        # §252 terrain pièce test 4 : les génératrices du
        # chanfrein vivent dans le profil coupé — la coupe est
        # essayée en normal aussi (ordre des vues : principale
        # d'abord, §188 inchangé pour le reste).
        g = geoms.get(id(vue))
        if not g or cos_h is None:
            continue
        gen = None
        for L in g["lignes"]:
            if L.get("dir") is None:
                continue
            if abs(abs(_dot(L["dir"], axe)) - cos_h) > 0.08:
                continue
            r = _radio(L)
            if rmin - 0.12 <= r <= rmax + 0.12:
                gen = L
                break
        if gen is None:
            diag_toutes = [(round(abs(_dot(L["dir"], axe)), 2)
                            if L.get("dir") is not None else None,
                            round(_radio(L), 2)) for L in g["lignes"]]
            journal.append(f"[dimxpert maison] chanfrein natif refusé : "
                           f"aucune génératrice au demi-angle en « {vue.get('nom')} » "
                           f"(lignes={len(g['lignes'])}, (cosdir,rayon)={diag_toutes[:10]}, "
                           f"bande {rmin}..{rmax}, cos_cible={cos_h:.3f})")
            continue
        # swDimensionType 10 = swChamferDimension (aide officielle :
        # arête du chanfrein d'abord, puis arête d'entrée). §218 :
        # la cote native est PILOTÉE par le modèle (valeurs système
        # jambe/angle, GetSystemChamferValues) — seule forme
        # « jambe × angle » qui suive une modification du modèle.
        # Variantes : génératrice seule (§182 : la paire donnait
        # une angulaire π/4 relue — revérifié ici par les valeurs
        # système), puis génératrice + arête d'entrée. Extension
        # TYPÉE + Error byref : les entiers simples donnent
        # DISP_E_TYPEMISMATCH (patron _byref_int, terrain §156).
        _activate_view(model, vue.get("nom"))
        _lead = None
        if gen.get("ends"):
            _cands_lead = []
            for _L in g["lignes"]:
                if _L is gen or _L.get("dir") is None or not _L.get("ends"):
                    continue
                _dmin_lead = min(
                    (sum((_e[k] - _g0[k]) ** 2 for k in range(3)) ** 0.5
                     for _e in _L["ends"] for _g0 in gen["ends"]),
                    default=1e9)
                if _dmin_lead < 0.05:
                    _axial_lead = abs(abs(_dot(_L["dir"], axe)) - 1.0) < 0.1
                    _cands_lead.append((0 if _axial_lead else 1, _L))
            if _cands_lead:
                _cands_lead.sort(key=lambda _t: _t[0])
                _lead = _cands_lead[0][1]
        _ctx226 = None  # §228 EXP chanfrein extras (post-natif)
        _seqs_nat = [(gen, None)] + ([(gen, _lead)] if _lead is not None else [])
        res = None
        _nat_lbl = "génératrice seule"
        _err_nat = None
        _sys_nat = (None, None)
        _natives_ok = False
        for _g_n, _l_n in _seqs_nat:
            _nat_lbl = "génératrice+entrée" if _l_n is not None else "génératrice seule"
            _clear_sel(model)
            if not _select_ent(vue, _g_n["ent"], False, model):
                refus.append(f"{vue.get('nom')}[natif {_nat_lbl}]: sélection génératrice du chanfrein refusée")
                continue
            if _l_n is not None and not _select_ent(vue, _l_n["ent"], True, model):
                refus.append(f"{vue.get('nom')}[natif {_nat_lbl}]: sélection arête d'entrée refusée")
                continue
            if _g_n.get("ends"):
                pt_modele = tuple((_g_n["ends"][0][k] + _g_n["ends"][1][k]) / 2.0 for k in range(3))
            else:
                pt_modele = _g_n["point"]
            pt = sheet_point_m(vue, pt_modele)
            if pt is None:
                continue
            if _l_n is not None:
                _ctx226 = (vue, _g_n, _l_n, pt)  # §228 : extras EXP après le natif
            # §220 Terrain §219 : création None err=0 sur les deux
            # variantes (sélections acceptées) — essayer placement
            # décalé hors entité et enveloppe dynamique de l'Extension.
            res = None
            brut_ext = None
            brut_doc = None
            _err_nat = _byref_int()
            for _off_nat in (0.0, 0.01):
                if res is not None:
                    break
                for _env_nat in (_ext_typee(_val(model, "Extension")),
                                 _dynamique(_val(model, "Extension")),
                                 model):
                    _err_nat = _byref_int()
                    _brut_nat = _call(_env_nat, "AddSpecificDimension",
                                      pt[0] + _off_nat, pt[1] + _off_nat, 0.0,
                                      10, _err_nat)
                    res = _flex_dim(_brut_nat)
                    if _env_nat is model:
                        brut_doc = _brut_nat
                    else:
                        brut_ext = _brut_nat
                    if res is not None:
                        _nat_lbl += f" dép{_off_nat:g}"
                        break
            if res is None:
                refus.append(f"{vue.get('nom')}[natif {_nat_lbl}]: AddSpecificDimension sans cote "
                             f"(brut ext={_decrit(brut_ext)} doc={_decrit(brut_doc)} err={_byref_val(_err_nat, 'int')!r} ; "
                             f"création refusée, variante suivante)")
                continue
            _dim_nat = _call(res, "GetDimension2", 0)
            if _dim_nat is None:
                _dim_nat = _call(res, "GetDimension")
            if _dim_nat is not None:
                _lv_nat = _byref_double()
                _av_nat = _byref_double()
                _raw_sys = _call(_dim_nat, "GetSystemChamferValues", _lv_nat, _av_nat)
                _l_sys = _byref_val(_lv_nat, "double")
                _a_sys = _byref_val(_av_nat, "double")
                if isinstance(_raw_sys, (list, tuple)) and _raw_sys:
                    _fl_sys = [v for v in _raw_sys[1:] if isinstance(v, (int, float))]
                    if len(_fl_sys) >= 2:
                        _l_sys, _a_sys = _fl_sys[0], _fl_sys[1]
                    elif len(_fl_sys) == 1 and _a_sys is None:
                        _l_sys = _fl_sys[0]
                if isinstance(_a_sys, (int, float)):
                    _a_sys = math.degrees(float(_a_sys))
                _sys_nat = (_l_sys, _a_sys)
            _natives_ok = True
            break
        if POSE_TOUT and _ctx226 is not None:  # §228 EXP : AddChamferDim/AngularRunning, sélection fraîche
            _vue226, _g226, _l226, _pt226 = _ctx226
            _activate_view(model, _vue226.get("nom"))
            _clear_sel(model)
            if _select_ent(_vue226, _g226["ent"], False, model) \
                    and _select_ent(_vue226, _l226["ent"], True, model):
                _r_ch226 = _flex_dim(_call(_doc_dessin(model), "AddChamferDim",
                                           _pt226[0], _pt226[1], 0.0))
                journal.append(f"[dimxpert maison] EXP §228 AddChamferDim « {_vue226.get('nom')} » : "
                               f"{'créée' if _r_ch226 is not None else 'None/refusée'}")
                _r_ar226 = _flex_dim(_call(_val(model, "Extension"), "AddAngularRunningDim",
                                           False, True, True,
                                           _pt226[0], _pt226[1], 0.0, _byref_int()))
                journal.append(f"[dimxpert maison] EXP §228 AddAngularRunningDim « {_vue226.get('nom')} » : "
                               f"{'créée' if _r_ar226 is not None else 'None/refusée'}")
            _clear_sel(model)
        if not _natives_ok:
            journal.append(f"[dimxpert maison] chanfrein natif refusé : {refus[-1]}")
            continue
        val = _dim_value(res)
        nums = _numbers_in_text(res)
        ok_val = val is not None and abs(val - float(leg_ax)) <= TOL_LEC
        ok_txt = any(abs(n - float(leg_ax)) <= 0.05 for n in nums) and (
            not isinstance(ang, (int, float)) or any(abs(n - float(ang)) <= 0.1 for n in nums))
        _l_sys, _a_sys = _sys_nat
        ok_sys = isinstance(_l_sys, (int, float)) \
            and abs(float(_l_sys) * 1000.0 - float(leg_ax)) <= TOL_LEC \
            and (not isinstance(ang, (int, float))
                 or (isinstance(_a_sys, (int, float))
                     and abs(float(_a_sys) - float(ang)) <= 0.1))
        if ok_sys or (ok_val and ok_txt):
            journal.append(f"[dimxpert maison] chanfrein natif posé dans « {vue.get('nom')} » "
                           f"[{_nat_lbl}, valeurs système pilotées={_sys_nat}, "
                           f"{val} relue fraction, textes={nums}]")
            return (True, vue, refus)
        sup, det_sup = delete_dim(model, vue, res)
        refus.append(f"{vue.get('nom')}[natif {_nat_lbl}]: valeur relue {val}, textes {nums}, "
                     f"système={_sys_nat} (jambe {leg_ax}, angle {ang}) ; supprimée={sup} ; {det_sup[:1500]}")
        journal.append(f"[dimxpert maison] chanfrein natif refusé : {refus[-1]}")
        if not sup:
            journal.append(f"[dimxpert maison] arrêt chanfrein {label} : cote native fausse "
                           f"NON supprimable — {refus[-1]} — arrêt global.")
            raise PoseAbort
    return (False, None, refus)


def _essaie_attaches302_conique(model, spec, face, vues, geoms, journal, label):
    """§308 (terrain campagne §307, pièces 3511/3521 : chanfreins
    coniques « non posée » — natif refusé faute de génératrice
    récoltée au demi-angle, repli géométrique sans candidat) :
    attaches §302 de la copie importée pour le chanfrein CONIQUE —
    même patron que le chanfrein plan (§302/§305 : entités
    attachées de SA cote importée, ou picking exact au leader/
    position quand les attaches sont vides), vérification système
    stricte du natif conique (jambe axiale + angle pilotés).
    Retourne (ok, vue, refus)."""
    if face is None:
        return (False, None, [])
    axe = _axis_of(spec, face)
    _rmin308, _rmax308, leg_ax = _cone_band(spec, face, axe)
    leg = _nombre(leg_ax) or _nombre(spec.get("leg_mm")) \
        or _nombre(spec.get("value_mm"))
    ang = _nombre(spec.get("angle_deg"))
    if ang is None and isinstance(face.get("half_angle_rad"), (int, float)):
        ang = math.degrees(float(face["half_angle_rad"]))
    if leg is None or leg <= 0:
        return (False, None, [])
    refus = []
    _call(model, "Save3", 1, _byref_int(), _byref_int())
    journal.append(f"[dimxpert maison] chanfrein {label} : sauvegarde du plan "
                   f"avant essai attaches §308")

    def _cree308(pt):
        # Patron §282 : extension typée, dynamique, document ; dép0/0,01.
        res = None
        _err308 = _byref_int()
        _brut308 = None
        for _off308 in (0.0, 0.01):
            if res is not None:
                break
            for _env308 in (_ext_typee(_val(model, "Extension")),
                            _dynamique(_val(model, "Extension")), model):
                _err308 = _byref_int()
                _brut308 = _call(_env308, "AddSpecificDimension",
                                 pt[0] + _off308, pt[1] + _off308,
                                 0.0, 10, _err308)
                res = _flex_dim(_brut308)
                if res is not None:
                    break
        return (res, _brut308, _err308)

    def _verifie308(vue, res, etiquette):
        # Même vérification que le natif conique (§218/§220) : valeurs
        # système pilotées (jambe axiale, angle), sinon relue+texte ;
        # suppression vérifiée, fausse cote insupprimable -> PoseAbort.
        _dim308 = _call(res, "GetDimension2", 0)
        if _dim308 is None:
            _dim308 = _call(res, "GetDimension")
        _l_sys308 = _a_sys308 = None
        if _dim308 is not None:
            _lv308 = _byref_double()
            _av308 = _byref_double()
            _raw308 = _call(_dim308, "GetSystemChamferValues", _lv308, _av308)
            _l_sys308 = _byref_val(_lv308, "double")
            _a_sys308 = _byref_val(_av308, "double")
            if isinstance(_raw308, (list, tuple)) and _raw308:
                _fl308 = [v for v in _raw308[1:]
                          if isinstance(v, (int, float))]
                if len(_fl308) >= 2:
                    _l_sys308, _a_sys308 = _fl308[0], _fl308[1]
                elif len(_fl308) == 1 and _a_sys308 is None:
                    _l_sys308 = _fl308[0]
            if isinstance(_a_sys308, (int, float)):
                _a_sys308 = math.degrees(float(_a_sys308))
        val = _dim_value(res)
        nums = _numbers_in_text(res)
        ok_val = val is not None and abs(val - float(leg)) <= TOL_LEC
        ok_txt = any(abs(n - float(leg)) <= 0.05 for n in nums) and (
            not ang or any(abs(n - float(ang)) <= 0.1 for n in nums))
        ok_sys = isinstance(_l_sys308, (int, float)) \
            and abs(float(_l_sys308) * 1000.0 - float(leg)) <= TOL_LEC \
            and (not ang or (isinstance(_a_sys308, (int, float))
                             and abs(float(_a_sys308) - float(ang)) <= 0.1))
        if ok_sys or (ok_val and ok_txt):
            journal.append(f"[dimxpert maison] chanfrein {label} attaches §308 "
                           f"posé dans « {vue.get('nom')} » [{etiquette}, "
                           f"système piloté={(_l_sys308, _a_sys308)}, "
                           f"{val} relue fraction, textes={nums}]")
            _clear_sel(model)
            return True
        sup, det_sup = delete_dim(model, vue, res)
        _clear_sel(model)
        refus.append(f"{vue.get('nom')}[§308 attaches {etiquette}]: valeur relue "
                     f"{val}, textes {nums}, système={(_l_sys308, _a_sys308)} "
                     f"(jambe {leg}, angle {ang}) ; supprimée={sup} ; {det_sup[:800]}")
        journal.append(f"[dimxpert maison] chanfrein attaches §308 refusé : "
                       f"{refus[-1]}")
        if not sup:
            journal.append(f"[dimxpert maison] arrêt chanfrein {label} : cote "
                           f"attaches §308 fausse NON supprimable — {refus[-1]} "
                           f"— arrêt global.")
            raise PoseAbort
        return False

    def _sel_silh308(vue, ent):
        # Silhouettes (patron §282) : Select4/Select2 avec SelectData.View.
        seldata = _call(_val(model, "SelectionManager"), "CreateSelectData")
        if seldata is not None:
            try:
                seldata.View = vue.get("obj")
            except Exception:
                pass
            if bool(_call(ent, "Select4", False, seldata)):
                return "Select4+View"
            if bool(_call(ent, "Select2", False, seldata)):
                return "Select2+View"
        if _select_ent(vue, ent, False, model):
            return "SelectEntity/_select_ent"
        return None

    for vue in _view_order(vues, bool(spec.get("interne")), axe):
        _caps308 = (geoms.get(("attaches302", id(vue))) or []) \
            if isinstance(geoms, dict) else []
        _src308 = spec.get("source_feature")
        if _src308:
            _caps308 = [_c308 for _c308 in _caps308
                        if _c308.get("feature") == _src308]
        if not _caps308:
            continue
        for _cap308 in _caps308:
            _ents308 = [e for e in (_cap308.get("ents") or []) if e is not None]
            _pts308 = [tuple(_cap308[_c308][:2]) for _c308 in ("pt", "pos")
                       if _cap308.get(_c308) is not None]
            if not _pts308:
                continue
            if _ents308:
                _seqs308 = [(_ents308, "attaches")]
                if len(_ents308) > 1:
                    _seqs308.append((list(reversed(_ents308)), "attaches-inv"))
                for _e308 in _ents308:
                    _seqs308.append(([_e308], "attache-seule"))
                journal.append(f"[dimxpert maison] chanfrein {label} §308 attaches "
                               f"{_cap308.get('feature')} en « {vue.get('nom')} » : "
                               f"{len(_ents308)} entité(s), points={_pts308} — essais")
                for _seq308, _lbl308 in _seqs308:
                    for _pt308 in _pts308:
                        _activate_view(model, vue.get("nom"))
                        _clear_sel(model)
                        _sel308 = True
                        for _i308, _e308 in enumerate(_seq308):
                            if _i308 == 0:
                                _ok308 = _select_ent(vue, _e308, False, model) \
                                    or bool(_sel_silh308(vue, _e308))
                            else:
                                _ok308 = _select_ent(vue, _e308, True, model)
                            if not _ok308:
                                _sel308 = False
                                break
                        if not _sel308:
                            refus.append(f"{vue.get('nom')}[§308 {_lbl308}]: "
                                         f"sélection entité(s) attachée(s) refusée "
                                         f"({_cap308.get('feature')})")
                            continue
                        res, _brut308, _err308 = _cree308(_pt308)
                        if res is None:
                            refus.append(f"{vue.get('nom')}[§308 {_lbl308}]: "
                                         f"AddSpecificDimension sans cote "
                                         f"(pt={_pt308}, "
                                         f"brut={_decrit(_brut308)}, "
                                         f"err={_byref_val(_err308, 'int')!r})")
                            continue
                        if _verifie308(vue, res, _lbl308):
                            return (True, vue, refus)
            else:
                # §305 leader seul : picking exact borné au pt/pos capturé.
                _ext308 = _val(model, "Extension")
                _adj308 = None
                _g308 = geoms.get(id(vue)) if isinstance(geoms, dict) else None
                if _g308:
                    _dmin308 = None
                    for _L308 in _g308.get("lignes") or []:
                        for _e308 in _L308.get("ends") or []:
                            if _e308 is None:
                                continue
                            _pf308 = sheet_point_m(vue, tuple(_e308))
                            if _pf308 is None:
                                continue
                            _d308 = sum((_pf308[k] - _pts308[0][k]) ** 2
                                        for k in range(2)) ** 0.5
                            if _dmin308 is None or _d308 < _dmin308:
                                _dmin308, _adj308 = _d308, _L308
                    if _dmin308 is None or _dmin308 > 0.05:
                        _adj308 = None  # >50 mm feuille du leader : pas adjacente
                journal.append(f"[dimxpert maison] chanfrein {label} §308 leader "
                               f"seul {_cap308.get('feature')} en "
                               f"« {vue.get('nom')} » : points={_pts308} "
                               f"— picking exact borné")
                for _pt308 in _pts308:
                    _sel308 = False
                    for _kind308 in ("EDGE", ""):
                        for _av308 in (False, True):
                            if _av308 and _adj308 is None:
                                continue
                            _activate_view(model, vue.get("nom"))
                            _clear_sel(model)
                            if not _pick_exact(_ext308, _pt308[0], _pt308[1],
                                               False, _kind308):
                                continue
                            _sel308 = True
                            if _av308 and not _select_ent(
                                    vue, _adj308["ent"], True, model):
                                continue
                            res, _brut308, _err308 = _cree308(_pt308)
                            if res is None:
                                refus.append(f"{vue.get('nom')}[§308 leader"
                                             f"{_kind308 or ' vide'}"
                                             f"{' +arête' if _av308 else ''}]: "
                                             f"AddSpecificDimension sans cote "
                                             f"(pt={_pt308}, "
                                             f"brut={_decrit(_brut308)}, "
                                             f"err={_byref_val(_err308, 'int')!r})")
                                continue
                            if _verifie308(vue, res, f"leader {_kind308 or 'vide'}"):
                                return (True, vue, refus)
                        if _sel308:
                            break
                # §310 (terrain §309 : leader seul au point d'attache ->
                # AddSpecificDimension sans cote sur 3511/3521/4101... —
                # le point d'attache n'est PAS sur l'arête du chanfrein) :
                # picking au point PROJETÉ sur les 3 lignes récoltées les
                # plus proches (distance au segment <= 50 mm feuille),
                # appariées à l'entité pickée dans les deux ordres ;
                # vérification système stricte inchangée (faux -> supprimée).
                if _g308:
                    def _dist_seg310(pt, a, b):
                        vx, vy = b[0] - a[0], b[1] - a[1]
                        wx, wy = pt[0] - a[0], pt[1] - a[1]
                        _den = vx * vx + vy * vy
                        _t = 0.0 if not _den else max(
                            0.0, min(1.0, (wx * vx + wy * vy) / _den))
                        _px, _py = a[0] + _t * vx, a[1] + _t * vy
                        return (((_px - pt[0]) ** 2 + (_py - pt[1]) ** 2) ** 0.5,
                                (_px, _py))
                    _toutes310 = []
                    for _L310 in _g308.get("lignes") or []:
                        _ends310 = _L310.get("ends") or []
                        if len(_ends310) < 2 or _L310.get("ent") is None:
                            continue
                        _sa = sheet_point_m(vue, tuple(_ends310[0]))
                        _sb = sheet_point_m(vue, tuple(_ends310[1]))
                        if _sa is None or _sb is None:
                            continue
                        _d310, _pp310 = _dist_seg310(_pts308[0], _sa[:2], _sb[:2])
                        _toutes310.append((_d310, _pp310, _L310))
                    _toutes310.sort(key=lambda _c: _c[0])
                    _cands310 = [_c for _c in _toutes310 if _c[0] <= 0.05]
                    _lointain310 = False
                    if not _cands310 and _toutes310:
                        # §314 (terrain run-312, 3511 1,5 × 60° : aucun
                        # essai bord journalisé — point d'attache à
                        # plus de 50 mm de la génératrice) : repli aux
                        # 3 lignes les plus proches ; la vérification
                        # système stricte (§308) écarte toute fausse cote.
                        _cands310 = _toutes310[:3]
                        _lointain310 = True
                    if not _cands310:
                        refus.append(f"{vue.get('nom')}[§310 bord]: aucune "
                                     f"ligne récoltée exploitable près de "
                                     f"{_pts308[0]!r}")
                    for _d310, _pp310, _L310 in _cands310[:3]:
                        for _ordre310 in ("pick+ligne", "ligne+pick"):
                            _activate_view(model, vue.get("nom"))
                            _clear_sel(model)
                            if _ordre310 == "pick+ligne":
                                if not _pick_exact(_ext308, _pp310[0],
                                                   _pp310[1], False, "EDGE"):
                                    continue
                                if not _select_ent(vue, _L310["ent"], True, model):
                                    continue
                            else:
                                if not _select_ent(vue, _L310["ent"], False, model):
                                    continue
                                if not _pick_exact(_ext308, _pp310[0],
                                                   _pp310[1], True, "EDGE"):
                                    continue
                            res, _brut308, _err308 = _cree308(_pp310)
                            if res is None:
                                refus.append(
                                    f"{vue.get('nom')}[§310 bord {_ordre310}"
                                    f"{' lointain' if _lointain310 else ''}]: "
                                    f"AddSpecificDimension sans cote "
                                    f"(pt={_pp310}, d={_d310:.4f}, "
                                    f"brut={_decrit(_brut308)}, "
                                    f"err={_byref_val(_err308, 'int')!r})")
                                continue
                            _lbl310 = f"bord §310 {_ordre310}" \
                                + (" lointain" if _lointain310 else "")
                            if _verifie308(vue, res, _lbl310):
                                return (True, vue, refus)
                else:
                    refus.append(f"{vue.get('nom')}[§310 bord]: pas de "
                                 f"géométrie récoltée dans cette vue")
    return (False, None, refus)


def try_planar_chamfer(model, spec, vues, geoms, journal, label):
    # §271 : vraie cote chanfrein (type10) pour un chanfrein
    # prismatique (faces planes) : l'arête diagonale de la face
    # de chanfrein, vue de profil, sélectionnée puis
    # AddSpecificDimension(10) — même patron/vérification que le
    # natif conique (§218/§220), garde stricte sinon suppression.
    leg = _nombre(spec.get("leg_mm")) or _nombre(spec.get("value_mm"))
    ang = _nombre(spec.get("angle_deg"))
    if leg is None or leg <= 0:
        return (False, None, [f"{label} : jambe absente"])
    refus = []
    _call(model, "Save3", 1, _byref_int(), _byref_int())
    journal.append(f"[dimxpert maison] chanfrein plan {label} : sauvegarde du plan avant essai natif")
    _largeurs = []
    if ang:
        _ar = math.radians(float(ang))
        if math.sin(_ar) > 0.05:
            _largeurs.append(float(leg) / math.sin(_ar))
        if math.cos(_ar) > 0.05:
            _largeurs.append(float(leg) / math.cos(_ar))
    else:
        _largeurs.append(float(leg) * math.sqrt(2.0))
    def _cree_type10_282(pt):
        # §282 : création type10 factorisée (enveloppes du patron
        # §271 : extension typée, dynamique, document ; dép0/0,01).
        # Retourne (res, brut, err_byref).
        res = None
        _err282 = _byref_int()
        _brut282 = None
        for _off282 in (0.0, 0.01):
            if res is not None:
                break
            for _env282 in (_ext_typee(_val(model, "Extension")),
                            _dynamique(_val(model, "Extension")), model):
                _err282 = _byref_int()
                _brut282 = _call(_env282, "AddSpecificDimension",
                                 pt[0] + _off282, pt[1] + _off282,
                                 0.0, 10, _err282)
                res = _flex_dim(_brut282)
                if res is not None:
                    break
        return (res, _brut282, _err282)

    def _verifie_type10_282(vue, res, etiquette_refus, etiquette_ok):
        # §282 : vérification système stricte (patron §271/§281) —
        # jambe/angle pilotés relus, sinon suppression vérifiée ;
        # fausse cote insupprimable -> PoseAbort (arrêt global).
        _dim282 = _call(res, "GetDimension2", 0)
        if _dim282 is None:
            _dim282 = _call(res, "GetDimension")
        _l_sys282 = _a_sys282 = None
        if _dim282 is not None:
            _lv282 = _byref_double()
            _av282 = _byref_double()
            _raw282 = _call(_dim282, "GetSystemChamferValues", _lv282, _av282)
            _l_sys282 = _byref_val(_lv282, "double")
            _a_sys282 = _byref_val(_av282, "double")
            if isinstance(_raw282, (list, tuple)) and _raw282:
                _fl282 = [v for v in _raw282[1:] if isinstance(v, (int, float))]
                if len(_fl282) >= 2:
                    _l_sys282, _a_sys282 = _fl282[0], _fl282[1]
                elif len(_fl282) == 1 and _a_sys282 is None:
                    _l_sys282 = _fl282[0]
            if isinstance(_a_sys282, (int, float)):
                _a_sys282 = math.degrees(float(_a_sys282))
        val = _dim_value(res)
        nums = _numbers_in_text(res)
        ok_val = val is not None and abs(val - float(leg)) <= TOL_LEC
        ok_txt = any(abs(n - float(leg)) <= 0.05 for n in nums) and (
            not ang or any(abs(n - float(ang)) <= 0.1 for n in nums))
        ok_sys = isinstance(_l_sys282, (int, float)) \
            and abs(float(_l_sys282) * 1000.0 - float(leg)) <= TOL_LEC \
            and (not ang or (isinstance(_a_sys282, (int, float))
                             and abs(float(_a_sys282) - float(ang)) <= 0.1))
        if ok_sys or (ok_val and ok_txt):
            journal.append(f"[dimxpert maison] chanfrein plan natif posé dans "
                           f"« {vue.get('nom')} » [{etiquette_ok}, "
                           f"système piloté={(_l_sys282, _a_sys282)}, "
                           f"{val} relue fraction, textes={nums}]")
            _clear_sel(model)
            return True
        sup, det_sup = delete_dim(model, vue, res)
        _clear_sel(model)
        refus.append(f"{vue.get('nom')}[{etiquette_refus}]: valeur relue {val}, "
                     f"textes {nums}, système={(_l_sys282, _a_sys282)} "
                     f"(jambe {leg}, angle {ang}) ; supprimée={sup} ; "
                     f"{det_sup[:800]}")
        journal.append(f"[dimxpert maison] chanfrein plan natif refusé : "
                       f"{refus[-1]}")
        if not sup:
            journal.append(f"[dimxpert maison] arrêt chanfrein {label} : "
                           f"cote native fausse NON supprimable — "
                           f"{refus[-1]} — arrêt global.")
            raise PoseAbort
        return False

    def _select_silh282(vue, ent):
        # §282 : silhouettes — Select4/Select2 avec SelectData.View
        # d'abord (patron officiel §175) ; SelectEntity seul peut
        # rendre True sans sélectionner en contexte vue (terrain
        # §281 : sélection « réussie » mais AddSpecificDimension
        # None dans plan1/2/4). Retourne la voie retenue ou None.
        seldata = _call(_val(model, "SelectionManager"), "CreateSelectData")
        if seldata is not None:
            try:
                seldata.View = vue.get("obj")
            except Exception:
                pass
            if bool(_call(ent, "Select4", False, seldata)):
                return "Select4+View"
            if bool(_call(ent, "Select2", False, seldata)):
                return "Select2+View"
        if _select_ent(vue, ent, False, model):
            return "SelectEntity/_select_ent"
        return None

    def _essaie_sans_ends282(vue, g):
        # §282 : lignes récoltées sans extrémités (GetStartVertex
        # muet) dont la reconstruction §281 n'a pas produit de
        # candidat longueur — l'entité d'arête reste
        # sélectionnable ; point de pose = sommet de la vue le
        # plus proche de la droite, projeté en feuille. Même
        # vérification système stricte ; borné ≤8/vues, diag
        # sommets proches journalisé.
        _cands282 = []
        _cats283 = {}
        for _L282 in g.get("lignes") or []:
            if _L282.get("ends"):
                continue
            # §283 (terrain §282 : aucun journal « lignes sans
            # extrémités » malgré 6 lignes sans ends en plan4) :
            # candidates = TOUTES les lignes sans extrémités,
            # dégradées comprises (dir et/ou point absents) —
            # l'entité reste sélectionnable. Catégories comptées
            # au diag pour trancher au terrain.
            _a_dir283 = _L282.get("dir") is not None
            _a_pt283 = _L282.get("point") is not None
            _cat283 = ("dir+pt" if _a_dir283 and _a_pt283
                       else "dir" if _a_dir283
                       else "pt" if _a_pt283 else "aucun")
            _cats283[_cat283] = _cats283.get(_cat283, 0) + 1
            _dmin282 = _pst282 = None
            _npro282 = 0
            for _S282 in (g.get("sommets") or []) \
                    if (_a_dir283 and _a_pt283) else []:
                _pv282 = _S282.get("point")
                if _pv282 is None:
                    continue
                _rel282 = tuple(float(_pv282[k]) - float(_L282["point"][k])
                                for k in range(3))
                _t282 = sum(_rel282[k] * float(_L282["dir"][k]) for k in range(3))
                _ec282 = math.sqrt(sum(
                    (_pv282[k] - (float(_L282["point"][k])
                                  + _t282 * float(_L282["dir"][k]))) ** 2
                    for k in range(3)))
                if _ec282 < 0.05:
                    _npro282 += 1
                if _dmin282 is None or _ec282 < _dmin282:
                    _dmin282, _pst282 = _ec282, _pv282
            _cands282.append((_L282, _dmin282, _npro282, _pst282))
        if not _cands282:
            return False
        _diag282 = [(round(_d, 2) if _d is not None else None, _n)
                    for _l, _d, _n, _p in _cands282[:8]]
        journal.append(f"[dimxpert maison] chanfrein plan §282 lignes sans "
                       f"extrémités en « {vue.get('nom')} » : "
                       f"{len(_cands282)} candidat(es) catégories={_cats283} — {_diag282} "
                       f"(dist. min sommet-droite mm, sommets <0,05)")
        for _L282, _dmin282, _npro282, _pst282 in _cands282[:8]:
            _pt282 = sheet_point_m(vue, tuple(_pst282)) \
                if _pst282 is not None else None
            if _pt282 is None and _L282.get("point") is not None:
                _pt282 = sheet_point_m(vue, tuple(_L282["point"]))
            if _pt282 is None:  # §283 : ligne dégradée — 1er sommet de la vue
                for _S282 in g.get("sommets") or []:
                    if _S282.get("point") is not None:
                        _pt282 = sheet_point_m(vue, tuple(_S282["point"]))
                        break
            if _pt282 is None:
                refus.append(f"{vue.get('nom')}[ligne sans extrémités §282]: "
                             f"aucun point de pose projetable")
                continue
            _activate_view(model, vue.get("nom"))
            _clear_sel(model)
            if not _select_ent(vue, _L282["ent"], False, model):
                refus.append(f"{vue.get('nom')}[ligne sans extrémités §282]: "
                             f"sélection arête refusée")
                continue
            res, _brut282, _err282 = _cree_type10_282(_pt282)
            if res is None:
                refus.append(f"{vue.get('nom')}[ligne sans extrémités §282]: "
                             f"AddSpecificDimension sans cote "
                             f"(brut={_decrit(_brut282)}, "
                             f"err={_byref_val(_err282, 'int')!r})")
                continue
            if _verifie_type10_282(vue, res, "ligne sans extrémités §282",
                                   "ligne sans extrémités §282"):
                return True
        return False

    def _points_geo291(g):
        # §291 (terrain §290 : en plan4, aucun sommet type-2 aux
        # extrémités de la diagonale alors que ses sommets sont
        # aussi les ends des arêtes d'entrée adjacentes, bien
        # décodées — même chaîne de conversion §238) : points
        # géométriques de la vue = sommets récoltés ∪ extrémités
        # converties des lignes, dédupliqués à 0,01 mm.
        _pts291, _vus291 = [], set()
        for _S291 in g.get("sommets") or []:
            _pv291 = _S291.get("point")
            if _pv291 is None:
                continue
            _cle291 = tuple(round(float(_pv291[k]), 2) for k in range(3))
            if _cle291 not in _vus291:
                _vus291.add(_cle291)
                _pts291.append(tuple(float(_pv291[k]) for k in range(3)))
        for _L291 in g.get("lignes") or []:
            for _e291 in _L291.get("ends") or []:
                if _e291 is None:
                    continue
                _cle291 = tuple(round(float(_e291[k]), 2) for k in range(3))
                if _cle291 not in _vus291:
                    _vus291.add(_cle291)
                    _pts291.append(tuple(float(_e291[k]) for k in range(3)))
        return _pts291

    def _essaie_pick292(vue, g, _pm0, _pm1, _pt292, _d292):
        # §292 (terrain §291 : points enrichis sans effet — la
        # diagonale n'est ni ligne récoltée, ni droite de ligne
        # contenant les deux sommets) : sélection de l'arête au
        # POINT MILIEU feuille de la paire (SelectByID2 exact
        # kind EDGE puis vide, jamais tentée sur une paire),
        # arête d'entrée adjacente en append, patron §271,
        # vérification système stricte. Borné : 2 kinds ×
        # ≤3 séquences, refus de picking journalisé une fois/kind.
        _adjs292 = []
        for _pm292 in (_pm0, _pm1):
            _adj292 = None
            _best292 = -1.0
            for _L292 in g.get("lignes") or []:
                if not _L292.get("ends"):
                    continue
                if min(sum((_e292[k] - _pm292[k]) ** 2 for k in range(3)) ** 0.5
                       for _e292 in _L292["ends"]) < 0.05:
                    _l292 = sum((_L292["ends"][1][k] - _L292["ends"][0][k]) ** 2
                                for k in range(3)) ** 0.5
                    if _l292 > _best292:
                        _best292 = _l292
                        _adj292 = _L292
            _adjs292.append(_adj292)
        _seqs292 = []
        if _adjs292[0] is not None:
            _seqs292.append((_adjs292[0], "arête+entrée"))
        if _adjs292[1] is not None:
            _seqs292.append((_adjs292[1], "arête+entrée"))
        _seqs292.append((None, "arête seule"))
        _ext292 = _val(model, "Extension")
        for _kind292 in ("EDGE", ""):
            _activate_view(model, vue.get("nom"))
            _clear_sel(model)
            if not _pick_exact(_ext292, _pt292[0], _pt292[1], False, _kind292):
                refus.append(f"{vue.get('nom')}[paires picking §292]: SelectByID2 "
                             f"{_kind292 or 'vide'} au point milieu refusé "
                             f"(paire {round(_d292, 2)} mm)")
                continue
            for _adj292, _lbl292 in _seqs292:
                _activate_view(model, vue.get("nom"))
                _clear_sel(model)
                if not _pick_exact(_ext292, _pt292[0], _pt292[1], False, _kind292):
                    refus.append(f"{vue.get('nom')}[paires picking §292 {_lbl292}]: "
                                 f"SelectByID2 {_kind292 or 'vide'} refusé en séquence "
                                 f"(paire {round(_d292, 2)} mm)")
                    continue
                if _adj292 is not None and not _select_ent(vue, _adj292["ent"], True, model):
                    refus.append(f"{vue.get('nom')}[paires picking §292 {_lbl292}]: "
                                 f"sélection arête d'entrée refusée")
                    continue
                res, _brut292, _err292 = _cree_type10_282(_pt292)
                if res is None:
                    refus.append(f"{vue.get('nom')}[paires picking §292 {_lbl292}]: "
                                 f"AddSpecificDimension sans cote (picking {_kind292 or 'vide'}, "
                                 f"brut={_decrit(_brut292)}, err={_byref_val(_err292, 'int')!r})")
                    continue
                if _verifie_type10_282(vue, res, f"paires picking §292 {_lbl292}",
                                       f"paires picking §292 {_lbl292}"):
                    return True
            break  # kind ayant sélectionné : l'autre kind viserait la même arête
        return False

    def _essaie_paires285(vue, g):
        # §285 (terrain §284 test 5 : filtre dir levé sans effet,
        # diag plan4/plan6 inchangé, aucun « sdir ») : les lignes
        # exclues ont des extrémités (sinon la voie §283 les
        # aurait journalisées) et sortent avant le diag —
        # l'instrumentation « exclues » ci-dessus le confirmera.
        # La diagonale du chanfrein est une vraie arête : ses
        # extrémités sont des sommets de la vue. Paires de
        # sommets à distance modèle ≈ largeur attendue (prédicat
        # §275 sur la corde 3D), angle feuille diagonal ; pose
        # sur l'entité de la ligne joignant les deux sommets
        # (les deux à <0,05 mm, §290), patron §282,
        # vérification système stricte. Borné ≤8/vues.
        _pts285 = []
        for _pv285 in _points_geo291(g):  # §291 : sommets ∪ ends de lignes
            _ps285 = sheet_point_m(vue, tuple(_pv285))
            if _ps285 is None:
                continue
            _pts285.append((tuple(float(_pv285[k]) for k in range(3)), _ps285))
        _paires285 = []
        _ecartees290 = []  # §290 : paires proches des cibles, rejetées (diag terrain)
        for _i285 in range(len(_pts285)):
            for _j285 in range(_i285 + 1, len(_pts285)):
                _d285 = math.sqrt(sum((_pts285[_j285][0][k] - _pts285[_i285][0][k]) ** 2
                                      for k in range(3)))
                _dx285 = (_pts285[_j285][1][0] - _pts285[_i285][1][0]) * 1000.0
                _dy285 = (_pts285[_j285][1][1] - _pts285[_i285][1][1]) * 1000.0
                if math.hypot(_dx285, _dy285) <= 0.01:
                    continue
                _ag285 = math.degrees(math.atan2(abs(_dy285), abs(_dx285)))
                _pred285 = _cand_chamfrein_plan274(_d285, _largeurs)
                if _pred285 and 2.0 <= _ag285 <= 88.0:  # diagonale hors axes purs
                    _paires285.append((_d285, _ag285, _pts285[_i285], _pts285[_j285]))
                elif _pred285 or any(0.45 * _c290 <= _d285 <= 0.55 * _c290
                                     for _c290 in _largeurs):
                    # §290 (terrain §289 : plan4 sans aucune paire) :
                    # rejetée par l'angle, ou distance ≈ cible×échelle
                    # (points sommets restés en feuille brute à 1:2 :
                    # signature 3,54 au lieu de 7,07) — consigné au diag.
                    _ecartees290.append((round(_d285, 2), round(_ag285, 1)))
        if _ecartees290:  # §290 : preuve terrain des rejets proches des cibles
            journal.append(f"[dimxpert maison] chanfrein plan §290 paires écartées "
                           f"« {vue.get('nom')} » : {_ecartees290[:8]} "
                           f"(distance modèle mm, angle° feuille ; cible×0,5 = échelle feuille brute)")
        if not _paires285:
            return False
        journal.append(f"[dimxpert maison] chanfrein plan §285 paires de sommets "
                       f"« {vue.get('nom')} » : "
                       f"{[(round(_d285, 2), round(_a285, 1)) for _d285, _a285, _, _ in _paires285[:8]]} "
                       f"(longueur modèle mm, angle° feuille)")
        for _d285, _ag285, (_pm0, _ps0), (_pm1, _ps1) in _paires285[:8]:
            # §290 (terrain §289 : les créations plan2/3 venaient de
            # supports ne touchant qu'UN sommet) : le support doit
            # joindre les DEUX sommets de la paire — un end à
            # <0,05 mm de chacun. Distances d'appui journalisées.
            _sup285 = None
            _supd285 = None
            for _L285 in g.get("lignes") or []:
                _ends285 = _L285.get("ends")
                if not _ends285:
                    continue
                _d0_290 = min(sum((_e285[k] - _pm0[k]) ** 2 for k in range(3)) ** 0.5
                              for _e285 in _ends285)
                _d1_290 = min(sum((_e285[k] - _pm1[k]) ** 2 for k in range(3)) ** 0.5
                              for _e285 in _ends285)
                if _d0_290 < 0.05 and _d1_290 < 0.05:
                    _sup285 = _L285
                    _supd285 = (round(_d0_290, 3), round(_d1_290, 3))
                    break
            if _sup285 is None:  # §291 : repli support-droite (ligne coïncidente)
                for _L291 in g.get("lignes") or []:
                    if _L291.get("dir") is None or _L291.get("point") is None:
                        continue
                    _ok291 = True
                    for _pm291 in (_pm0, _pm1):
                        _rel291 = tuple(float(_pm291[k]) - float(_L291["point"][k])
                                        for k in range(3))
                        _t291 = sum(_rel291[k] * float(_L291["dir"][k]) for k in range(3))
                        _ec291 = math.sqrt(sum(
                            (_pm291[k] - (float(_L291["point"][k])
                                          + _t291 * float(_L291["dir"][k]))) ** 2
                            for k in range(3)))
                        if _ec291 >= 0.05:
                            _ok291 = False
                            break
                    if _ok291:
                        _sup285 = _L291
                        _supd285 = ("droite",)
                        break
            _pt285 = tuple((_ps0[k] + _ps1[k]) / 2.0 for k in range(len(_ps0)))
            if _sup285 is None:
                refus.append(f"{vue.get('nom')}[paires sommets §290]: aucun support "
                             f"joignant les deux sommets pour la paire {round(_d285, 2)} mm")
                # §292 : sans support ni droite (§§290-291 épuisés),
                # sélection de l'arête au point milieu de la paire.
                if _essaie_pick292(vue, g, _pm0, _pm1, _pt285, _d285):
                    return True
                continue
            journal.append(f"[dimxpert maison] chanfrein plan §290 paire "
                           f"{round(_d285, 2)} mm « {vue.get('nom')} » : support "
                           f"bi-sommets (distances {_supd285} mm)")  # §290 (piste 1)
            # §287 (terrain §285 : en arête seule, AddSpecificDimension
            # = None partout, paires comprises — le patron gagnant
            # §271 sélectionne l'arête diagonale ET une arête
            # d'entrée adjacente, arête seule ensuite).
            _adjs285 = []
            for _pm285 in (_pm0, _pm1):
                _adj285 = None
                _best285 = -1.0
                for _L285 in g.get("lignes") or []:
                    if _L285 is _sup285 or _L285.get("ent") is _sup285.get("ent") \
                            or not _L285.get("ends"):
                        continue
                    if min(sum((_e285[k] - _pm285[k]) ** 2 for k in range(3)) ** 0.5
                           for _e285 in _L285["ends"]) < 0.05:
                        _l285 = sum((_L285["ends"][1][k] - _L285["ends"][0][k]) ** 2
                                    for k in range(3)) ** 0.5
                        if _l285 > _best285:
                            _best285 = _l285
                            _adj285 = _L285
                _adjs285.append(_adj285)
            _seqs285 = []
            if _adjs285[0] is not None:
                _seqs285.append((_adjs285[0], "arête+entrée"))
            if _adjs285[1] is not None:
                _seqs285.append((_adjs285[1], "arête+entrée"))
            _seqs285.append((None, "arête seule"))
            for _adj285, _lbl285 in _seqs285:
                _activate_view(model, vue.get("nom"))
                _clear_sel(model)
                if _sup285.get("silh"):
                    _voie285 = _select_silh282(vue, _sup285["ent"])
                elif _select_ent(vue, _sup285["ent"], False, model):
                    _voie285 = "SelectEntity/_select_ent"
                else:
                    _voie285 = None
                if not _voie285:
                    refus.append(f"{vue.get('nom')}[paires sommets §287 {_lbl285}]: sélection support refusée")
                    continue
                if _adj285 is not None and not _select_ent(vue, _adj285["ent"], True, model):
                    refus.append(f"{vue.get('nom')}[paires sommets §287 {_lbl285}]: sélection arête d'entrée refusée")
                    continue
                res, _brut285, _err285 = _cree_type10_282(_pt285)
                if res is None:
                    refus.append(f"{vue.get('nom')}[paires sommets §287 {_lbl285}]: AddSpecificDimension sans cote "
                                 f"(voie {_voie285}, brut={_decrit(_brut285)}, "
                                 f"err={_byref_val(_err285, 'int')!r})")
                    continue
                if _verifie_type10_282(vue, res, f"paires sommets §287 {_lbl285}", f"paires sommets §287 {_lbl285}"):
                    return True
        return False

    def _essaie_recours282(vue, g):
        # §282 : voies de recours ordonnées dans une vue —
        # lignes sans extrémités (entités réelles) puis
        # silhouettes muettes (sélection Select4+View §282) ;
        # §285 : paires de sommets en dernier recours.
        return _essaie_sans_ends282(vue, g) or _essaie_muettes281(vue, g) \
            or _essaie_paires285(vue, g)

    def _essaie_muettes281(vue, g):
        # §281 : dernier recours borné — silhouettes visibles non
        # décodées de la vue (_silh_muets §203) essayées une à une
        # en cote chanfrein (type10), vérification système stricte
        # identique au patron natif ci-dessous, suppression si
        # fausse. Terrain §274 plan4 : l'arête diagonale du
        # coin-brisé 5 mm est absente des lignes récoltées
        # (aucun 7,07 mm au diag) et « 1 silhouette(s) sans
        # courbe » est journalisée sur cette vue.
        muets281 = list(g.get("_silh_muets") or [])[:8]
        if not muets281:
            return False
        _pt281 = None
        for _S281 in g.get("sommets") or []:
            if _S281.get("point") is not None:
                _pt281 = sheet_point_m(vue, tuple(_S281["point"]))
                break
        if _pt281 is None:
            for _L281 in g.get("lignes") or []:
                if _L281.get("ends"):
                    _pt281 = sheet_point_m(vue, tuple(_L281["ends"][0]))
                    break
        if _pt281 is None:
            journal.append(f"[dimxpert maison] chanfrein plan §281 : silhouettes "
                           f"muettes en « {vue.get('nom')} » mais aucun point de "
                           f"pose — ignorées")
            return False
        for _m281 in muets281:
            _activate_view(model, vue.get("nom"))
            _clear_sel(model)
            _voie282 = _select_silh282(vue, _m281)  # §282 : Select4+View d'abord
            if _voie282 is None:
                refus.append(f"{vue.get('nom')}[muette §281]: sélection "
                             f"silhouette refusée")
                continue
            res, _brut281, _err281 = _cree_type10_282(_pt281)  # §282 factorisé
            if res is None:
                refus.append(f"{vue.get('nom')}[muette §281]: "
                             f"AddSpecificDimension sans cote (voie {_voie282}, "
                             f"brut={_decrit(_brut281)}, "
                             f"err={_byref_val(_err281, 'int')!r})")
                continue
            if _verifie_type10_282(vue, res, "muette §281",
                                   "silhouette muette §281"):
                return True
        return False

    def _essaie_attaches302(vue, caps302):
        # §302 (reprise test 5) : entités attachées aux cotes
        # chanfrein importées, capturées au §248 avant suppression
        # (_attache_chamfrein302) — SolidWorks y désigne les arêtes
        # de SA propre cote, là où picking §292 (point milieu),
        # silhouettes muettes §281 et paires §285 échouaient.
        # Séquences : attaches dans l'ordre, ordre inverse, chaque
        # entité seule ; points : leader puis position d'annotation.
        # Même vérification système stricte (_verifie_type10_282).
        for _cap302 in caps302:
            _ents302 = [e for e in (_cap302.get("ents") or []) if e is not None]
            if not _ents302:
                # §305 (terrain §303/§304 : attaches vides partout,
                # count3=0 — doc 2021 : annotation sans géométrie
                # associée) : picking exact au point de leader de
                # la copie importée (EDGE puis vide), séquence
                # seule puis + arête d'entrée adjacente la plus
                # proche du leader en feuille. Borné : ≤2 points
                # × ≤2 kinds × ≤2 séquences ; vérification système
                # stricte inchangée (§282).
                _ext305 = _val(model, "Extension")
                _pts305 = [tuple(_cap302[_c305][:2]) for _c305 in ("pt", "pos")
                           if _cap302.get(_c305) is not None]
                if not _pts305:
                    continue
                _adj305 = None
                _g305 = geoms.get(id(vue)) if isinstance(geoms, dict) else None
                if _g305:
                    _dmin305 = None
                    for _L305 in _g305.get("lignes") or []:
                        for _e305 in _L305.get("ends") or []:
                            if _e305 is None:
                                continue
                            _pf305 = sheet_point_m(vue, tuple(_e305))
                            if _pf305 is None:
                                continue
                            _d305 = sum((_pf305[k] - _pts305[0][k]) ** 2
                                        for k in range(2)) ** 0.5
                            if _dmin305 is None or _d305 < _dmin305:
                                _dmin305, _adj305 = _d305, _L305
                    if _dmin305 is None or _dmin305 > 0.05:
                        _adj305 = None  # >50 mm feuille du leader : pas adjacente
                journal.append(f"[dimxpert maison] chanfrein plan §305 "
                               f"leader seul {_cap302.get('feature')} en "
                               f"« {vue.get('nom')} » : points={_pts305} "
                               f"— picking exact borné")
                for _pt305 in _pts305:
                    _sel305 = False
                    for _kind305 in ("EDGE", ""):
                        for _av305 in (False, True):
                            if _av305 and _adj305 is None:
                                continue
                            _activate_view(model, vue.get("nom"))
                            _clear_sel(model)
                            if not _pick_exact(_ext305, _pt305[0], _pt305[1],
                                               False, _kind305):
                                continue
                            _sel305 = True
                            if _av305 and not _select_ent(
                                    vue, _adj305["ent"], True, model):
                                continue
                            res, _brut305, _err305 = _cree_type10_282(_pt305)
                            if res is None:
                                refus.append(f"{vue.get('nom')}[§305 leader"
                                             f"{_kind305 or ' vide'}"
                                             f"{' +arête' if _av305 else ''}]: "
                                             f"AddSpecificDimension sans cote "
                                             f"(pt={_pt305}, "
                                             f"brut={_decrit(_brut305)}, "
                                             f"err={_byref_val(_err305, 'int')!r})")
                                continue
                            if _verifie_type10_282(vue, res, "§305 leader",
                                                   "§305 leader"):
                                return True
                        if _sel305:
                            break
                continue
            _pts302 = []
            for _cle302 in ("pt", "pos"):
                if _cap302.get(_cle302) is not None:
                    _pts302.append(tuple(_cap302[_cle302][:2]))
            if not _pts302:
                continue
            _seqs302 = [(_ents302, "attaches")]
            if len(_ents302) > 1:
                _seqs302.append((list(reversed(_ents302)), "attaches-inv"))
            for _e302 in _ents302:
                _seqs302.append(([_e302], "attache-seule"))
            journal.append(f"[dimxpert maison] chanfrein plan §302 attaches "
                           f"{_cap302.get('feature')} en « {vue.get('nom')} » : "
                           f"{len(_ents302)} entité(s), points={_pts302} — essais")
            for _seq302, _lbl302 in _seqs302:
                for _pt302 in _pts302:
                    _activate_view(model, vue.get("nom"))
                    _clear_sel(model)
                    _sel302 = True
                    for _i302, _e302 in enumerate(_seq302):
                        if _i302 == 0:
                            _ok302 = _select_ent(vue, _e302, False, model) \
                                or bool(_select_silh282(vue, _e302))
                        else:
                            _ok302 = _select_ent(vue, _e302, True, model)
                        if not _ok302:
                            _sel302 = False
                            break
                    if not _sel302:
                        refus.append(f"{vue.get('nom')}[§302 {_lbl302}]: sélection "
                                     f"entité(s) attachée(s) refusée "
                                     f"({_cap302.get('feature')})")
                        continue
                    res, _brut302, _err302 = _cree_type10_282(_pt302)
                    if res is None:
                        refus.append(f"{vue.get('nom')}[§302 {_lbl302}]: "
                                     f"AddSpecificDimension sans cote (pt={_pt302}, "
                                     f"brut={_decrit(_brut302)}, "
                                     f"err={_byref_val(_err302, 'int')!r})")
                        continue
                    if _verifie_type10_282(vue, res, f"§302 {_lbl302}",
                                           f"§302 {_lbl302}"):
                        return True
        return False

    _vues271 = sorted(vues or [], key=lambda v: 1 if v.get("coupe") else 0)
    for vue in _vues271:
        _caps302 = (geoms.get(("attaches302", id(vue))) or []) \
            if isinstance(geoms, dict) else []  # §302 : attaches §248
        _src302 = spec.get("source_feature")
        if _src302:
            _caps302 = [_c302 for _c302 in _caps302
                        if _c302.get("feature") == _src302]
        if _caps302 and _essaie_attaches302(vue, _caps302):
            return (True, vue, refus)
        g = geoms.get(id(vue))
        if not g:
            continue
        _cands271 = []
        _diag271 = []
        _n_rec281 = 0
        _excl271 = []  # §285 : raison d'exclusion de chaque ligne (terrain §284)
        for L in g["lignes"]:
            # §284 (terrain §283 test 5 plan4/plan6 : 14 lignes,
            # 8 au diag, aucune sans-ends dir+point journalisée)
            # : les lignes restantes ont des extrémités mais pas
            # de direction exploitable (LineParams muet) — le
            # prédicat §275 ne compare que la longueur 3D des
            # extrémités, la direction n'est pas requise. Seule
            # la reconstruction §281 (droite nécessaire) reste
            # bornée aux lignes avec dir+point.
            if L.get("dir") is None and not L.get("ends"):
                _excl271.append("dir-None sans-ends")  # §285
                continue
            if not L.get("ends"):
                if L.get("dir") is None or L.get("point") is None:
                    _excl271.append("sans-ends sans dir/pt")  # §285
                    continue
                # §281 : ligne sans extrémités récoltées
                # (GetStartVertex muet, fréquent en auxiliaire) :
                # extrémités = sommets de la vue sur la droite —
                # borné à ce patron, copie de la ligne.
                _sur281 = []
                for _S281 in g.get("sommets") or []:
                    _pv281 = _S281.get("point")
                    if _pv281 is None:
                        continue
                    _rel281 = tuple(float(_pv281[k]) - float(L["point"][k])
                                    for k in range(3))
                    _t281 = sum(_rel281[k] * float(L["dir"][k]) for k in range(3))
                    _ec281 = math.sqrt(sum(
                        (_pv281[k] - (float(L["point"][k])
                                      + _t281 * float(L["dir"][k]))) ** 2
                        for k in range(3)))
                    if _ec281 < 0.05:
                        _sur281.append((_t281, tuple(float(_pv281[k])
                                                     for k in range(3))))
                if len(_sur281) >= 2:
                    _sur281.sort(key=lambda _x281: _x281[0])
                    if _sur281[-1][0] - _sur281[0][0] > 0.1:
                        L = dict(L)
                        L["ends"] = (_sur281[0][1], _sur281[-1][1])
                        _n_rec281 += 1
                if not L.get("ends"):
                    _excl271.append("sans-ends non reconstruite")  # §285
                    continue
            _lgmod271 = math.sqrt(sum((float(L["ends"][1][k])
                                       - float(L["ends"][0][k])) ** 2
                                      for k in range(3)))
            # §287 (terrain §285 : TOUTES les exclues sont des
            # « ends coïncidentes ») : mêmes extrémités lues aux
            # deux bouts — si dir+point sont valides, reconstruire
            # les extrémités depuis les sommets de la vue sur la
            # droite (patron §281) : la ligne redevient candidate
            # normale du patron §271 (arête+entrée d'abord).
            if _lgmod271 <= 0.01 and L.get("dir") is not None \
                    and L.get("point") is not None:
                _sur287 = []
                for _pv287 in _points_geo291(g):  # §291 : sommets ∪ ends de lignes
                    _rel287 = tuple(float(_pv287[k]) - float(L["point"][k])
                                    for k in range(3))
                    _t287 = sum(_rel287[k] * float(L["dir"][k]) for k in range(3))
                    _ec287 = math.sqrt(sum(
                        (_pv287[k] - (float(L["point"][k])
                                      + _t287 * float(L["dir"][k]))) ** 2
                        for k in range(3)))
                    if _ec287 < 0.05:
                        _sur287.append((_t287, tuple(float(_pv287[k])
                                                     for k in range(3))))
                if len(_sur287) >= 2:
                    _sur287.sort(key=lambda _x287: _x287[0])
                    if _sur287[-1][0] - _sur287[0][0] > 0.1:
                        L = dict(L)
                        L["ends"] = (_sur287[0][1], _sur287[-1][1])
                        _n_rec281 += 1
                        _lgmod271 = math.sqrt(sum(
                            (float(L["ends"][1][k])
                             - float(L["ends"][0][k])) ** 2
                            for k in range(3)))
            _p0 = sheet_point_m(vue, tuple(L["ends"][0]))
            _p1 = sheet_point_m(vue, tuple(L["ends"][1]))
            if _p0 is None or _p1 is None:
                _excl271.append("sheet None")  # §285
                continue
            _dx271 = (_p1[0] - _p0[0]) * 1000.0
            _dy271 = (_p1[1] - _p0[1]) * 1000.0
            _lg271 = math.hypot(_dx271, _dy271)
            if _lgmod271 <= 0.01:
                _excl271.append("ends coïncidentes")  # §285
                continue
            _angl271 = math.degrees(math.atan2(abs(_dy271), abs(_dx271)))
            _diag271.append((round(_lgmod271, 2), round(_lg271, 2),
                             round(_angl271, 1)))
            # §273/§274 : longueur MODÈLE vraie + arête bien vue
            # dans la vue (les auxiliaires apparentent en feuille :
            # terrain §272 candidat 6,5 mm feuille ; §274 ratio).
            if not _cand_chamfrein_plan274(_lgmod271, _largeurs):
                continue
            _cands271.append((L, (_p0, _p1), _lgmod271, _angl271))
        journal.append(f"[dimxpert maison] chanfrein plan diag « {vue.get('nom')} » : "
                       f"(longueur vue, longueur feuille, angle°)={_diag271[:40]}")  # §273 ; §287 : diag complet
        if _excl271:  # §285 : pourquoi les autres lignes sont hors diag
            journal.append(f"[dimxpert maison] chanfrein plan exclues « {vue.get('nom')} » : {_excl271}")
        if _n_rec281:  # §281 : preuve terrain des reconstruites
            journal.append(f"[dimxpert maison] chanfrein plan §281 : {_n_rec281} ligne(s) "
                           f"reconstruite(s) depuis les sommets (§281/§287) "
                           f"en « {vue.get('nom')} »")
        if _cands271:  # §272 : diagnostic systématique des candidats retenus
            journal.append(f"[dimxpert maison] chanfrein plan candidats « {vue.get('nom')} » : "
                           f"(longueur vue, angle° feuille, dir)="
                           f"{[(round(_lg_c271, 2), round(_ag_c271, 1), 'sdir' if _l_c271.get('dir') is None else 'dir') for _l_c271, _se_c271, _lg_c271, _ag_c271 in _cands271]}")  # §284 : 'sdir' = sans direction (§283)
        if not _cands271:
            journal.append(f"[dimxpert maison] chanfrein plan natif refusé : aucun segment diagonal "
                           f"(jambe {leg}, angle {ang}) en « {vue.get('nom')} » "
                           f"(lignes={len(g['lignes'])}, (longueur vue, longueur feuille, angle°)={_diag271[:12]})")
            if _essaie_recours282(vue, g):  # §282 : sans-ends puis muettes
                return (True, vue, refus)
            continue
        for _diag_l271, (_sp0, _sp1), _lg_c271, _ag_c271 in _cands271:
            _adj271 = []
            for _bout271 in _diag_l271["ends"]:
                _adj_b271 = None
                _best_adj271 = -1.0
                for _L2 in g["lignes"]:
                    if _L2 is _diag_l271 or _L2.get("ent") is _diag_l271.get("ent") \
                            or not _L2.get("ends"):
                        continue
                    if min(sum((_e[k] - _bout271[k]) ** 2
                               for k in range(3)) ** 0.5
                           for _e in _L2["ends"]) < 0.05:
                        _l2len271 = sum((_L2["ends"][1][k] - _L2["ends"][0][k]) ** 2
                                        for k in range(3)) ** 0.5
                        if _l2len271 > _best_adj271:  # §272 : arête d'entrée = plus longue incidente
                            _best_adj271 = _l2len271
                            _adj_b271 = _L2
                _adj271.append(_adj_b271)
            _seqs271 = []  # §272 : paires d'abord (arête seule = sans cote aux terrains §271/§272)
            if _adj271[0] is not None:
                _seqs271.append((_diag_l271, _adj271[0], "arête+entrée"))
            if _adj271[1] is not None:
                _seqs271.append((_diag_l271, _adj271[1], "arête+entrée"))
            _seqs271.append((_diag_l271, None, "arête seule"))
            _pt271 = ((_sp0[0] + _sp1[0]) / 2.0, (_sp0[1] + _sp1[1]) / 2.0)
            for _g271, _l271, _lbl271 in _seqs271:
                _activate_view(model, vue.get("nom"))
                _clear_sel(model)
                if not _select_ent(vue, _g271["ent"], False, model):
                    refus.append(f"{vue.get('nom')}[plan {_lbl271}]: sélection arête chanfrein refusée")
                    continue
                if _l271 is not None and not _select_ent(vue, _l271["ent"], True, model):
                    refus.append(f"{vue.get('nom')}[plan {_lbl271}]: sélection arête d'entrée refusée")
                    continue
                res = None
                _err271 = _byref_int()
                _brut_ext271 = _brut_doc271 = None
                _lbl_done271 = _lbl271
                for _off271 in (0.0, 0.01):
                    if res is not None:
                        break
                    for _env271 in (_ext_typee(_val(model, "Extension")),
                                    _dynamique(_val(model, "Extension")), model):
                        _err271 = _byref_int()
                        _brut271 = _call(_env271, "AddSpecificDimension",
                                         _pt271[0] + _off271, _pt271[1] + _off271,
                                         0.0, 10, _err271)
                        res = _flex_dim(_brut271)
                        if _env271 is model:
                            _brut_doc271 = _brut271
                        else:
                            _brut_ext271 = _brut271
                        if res is not None:
                            _lbl_done271 += f" dép{_off271:g}"
                            break
                if res is None:
                    refus.append(f"{vue.get('nom')}[plan {_lbl_done271}]: AddSpecificDimension sans cote "
                                 f"(brut ext={_decrit(_brut_ext271)} doc={_decrit(_brut_doc271)} "
                                 f"err={_byref_val(_err271, 'int')!r} ; création refusée, variante suivante)")
                    continue
                _dim271 = _call(res, "GetDimension2", 0)
                if _dim271 is None:
                    _dim271 = _call(res, "GetDimension")
                _l_sys271 = _a_sys271 = None
                if _dim271 is not None:
                    _lv271 = _byref_double()
                    _av271 = _byref_double()
                    _raw271 = _call(_dim271, "GetSystemChamferValues", _lv271, _av271)
                    _l_sys271 = _byref_val(_lv271, "double")
                    _a_sys271 = _byref_val(_av271, "double")
                    if isinstance(_raw271, (list, tuple)) and _raw271:
                        _fl271 = [v for v in _raw271[1:] if isinstance(v, (int, float))]
                        if len(_fl271) >= 2:
                            _l_sys271, _a_sys271 = _fl271[0], _fl271[1]
                        elif len(_fl271) == 1 and _a_sys271 is None:
                            _l_sys271 = _fl271[0]
                    if isinstance(_a_sys271, (int, float)):
                        _a_sys271 = math.degrees(float(_a_sys271))
                val = _dim_value(res)
                nums = _numbers_in_text(res)
                ok_val = val is not None and abs(val - float(leg)) <= TOL_LEC
                ok_txt = any(abs(n - float(leg)) <= 0.05 for n in nums) and (
                    not ang or any(abs(n - float(ang)) <= 0.1 for n in nums))
                ok_sys = isinstance(_l_sys271, (int, float)) \
                    and abs(float(_l_sys271) * 1000.0 - float(leg)) <= TOL_LEC \
                    and (not ang or (isinstance(_a_sys271, (int, float))
                                     and abs(float(_a_sys271) - float(ang)) <= 0.1))
                if ok_sys or (ok_val and ok_txt):
                    journal.append(f"[dimxpert maison] chanfrein plan natif posé dans « {vue.get('nom')} » "
                                   f"[{_lbl_done271}, valeurs système pilotées={(_l_sys271, _a_sys271)}, "
                                   f"{val} relue fraction, textes={nums}]")
                    _clear_sel(model)
                    return (True, vue, refus)
                sup, det_sup = delete_dim(model, vue, res)
                _clear_sel(model)
                refus.append(f"{vue.get('nom')}[plan {_lbl_done271}]: valeur relue {val}, textes {nums}, "
                             f"système={(_l_sys271, _a_sys271)} (jambe {leg}, angle {ang}) ; "
                             f"supprimée={sup} ; {det_sup[:1500]}")
                journal.append(f"[dimxpert maison] chanfrein plan natif refusé : {refus[-1]}")
                if not sup:
                    journal.append(f"[dimxpert maison] arrêt chanfrein {label} : cote native fausse "
                                   f"NON supprimable — {refus[-1]} — arrêt global.")
                    raise PoseAbort
        if _essaie_recours282(vue, g):  # §282 : sans-ends puis muettes
            return (True, vue, refus)
    return (False, None, refus)


def try_addchamferdim(model, spec, face, vues, geoms, journal, label):
    """§245 : seconde cote chanfrein de la référence (deux type10
    45° en principale) — bêtement le patron EXP §228 qui a créé
    RD30 : sélection fraîche génératrice + arête d'entrée,
    AddChamferDim, vérification type10 + valeur d'angle relue
    (rad×1000 : postanalyse 785.398… pour 45°). Aucun texte écrit
    (slots vides dans la référence), aucun repli jambe/embouchure."""
    if face is None:
        return (False, None, [])
    axe = _axis_of(spec, face)
    orig = _origin_of(face)
    rmin, rmax, leg_ax = _cone_band(spec, face, axe)
    if rmin is None or not leg_ax:
        return (False, None, [])
    ang = spec.get("angle_deg")
    if not isinstance(ang, (int, float)) and isinstance(face.get("half_angle_rad"), (int, float)):
        ang = math.degrees(float(face["half_angle_rad"]))
    if not isinstance(ang, (int, float)):
        return (False, None, [])
    cos_h = math.cos(math.radians(float(ang)))
    attendu = math.radians(float(ang)) * 1000.0
    tolval = max(TOL_LEC, abs(attendu) * 1e-4)
    refus = []

    def _radio245(L):
        if L.get("ends"):
            return sum(_dist_pt_axe(e, orig, axe) for e in L["ends"]) / len(L["ends"])
        return _dist_pt_axe(L["point"], orig, axe)

    for vue in _view_order(vues, bool(spec.get("interne")), axe):
        if vue.get("coupe") and not spec.get("interne"):
            continue  # §188/§245 : référence en vue principale
        g = geoms.get(id(vue))
        if not g:
            continue
        gen = None
        for L in g["lignes"]:
            if L.get("dir") is None:
                continue
            if abs(abs(_dot(L["dir"], axe)) - cos_h) > 0.08:
                continue
            if rmin - 0.12 <= _radio245(L) <= rmax + 0.12:
                gen = L
                break
        if gen is None or not gen.get("ends"):
            continue
        lead = None
        _cands_lead = []
        for _L in g["lignes"]:
            if _L is gen or _L.get("dir") is None or not _L.get("ends"):
                continue
            _dmin_lead = min(
                (sum((_e[k] - _g0[k]) ** 2 for k in range(3)) ** 0.5
                 for _e in _L["ends"] for _g0 in gen["ends"]),
                default=1e9)
            if _dmin_lead < 0.05:
                _axial_lead = abs(abs(_dot(_L["dir"], axe)) - 1.0) < 0.1
                _cands_lead.append((0 if _axial_lead else 1, _L))
        if _cands_lead:
            _cands_lead.sort(key=lambda _t: _t[0])
            lead = _cands_lead[0][1]
        if lead is None:
            refus.append(f"{vue.get('nom')}[AddChamferDim §245]: arête d'entrée introuvable")
            continue
        pt_modele = tuple((gen["ends"][0][k] + gen["ends"][1][k]) / 2.0 for k in range(3))
        pt = sheet_point_m(vue, pt_modele)
        if pt is None:
            continue
        _activate_view(model, vue.get("nom"))
        _clear_sel(model)
        if not _select_ent(vue, gen["ent"], False, model) \
                or not _select_ent(vue, lead["ent"], True, model):
            refus.append(f"{vue.get('nom')}[AddChamferDim §245]: sélection refusée")
            continue
        res = _flex_dim(_call(_doc_dessin(model), "AddChamferDim", pt[0], pt[1], 0.0))
        _clear_sel(model)
        if res is None:
            refus.append(f"{vue.get('nom')}[AddChamferDim §245]: créée None/refusée")
            continue
        val = _dim_value(res)
        typ = _val(res, "Type2")
        if typ == 10 and val is not None and abs(val - attendu) <= tolval:
            journal.append(f"[dimxpert maison] chanfrein AddChamferDim §245 posé dans "
                           f"« {vue.get('nom')} » [{label}, type={typ}, {val!r} relue "
                           f"(angle {ang}°)]")
            return (True, vue, refus)
        sup, det_sup = delete_dim(model, vue, res)
        refus.append(f"{vue.get('nom')}[AddChamferDim §245]: type={typ} valeur {val!r} "
                     f"!= angle {ang}° ({attendu:.3f}) ; supprimée={sup}")
        if not sup:
            raise PoseAbort
    return (False, None, refus)


# ---------------------------------------------------------------------------
# Pose d'une cote (boucle DimXpert : sélection -> création -> relecture)
# ---------------------------------------------------------------------------

def pose_spec(model, spec, face, vues, geoms, journal):
    kind = str(spec.get("kind") or "")
    label = _label_of(spec)
    valeur = spec.get("value_mm")
    refus = []
    _diag_c = []
    if kind == "chamfer":
        if spec.get("planar"):  # §271 : chanfrein prismatique, faces planes
            try:
                ok_pl, vue_pl, refus_pl = try_planar_chamfer(
                    model, spec, vues, geoms, journal, label)
            except PoseStop:
                return (False, None)
            refus.extend(refus_pl)
            if ok_pl:
                if refus:
                    journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:3])})")
                return (True, vue_pl)
            journal.append(f"[dimxpert maison] non posée : {label} — (chanfrein plan §271 sans création conforme"
                           + (f" : {'; '.join(refus[:4])}" if refus else "") + ")")
            return (False, None)
        if spec.get("double_chamfer"):  # §245 : 2e type10 de la référence
            try:
                ok_dc, vue_dc, refus_dc = try_addchamferdim(
                    model, spec, face, vues, geoms, journal, label)
            except PoseStop:
                return (False, None)
            refus.extend(refus_dc)
            if ok_dc:
                if refus:
                    journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:3])})")
                return (True, vue_dc)
            journal.append(f"[dimxpert maison] non posée : {label} (seconde cote "
                           f"chanfrein §245 AddChamferDim sans création conforme)")
            return (False, None)
        try:
            ok_nat, vue_nat, refus_nat = try_native_chamfer(model, spec, face, vues, geoms, journal, label)
        except PoseStop:
            return (False, None)
        refus.extend(refus_nat)
        if ok_nat:
            if refus:
                journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:3])})")
            return (True, vue_nat)
        # §308 (terrain campagne §307, 3511/3521 : natif sans
        # génératrice récoltée, repli sans candidat — position §302
        # capturée mais leader=None) : attaches de la copie importée
        # (§302 entités / §305 leader seul) AVANT le repli géométrique.
        try:
            ok_att, vue_att, refus_att = _essaie_attaches302_conique(
                model, spec, face, vues, geoms, journal, label)
        except PoseStop:
            return (False, None)
        refus.extend(refus_att)
        if ok_att:
            if refus:
                journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:3])})")
            return (True, vue_att)
        cands = _cands_chanfrein_fallback(spec, face, vues, geoms)
        if not cands:
            journal.append(f"[dimxpert maison] chanfrein repli {label} : aucun candidat "
                           f"(jambe {spec.get('leg_mm') or spec.get('axial_mm')} mm, "
                           f"angle {spec.get('angle_deg')})")
        attendu_defaut = float(spec.get("mouth_diameter_mm") or valeur or 0)
    elif kind == "thread":
        _drill = spec.get("drill_diameter_mm")
        _dia_face = _nombre((face or {}).get("diameter_mm")) if face else None
        if spec.get("interne") and isinstance(_drill, (int, float)) and _drill > 0:
            valeur = float(_drill)
        elif spec.get("interne") and _dia_face is not None and _dia_face > 0:
            valeur = float(_dia_face)
        elif spec.get("nominal_mm"):
            valeur = float(spec["nominal_mm"])
        # §188 : d'abord la représentation cosmétique du taraudage
        # (Ø majeur nominal), repli ensuite sur le foret Ø3,3.
        cands = _cands_thread_cosmetic(spec, face, vues, geoms) \
            if spec.get("interne") else []
        _cands_dia244 = list(_cands_diametre(spec, face, vues, geoms, valeur,
                                      "lineaire_radial", diag=_diag_c))
        # §244 (retour utilisateur : « tout est déjà donné » dans
        # le journal EXP, « tu ne peux pas bêtement appliquer
        # ça ») : les cotes Ø15/Ø10/M6 gardées du journal EXP
        # naissent en Add{H,V}Dimension2 LINÉAIRE sur la paire
        # de génératrices — jamais en diamètre sur le cercle,
        # qui impose le <MOD-DIAM> dans le texte. Pour une
        # désignation filetage : paire d'abord (bêtement, comme
        # le journal), cercle en repli seulement.
        _cands_dia244.sort(key=lambda _c244: 0 if _c244.get("tag") == "paire" else 1)
        cands += _cands_dia244
        attendu_defaut = float(valeur)
    elif kind == "diameter_profil" or (kind == "overall" and "Ø" in str(spec.get("label") or "")):
        cands = _cands_diametre(spec, face, vues, geoms, valeur, "diametre",
                                diag=_diag_c)
        attendu_defaut = float(valeur)
    elif kind == "radius":
        cands = _cands_rayon(vues, geoms, valeur, bool(spec.get("interne")))
        attendu_defaut = float(valeur)
    elif kind in ("turned_segment", "overall"):
        cands = _cands_axial(spec, face, vues, geoms, valeur)
        attendu_defaut = float(valeur)
    else:
        journal.append(f"[dimxpert maison] non posée : {label} (type « {kind} » non géré)")
        return (False, None)

    # §189 : taraudage interne d'abord par picking cosmétique aux
    # coordonnées (les lignes Ø majeur ne sont pas récoltées).
    if kind == "thread" and spec.get("interne"):
        ok_pick, vue_pick = pose_thread_cosmetic_pick(model, spec, face, vues,
                                                      geoms, journal)
        if ok_pick:
            return (True, vue_pick)

    essais = 0
    for cand in cands:
        # §188 : hors coupe sauf fonction exclusive à la coupe
        # (les candidats coupe sont sautés sans consommer d'essai).
        if cand["vue"].get("coupe") and not _coupe_autorisee(spec):
            continue
        if essais >= 8 and not POSE_TOUT:  # §227 EXP : plafond levé
            break
        essais += 1
        vue = cand["vue"]
        attendu = float(cand.get("attendu", attendu_defaut))
        ok, det, val, res = create_dim(model, vue, cand["ents"], cand["reps"], cand["mode"])
        if not ok:
            refus.append(f"{vue.get('nom')}[{cand['tag']}]: {det}")
            continue
        if val is None or abs(val - attendu) > TOL_LEC + 1e-9:
            sup, det_sup = delete_dim(model, vue, res)
            _clear_sel(model)
            refus.append(f"{vue.get('nom')}[{cand['tag']} via {det}]: valeur relue {val} != {attendu} ; "
                         f"supprimée={sup} ; {det_sup[:1500]}")
            if not sup:
                journal.append(f"[dimxpert maison] arrêt {label} : cote fausse NON supprimable en "
                               f"« {vue.get('nom')} » — {refus[-1]} — arrêt global.")
                raise PoseAbort
            continue
        ok_t, det_t = apply_text(res, spec, cand)
        if not ok_t:
            sup, det_sup = delete_dim(model, vue, res)
            _clear_sel(model)
            refus.append(f"{vue.get('nom')}[{cand['tag']} via {det}]: {det_t} ; "
                         f"supprimée={sup} ; {det_sup[:1500]}")
            if not sup:
                journal.append(f"[dimxpert maison] arrêt {label} : cote au texte refusé NON supprimable "
                               f"en « {vue.get('nom')} » — {refus[-1]} — arrêt global.")
                raise PoseAbort
            continue
        vue["rang"] = int(vue.get("rang") or 0) + 1
        _clear_sel(model)
        journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                       f"[{det}, {val:.2f} mm relue ; {det_t} ; entités sélectionnées]")
        if refus:
            journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:6])})")
        return (True, vue)
    if _diag_c:
        journal.append(f"[dimxpert maison] candidats {label} (aucun retenu) : "
                       + " ; ".join(_diag_c)[:500])
    journal.append(f"[dimxpert maison] non posée : {label} — "
                   + (f"({'; '.join(refus[:8])})" if refus else "(aucune entité mesurée à la valeur)"))
    return (False, None)


def _ext_typee(ext):
    """§204 : enveloppe typée IModelDocExtension (forme prouvée par
    la récolte : SelectByID2 vue accepté tel quel). Terrain §203 :
    plan déjà ouvert au lancement -> Extension dynamique seule,
    SelectByID2 en type mismatch (arg callout) partout — pickings
    muets et suppression d'une fausse cote impossible (arrêt
    global). La forme typée passe en tête des voies."""
    if ext is None:
        return None
    return _cast_typed(ext, "IModelDocExtension") or ext


def _pick(ext, x_m, y_m, append):
    ext = _ext_typee(ext)
    pts = [(float(x_m), float(y_m))]
    for dx, dy in ((0.0008, 0.0), (-0.0008, 0.0), (0.0, 0.0008), (0.0, 0.0008), (0.0, -0.0008)):
        pts.append((float(x_m) + dx, float(y_m) + dy))
    # §192 : type vide en dernier recours (les lignes cosmétiques
    # ne sont pas des arêtes de modèle — terrain §191 : 0 sélection).
    for kind in ("EDGE", "VERTEX", ""):
        for px, py in pts:
            try:
                if bool(ext.SelectByID2("", kind, px, py, 0.0, bool(append), 0, _callout_null(), 0)):
                    return True
            except Exception:
                continue
    return False


def _pick_exact(ext, x_m, y_m, append, kind=""):
    """§199 : picking au point exact, type vide seulement — les
    lignes cosmétiques (annotation) ne sont pas des EDGE/VERTEX ;
    le _pick générique, qui essaie EDGE d'abord (avec offsets),
    peut accrocher la génératrice voisine à 1,2 mm feuille
    (terrain §198 longueur M6 : cote 24,8 créée sur les voisines,
    relue puis supprimée).
    §203 : kind paramétrable — terrain §202, au milieu du segment
    le type vide prenait la génératrice réelle voisine (foret
    11,5) : essai en type ANNOTATION explicite."""
    ext = _ext_typee(ext)
    try:
        return bool(ext.SelectByID2("", kind, float(x_m), float(y_m), 0.0,
                                    bool(append), 0, _callout_null(), 0))
    except Exception:
        return False


def pose_thread_cosmetic_pick(model, spec, face, vues, geoms, journal):
    """Taraudage interne sur la représentation cosmétique par
    picking aux coordonnées (§189) : les lignes cosmétiques au
    Ø majeur ne sont pas récoltées comme entités (terrain §188 :
    aucun candidat « cosmetique », repli foret) — sélection par
    points feuille aux stations bouche/profondeur du modèle au
    rayon nominal/2, comme la longueur filetée externe.
    Valeur relue = nominal exigée, littéral ensuite."""
    label = _label_of(spec)
    nominal = _nombre(spec.get("nominal_mm")) or _nombre(spec.get("value_mm"))
    depth = _nombre(spec.get("depth_mm"))
    if not nominal or not depth:
        journal.append(f"[dimxpert maison] taraudage cosmétique picking impossible : "
                       f"nominal={nominal} profondeur={depth} (repli foret)")
        return (False, None)
    if face is None:
        return (False, None)
    axe = _axe_signe_schema(_axis_of(spec, face))
    orig = _origin_of(face)
    a_f, b_f = spec.get("station_a_mm"), spec.get("station_b_mm")
    if not isinstance(a_f, (int, float)) or not isinstance(b_f, (int, float)):
        a_f, b_f = _intervalle_axial(face, axe)
    if b_f < a_f:
        a_f, b_f = b_f, a_f
    segments = [(a_f, a_f + depth), (b_f, b_f - depth)]
    # §193 : paires diamétrales à station fixe (bouche et fond du
    # filetage), points de part et d'autre de l'axe — les anciens
    # couples axiaux du même côté re-sélectionnaient la même ligne
    # (terrain §192 : 8 sélections p0, aucune paire complétée).
    # §192 diagnostic récolte : les génératrices au rayon nominal
    # figurent-elles parmi les entités récoltées ? (terrain §191 :
    # picking par points = 0 sélection ; candidats « cosmetique »
    # vides dès §188 — les lignes cosmétiques sont-elles hors
    # récolte swSelEDGES, ou le picking par points les manque ?)
    for vue in _view_order(vues, True, axe):
        g = geoms.get(id(vue)) if geoms else None
        if not g:
            continue
        la = _lignes_axiales(g, axe)
        rayons: dict = {}
        for L in la:
            if not L.get("point"):
                continue
            rr = round(_dist_pt_axe(L["point"], orig, axe), 2)
            rayons[rr] = rayons.get(rr, 0) + 1
        journal.append(
            f"[dimxpert maison] taraudage cosmétique récolte "
            f"« {vue.get('nom')} » : {len(la)} génératrice(s) axiale(s), "
            f"rayons(mm)={dict(sorted(rayons.items()))} "
            f"(cible r={float(nominal) / 2.0:g})")
    ext = _val(model, "Extension")
    r = float(nominal) / 2.0
    nb_pick_ok = 0
    nb_paires = 0
    nb_dim_none = 0
    for vue in _view_order(vues, True, axe):
        mat = vue.get("mat")
        if mat is None:
            continue
        for v_rad in (tuple(mat[1]), tuple(mat[0])):
            v_rad = _unit(v_rad)
            if v_rad is None:
                continue
            for s in (a_f, b_f):
                for sg0, sg1 in ((1.0, -1.0),):
                    p0m = tuple(_point_sur_axe(axe, orig, s)[k] + sg0 * r * v_rad[k]
                                for k in range(3))
                    p1m = tuple(_point_sur_axe(axe, orig, s)[k] + sg1 * r * v_rad[k]
                                for k in range(3))
                    sp0 = sheet_point_m(vue, p0m)
                    sp1 = sheet_point_m(vue, p1m)
                    if sp0 is None or sp1 is None:
                        continue
                    _activate_view(model, vue.get("nom"))
                    _clear_sel(model)
                    p0_ok = _pick(ext, sp0[0], sp0[1], False)
                    if p0_ok:
                        nb_pick_ok += 1
                    if not p0_ok:
                        continue
                    if not _pick(ext, sp1[0], sp1[1], True):
                        continue
                    nb_paires += 1
                    # §196 : dire ce qui est réellement sélectionné
                    # (terrain §195 : paire complète mais cote None —
                    # lignes cosmétiques ? voisines ? sommets ?).
                    sel_mgr = _val(model, "SelectionManager")
                    infos_sel = []
                    sel_objs = []
                    # §199 : GetSelectedObject6(index, marque) —
                    # sans la marque (-1, patron harvest §176)
                    # l'appel rendait None : le diagnostic §196
                    # affichait None/None sur une sélection réelle.
                    # §200 : terrain §199, l'indice 2 rendait None
                    # (indexation 0-based ?) — collecte 1, 2, 0 et
                    # garde les objets non None, dans cet ordre.
                    for _i in (1, 2, 0):
                        _obj_sel = _essai(sel_mgr, "GetSelectedObject6", _i, -1)[0] \
                            if sel_mgr is not None else None
                        if _obj_sel is not None:
                            sel_objs.append(_obj_sel)
                    infos_sel = [f"{_decrit(o)}/{_texte(_val(o, 'Name'))}"
                                 for o in sel_objs]
                    journal.append(
                        f"[dimxpert maison] taraudage cosmétique paire sélectionnée "
                        f"dans « {vue.get('nom')} » : sp0=({sp0[0] * 1000:.2f},"
                        f"{sp0[1] * 1000:.2f}) sp1=({sp1[0] * 1000:.2f},"
                        f"{sp1[1] * 1000:.2f}) mm sélections={infos_sel}")
                    fn = "AddVerticalDimension2" if abs(sp1[1] - sp0[1]) >= abs(sp1[0] - sp0[0]) \
                        else "AddHorizontalDimension2"
                    res = _flex_dim(_call(model, fn, sp1[0], sp1[1], 0.0))
                    if res is None:
                        # §196 : même repli que create_dim (prouvé terrain).
                        res = _flex_dim(_call(model, "AddDimension2", sp1[0], sp1[1], 0.0))
                    if res is None and len(sel_objs) >= 2:
                        # §199 : la sélection par nom de point peut ne
                        # pas porter le contexte de vue qu'exige la
                        # création (terrain §198 : pair complète,
                        # création None) — re-sélectionner les objets
                        # pris via _select_ent (Select4+SelectData.View
                        # de create_dim) et retenter une fois.
                        _clear_sel(model)
                        _activate_view(model, vue.get("nom"))
                        if (_select_ent(vue, sel_objs[0], False, model)
                                and _select_ent(vue, sel_objs[1], True, model)):
                            res = _flex_dim(_call(model, fn, sp1[0], sp1[1], 0.0))
                            if res is None:
                                res = _flex_dim(_call(model, "AddDimension2", sp1[0], sp1[1], 0.0))
                        journal.append(
                            f"[dimxpert maison] taraudage cosmétique ré-essai "
                            f"re-sélection dans « {vue.get('nom')} » : "
                            f"{'créée' if res is not None else 'None'}")
                    if res is None:
                        nb_dim_none += 1
                        continue
                    val = _dim_value(res)
                    if val is None or abs(val - float(nominal)) > TOL_LEC + 1e-9:
                        sup, det_sup = delete_dim(model, vue, res)
                        _clear_sel(model)
                        journal.append(
                            f"[dimxpert maison] taraudage cosmétique refusé : "
                            f"{vue.get('nom')} valeur relue {val} != {nominal} ; "
                            f"supprimée={sup} ; {det_sup[:1500]}")
                        if not sup:
                            journal.append(f"[dimxpert maison] arrêt {label} : fausse cote "
                                           f"NON supprimable — arrêt global.")
                            raise PoseAbort
                        continue
                    ok_t, det_t = apply_text(res, spec,
                                             {"tag": "cosmetique-pick",
                                              "mode": "lineaire_radial"})
                    if not ok_t:
                        sup, det_sup = delete_dim(model, vue, res)
                        _clear_sel(model)
                        journal.append(
                            f"[dimxpert maison] taraudage cosmétique refusé : "
                            f"{vue.get('nom')} {det_t} ; supprimée={sup} ; {det_sup[:1500]}")
                        if not sup:
                            journal.append(f"[dimxpert maison] arrêt {label} : fausse cote "
                                           f"NON supprimable — arrêt global.")
                            raise PoseAbort
                        continue
                    _clear_sel(model)
                    journal.append(
                        f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                        f"[cosmétique picking Ø{_fmt(nominal)} aux stations du modèle, "
                        f"{val:.2f} mm relue ; {det_t} ; entités sélectionnées]")
                    return (True, vue)
    journal.append(f"[dimxpert maison] taraudage cosmétique picking sans sélection "
                   f"(r={r:g} mm, stations {a_f:g}..{b_f:g} prof={depth:g}, "
                   f"sélections={nb_pick_ok} paires={nb_paires} "
                   f"dimNone={nb_dim_none}) ; repli foret")
    return (False, None)


def pose_thread_length(model, spec, face, vues, geoms, journal, vue_pref=None,
                       interne=False):
    """Longueur filetée externe (vue principale, §188) ou, si
    interne, profondeur de taraudage (§202 : coupe d'abord,
    segment cosmétique au Ø majeur nominal) — mêmes voies
    (stations, segment en milieu, duo), valeur relue exigée."""
    _nom = "profondeur taraudage" if interne else "longueur filetage"
    label = _label_of(spec)
    valeur = float(spec.get("value_mm") or 0)
    nominal = float(spec.get("nominal_mm") or 0)
    refus = []
    if face is None or not valeur:
        journal.append(f"[dimxpert maison] non posée : {label} (face ou valeur absente)")
        return (False, None)
    axe = _axe_signe_schema(_axis_of(spec, face))
    orig = _origin_of(face)
    cos = spec.get("cosmetic_diameter_mm")
    cos_r = float(cos) / 2.0 if isinstance(cos, (int, float)) and cos \
        else (nominal / 2.0 if interne else nominal * 0.41)
    a_f = spec.get("station_a_mm")
    b_f = spec.get("station_b_mm")
    if not isinstance(a_f, (int, float)):
        a_f, b_f = _intervalle_axial(face, axe)
    paires = [(b_f - valeur, b_f), (a_f, a_f + valeur)]
    if abs((b_f - a_f) - valeur) <= 0.01:
        paires.append((a_f, b_f))
    ordre = list(vues)
    if vue_pref is not None and vue_pref in ordre:
        ordre.remove(vue_pref)
        ordre.insert(0, vue_pref)
    elif interne:
        # §202 : profondeur de taraudage en coupe d'abord (§188 :
        # l'interne est exclusif-coupe, le cosmétique y est lu).
        ordre.sort(key=lambda v: 0 if v.get("coupe") else 1)

    # §193 : d'abord les arêtes réelles aux stations de début/fin du
    # filetage (lignes radiales des faces d'extrémité, sommets,
    # cercles récoltés) — les lignes cosmétiques ne sont pas
    # récoltées (terrain §192 : rayons 2.2/3.0 présents, rien au
    # rayon cosmétique) et le picking par points y accroche les
    # voisines (Add*Dimension2 rend None).
    def _ents_station(g, s):
        out = []
        for L in g.get("lignes") or []:
            if L.get("ends") and all(abs(_station(e, axe) - s) <= TOL_ENT
                                    for e in L["ends"]):
                mil = tuple((L["ends"][0][k] + L["ends"][1][k]) / 2.0
                            for k in range(3))
                out.append((L["ent"], mil, "ligne"))
        for S in g.get("sommets") or []:
            if abs(_station(S["point"], axe) - s) <= TOL_ENT:
                out.append((S["ent"], S["point"], "sommet"))
        for C in g.get("cercles") or []:
            if abs(_station(C["centre"], axe) - s) <= TOL_ENT:
                out.append((C["ent"], C["centre"], "cercle"))
        return out

    for vue in ordre:
        if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
            continue  # §188 : filetage externe en vue principale
        g = geoms.get(id(vue)) if geoms else None
        if not g:
            continue
        nb_cand = 0
        nb_sel = 0
        _n0 = _n1 = 0
        for s0, s1 in paires:
            e0s, e1s = _ents_station(g, s0), _ents_station(g, s1)
            _n0, _n1 = len(e0s), len(e1s)
            essais = 0
            for ent0, rep0, _k0 in e0s:
                for ent1, rep1, _k1 in e1s:
                    if ent0 is ent1 or (essais >= 8 and not POSE_TOUT):
                        continue
                    essais += 1
                    nb_cand += 1
                    sp0 = sheet_point_m(vue, rep0)
                    sp1 = sheet_point_m(vue, rep1)
                    if sp0 is None or sp1 is None:
                        continue
                    _activate_view(model, vue.get("nom"))
                    _clear_sel(model)
                    if not (_select_ent(vue, ent0, False, model)
                            and _select_ent(vue, ent1, True, model)):
                        continue
                    nb_sel += 1
                    fn = "AddVerticalDimension2" if abs(sp1[1] - sp0[1]) >= abs(sp1[0] - sp0[0]) \
                        else "AddHorizontalDimension2"
                    res = _flex_dim(_call(model, fn, sp1[0], sp1[1], 0.0))
                    if res is None:
                        refus.append(f"{vue.get('nom')}[stations]: {fn} a rendu None")
                        continue
                    val = _dim_value(res)
                    if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                        sup, det_sup = delete_dim(model, vue, res)
                        _clear_sel(model)
                        refus.append(f"{vue.get('nom')}[stations via {fn}]: valeur relue {val} != {valeur} ; "
                                     f"supprimée={sup} ; {det_sup[:1500]}")
                        if not sup:
                            journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                           f"{refus[-1]} — arrêt global.")
                            raise PoseAbort
                        continue
                    _clear_sel(model)
                    journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                                   f"[longueur filetage sur arêtes réelles aux stations "
                                   f"{s0:g}..{s1:g}, {val:.2f} mm relue ; numéro nu]")
                    return (True, vue)
        # §196 : bilan de la voie stations par vue (terrain §195 :
        # aucun refus journalisé — candidats absents ou sélections
        # muettes ? le compteur tranche au prochain run).
        journal.append(f"[dimxpert maison] {_nom} stations "
                       f"« {vue.get('nom')} » : candidats={nb_cand} "
                       f"(dernière paire s0:{_n0} s1:{_n1}) "
                       f"sélections={nb_sel} refus={len(refus)}")
        if not nb_cand or interne:
            # §199 : dire où sont réellement les stations récoltées
            # (terrain §198 : 0 candidat malgré 6 lignes — la station
            # intérieure au tronçon n'a ni cercle ni extrémité).
            _c_st = sorted({round(_station(C["centre"], axe), 2)
                            for C in g.get("cercles") or []})
            _l_st = sorted({round(_station(_e, axe), 2)
                            for L in g.get("lignes") or [] if L.get("ends")
                            for _e in L["ends"]})
            _s_st = sorted({round(_station(S["point"], axe), 2)
                            for S in g.get("sommets") or [] if S.get("point")})
            journal.append(f"[dimxpert maison] {_nom} stations détail "
                           f"« {vue.get('nom')} » : paires={[(round(a, 2), round(b, 2)) for a, b in paires]} "
                           f"cercles@{_c_st[:14]} extrémités@{_l_st[:14]} sommets@{_s_st[:14]}")

    # §205 : annotation CThread de la vue allouée, sélectionnée PAR
    # NOM (aide officielle 2013/2021 : IView.GetCThreads(),
    # ICThread.GetAnnotation(), entités attachées + rayons ;
    # SelectByID2(nom, "ANNOTATION", ...) recommandé pour les
    # IAnnotation). Terrain §204 : les traits cosmétiques ne sont
    # ni dans GetVisibleEntities2 (12 silhouettes = réelles) ni
    # accrochés par les pickings par points (voisines lues : 4,4
    # en principale, 11,5 foret en coupe). Tri par proximité du
    # rayon attaché au nominal/2, valeur relue exigée.
    for vue in ordre:
        if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
            continue  # §188/§204 : vue allouée seule
        mat = vue.get("mat")
        vobj = vue.get("obj")
        if mat is None or vobj is None:
            continue
        # §206/§212 Terrain §211 : diag « AttributeError:
        # GetCThreads.GetName » — les objets d'un retour TABLEAU
        # pywin32 sont des wrappers vides ; le chaînage singulier
        # (GetFirstCThread/GetNext, aide 2013) et la traversée
        # GetFirstAnnotation3/GetNext3 (aide 2021) marshalent des
        # objets unitaires sains. Vue activée d'abord (§206).
        _activate_view(model, vue.get("nom"))
        cts = []
        for _vobj_ct in (vobj, _dynamique(vobj), _cast_typed(vobj, "IView")):
            if _vobj_ct is None or cts:
                continue
            _ct_cur = _call(_vobj_ct, "GetFirstCThread")
            _nct = 0
            while _ct_cur is not None and _nct < 8:
                cts.append(_ct_cur)
                _ct_cur = _call(_ct_cur, "GetNext")
                _nct += 1
        if not cts:
            cts = _seq(_call(vobj, "GetCThreads"))
        if not cts:
            cts = _seq(_call(_cast_typed(vobj, "IView"), "GetCThreads"))
        _annos_chaine = []
        for _vobj_ct in (vobj, _cast_typed(vobj, "IView")):
            if _vobj_ct is None or _annos_chaine:
                continue
            _ann_cur = _call(_vobj_ct, "GetFirstAnnotation3")
            _nan = 0
            while _ann_cur is not None and _nan < 32:
                _annos_chaine.append(_ann_cur)
                _ann_cur = _call(_ann_cur, "GetNext3")
                _nan += 1
        if not cts and not _annos_chaine:
            journal.append(f"[dimxpert maison] {_nom} CThread « {vue.get('nom')} » : "
                           f"aucune annotation énumérée (GetCThreads/GetFirstCThread vides)")
            continue

        def _rayons_attach(anno):
            _out = []
            _cands_ann = []
            for _cand in (anno,
                          _cast_typed(anno, "IAnnotation") if anno is not None else None,
                          _dynamique(anno)):
                if _cand is not None and all(_cand is not _cc for _cc in _cands_ann):
                    _cands_ann.append(_cand)
            for _cand in _cands_ann:
                for _ent in _seq(_call(_cand, "GetAttachedEntities")):
                    _cur = _call(_ent, "GetCurve")
                    for _src in ((_cast_typed(_cur, "ICurve") or _cur),
                                 _call(_ent, "GetSurface")):
                        if _src is None:
                            continue
                        _lu = None
                        for _cle in ("CircleParams", "CylinderParams"):
                            _fl = _floats(_val(_src, _cle), 7)
                            if _fl is not None:
                                _lu = round(_fl[6] * 1000.0, 3)
                                break
                        if _lu is not None:
                            _out.append(_lu)
                            break
                if _out:
                    break
            return _out

        _ct_infos = []
        for _ct in cts:
            _ann = _call(_ct, "GetAnnotation")
            # §207/§211 Terrain §210 : GetAnnotation() rend None
            # sur ces enveloppes (diag absent : objet résolu None,
            # ? rayons=[]) alors que l'énumération rend 2 objets/vue
            # — l'objet CThread lui-même est l'annotation en propre
            # (ICThread hérite IAnnotation) : candidat direct.
            _nom_ct = None
            _ann_ok = _ann if _ann is not None else _ct
            _cands_ct = []
            for _cand in (_ann_ok, _cast_typed(_ann_ok, "IAnnotation"),
                          _dynamique(_ann_ok), _ct,
                          _cast_typed(_ct, "IAnnotation")):
                if _cand is not None and all(
                        _cand is not _cc for _cc in _cands_ct):
                    _cands_ct.append(_cand)
            for _cand in _cands_ct:
                for _meth in ("GetName", "GetNameForSelection"):
                    _nom_ct = _texte(_call(_cand, _meth))
                    if _nom_ct:
                        _ann_ok = _cand
                        break
                if _nom_ct:
                    break
            _rays = _rayons_attach(_ann_ok) if _ann_ok is not None else []
            _ct_infos.append((_nom_ct, _rays, _ann_ok))
        # §212 : annotations de la traversée en candidats
        # supplémentaires (déjà des IAnnotation), triés ensuite
        # par rayon attaché ; plafond d'essais borné.
        for _ann_cha in _annos_chaine:
            _nom_cha = _texte(_call(_ann_cha, "GetName")) or _texte(
                _call(_ann_cha, "GetNameForSelection"))
            _ct_infos.append((_nom_cha, _rayons_attach(_ann_cha), _ann_cha))
        _vus_id_ct = set()
        _infos_dedup = []
        for _ci in _ct_infos:
            if _ci[2] is not None and id(_ci[2]) in _vus_id_ct:
                continue
            if _ci[2] is not None:
                _vus_id_ct.add(id(_ci[2]))
            _infos_dedup.append(_ci)
        _ct_infos = _infos_dedup[:10]
        _ct_infos.sort(key=lambda _ci: min(
            (abs(r - nominal / 2.0) for r in _ci[1]), default=1e9))
        journal.append(f"[dimxpert maison] {_nom} CThread « {vue.get('nom')} » : "
                       f"{len(_ct_infos)} annotation(s) — "
                       + "; ".join(f"{_n or '?'} rayons={_r}" for _n, _r, _a in _ct_infos))
        # §210 Terrain §209 : sélection objet refusée partout —
        # diagnostic du 1er objet (ce que l'API expose vraiment).
        _ci_diag = next((_ci for _ci in _ct_infos if _ci[0]), None) or (
            _ct_infos[0] if _ct_infos else None)
        if _ci_diag is not None and _ci_diag[2] is not None:
            _a0 = _ci_diag[2]
            _gn210 = _essai(_a0, "GetName")
            _ty210 = _val(_a0, "Type")
            if _ty210 is None:
                _ty210 = _essai(_a0, "GetType")[0]
            _at210 = _essai(_a0, "GetAttachedEntities")
            _cast_a = _cast_typed(_a0, "ICThread")
            _cast_b = _cast_typed(_a0, "IAnnotation")
            _gn_a = _essai(_cast_a, "GetName") if _cast_a is not None else (None, "castNone")
            _gn_b = _essai(_cast_b, "GetName") if _cast_b is not None else (None, "castNone")
            # §213 Terrain §212 : la traversée rend des noms sains
            # (« Filetage de perçage1 ») mais SelectByID2(nom) et
            # les sélections d'objet échouent — sonder l'annotation
            # NOMMÉE : nom de sélection + résultats bruts.
            _ns210 = _texte(_call(_a0, "GetNameForSelection"))
            _s3_210 = _essai(_a0, "Select3", False, None)
            _sm210 = _val(model, "SelectionManager")
            _sel210 = _essai(_sm210, "GetSelectedObject6", 1, -1)[0] \
                if _sm210 is not None else None
            _sde210 = _essai(_sm210, "CreateSelectData") \
                if _sm210 is not None else (None, "skip")
            _sd210 = _sde210[0]
            if _sd210 is not None:
                try:
                    _sd210.View = vue.get("obj")
                except Exception:
                    pass
            # §217 Terrain §216 : seldata None partout (wrapper
            # typé sans CreateSelectData) — vrai ISelectData via
            # l'enveloppe dynamique, puis sondes avec ce seldata.
            _sdd210 = _essai(_dynamique(_sm210), "CreateSelectData") \
                if _sm210 is not None else (None, "skip")
            _sdv210 = _sdd210[0]
            if _sdv210 is not None:
                try:
                    _sdv210.View = vue.get("obj")
                except Exception:
                    pass
            _add210 = _essai(_sm210, "AddSelectionListObject", _a0, _sdv210) \
                if _sm210 is not None else (None, "skip")
            _seladd210 = _essai(_sm210, "GetSelectedObject6", 1, -1)[0] \
                if _sm210 is not None else None
            # §216 Terrain §215 : AddList = type mismatch
            # (0x80020005) — isoler l'argument fautif : objet
            # dynamique, seldata None, forme plurielle tableau.
            _ald210 = _essai(_sm210, "AddSelectionListObject",
                             _dynamique(_a0), _sdv210) \
                if _sm210 is not None else (None, "skip")
            _s3sd210 = _essai(_a0, "Select3", False, _sdv210) \
                if _sm210 is not None else (None, "skip")
            _alp210 = _essai(_sm210, "AddSelectionListObjects", (_a0,), _sdv210) \
                if _sm210 is not None else (None, "skip")
            _selal210 = _essai(_sm210, "GetSelectedObject6", 1, -1)[0] \
                if _sm210 is not None else None
            # §219 Terrain §218 : CreateSelectData absent des deux
            # enveloppes (sd/sdDyn membre introuvable) — obtenir un
            # ISelectData via la spécification de la sélection de la
            # vue (SelectByID2 DRAWINGVIEW prouvé terrain).
            _spec210 = (None, "skip")
            _s3spec210 = (None, "skip")
            _addspec210 = (None, "skip")
            _selspec210 = None
            if _sm210 is not None:
                _extspec210 = _ext_typee(_val(model, "Extension"))
                if _extspec210 is not None:
                    _essai(_extspec210, "SelectByID2", str(vue.get("nom") or ""),
                           "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0,
                           _callout_null(), 0)
                _spec210 = _essai(_sm210, "GetSelectionSpecification", 1)
                if _spec210[0] is not None:
                    _s3spec210 = _essai(_a0, "Select3", False, _spec210[0])
                    _addspec210 = _essai(_sm210, "AddSelectionListObject",
                                         _a0, _spec210[0])
                    _selspec210 = _essai(_sm210, "GetSelectedObject6", 1, -1)[0]
            # §220 Terrain §219 : spec(1) -> paramètre non trouvé ;
            # sonder le SelectionManager du modèle dynamique
            # (chaine _seldata_vue étendue) et spec(1, marque).
            _smdd210 = _call(_dynamique(model), "SelectionManager") \
                if _sm210 is not None else None
            _sddm210 = _essai(_smdd210, "CreateSelectData") \
                if _smdd210 is not None else (None, "skip")
            _sddmv210 = _sddm210[0]
            if _sddmv210 is not None:
                try:
                    _sddmv210.View = vue.get("obj")
                except Exception:
                    pass
            _s3dm210 = _essai(_a0, "Select3", False, _sddmv210) \
                if _sddmv210 is not None else (None, "skip")
            _spec2a210 = _essai(_sm210, "GetSelectionSpecification", 1, -1) \
                if _sm210 is not None else (None, "skip")
            _spec2b210 = _essai(_sm210, "GetSelectionSpecification", 1, 0) \
                if _sm210 is not None else (None, "skip")
            _selspec2_210 = _essai(_sm210, "GetSelectedObject6", 1, -1)[0] \
                if _sm210 is not None else None
            # §218 : le callout cosmétique piloté (note liée à la
            # fonction modèle) est le seul texte de désignation
            # qui suive une modification du modèle — sonder la
            # PRÉSENCE d'une méthode d'insertion sans l'appeler.
            _co210 = []
            for _nom_m210 in ("InsertCallout", "InsertThreadCallout",
                              "ShowCallout"):
                try:
                    _co210.append(
                        f"{_nom_m210}="
                        f"{'oui' if hasattr(_dynamique(_a0), _nom_m210) else 'non'}")
                except Exception:
                    _co210.append(f"{_nom_m210}=?")
            _co210txt = " ".join(_co210)
            _ext210 = _ext_typee(_val(model, "Extension"))
            _sb210 = _essai(_ext210, "SelectByID2", _ci_diag[0], "ANNOTATION",
                            0.0, 0.0, 0.0, False, 0, _callout_null(), 0) \
                if _ext210 is not None and _ci_diag[0] else (None, "skip")
            journal.append(
                f"[dimxpert maison] {_nom} CThread diag « {vue.get('nom')} » : "
                f"anno={_decrit(_a0)} GetName={_gn210[0]!r:.40} err={_gn210[1]!r:.60} "
                f"Type={_ty210!r:.30} attachées={len(_seq(_at210[0]))} err2={_at210[1]!r:.60} "
                f"castCT={_gn_a[0]!r:.30}/{_gn_a[1]!r:.40} castAnn={_gn_b[0]!r:.30}/{_gn_b[1]!r:.40} "
                f"chaînées={len(_annos_chaine)} selName={_ns210!r:.50} "
                f"Select3={_s3_210[0]!r:.30}/{_s3_210[1]!r:.50} "
                f"SelectByID2={_sb210[0]!r:.30}/{_sb210[1]!r:.50} "
                f"selAprèsSelect3={_decrit(_sel210)}/{_texte(_call(_sel210, 'GetName'))!r:.40} "
                f"AddList={_add210[0]!r:.30}/{_add210[1]!r:.50} "
                f"selAprèsAddList={_decrit(_seladd210)}/{_texte(_call(_seladd210, 'GetName'))!r:.40} "
                f"sd={_decrit(_sd210)}/{_sde210[1]!r:.40} "
                f"ALdyn={_ald210[0]!r:.20}/{_ald210[1]!r:.40} "
                f"sdDyn={_decrit(_sdv210)}/{_sdd210[1]!r:.40} "
                f"S3sd={_s3sd210[0]!r:.20}/{_s3sd210[1]!r:.40} "
                f"ALplur={_alp210[0]!r:.20}/{_alp210[1]!r:.40} "
                f"selAprèsAL={_decrit(_selal210)}/{_texte(_call(_selal210, 'GetName'))!r:.40} "
                f"callout[{_co210txt}] "
                f"spec={_decrit(_spec210[0])}/{_spec210[1]!r:.40} "
                f"S3spec={_s3spec210[0]!r:.20}/{_s3spec210[1]!r:.40} "
                f"AddSpec={_addspec210[0]!r:.20}/{_addspec210[1]!r:.40} "
                f"selAprèsSpec={_decrit(_selspec210)}/{_texte(_call(_selspec210, 'GetName'))!r:.40} "
                f"sdDM={_decrit(_sddmv210)}/{_sddm210[1]!r:.40} "
                f"S3dm={_s3dm210[0]!r:.20}/{_s3dm210[1]!r:.40} "
                f"spec2a={_decrit(_spec2a210[0])}/{_spec2a210[1]!r:.40} "
                f"spec2b={_decrit(_spec2b210[0])}/{_spec2b210[1]!r:.40} "
                f"selAprèsSpec2={_decrit(_selspec2_210)}/{_texte(_call(_selspec2_210, 'GetName'))!r:.40})")
        _vr_ct = _unit(tuple(mat[1])) or _unit(tuple(mat[0]))

        def _pt_ct(s, _vr=_vr_ct):
            return tuple(_point_sur_axe(axe, orig, s)[k]
                         + (cos_r * _vr[k] if _vr else 0.0) for k in range(3))

        spa_c = sheet_point_m(vue, _pt_ct(paires[0][0]))
        spb_c = sheet_point_m(vue, _pt_ct(paires[0][1]))
        if spa_c is None or spb_c is None:
            continue
        fn_c = "AddVerticalDimension2" if abs(spb_c[1] - spa_c[1]) >= abs(spb_c[0] - spa_c[0]) \
            else "AddHorizontalDimension2"
        fn_c2 = "AddHorizontalDimension2" if fn_c == "AddVerticalDimension2" \
            else "AddVerticalDimension2"
        ext_ct = _ext_typee(_val(model, "Extension"))
        # §210 : objet vue sélectionnée (patron récolte §176) pour
        # les variantes de seldata.View des sélections d'annotation.
        _vue_sel_obj = None
        try:
            if ext_ct is not None and bool(ext_ct.SelectByID2(
                    str(vue.get("nom") or ""), "DRAWINGVIEW", 0.0, 0.0, 0.0,
                    False, 0, _callout_null(), 0)):
                _vue_sel_obj = _essai(_val(model, "SelectionManager"),
                                      "GetSelectedObject6", 1, -1)[0]
        except Exception:
            _vue_sel_obj = None
        _clear_sel(model)
        for _nom_ct, _rays_ct, _ann_ct in _ct_infos:
            if ext_ct is None and _ann_ct is None:
                continue
            _activate_view(model, vue.get("nom"))
            _clear_sel(model)
            _ok_ct = False
            _via_al = ""

            def _sel_verifiee_ct():
                # §214 Terrain §213 : Select3 rend False sans erreur
                # sur une annotation saine (attachées lues=1) — le
                # retour peut mentir (déjà vu en suppression §204) :
                # foi à l'état réel de la sélection.
                _sm_v = _val(model, "SelectionManager")
                if _sm_v is None:
                    return False
                for _idx_v in (1, 2):  # §240 : type 39 = swSelCTHREADS
                    if _call(_sm_v, "GetSelectedObjectType3", _idx_v, -1) == 39:
                        return True
                _o_sel = _essai(_sm_v, "GetSelectedObject6", 1, -1)[0]
                if _o_sel is None:
                    return False
                _n_sel = _texte(_call(_o_sel, "GetName")) or _texte(
                    _val(_o_sel, "Name"))
                return bool(_nom_ct and _n_sel == _nom_ct) \
                    or "CThread" in _decrit(_o_sel) \
                    or "Annotation" in _decrit(_o_sel)

            if _nom_ct and ext_ct is not None:
                # §213 Terrain §212 : nom lisible via la traversée
                # mais SelectByID2(nom) refusé — variantes : nom de
                # sélection (GetNameForSelection) et marque -1.
                _noms_sel_ct = [_nom_ct, f"{_nom_ct}@{vue.get('nom')}"]
                _ns_ct = _texte(_call(_ann_ct, "GetNameForSelection")) \
                    if _ann_ct is not None else None
                if _ns_ct and _ns_ct not in _noms_sel_ct:
                    _noms_sel_ct.append(_ns_ct)
                for _nom_sel in _noms_sel_ct:
                    for _type_ct in ("CTHREAD", "ANNOTATION"):  # §240 swSelCTHREADS jamais essayé
                        for _mark_ct in (0, -1):
                            try:
                                _ok_ct = bool(ext_ct.SelectByID2(
                                    _nom_sel, _type_ct, 0.0, 0.0, 0.0,
                                    False, _mark_ct, _callout_null(), 0))
                            except Exception:
                                _ok_ct = False
                            if _ok_ct:
                                break
                        if _ok_ct:
                            break
                    if _ok_ct:
                        break
            if not _ok_ct and _sel_verifiee_ct():
                _ok_ct = True
            if not _ok_ct and _ann_ct is not None:
                # §209/§210 Terrain §209 : Select3/4/2 refusés sur
                # toutes enveloppes avec seldata.View = vue GetViews.
                # Variantes §210 : seldata.View = vue sélectionnée
                # (patron récolte) et IView.SelectEntity(annotation).
                _sm_ct = _val(model, "SelectionManager")
                _datas_ct = [None]
                for _vobj_ct in (vue.get("obj"), _vue_sel_obj):
                    if _vobj_ct is None:
                        continue
                    _sd_v = _seldata_vue(_sm_ct, _vobj_ct, model)
                    if _sd_v is not None and \
                            all(_sd_v is not _d for _d in _datas_ct):
                        _datas_ct.append(_sd_v)
                _cibs_ct = []
                for _cib in (_ann_ct, _cast_typed(_ann_ct, "IAnnotation"),
                             _dynamique(_ann_ct)):
                    if _cib is not None and all(_cib is not _cc for _cc in _cibs_ct):
                        _cibs_ct.append(_cib)
                for _cib in _cibs_ct:
                    if _ok_ct:
                        break
                    for _meth_ct in ("Select3", "Select4", "Select2"):
                        if _ok_ct:
                            break
                        for _data_ct in _datas_ct:
                            if bool(_call(_cib, _meth_ct, False, _data_ct)) \
                                    or _sel_verifiee_ct():
                                _ok_ct = True
                                break
                    if not _ok_ct:
                        for _vobj_ct in (vue.get("obj"), _vue_sel_obj):
                            if _vobj_ct is not None and (
                                    bool(_call(_vobj_ct, "SelectEntity", _cib, False))
                                    or _sel_verifiee_ct()):
                                _ok_ct = True
                                break
            if not _ok_ct and _ann_ct is not None:
                # §215 Terrain §214 : 13/13 atteint mais par le
                # picking segment (chanceux les runs précédents) ;
                # la sélection d'annotation est vraiment refusée
                # (selAprèsSelect3=None). Aide officielle
                # ISelectionMgr.AddSelectionListObject : alimente
                # la liste de sélection par l'objet, sans passer
                # par la sélection UI — compteur >= 1 ou état réel.
                _sm_al = _val(model, "SelectionManager")
                if _sm_al is not None:
                    _datas_al = []
                    for _vobj_al in (vue.get("obj"), _vue_sel_obj):
                        if _vobj_al is None:
                            continue
                        _sd_al = _seldata_vue(_sm_al, _vobj_al, model)
                        if _sd_al is not None and \
                                all(_sd_al is not _d for _d in _datas_al):
                            _datas_al.append(_sd_al)
                    _datas_al.append(None)
                    _cibs_al = []
                    for _cib in (_ann_ct, _cast_typed(_ann_ct, "IAnnotation"),
                                 _dynamique(_ann_ct)):
                        if _cib is not None and \
                                all(_cib is not _cc for _cc in _cibs_al):
                            _cibs_al.append(_cib)
                    for _cib in _cibs_al:
                        if _ok_ct:
                            break
                        for _meth_al in ("AddSelectionListObject",
                                         "AddSelectionListObjects"):
                            if _ok_ct:
                                break
                            for _data_al in _datas_al:
                                _arg_al = (_cib,) \
                                    if _meth_al == "AddSelectionListObjects" \
                                    else _cib
                                _n_al = _call(_sm_al, _meth_al, _arg_al, _data_al)
                                if (isinstance(_n_al, (int, float)) and _n_al >= 1) \
                                        or _sel_verifiee_ct():
                                    _ok_ct = True
                                    _via_al = _meth_al
                                    break
            if not _ok_ct:
                refus.append(f"{vue.get('nom')}[CThread {_nom_ct or '?'}]: sélection refusée (nom et objet)")
                continue
            res, _lbl_c = _essais_creation(model, spb_c[0], spb_c[1], fn_c, fn_c2)  # §225
            if res is None:
                refus.append(f"{vue.get('nom')}[CThread {_nom_ct}]: {fn_c} a rendu None")
                continue
            val = _dim_value(res)
            if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                sup, det_sup = delete_dim(model, vue, res)
                _clear_sel(model)
                refus.append(f"{vue.get('nom')}[CThread {_nom_ct} via {fn_c}]: valeur relue "
                             f"{val} != {valeur} ; supprimée={sup} ; {det_sup[:1500]}")
                if not sup:
                    journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                   f"{refus[-1]} — arrêt global.")
                    raise PoseAbort
                continue
            _clear_sel(model)
            journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                           f"[annotation CThread {_nom_ct or _decrit(_ann_ct)}, rayons attachés {_rays_ct}"
                           + (f", sélection {_via_al}" if _via_al else "")
                           + f", {val:.2f} mm relue ; numéro nu]")
            return (True, vue)

    _seg_det = []  # §233 : détail des essais segment (terrain : que prend le pick ?)
    # §232 : 3 rondes du segment — le picking par points est
    # dépendant de l'état de sélection/redraw (profondeur :
    # 2/6 runs §222-231) ; chaque ronde repart après
    # GraphicsRedraw2, valeur relue toujours exigée.
    for _ronde_seg in (1, 2, 3):
        _call(model, "GraphicsRedraw2")
        journal.append(f"[dimxpert maison] {_nom} segment ronde {_ronde_seg} (§232)")
        # §201 : segment cosmétique pris en son MILIEU (un seul picking,
        # dimension sur l'entité seule) — les pickings aux extrémités du
        # segment accrochent les voisines (terrain §§198-200 : cote 24,8
        # relue/supprimée ; à l'extrémité -0,8 vit l'arête verticale du
        # chanfrein, à -3,8 rien). Au milieu, le point exact est sur le
        # segment cosmétique, loin de Ø6 (2,8 mm feuille) et Ø4,4 (hors
        # segment) ; valeur relue exigée, suppression vérifiée sinon.
        _paires_seg = list(dict.fromkeys(paires))
        for vue in ordre:
            if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
                continue  # §188 : filetage externe en vue principale
            mat = vue.get("mat")
            if mat is None:
                continue
            nb_seg = 0
            for _ivrad, v_rad in enumerate((tuple(mat[1]), tuple(mat[0]))):
                v_rad = _unit(v_rad)
                if v_rad is None:
                    continue
                if abs(_dot(v_rad, axe)) > 0.9:  # §240 radial ⟂ axe (l'autre ligne = axiale)
                    continue
                for s0, s1 in _paires_seg[:2]:
                    for signe in (1.0, -1.0):
                        def _pt_seg(s, _signe=signe, _vr=v_rad):
                            return tuple(_point_sur_axe(axe, orig, s)[k]
                                         + _signe * cos_r * _vr[k] for k in range(3))

                        spa = sheet_point_m(vue, _pt_seg(s0))
                        spb = sheet_point_m(vue, _pt_seg(s1))
                        if spa is None or spb is None:
                            continue
                        _ext_seg = _val(model, "Extension")
                        # §221 (conseil utilisateur : arête de fond de
                        # filet) : échantillonner aussi vers le fond du
                        # segment (fractions 0,25/0,75), le milieu seul
                        # perdait la profondeur (terrain §218 : 7/11).
                        for _frac_seg in (0.75, 0.5, 0.25):  # §232 : 0,75 prouvé (§228/231 longueur)
                            spm = sheet_point_m(
                                vue, _pt_seg(s0 + _frac_seg * (s1 - s0)))
                            if spm is None:
                                continue
                            for mode_seg in ("annotation", "cthread", "exacte", "repli"):  # §240
                                _activate_view(model, vue.get("nom"))
                                _clear_sel(model)
                                if mode_seg == "annotation":
                                    # §203 : type ANNOTATION explicite au point
                                    # exact du segment (terrain §202 : le type
                                    # vide prenait la génératrice réelle).
                                    okp = _pick_exact(_ext_seg, spm[0], spm[1], False,
                                                      kind="ANNOTATION")
                                elif mode_seg == "cthread":  # §240 : type swSelCTHREADS au point exact
                                    okp = _pick_exact(_ext_seg, spm[0], spm[1], False, kind="CTHREAD")
                                elif mode_seg == "exacte":
                                    okp = _pick_exact(_ext_seg, spm[0], spm[1], False)
                                else:
                                    okp = _pick(_ext_seg, spm[0], spm[1], False)
                                if not okp:
                                    continue
                                nb_seg += 1
                                _selobj_seg = _call(_val(model, "SelectionManager"),
                                                    "GetSelectedObject6", 1, -1)
                                _selnom_seg = (_call(_selobj_seg, "GetName")
                                               or _dim_name(_selobj_seg)) \
                                    if _selobj_seg is not None else None
                                _sm_seg = _val(model, "SelectionManager")  # §239
                                _seltype_seg = _call(_sm_seg, "GetSelectedObjectType3", 1, -1)
                                _selcnt_seg = _call(_sm_seg, "GetSelectedObjectCount2", -1)
                                _selobj2_seg = _call(_sm_seg, "GetSelectedObject6", 2, -1)  # §240 entité (index 1 = vue)
                                _selnom2_seg = (_call(_selobj2_seg, "GetName")
                                                  or _dim_name(_selobj2_seg)) \
                                    if _selobj2_seg is not None else None
                                _seltype2_seg = _call(_sm_seg, "GetSelectedObjectType3", 2, -1)  # 39 = CTHREAD
                                fn = "AddVerticalDimension2" if abs(spb[1] - spa[1]) >= abs(spb[0] - spa[0]) \
                                    else "AddHorizontalDimension2"
                                res, fn = _essais_creation(model, spb[0], spb[1], fn)  # §225
                                if res is None:
                                    _seg_det.append(f"{mode_seg} frac={_frac_seg:g} signe={signe:g} "
                                                    f"vrad={_ivrad} sel2={_selnom2_seg!r} t2={_seltype2_seg} "
                                                    f"cnt={_selcnt_seg} val=None")
                                    refus.append(f"{vue.get('nom')}[segment {mode_seg}]: {fn} a rendu None")
                                    continue
                                val = _dim_value(res)
                                if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                                    _seg_det.append(f"{mode_seg} frac={_frac_seg:g} signe={signe:g} "
                                                    f"vrad={_ivrad} sel2={_selnom2_seg!r} t2={_seltype2_seg} "
                                                    f"cnt={_selcnt_seg} val={val!r}")
                                    sup, det_sup = delete_dim(model, vue, res)
                                    _clear_sel(model)
                                    refus.append(f"{vue.get('nom')}[segment {mode_seg} via {fn}]: valeur relue {val} != {valeur} ; "
                                                 f"supprimée={sup} ; {det_sup[:1500]}")
                                    if not sup:
                                        journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                                       f"{refus[-1]} — arrêt global.")
                                        raise PoseAbort
                                    continue
                                _clear_sel(model)
                                journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                                               f"[segment cosmétique {mode_seg} en son milieu (fraction {_frac_seg:g}), "
                                               f"rayon {cos_r:.3f} mm, {val:.2f} mm relue ; numéro nu]")
                                return (True, vue)
            journal.append(f"[dimxpert maison] {_nom} segment "
                           f"« {vue.get('nom')} » : essais={nb_seg} refus={len(refus)}")

    _det_triees = ([_d for _d in _seg_det if "val=None" not in _d]
                   + [_d for _d in _seg_det if "val=None" in _d])
    for _det_seg in _det_triees[:12]:
        journal.append(f"[dimxpert maison] {_nom} seg-diag : {_det_seg}")
    if len(_seg_det) > 12:
        journal.append(f"[dimxpert maison] {_nom} seg-diag : (+{len(_seg_det) - 12} autres essais)")

    # §234 : bouche réelle + fond cosmétique — l'entité de bouche
    # (station extrême récoltée) est sélectionnée par OBJET
    # (_select_ent, déterministe) ; seul le point de fond (extrémité
    # du segment cosmétique) est pické. Terrain §233 : en coupe le
    # pick au milieu prend bien le cosmétique (annotation/exacte)
    # mais la création sur l'entité seule y rend None, et le repli
    # prend la génératrice du foret (11,5 relue).
    _s_bouche, _s_fond = paires[0]
    for vue in ordre:
        if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
            continue
        g = geoms.get(id(vue)) if geoms else None
        mat = vue.get("mat")
        if not g or mat is None:
            continue
        _bouches = _ents_station(g, _s_bouche)
        if not _bouches:
            continue
        _ext_hyb = _val(model, "Extension")
        nb_hyb = 0
        for ent_b, rep_b, _kind_b in _bouches:
            _ray_b = round(_dist_pt_axe(rep_b, orig, axe), 2)  # §239 diag bouche
            sp_b = sheet_point_m(vue, rep_b)
            if sp_b is None:
                continue
            for _ivrad_h, v_rad_h in enumerate((tuple(mat[1]), tuple(mat[0]))):
                v_rad_h = _unit(v_rad_h)
                if v_rad_h is None:
                    continue
                if abs(_dot(v_rad_h, axe)) > 0.9:  # §240 radial ⟂ axe
                    continue
                for signe_h in (1.0, -1.0):
                    p_f = tuple(_point_sur_axe(axe, orig, _s_fond)[k]
                                + signe_h * cos_r * v_rad_h[k] for k in range(3))
                    sp_f = sheet_point_m(vue, p_f)
                    if sp_f is None:
                        continue
                    for mode_h in ("ANNOTATION", "CTHREAD", "", "VERTEX"):  # §240
                        _fn_dom = "AddVerticalDimension2" if abs(sp_f[1] - sp_b[1]) >= abs(sp_f[0] - sp_b[0]) \
                            else "AddHorizontalDimension2"
                        for fn_h0 in (_fn_dom, "AddHorizontalDimension2"
                                        if _fn_dom == "AddVerticalDimension2"
                                        else "AddVerticalDimension2"):  # §239 deux sens
                            _activate_view(model, vue.get("nom"))
                            _clear_sel(model)
                            if not _select_ent(vue, ent_b, False, model):
                                continue
                            if not _pick_exact(_ext_hyb, sp_f[0], sp_f[1], True, kind=mode_h):
                                continue
                            nb_hyb += 1
                            _seltype2_h = _call(_val(model, "SelectionManager"), "GetSelectedObjectType3", 2, -1)  # §240
                            res, fn_h = _essais_creation(model, sp_f[0], sp_f[1], fn_h0)
                            if res is None:
                                refus.append(f"{vue.get('nom')}[hybride bouche+fond {mode_h}]: {fn_h} a rendu None")
                                continue
                            val = _dim_value(res)
                            if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                                _seg_det.append(f"hybride {mode_h!r} ent={_kind_b} rep_r={_ray_b:.2f} "
                                                f"vrad={_ivrad_h} signe={signe_h:g} t2={_seltype2_h} fn={fn_h} val={val!r}")
                                sup, det_sup = delete_dim(model, vue, res)
                                _clear_sel(model)
                                refus.append(f"{vue.get('nom')}[hybride bouche+fond {mode_h} via {fn_h}]: valeur relue "
                                             f"{val} != {valeur} ; supprimée={sup} ; {det_sup[:1500]}")
                                if not sup:
                                    journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                                     f"{refus[-1]} — arrêt global.")
                                    raise PoseAbort
                                continue
                            _clear_sel(model)
                            journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                                           f"[hybride bouche réelle + fond cosmétique (pick {mode_h or 'exact'}), "
                                           f"{val:.2f} mm relue ; numéro nu]")
                            return (True, vue)
        journal.append(f"[dimxpert maison] {_nom} hybride « {vue.get('nom')} » : essais={nb_hyb}")
    _vues_det_h = []
    for _det_h in [_d for _d in _seg_det if _d.startswith("hybride")]:
        if _det_h not in _vues_det_h:
            _vues_det_h.append(_det_h)
    for _det_h in _vues_det_h[:16]:
        journal.append(f"[dimxpert maison] {_nom} seg-diag : {_det_h}")

    # §203 : silhouettes muettes de la récolte (non décodées) — les
    # lignes cosmétiques y figurent probablement (principale :
    # 6/12 sans courbe, aucun rayon cosmétique parmi les décodées).
    # Essai entité par entité : sélection _select_ent, dimension sur
    # l'entité seule, valeur relue exigée, suppression vérifiée
    # sinon (les autres muettes donnent leurs vraies longueurs).
    for vue in ordre:
        if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
            continue
        g = geoms.get(id(vue)) if geoms else None
        if not g:
            continue
        muets = g.get("_silh_muets") or []
        mat = vue.get("mat")
        if not muets or mat is None:
            continue
        _vr = _unit(tuple(mat[1])) or _unit(tuple(mat[0]))

        def _pt_muet(s, _vr=_vr):
            return tuple(_point_sur_axe(axe, orig, s)[k]
                         + (cos_r * _vr[k] if _vr else 0.0) for k in range(3))

        _s0m, _s1m = _paires_seg[0]
        spa = sheet_point_m(vue, _pt_muet(_s0m))
        spb = sheet_point_m(vue, _pt_muet(_s1m))
        if spa is None or spb is None:
            continue
        fn_m = "AddVerticalDimension2" if abs(spb[1] - spa[1]) >= abs(spb[0] - spa[0]) \
            else "AddHorizontalDimension2"
        fn_m2 = "AddHorizontalDimension2" if fn_m == "AddVerticalDimension2" \
            else "AddVerticalDimension2"
        nb_muet = 0
        for entm in muets:
            _activate_view(model, vue.get("nom"))
            _clear_sel(model)
            if not _select_ent(vue, entm, False, model):
                continue
            nb_muet += 1
            res, _lbl_m = _essais_creation(model, spb[0], spb[1], fn_m, fn_m2)  # §225
            if res is None:
                refus.append(f"{vue.get('nom')}[muette]: {fn_m} a rendu None")
                continue
            val = _dim_value(res)
            if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                sup, det_sup = delete_dim(model, vue, res)
                _clear_sel(model)
                refus.append(f"{vue.get('nom')}[muette via {fn_m}]: valeur relue {val} != {valeur} ; "
                             f"supprimée={sup} ; {det_sup[:1500]}")
                if not sup:
                    journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                   f"{refus[-1]} — arrêt global.")
                    raise PoseAbort
                continue
            _clear_sel(model)
            journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                           f"[segment muet de la récolte, {val:.2f} mm relue ; numéro nu]")
            return (True, vue)
        journal.append(f"[dimxpert maison] {_nom} muettes "
                       f"« {vue.get('nom')} » : essais={nb_muet} refus={len(refus)}")

    ext = _val(model, "Extension")
    for vue in ordre:
        if bool(vue.get("coupe")) != bool(interne) and not POSE_TOUT:  # §226 EXP toutes vues
            continue  # §188 : filetage externe en vue principale
        mat = vue.get("mat")
        if mat is None:
            continue
        for v_rad in (tuple(mat[1]), tuple(mat[0])):
            v_rad = _unit(v_rad)
            if v_rad is None:
                continue
            for s0, s1 in paires:
                for signe in (1.0, -1.0):
                    p0m = tuple(_point_sur_axe(axe, orig, s0)[k] + signe * cos_r * v_rad[k] for k in range(3))
                    p1m = tuple(_point_sur_axe(axe, orig, s1)[k] + signe * cos_r * v_rad[k] for k in range(3))
                    sp0 = sheet_point_m(vue, p0m)
                    sp1 = sheet_point_m(vue, p1m)
                    if sp0 is None or sp1 is None:
                        continue
                    _activate_view(model, vue.get("nom"))
                    _clear_sel(model)
                    # §199 : d'abord le point exact en type vide (les
                    # lignes cosmétiques) ; le _pick générique EDGE+
                    # offsets accroche les génératrices voisines
                    # (terrain §198 : cote 24,8 sur les voisines).
                    etiquette_pick = "cosmétique annotation (§232)"
                    if not (_pick_exact(ext, sp0[0], sp0[1], False, kind="ANNOTATION")
                            and _pick_exact(ext, sp1[0], sp1[1], True, kind="ANNOTATION")):
                        _clear_sel(model)
                        etiquette_pick = "cosmétique exacte"
                        if not (_pick_exact(ext, sp0[0], sp0[1], False)
                                and _pick_exact(ext, sp1[0], sp1[1], True)):
                            etiquette_pick = "cosmétique (repli)"
                            _clear_sel(model)
                            if not (_pick(ext, sp0[0], sp0[1], False)
                                    and _pick(ext, sp1[0], sp1[1], True)):
                                continue
                    fn = "AddVerticalDimension2" if abs(sp1[1] - sp0[1]) >= abs(sp1[0] - sp0[0]) \
                        else "AddHorizontalDimension2"
                    res, fn = _essais_creation(model, sp1[0], sp1[1], fn)  # §225
                    if res is None:
                        refus.append(f"{vue.get('nom')}[{etiquette_pick}]: {fn} a rendu None")
                        continue
                    val = _dim_value(res)
                    if val is None or abs(val - valeur) > TOL_LEC + 1e-9:
                        sup, det_sup = delete_dim(model, vue, res)
                        _clear_sel(model)
                        refus.append(f"{vue.get('nom')}[{etiquette_pick} via {fn}]: valeur relue {val} != {valeur} ; "
                                     f"supprimée={sup} ; {det_sup[:1500]}")
                        if not sup:
                            journal.append(f"[dimxpert maison] arrêt {label} : fausse cote NON supprimable — "
                                           f"{refus[-1]} — arrêt global.")
                            raise PoseAbort
                        continue
                    _clear_sel(model)
                    journal.append(f"[dimxpert maison] posée : {label} dans « {vue.get('nom')} » "
                                   f"[arête cosmétique duo {etiquette_pick} aux stations du modèle, rayon {cos_r:.3f} mm, {val:.2f} mm relue ; numéro nu]")
                    return (True, vue)
    # §241 (texte utilisateur sur le journal EXP §239 : « je la vois
    # moi la cote de 8 de profondeur » — dans l'EXP, la seule voie
    # qui produise un 8 en coupe est InsertModelAnnotations3
    # types=32768, 25 annotations rendues, valeur 8,0 présente en
    # coupe après import) : import CIBLÉ des marquées pour la
    # profondeur seule — on garde la cote insérée de la coupe à la
    # valeur attendue (hors doublon inter-vues §231 : même base
    # présente en principale = tronçon dupliqué, écarté) et on
    # supprime TOUTES les autres annotations insérées, pour ne pas
    # reproduire les doublons qui ont fait retirer l'insert du
    # normal (§231). Échec de suppression = arrêt net (plan non
    # enregistré par ce run), jamais de plan pollué accepté.
    if interne and not POSE_TOUT:
        _dd241 = _doc_dessin(model)
        if _dd241 is not None:
            def _dims241(_vue):
                _vo = _cast_typed(_vue.get("obj"), "IView") or _vue.get("obj")
                _out = []
                for _res241 in _seq(_call(_vo, "GetDisplayDimensions")):
                    _nm241 = _dim_name(_res241)
                    if _nm241:
                        _out.append((_nm241, _dim_value(_res241), _res241))
                return _out

            _avant241 = {}
            for _vue241 in ordre:
                try:
                    _avant241[_vue241.get("nom")] = {_n for _n, _v, _r in _dims241(_vue241)}
                except Exception:
                    _avant241[_vue241.get("nom")] = set()
            _vue_coupe241 = next((v for v in ordre if v.get("coupe")), None)
            if _vue_coupe241 is not None:
                _activate_view(model, _vue_coupe241.get("nom"))
            _ann241 = _call(_dd241, "InsertModelAnnotations3", 0, 32768,
                            True, False, False, False)
            journal.append(f"[dimxpert maison] {_nom} §241 insert marquées : "
                           f"{len(_seq(_ann241))} annotation(s) rendue(s)")
            _nouv241 = []
            for _vue241 in ordre:
                for _nm241, _vl241, _res241 in _dims241(_vue241):
                    if _nm241 not in _avant241.get(_vue241.get("nom"), set()):
                        _nouv241.append((_vue241, _nm241, _vl241, _res241))
            _bases241 = {}
            for _vue241, _nm241, _vl241, _res241 in _nouv241:
                _bases241.setdefault(_nm241.split("@")[0], set()).add(_vue241.get("nom"))
            _cands241 = []
            for _ent241 in _nouv241:
                _vue241, _nm241, _vl241, _res241 = _ent241
                if not _vue241.get("coupe"):
                    continue
                if _vl241 is None or abs(_vl241 - valeur) > TOL_LEC + 1e-9:
                    continue
                if len(_bases241.get(_nm241.split("@")[0], ())) > 1:
                    continue  # §231 : même base en principale = doublon inter-vues
                _cands241.append(_ent241)
            _garde241 = _cands241[0] if _cands241 else None
            _ech241 = 0
            for _vue241, _nm241, _vl241, _res241 in _nouv241:
                if _garde241 is not None and _res241 is _garde241[3]:
                    continue
                _sup241, _det241 = delete_dim(model, _vue241, _res241)
                if not _sup241:
                    _ech241 += 1
                    journal.append(f"[dimxpert maison] {_nom} §241 : cote insérée "
                                   f"{_nm241!r} (valeur {_vl241!r}) NON supprimable — {_det241[:400]}")
            if _garde241 is not None and not _ech241:
                _clear_sel(model)
                journal.append(f"[dimxpert maison] posée : {label} dans "
                               f"« {_garde241[0].get('nom')} » [§241 cote insérée "
                               f"{_garde241[1]!r} gardée ({_garde241[2]:.2f} mm relue), "
                               f"{len(_nouv241) - 1} autre(s) annotation(s) insérée(s) "
                               f"supprimée(s) ; candidates coupe hors doublon="
                               f"{len(_cands241)}]")
                return (True, _garde241[0])
            if _ech241:
                if _garde241 is not None:
                    delete_dim(model, _garde241[0], _garde241[3])
                journal.append(f"[dimxpert maison] arrêt {label} : import §241 pollué "
                               f"({_ech241} cote(s) insérée(s) insupprimable(s)) — arrêt global.")
                raise PoseAbort
            journal.append(f"[dimxpert maison] {_nom} §241 : aucune cote insérée "
                           f"retenue (nouvelles={len(_nouv241)}, candidates coupe "
                           f"valeur={len(_cands241)})")
    journal.append(f"[dimxpert maison] non posée : {label} — picking cosmétique sans valeur conforme"
                   + (f" ({'; '.join(refus[:4])})" if refus else ""))
    return (False, None)


# ---------------------------------------------------------------------------
# Main : ouvrir le plan, lire les fonctions du modèle, les coter une à une
# ---------------------------------------------------------------------------

def analyse_post_cotation(model, vues, journal):
    """§222 : second journal — énumère les cotes présentes sur le
    plan (lecture seule), pour comparaison avec le journal de pose
    après les suppressions manuelles de l'utilisateur."""
    total = 0
    for vue in vues or []:
        vobj = _cast_typed(vue.get("obj"), "IView") or vue.get("obj")
        dims = _seq(_call(vobj, "GetDisplayDimensions"))
        journal.append(f"[dimxpert maison] postanalyse « {vue.get('nom')} » : "
                       f"{len(dims)} cote(s) présente(s)")
        for res in dims:
            total += 1
            _nom_dim = _dim_name(res) or "?"  # §225 : casts ess./dyn.
            _dim2 = _call(res, "GetDimension2", 0)
            if _dim2 is None:
                _dim2 = _call(res, "GetDimension")
            journal.append(
                f"[dimxpert maison] postanalyse cote {_nom_dim} dans « {vue.get('nom')} » : "
                f"valeur={_dim_value(res)!r} type={_val(res, 'Type2')!r} "
                f"préfixe={_dim_text(res, 1)!r:.60} suffixe={_dim_text(res, 2)!r:.60} "
                f"texte0={_dim_text(res, 0)!r:.60}")
    journal.append(f"[dimxpert maison] postanalyse terminée : {total} cote(s) "
                   f"présente(s) au total (lecture seule, plan non enregistré)")
    return total


def _specs_exp(data):
    """§226 EXP : cotes imaginables au-delà du schéma, depuis les
    faces du modèle — Ø et rayon de chaque cylindre, rayon de
    chaque tore, Ø de référence de chaque cône. Étiquettes EXP."""
    out = []
    for f in data.get("cylindrical_faces") or []:
        _d = _nombre(f.get("diameter_mm"))
        _r = _nombre(f.get("radius_mm"))
        if _d:
            out.append({"label": f"EXP-Ø{_fmt(_d)}", "kind": "diameter_profil",
                        "value_mm": _d, "entities": [f.get("face_id")]})
        if _r:
            out.append({"label": f"EXP-R{_fmt(_r)}", "kind": "radius",
                        "value_mm": _r, "entities": [f.get("face_id")]})
    for f in data.get("toroidal_faces") or []:
        _r = _nombre(f.get("minor_radius_mm"))
        if _r:
            out.append({"label": f"EXP-Rtor{_fmt(_r)}", "kind": "radius",
                        "value_mm": _r, "entities": [f.get("face_id")]})
    for f in data.get("conical_faces") or []:
        _rr = _nombre(f.get("reference_radius_mm"))
        if _rr:
            out.append({"label": f"EXP-Øcone{_fmt(2 * _rr)}", "kind": "diameter_profil",
                        "value_mm": 2 * _rr, "entities": [f.get("face_id")]})
    # §227 EXP : distances entre plans parallèles (offsets signés)
    _pln = [f for f in (data.get("planar_faces") or [])
            if f.get("normal") and f.get("signed_offset_mm") is not None]
    _vus227 = set()
    for _i in range(len(_pln)):
        for _j in range(_i + 1, len(_pln)):
            _na, _nb = _pln[_i], _pln[_j]
            _va, _vb = tuple(_na["normal"]), tuple(_nb["normal"])
            if _va == _vb or _va == tuple(-_x for _x in _vb):
                _v = abs(float(_na["signed_offset_mm"]) - float(_nb["signed_offset_mm"]))
                _k227 = (round(_v, 3), str(_na.get("face_id")))
                if _v > 0.01 and _k227 not in _vus227:
                    _vus227.add(_k227)
                    out.append({"label": f"EXP-dist{_fmt(_v)}", "kind": "turned_segment",
                                "value_mm": _v, "entities": [_na.get("face_id")]})
    return out


def exploration_auto(doc_plan, doc_modele, vues, journal):
    """§226 EXP : appels d'import automatique — DimXpert
    AutoDimensionScheme (sur le modèle), InsertModelAnnotations3
    (combos de types), InsertModelDimensions et InsertBaseDim par
    vue, sonde AutoDimension. Chaque essai journalisé ; aucun ne
    peut arrêter le run (appels gardés via _call/_val)."""
    journal.append("[dimxpert maison] EXP §226 exploration automatique : appels d'import…")
    # 1) DimXpert AutoDimensionScheme sur le modèle (aide 2023 swdimxpertapi :
    #    Extension.DimXpertManager(config, True) -> DimXpertPart ->
    #    GetAutoDimSchemeOption -> AutoDimensionScheme(option))
    try:
        _ext_m = _val(doc_modele, "Extension")
        _cfg_obj = _call(doc_modele, "GetActiveConfiguration")
        _cfg = _texte(_val(_cfg_obj, "Name")) or "Default"
        _noms_cfg = []  # §229 : candidats (Name, GetName, Default) dédupliqués
        for _cand in (_cfg, _texte(_call(_cfg_obj, "GetName")), "Default"):
            if _cand and _cand not in _noms_cfg:
                _noms_cfg.append(_cand)
        journal.append(f"[dimxpert maison] EXP §229 configurations candidates : {_noms_cfg!r}")
        _mgr = None
        for _env_lbl, _env_dx in (("ext", _ext_m), ("ext_typée", _ext_typee(_ext_m)),
                                  ("ext_dyn", _dynamique(_ext_m))):
            for _nom_dx in _noms_cfg:
                if _mgr is not None:
                    break
                _mgr = _call(_env_dx, "DimXpertManager", _nom_dx, True)
                journal.append(f"[dimxpert maison] EXP §228 DimXpertManager({_nom_dx!r}) "
                               f"via {_env_lbl} : {'ok' if _mgr is not None else 'None'}")
            if _mgr is not None:
                break
        if _mgr is None:  # §229 : voie application (GetAddInObject)
            _app_dx = _val(doc_modele, "Application") or _call(doc_modele, "GetApplication")
            for _nom_app in ("DimXpert", "SldWorks.DimXpert"):
                _obj_app = _call(_app_dx, "GetAddInObject", _nom_app)
                journal.append(f"[dimxpert maison] EXP §229 GetAddInObject({_nom_app!r}) : "
                               f"{'ok' if _obj_app is not None else 'None'}")
                if _obj_app is not None:
                    _mgr = _obj_app
                    break
        _dxp = _val(_mgr, "DimXpertPart") if _mgr is not None else None
        _opt = _val(_dxp, "GetAutoDimSchemeOption") if _dxp is not None else None
        _ok_dx = _call(_dxp, "AutoDimensionScheme", _opt) if _dxp is not None else None
        journal.append(f"[dimxpert maison] EXP §226 DimXpert AutoDimensionScheme (modele, config {_cfg}) : "
                       f"mgr={'ok' if _mgr is not None else 'None'} part={'ok' if _dxp is not None else 'None'} "
                       f"opt={'ok' if _opt is not None else 'None'} résultat={_decrit(_ok_dx)}")
        if _dxp is not None:
            journal.append(f"[dimxpert maison] EXP §226 DimXpert features après schéma : "
                           f"{_call(_dxp, 'GetFeatureCount')!r}")
            # §227 EXP : reste de la surface DimXpert (interdits levés en EXP)
            _dopt = _call(_dxp, "GetDimOption")
            journal.append(f"[dimxpert maison] EXP §227 DimXpert GetDimOption : "
                           f"{'ok' if _dopt is not None else 'None'}")
            journal.append(f"[dimxpert maison] EXP §227 DimXpert InsertLocationDimension : "
                           f"{_decrit(_call(_dxp, 'InsertLocationDimension', _dopt))}")
            journal.append(f"[dimxpert maison] EXP §227 DimXpert InsertSizeDimension : "
                           f"{_decrit(_call(_dxp, 'InsertSizeDimension', _dopt))}")
            journal.append(f"[dimxpert maison] EXP §227 DimXpert GetAnnotations : "
                           f"{len(_seq(_call(_dxp, 'GetAnnotations')))} annotation(s)")
    except Exception as _e_dx:
        journal.append(f"[dimxpert maison] EXP §226 DimXpert AutoDimensionScheme exception : "
                       f"{type(_e_dx).__name__}: {_e_dx}")
    _dd = _doc_dessin(doc_plan)
    # 2) InsertModelAnnotations3 — Option 0 = modèle entier ; Types
    #    bitmask swInsertAnnotation (8=Dimensions, 32768=marquées
    #    pour le plan, 524288=non marquées ; exemple officiel 2022).
    for _types, _dup, _hid, _sk in ((32768, False, False, False),
                                    (8, True, True, False),
                                    (8 | 32768 | 524288, True, True, True)):
        _ann = _call(_dd, "InsertModelAnnotations3", 0, _types, True, _dup, _hid, _sk)
        journal.append(f"[dimxpert maison] EXP §226 InsertModelAnnotations3 types={_types} "
                       f"dup={_dup} hidden={_hid} sketch={_sk} : "
                       f"{len(_seq(_ann))} annotation(s) rendue(s)")
    # 3) par vue : InsertModelDimensions + InsertBaseDim, puis sonde.
    for _vue in vues or []:
        _activate_view(doc_plan, _vue.get("nom"))
        journal.append(f"[dimxpert maison] EXP §226 InsertModelDimensions(0) "
                       f"« {_vue.get('nom')} » : {_decrit(_call(_dd, 'InsertModelDimensions', 0))}")
        journal.append(f"[dimxpert maison] EXP §226 InsertBaseDim "
                       f"« {_vue.get('nom')} » : {_decrit(_call(_dd, 'InsertBaseDim'))}")
    # §231 EXP : où les inserts ont-ils mis les cotes ? (par vue)
    for _nom_vx, _vals_vx in _valeurs_cotes_presentes(doc_plan, vues).items():
        journal.append(f"[dimxpert maison] EXP §231 valeurs présentes « {_nom_vx} » : "
                       f"{sorted(_vals_vx)!r}")
    _sonde_ad = _val(_dd, "AutoDimension")
    journal.append(f"[dimxpert maison] EXP §226 sonde IDrawingDoc.AutoDimension : "
                   f"{'présent' if _sonde_ad is not None else 'absent'}")
    journal.append(f"[dimxpert maison] EXP §226 AutoDimension(0) tenté : "
                   f"{_decrit(_call(_dd, 'AutoDimension', 0))}")


def _valeurs_cotes_presentes(doc_plan, vues):
    """§230 : valeurs arrondies (0,01 mm) des cotes déjà sur le
    plan, par vue — base de la déduplication schéma ↔ insérées."""
    _out = {}
    for _vue in vues or []:
        _vals = set()
        _vobj = _cast_typed(_vue.get("obj"), "IView") or _vue.get("obj")
        for _res in _seq(_call(_vobj, "GetDisplayDimensions")):
            _v = _dim_value(_res)
            if _v is not None:
                _vals.add(round(_v, 2))
        _out[_vue.get("nom")] = _vals
    return _out


def _bool259(v):
    return bool(v) and v is not False


def _recree_rayon_pli275(doc_plan, vue, res_src, valeur_mm, geoms, journal):
    """§275 (terrain §274 test 5 + clarification utilisateur) : le
    R3 de pli importé en plan1 a un leader qui ne désigne rien ;
    il est recréé sur l'arc de rayon égal DE LA MÊME VUE
    (création vérifiée d'abord, copie importée supprimée ensuite,
    rollback sinon). « si on le supprime purement et simplement
    c'est bon ; il faudrait juste ajouter à un endroit un rayon
    de pliage sur la vue de mise en plan 1 »."""
    if valeur_mm is None:
        return False
    refus = []
    for cand in _cands_rayon([vue], geoms, float(valeur_mm)):
        ok, det, val, res = create_dim(doc_plan, vue, cand["ents"],
                                       cand["reps"], cand["mode"])
        if not ok or val is None or abs(val - float(valeur_mm)) > TOL_LEC + 1e-9:
            if res is not None:
                delete_dim(doc_plan, vue, res)
                _clear_sel(doc_plan)
            refus.append(f"[{det}]: relue={val}")
            continue
        spec_mig = {"kind": "radius", "value_mm": float(valeur_mm),
                    "label": "R" + _fmt(float(valeur_mm))}
        ok_t, det_t = apply_text(res, spec_mig, cand)
        if not ok_t:
            delete_dim(doc_plan, vue, res)
            _clear_sel(doc_plan)
            refus.append(f"[texte]: {det_t}")
            continue
        sup_src, det_src = delete_dim(doc_plan, vue, res_src)
        if not sup_src:  # rollback : la copie importée fait foi
            delete_dim(doc_plan, vue, res)
            _clear_sel(doc_plan)
            journal.append(f"[dimxpert maison] §275 recréation rayon de pli impossible "
                           f"(copie importée non supprimable) — copie gardée")
            return False
        _clear_sel(doc_plan)
        journal.append(f"[dimxpert maison] §275 rayon de pli R{_fmt(float(valeur_mm))} recréé sur "
                       f"l'arc dans « {vue.get('nom')} » ({det}, {val:.2f} mm relue) ; "
                       f"copie importée supprimée=True")
        return True
    journal.append(f"[dimxpert maison] §275 recréation rayon de pli impossible "
                   f"(R{_fmt(float(valeur_mm))}) : "
                   f"{(' ; '.join(refus[:3]) if refus else 'aucun arc du rayon dans la vue')}"
                   f" — copie gardée")
    return False


def _repositionne_angle259(res, vue, nom, journal):
    """§259 (terrain §258 : D3@Répétition circulaire1 gardée en
    plan5, valeur 20° lue au journal, mais invisible sur le plan —
    texte/arc importés au centre, sous le carré central) : une
    cote d'angle gardée est rendue visible et repositionnée sous
    le contour de sa vue (centre bas, 12 mm sous le contour).
    Doc officielle : IAnnotation.SetPosition2 (origine = coin
    haut-gauche de la zone de texte ; texte décalé coupé le temps
    du déplacement pour entraîner la cote entière), IView.GetOutline."""
    ann = None
    for cand in (res, _cast_typed(res, "IDisplayDimension"), _dynamique(res)):
        ann = _call(cand, "GetAnnotation")
        if ann is not None:
            break
    if ann is None:
        journal.append(f"[dimxpert maison] §259 angle {nom} : annotation "
                       f"introuvable, position inchangée")
        return
    vo = _cast_typed(vue.get("obj"), "IView") or vue.get("obj")
    out = _floats(_call(vo, "GetOutline"), 4)
    pos = _floats(_call(ann, "GetPosition"), 3)
    if out is not None:
        tx, ty = (out[0] + out[2]) / 2.0, out[1] - 0.012
    elif pos is not None:
        tx, ty = pos[0], pos[1] - 0.05
    else:
        journal.append(f"[dimxpert maison] §259 angle {nom} : ni contour "
                       f"de vue ni position lus, inchangé")
        return
    try:
        ann.Visible = True
    except Exception as exc259:
        if _est_mort(exc259):
            raise _SwMort(str(exc259)[:160]) from exc259
    disp = _cast_typed(res, "IDisplayDimension") or _dynamique(res) or res
    off0 = _val(disp, "OffsetText")
    try:
        disp.OffsetText = False
    except Exception as exc259:
        if _est_mort(exc259):
            raise _SwMort(str(exc259)[:160]) from exc259
        off0 = None
    ok259 = _bool259(_call(ann, "SetPosition2", tx, ty, 0.0))
    if not ok259:
        ok259 = _bool259(_call(ann, "SetPosition", tx, ty, 0.0))
    if off0 is not None:
        try:
            disp.OffsetText = off0
        except Exception as exc259:
            if _est_mort(exc259):
                raise _SwMort(str(exc259)[:160]) from exc259
    journal.append(f"[dimxpert maison] §259 angle {nom} "
                   f"{'repositionné visible' if ok259 else 'NON repositionné'} "
                   f"(avant={pos!r} -> ({tx:.4f}, {ty:.4f}, 0) m)")


def _designation_cutlist296(nom):
    """§296 : désignation affichée d'une liste de coupe weldment —
    le nom du dossier (« UPE 140<1> ») sans son compteur final."""
    n = str(nom or "").strip()
    if "<" in n and n.endswith(">"):
        tete, suffixe = n.rsplit("<", 1)
        if suffixe[:-1].strip().isdigit() and tete.strip():
            return tete.strip()
    return n


def _bulles_vue300(vue, diag=None):
    """§300+§301+§303 : bulles BOM présentes dans la vue, [(annotation,
    note, texte)]. §301 (terrain §300 : purge « 0 bulle(s) » sur
    test 1/test 6 alors qu'une bulle §296 était enregistrée) :
    la chaîne GetFirstAnnotation3/GetNext3 donne des annotations
    en lecture seule — on passe par IView.GetAnnotations (objets
    modifiables, guide officiel « Getting and Setting
    Annotations »), la chaîne restant en repli ; la note se prend
    via IAnnotation.GetSpecificAnnotation ; IsBomBalloon et
    HasBalloon sont des méthodes (doc 2023) lues par _val — les
    deux verdicts essayés sans saut sur False (§306 : bulle libre
    §296 = HasBalloon, pas IsBomBalloon). Texte :
    GetBomBalloonText(True/False), replis GetCompoundTextAtIndex(0)
    (obsolète post-2016) puis GetText. On garde l'enveloppe la plus
    complète (dynamique, brute, typée IView — patron
    _dims_vue277), borné ≤200 annotations.
    §303 (terrain §§300-302 : purge « 0 bulle(s) » malgré bulle
    §296 présente et sauvée) : `diag` reçoit une ligne résumant,
    par enveloppe, le nombre d'annotations vues, les `GetType`
    et le verdict `_note_bulle` (est-bulle ou non) — journalisée
    uniquement par la purge, une seule fois. Aucun de ces
    appels ne modifie quoi que ce soit."""
    vobj = vue.get("obj") if isinstance(vue, dict) else None
    if vobj is None:
        return []

    def _note_bulle(ann):
        spec = _call(ann, "GetSpecificAnnotation")
        vus = []
        for cand in (spec, _cast_typed(spec, "INote"), _dynamique(spec),
                     _cast_typed(ann, "INote"), _dynamique(ann), ann):
            if cand is None or any(cand is v for v in vus):
                continue
            vus.append(cand)
            _flag(cand, "IsBomBalloon", "HasBalloon", "GetBomBalloonText",
                  "GetCompoundTextAtIndex", "GetText")  # §306 CDispatch
            # §306 (doc 2023 : IsBomBalloon EST une méthode ; terrain
            # §305 : la bulle §296 est un ballon libre à texte custom
            # -> IsBomBalloon() False mais HasBalloon() True. L'ancien
            # code ne tentait HasBalloon que si IsBomBalloon rendait
            # None — False sautait le repli, d'où « 0 bulle(s) »
            # partout malgré les notes présentes : les deux verdicts
            # sont maintenant essayés, jamais sautés sur False.)
            if _val(cand, "IsBomBalloon") or _val(cand, "HasBalloon"):
                return cand
        return None

    def _texte_bulle(note):
        # §306 : GetBomBalloonText(Upper=True) — l'argument booléen
        # est requis (doc/VBA officiel ; sans arg -> erreur -> None,
        # terrain §296 « relu=None »). GetCompoundTextAtIndex est
        # OBSOLÈTE post-2016 : repli seulement, devant GetText.
        for _bt_arg in (True, False):
            _bt = _call(note, "GetBomBalloonText", _bt_arg)
            if isinstance(_bt, (list, tuple)) and _bt:
                _bt = _bt[0]
            if _texte(_bt):
                return _texte(_bt).strip()
        texte = (_texte(_call(note, "GetCompoundTextAtIndex", 0))
                 or "").strip()
        if not texte:
            texte = (_texte(_val(note, "GetText")) or "").strip()
        return texte

    meilleur = []
    _res303 = []  # §303 : résumé de diagnostic par enveloppe
    for cand in (_dynamique(vobj), vobj, _cast_typed(vobj, "IView")):
        if cand is None:
            continue
        anns = _call(cand, "GetAnnotations")  # §301 : voie modifiable
        _via = "annotations"
        if anns is not None:
            seq_ann = _seq(anns)
        else:  # repli chaîne lecture seule (§299/§300)
            _via = "chaine"
            seq_ann = []
            ann = _call(cand, "GetFirstAnnotation3")
            garde = 0
            while ann is not None and garde < 200:
                garde += 1
                seq_ann.append(ann)
                suiv = _call(ann, "GetNext3")
                if suiv is None or suiv is ann:
                    break
                ann = suiv
        bulles = []
        _types303 = {}
        for ann in seq_ann[:200]:
            if ann is None:
                continue
            note = _note_bulle(ann)
            if diag is not None:  # §303 : pas d'appels COM de diag hors demande explicite
                _type303 = _val(ann, "GetType")
                _types303[_type303] = _types303.get(_type303, 0) + 1
            if note is not None:
                bulles.append((ann, note, _texte_bulle(note)))
        if diag is not None:
            _res303.append(f"{_decrit(cand)}: {len(seq_ann)} ann "
                           f"({', '.join(f'{k}x{v}' for k, v in _types303.items()) or 'vide'}) "
                           f"via {_via}, {len(bulles)} bulle(s)")
        if len(bulles) > len(meilleur):
            meilleur = bulles
    if diag is not None and _res303:
        diag.append(" ; ".join(_res303))
    return meilleur


def _supprime_bulle300(doc_plan, vue, ann, note=None):
    """§300+§301 : supprime une bulle par le patron éprouvé de
    delete_dim (sélection d'annotation puis DeleteSelection2(0)).
    Voies : annotation de la note (INote.GetAnnotation) puis
    annotation/note données, Select3(None puis SelectData),
    replis Select2 ; DeleteSelection2 sur l'Extension typée,
    dynamique puis brute. Retourne True si une sélection a pu
    être supprimée — l'appelant revérifie par re-listage des
    bulles (le retour COM seul n'est pas probant)."""
    if ann is None and note is None:
        return False
    ext = _val(doc_plan, "Extension")
    if ext is None:
        return False
    sm = _val(doc_plan, "SelectionManager")
    _activate_view(doc_plan, vue.get("nom") if isinstance(vue, dict) else None)
    _clear_sel(doc_plan)
    seldata = _seldata_vue(sm, (vue.get("obj") if isinstance(vue, dict)
                                else None), doc_plan)
    ann_note = _call(note, "GetAnnotation") if note is not None else None
    cibles = []
    for cand in (ann_note, _cast_typed(ann_note, "IAnnotation"),
                 _dynamique(ann_note),
                 ann, _cast_typed(ann, "IAnnotation"), _dynamique(ann),
                 note, _cast_typed(note, "INote"), _dynamique(note)):
        if cand is not None and all(cand is not c for c in cibles):
            cibles.append(cand)
    choisi = False
    for cible in cibles:
        for _a, _b in ((False, None), (False, seldata)):
            if bool(_call(cible, "Select3", _a, _b)):
                choisi = True
                break
        if not choisi and seldata is not None:
            if bool(_call(cible, "Select2", False, seldata)):
                choisi = True
            elif bool(_call(cible, "Select2", seldata, 0)):
                choisi = True
        if choisi:
            break
    if not choisi:
        _clear_sel(doc_plan)
        return False
    vus_ext = []
    for ext_c in (_ext_typee(ext), _dynamique(ext), ext):
        if ext_c is None or any(ext_c is v for v in vus_ext):
            continue
        vus_ext.append(ext_c)
        _call(ext_c, "DeleteSelection2", 0)
    _clear_sel(doc_plan)
    return True


def _bulle_deja296(vue, designation):
    """§299/§300/§301 : True si une bulle BOM portant déjà
    `designation` existe dans la vue. Anti-doublon de filet :
    la purge §277 supprime aussi les bulles (§300), mais si la
    case n'est pas cochée — ou si une bulle n'a pas pu être
    supprimée — on ne la repose pas en double (terrain §298
    test 6, 2e run ; listage terrain corrigé §301)."""
    return any(texte == designation
               for _ann, _note, texte in _bulles_vue300(vue))


def _pose_bulles_profiles296(doc_plan, vues, journal, faits, data):
    """§296 (demande utilisateur terrain §295, pièce test 1
    mécano-soudée : « il manque juste une bulle qui indique le
    profilé » — capture : texte libre « UPE 140 » sans forme,
    leader sur le membre) : une bulle par liste de coupe
    weldment distincte, accrochée au centre projeté du modèle
    dans la première vue pleine (picking FACE puis EDGE puis
    vide), créée par InsertBOMBalloon2 (Style swBS_None=0,
    UpperTextContent swBalloonTextCustom=0), texte posé après
    création par SetBomBalloonText (aide officielle : le texte
    d'une bulle BOM ne se règle qu'après insertion via INote).
    Valeur Custom côté INote : 1 (décalage documenté face à
    swBalloonTextContent_e — relecture GetBomBalloonText au
    journal pour trancher au terrain). Échec = journal
    seulement : les cotes sont déjà posées. Borné ≤4 bulles."""
    cutlists = (faits or {}).get("cutlists") or []
    membres = (faits or {}).get("weld_members") or []
    if not cutlists or not membres:
        return 0
    bmin, bmax = (data or {}).get("bbox_min_mm"), (data or {}).get("bbox_max_mm")
    if not bmin or not bmax:
        journal.append("[dimxpert maison] §296 bulle profilé : boîte "
                       "englobante illisible, bulle non posée")
        return 0
    centre296 = tuple((float(bmin[k]) + float(bmax[k])) / 2.0 for k in range(3))
    vue_cible = next((v for v in vues if not v.get("coupe")), None) \
        or (vues[0] if vues else None)
    if vue_cible is None:
        return 0
    pt296 = sheet_point_m(vue_cible, centre296)
    if pt296 is None:
        journal.append("[dimxpert maison] §296 bulle profilé : projection "
                       "du centre illisible, bulle non posée")
        return 0
    ext296 = _val(doc_plan, "Extension")
    posees296, vus296 = 0, set()
    for nom296 in cutlists:
        des296 = _designation_cutlist296(nom296)
        if not des296 or des296 in vus296:
            continue
        vus296.add(des296)
        if len(vus296) > 4:
            break
        if _bulle_deja296(vue_cible, des296):  # §299 : pas de doublon entre runs
            journal.append(f"[dimxpert maison] §296 bulle « {des296} » déjà "
                           f"présente dans « {vue_cible.get('nom')} » — non doublée")
            continue
        _activate_view(doc_plan, vue_cible.get("nom"))
        _clear_sel(doc_plan)
        accroche296 = None
        for kind296 in ("FACE", "EDGE", ""):
            if _pick_exact(ext296, pt296[0], pt296[1], False, kind296):
                accroche296 = kind296 or "vide"
                break
        if accroche296 is None:
            journal.append(f"[dimxpert maison] §296 bulle « {des296} » non "
                           f"posée : aucun accrochage au centre projeté "
                           f"(FACE/EDGE/vide refusés)")
            continue
        note296 = None
        for env296 in (_ext_typee(ext296), _dynamique(ext296), ext296):
            if env296 is None:
                continue
            opts296 = _call(env296, "CreateBalloonOptions")
            if opts296 is None:
                continue
            for _prop296, _val296 in (("Style", 0), ("Size", 0),
                                      ("UpperTextContent", 0),
                                      ("ShowQuantity", False)):
                try:
                    setattr(opts296, _prop296, _val296)
                except Exception:
                    pass
            note296 = _call(env296, "InsertBOMBalloon2", opts296)
            if note296 is not None:
                break
        if note296 is None:
            journal.append(f"[dimxpert maison] §296 bulle « {des296} » non "
                           f"posée : InsertBOMBalloon2 sans note "
                           f"(accrochage {accroche296})")
            continue
        _ok_txt296 = _call(note296, "SetBomBalloonText", 1, des296, 1, "")
        _relu296 = _call(note296, "GetBomBalloonText", True)  # §306 : arg booléen requis
        ann296 = _call(note296, "GetAnnotation")
        _pos296 = _call(ann296, "GetPosition")
        _call(ann296, "SetPosition",
              float(pt296[0]) + 0.05, float(pt296[1]) + 0.02, 0.0)
        journal.append(f"[dimxpert maison] §296 bulle profilé posée "
                       f"« {des296} » dans « {vue_cible.get('nom')} » "
                       f"(accrochage {accroche296}, texte posé={_ok_txt296!r}, "
                       f"relu={_decrit(_relu296)}, position avant={_decrit(_pos296)})")
        # §305 (analyse Alice terrain §304 test 6 : note « Bosch
        # 30×30L » répétée 2× dans la même vue — bulle préexistante
        # non vue au contrôle §299) : re-listage après pose ;
        # doublons au-delà du premier supprimés (patron §300,
        # revérifiés par l'appelant au run suivant).
        _dups305 = [b for b in _bulles_vue300(vue_cible) if b[2] == des296]
        _supp305 = 0
        for _ann305, _note305, _txt305 in _dups305[1:]:
            if _supprime_bulle300(doc_plan, vue_cible, _ann305, _note305):
                _supp305 += 1
        if len(_dups305) > 1:
            journal.append(f"[dimxpert maison] §305 bulle « {des296} » "
                           f"en doublon dans « {vue_cible.get('nom')} » : "
                           f"{len(_dups305)} exemplaire(s) relu(s), "
                           f"{_supp305} supprimé(s) — 1 seule conservée (§305)")
        posees296 += 1
    return posees296


def _attache_chamfrein302(res, diag=None):
    """§302 (reprise test 5, stand-by levé) : entités attachées à
    une cote chanfrein importée + point de leader, lus AVANT sa
    suppression §248 — la copie importée prouve que la diagonale
    est dimensionnable dans sa vue ; ses attaches désignent les
    arêtes exactes pour la création type10 (§271). §303 (terrain
    §302 test 5 : capture muette, aucune ligne au journal) : la
    doc 2023 dit GetAttachedEntities2 OBSOLÈTE, remplacé par
    GetAttachedEntities3 (+ GetAttachedEntityCount3) — l'appel
    obsolète seul rendait None en silence. Ordre 3 → 2 → legacy,
    chaque essai via _essai ; si rien ne rend, `diag` (liste)
    reçoit une ligne de diagnostic bornée (enveloppe ann,
    compteurs, erreurs par méthode) que l'appelant journalise.
    GetLeaderPointsAtIndex(0) (1er point = bout de flèche sur la
    géométrie), GetPosition en repli. Retourne (ents, pt_leader,
    pt_position) ou None si aucune entité attachée n'est lisible.
    Points feuille (x, y) en mètres, ou None."""
    if res is None:
        return None
    ann = None
    for cand in (res, _cast_typed(res, "IDisplayDimension"), _dynamique(res)):
        ann = _call(cand, "GetAnnotation")
        if ann is not None:
            break
    if ann is None:
        ann = _cast_typed(res, "IAnnotation") or _dynamique(res) or res
    ents = []
    _diag303 = []
    for cand in (ann, _cast_typed(ann, "IAnnotation"), _dynamique(ann), res):
        if cand is None:
            continue
        _flag(cand, "GetAttachedEntities3", "GetAttachedEntities2",
              "GetAttachedEntities", "GetLeaderCount",
              "GetLeaderPointsAtIndex", "GetPosition")  # §306 CDispatch
        for _meth302 in ("GetAttachedEntities3", "GetAttachedEntities2",
                         "GetAttachedEntities"):
            brut, _err302 = _essai(cand, _meth302)
            _nb302 = len([e for e in _seq(brut) if e is not None])
            _diag303.append(f"{_meth302}@{_decrit(cand)}={_nb302} err={_err302!r}")
            if _nb302:
                ents = [e for e in _seq(brut) if e is not None]
                break
        if ents:
            break
    def _pt302(val):
        vals = _floats(val, 2)
        return (vals[0], vals[1]) if vals else None

    # §306 (terrain §305 : leader illisible via l'ann CDispatch —
    # « TypeError: 'NoneType' object is not callable » sur toutes
    # ses méthodes, jamais tenté via le cast IAnnotation qui, lui,
    # répond) : lectures leader/position sur TOUTES les enveloppes
    # (cast d'abord, flag CDispatch), premier point lu gagne.
    _envs306 = []
    for _c306 in (_cast_typed(ann, "IAnnotation"), ann, _dynamique(ann),
                  _cast_typed(res, "IDisplayDimension"), res):
        if _c306 is None or any(_c306 is _e306 for _e306 in _envs306):
            continue
        _envs306.append(_c306)
    pt_leader = pt_pos = None
    for _env306 in _envs306:
        _flag(_env306, "GetLeaderCount", "GetLeaderPointsAtIndex",
              "GetPosition")  # §306 CDispatch
        if pt_leader is None:
            if _val(_env306, "GetLeaderCount"):
                pt_leader = _pt302(_call(_env306, "GetLeaderPointsAtIndex", 0))
            if pt_leader is None:  # §305 : compteur muet — essai direct borné
                pt_leader = _pt302(_call(_env306, "GetLeaderPointsAtIndex", 0))
        if pt_pos is None:
            pt_pos = _pt302(_call(_env306, "GetPosition"))
        if pt_leader is not None and pt_pos is not None:
            break
    if not ents:
        # §305 (terrain §303/§304 tests 5/4 : GetAttachedEntities3
        # rend [] partout, count3=0 — doc 2021 : tableau vide si
        # l'annotation n'est associée à aucune géométrie) : le
        # point de leader reste exploitable par picking exact
        # (§292 borné au point désigné par la copie importée
        # elle-même). Ni entités ni points -> diag + None (§303).
        if pt_leader is None and pt_pos is None:
            if diag is not None:
                _nb3 = _val(ann, "GetAttachedEntityCount3")
                diag.append(f"ann={_decrit(ann)} count3={_nb3!r} | "
                            + " ; ".join(_diag303[:6])
                            + f" | leader@{len(_envs306)}env "
                              f"pt={pt_leader!r} pos={pt_pos!r}")  # §306
            return None
        return ([], pt_leader, pt_pos)
    return (ents, pt_leader, pt_pos)


def _nom_vue_modele308(mod_doc, orient, id_vue, journal):
    """§308 (terrain campagne §307 : création §302B muette
    res=None err=None sur *Front/*Top/*Right avec les 4 enveloppes)
    : nom RÉEL de la vue standard dans le modèle — sur SolidWorks
    localisé (FR), les vues standards ne s'appellent pas
    *Front/*Top/*Right et CreateDrawViewFromModelView3 rend None
    en silence (doc officielle : ViewName doit correspondre
    EXACTEMENT au nom de la vue du modèle). GetModelViewNames
    liste les noms du modèle ; l'orientation cible
    (swStandardViews_e : 1=Front, 2=Top, 3=Right) est retrouvée
    par égalité de matrice de rotation (GetNamedViewRotation sur
    l'extension vs GetStandardViewRotation — 9 doubles chacun,
    doc officielle). Repli : nom littéral si déjà présent
    (installation EN), sinon 1er nom préfixé « * » journalisé.
    None si illisible."""
    if mod_doc is None:
        return None
    _ext308 = _val(mod_doc, "Extension")
    _noms308 = []
    for _env308 in (mod_doc, _dynamique(mod_doc)):
        if _env308 is None:
            continue
        _flag(_env308, "GetModelViewNames", "GetStandardViewRotation")
        _noms308 = [_n for _n in _seq(_call(_env308, "GetModelViewNames"))
                    if isinstance(_n, str) and _n.strip()]
        if _noms308:
            break
    if not _noms308:
        journal.append(f"[dimxpert maison] §308 noms de vues du modèle "
                       f"illisibles (GetModelViewNames muet) — littéral {orient!r}")
        return None
    journal.append(f"[dimxpert maison] §308 vues du modèle : {_noms308}")
    if orient in _noms308:
        return orient
    # §309 (terrain §308 : noms FR listés ['*Normal à', '*Face', …]
    # mais AUCUNE rotation en correspondance via CDispatch -> repli
    # '*Normal à' pour les 3 orientations) : casts typés d'abord
    # (IModelDoc2 / IModelDocExtension), diag des rotations lues si
    # échec, puis repli littéral localisé (noms FR observés terrain).
    _rot_cible308 = None
    for _env308 in (_cast_typed(mod_doc, "IModelDoc2"), mod_doc,
                    _dynamique(mod_doc)):
        if _env308 is None:
            continue
        _flag(_env308, "GetStandardViewRotation")
        _rot_cible308 = _floats(_call(_env308, "GetStandardViewRotation",
                                      id_vue), 9)
        if _rot_cible308:
            break
    _diag_rot309 = []
    # §311 sommeil rotation (terrain §309 : rotations nommées toutes
    # nulles via CDispatch sur install FR — diag §309 [0.0]*9 partout —
    # alors que le repli littéral localisé ci-dessous pose 120/120) :
    # SONDE sur la 1re vue nommée ; muette (None ou zéros) -> balayage
    # des rotations sauté, repli littéral direct. Une rotation saine
    # (non nulle) relance le balayage complet (§308 inchangé).
    _rot_muet311 = False
    if _rot_cible308 and SOMMEIL_EXTRACTIONS.get("rotation_vues302B"):
        _sonde311 = None
        for _env311 in (_cast_typed(_ext308, "IModelDocExtension"),
                        _ext308, _dynamique(_ext308)):
            if _env311 is None:
                continue
            _flag(_env311, "GetNamedViewRotation")
            _sonde311 = _floats(_call(_env311, "GetNamedViewRotation",
                                      _noms308[0]), 9)
            if _sonde311:
                break
        _rot_muet311 = (not _sonde311) or all(abs(_v) < 1e-9
                                              for _v in _sonde311)
        if _rot_muet311:
            journal.append(f"[dimxpert maison] §311 rotation "
                           f"{_noms308[0]!r} muette (sonde) — "
                           f"correspondance par rotation en sommeil "
                           f"pour {orient}, repli littéral direct")
    if _rot_cible308 and not _rot_muet311:
        _rot_cible308 = _rot_cible308[:9]
        for _env308 in (_cast_typed(_ext308, "IModelDocExtension"), _ext308,
                        _dynamique(_ext308)):
            if _env308 is None:
                continue
            _flag(_env308, "GetNamedViewRotation")
            for _nm308 in _noms308:
                _rot308 = _floats(_call(_env308, "GetNamedViewRotation",
                                        _nm308), 9)
                if not _rot308:
                    continue
                _rot308 = _rot308[:9]
                if len(_diag_rot309) < 3:
                    _diag_rot309.append(
                        (_nm308, [round(_v, 3) for _v in _rot308]))
                if all(abs(_rot308[k] - _rot_cible308[k]) < 1e-4
                       for k in range(9)):
                    journal.append(f"[dimxpert maison] §308 vue {orient} "
                                   f"résolue en {_nm308!r} (rotation id={id_vue})")
                    return _nm308
            if _diag_rot309:
                break
        journal.append(f"[dimxpert maison] §308 aucune vue du modèle à la "
                       f"rotation de {orient} (id={id_vue}, cible="
                       f"{[round(_v, 3) for _v in _rot_cible308]}) — diag "
                       f"rotations nommées={_diag_rot309} (§309)")
    elif _rot_cible308:  # §311 : rotation muette (sonde) — déjà journalisé
        pass
    else:
        journal.append(f"[dimxpert maison] §308 rotation cible illisible "
                       f"(GetStandardViewRotation id={id_vue} muet) (§309)")
    _fr309 = {"*Front": ("*Face", "*Avant"), "*Top": ("*Dessus",),
              "*Right": ("*Droite",)}.get(orient) or ()
    for _nm308 in _fr309:
        if _nm308 in _noms308:
            journal.append(f"[dimxpert maison] §308 vue {orient} : repli "
                           f"nom localisé {_nm308!r} (§309)")
            return _nm308
    for _nm308 in _noms308:
        if _nm308.startswith("*"):
            journal.append(f"[dimxpert maison] §308 vue {orient} : repli "
                           f"1er nom standard {_nm308!r}")
            return _nm308
    return None


def _import_modele_247(doc_plan, vues, journal, faits, geoms=None, interieurs=None, sw=None, diag_modele=None):  # §315 : diag_modele
    """§247 (postanalyse utilisateur après run EXP : seules les
    cotes IMPORTÉES du modèle ont survécu au tri manuel —
    D@Esquisse1/Chanfrein/Filetage/Congé, Ø en type6, angle du
    chanfrein en type3, jambe/longueurs/profondeur en type2, R
    en type5 ; zéro cote créée RD gardée) : le mode normal
    applique ça à la lettre — InsertModelAnnotations3
    types=32768 (arguments du journal EXP §226), puis §248.
    Import vide -> les créations RD (§246) restent le repli.
    §251 (procédure généralisée utilisateur) : seules les cotes
    dites sont gardées (types 2/5/6 de la référence) ; en coupe,
    l'intérieur n'est gardé que là où l'élément est VISIBLE
    dans la géométrie récoltée de la vue (plusieurs coupes
    possibles), jamais en vue non-coupe.
    §253 (règle utilisateur) : un enlèvement de matière (et
    son esquisse profil) est systématiquement gardé en coupe
    — sa profondeur et la partie enlevée vivent dans le
    profil coupé.
    §254 (régression pièce test 2 corrigée) : l'intérieur est
    gardé d'abord dans une coupe où il est visible ; le
    repli « toute vue visible » (§252) ne sert qu'en
    l'absence de copie visible en coupe (trou vu de face).
    §255 (Q1/Q2/Q4 confirmées par l'utilisateur) : les cotes
    d'une esquisse restent ensemble dans sa vue d'attache
    (profil en vraie grandeur : vue rendant le plus de ses
    cotes, non-coupe à égalité) ; §253 ne force plus que la
    fonction d'enlèvement en coupe ; un intérieur invisible
    partout mais présent en vue non récoltée y est gardé.
    §257 (doc officielle + terrain test 4 §256 non concluant) :
    les callouts de trous sont IMPORTÉS (bit 1048576 — jetons
    étendus par SolidWorks), la création manuelle §256 est
    abandonnée ; un 2e import hidden rattrape les angles
    cotés/marques (type3 admis hors chanfrein), garde snapshot
    anti-flood hors type3. §268E : imports des marquées par vue
    SÉLECTIONNÉE au combo officiel AVANT les imports toutes-vues
    (doc 2019 : DuplicateDims=True élimine les doublons, False
    les permet ; AllViews=False vise la vue sélectionnée ;
    §§261-264 après les toutes-vues = 0 au terrain) — les
    positions de perçages (Esquisse6/8/10) et
    l'angle d'esquisse ne sont rendus que dans une vue NEUVE
    (preuve : import UI de l'utilisateur dans plan9) — §268E
    crée une vue temporaire, y importe, rattache les manquantes
    à la 1re vue pleine (AttachAnnotation) et la supprime.
    §258 (terrain §257 test 4) : imports en 3 temps — les marquées
    rendues par le 2e import (hidden) sont admises (D1/D2@Esquisse5
    restaurées), seul l'import général ne laisse entrer que les
    type3 nouveaux ; un groupe RD importé est un callout — sans
    signature (fentes « 6 X16 ») il est écarté, la tuyauterie G
    matchée par désignation est gardée ; angles d'esquisse
    extraits de l'arbre + tentative d'import placement."""
    _dd = _doc_dessin(doc_plan)
    def _bases258():
        """§258 : bases de cotes présentes (D@feat / RD…) — clefs
        d'admission des imports suivants."""
        _bases = set()
        for _vue258 in vues or []:
            _vo258 = _cast_typed(_vue258.get("obj"), "IView") or _vue258.get("obj")
            for _res258 in _seq(_call(_vo258, "GetDisplayDimensions")):
                _nm258 = _dim_name(_res258) or ""
                _sg258 = _nm258.split("@")
                _bases.add(_nm258 if _sg258[0].startswith("RD")
                           else ("@".join(_sg258[:2]) if len(_sg258) > 1 else _nm258))
        return _bases

    # §265 (terrain §264 : patron officiel APRÈS les imports 1-2
    # = toujours 0 annotation) : les imports par vue passent
    # AVANT les imports toutes-vues, sur dessin vierge — les
    # conditions de l'import UI de l'utilisateur dans sa vue
    # neuve (plan9 : positions Esquisse6/8/10 + angle rendus).
    # Même patron §264 (sélection DRAWINGVIEW append=False +
    # activation, sélection maintenue, dup=False = doublons
    # permis). Terrain §265 : A (sk=False) rend 14/18 en
    # plan5/plan7 mais PAS Esquisse6/8/10 ni l'angle ; B
    # (sk=True) = 0 après A. Terrain §266 : C (hidden=True)
    # APRÈS A = 0 aussi (conclusif seulement si A n'a rien
    # consommé). §267 : protocole propre — C (hidden=True)
    # D'ABORD sur dessin vierge, puis A (tests l'hypothèse
    # esquisses cachées sans pollution d'ordre) ; puis SONDE D
    # Types=8 par vue (hidden=True) NON admise : ses nouveautés
    # sont journalisées, le nettoyage §257 admet de toute façon
    # les type3 (angles) rendus, les linéaires sonde restent
    # écartés (§251) tant que le terrain n'a pas tranché.
    # Nouveautés A+C admises comme marquées (snapshot) ; les
    # imports 1-2 complètent ensuite, §248 élimine les copies.
    _avant265 = _bases258()
    _ext265_obj = _val(doc_plan, "Extension")
    _ext265 = (_cast_typed(_ext265_obj, "IModelDocExtension") or _ext265_obj
               or _dynamique(_ext265_obj)) if _ext265_obj is not None else None
    _call(doc_plan, "ClearSelection2", True)
    _nb_pv265 = 0
    for _types265, _hid265, _tag265 in ((32768, True, "C"), (32768, False, "A")):
        for _vue265 in vues or []:
            if _vue265.get("coupe"):
                continue
            _sel265 = _call(_ext265, "SelectByID2", _vue265.get("nom"),
                            "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0, None, 0) \
                if _ext265 is not None else None
            _activ265 = _activate_view(doc_plan, _vue265.get("nom"))
            _ann265 = _call(_dd, "InsertModelAnnotations3", 0, _types265, False,
                            False, _hid265, False)
            _nb265 = len(_seq(_ann265))
            _nb_pv265 += _nb265
            journal.append(f"[dimxpert maison] §267{_tag265} import marquées vue "
                           f"« {_vue265.get('nom')} » (types={_types265}, hidden={_hid265}, "
                           f"sélectionnée={bool(_sel265)}, activée={_activ265}) : "
                           f"{_nb265} annotation(s)")
    _marquees258 = _bases258()
    _nouv265 = sorted(_marquees258 - _avant265)
    journal.append(f"[dimxpert maison] §267 nouveautés des imports par vue "
                   f"(avant toutes-vues) : {_nouv265 if _nouv265 else 'aucune'}")
    # §268E (terrain §267 : C vierge = même ensemble qu'A, sonde
    # Types=8 = 0 — InsertModelAnnotations3 ne rend JAMAIS
    # Esquisse6/8/10 ni l'angle dans une vue existante) : on
    # reproduit le geste UI qui les a rendus (plan9) — CRÉER une
    # vue temporaire, y importer les marquées (combo officiel,
    # vue sélectionnée), rattacher les cotes absentes du snapshot
    # à la 1re vue pleine (AttachAnnotation, option View=2 — doc
    # officielle : multi-sélection annotation + vue), puis
    # supprimer la vue temporaire (DeleteSelection2 ne demande
    # jamais confirmation — doc ; EditDelete en repli journalisé).
    # Orientations essayées dans l'ordre jusqu'à des candidates
    # rattachées ; chaque étape est journalisée.
    _cible268 = next((_v268 for _v268 in vues or []
                      if not _v268.get("coupe")), None)
    _ref268 = _ref_vue(_cible268.get("obj")) if _cible268 is not None else None
    _chemin268 = _ref268 if isinstance(_ref268, str) else \
        (_texte(_val(_ref268, "GetPathName")) if _ref268 is not None else None)
    if _cible268 is None or not _chemin268:
        journal.append("[dimxpert maison] §268E vue temporaire ignorée "
                       f"(cible={'oui' if _cible268 is not None else 'non'}, "
                       f"chemin modèle={_chemin268!r})")
    else:
        _seldata268 = _call(_val(doc_plan, "SelectionManager"), "CreateSelectData")
        _show_muet311 = False  # §311 : sommeil adaptatif ShowNamedView2
        for _orient268 in ("*Front", "*Top", "*Right"):
            # §269E (terrain §268E : création = None sur les 3
            # orientations via _dd seul, erreur avalée par _call) :
            # _essai journalise l'erreur et les enveloppes
            # typée/dynamique sont essayées tour à tour (leçon
            # §171 : le wrapper typé peut ne pas exposer la méthode).
            _tvue268 = None
            # §302B (reprise test 4, stand-by levé ; terrain §269E :
            # res=None err=None sur les 4 enveloppes) : patron
            # documenté sur SolidWorks réel — la création ne rend
            # que si la vue nommée existe AFFICHÉE dans le modèle
            # ouvert : ShowNamedView2 sur le modèle (via l'app du
            # plan), puis création à deux positions (historique
            # 0.05,0.05 puis 0.15,0.15). Journal §302B par essai.
            # §303 (terrain §302 : « modèle : None » sur les 6
            # pièces, ShowNamedView2 jamais tenté) : le membre
            # réel est la propriété Application — « GetApplication »
            # n'existe pas et rendait toujours None.
            # §305 (terrain §303/§304 : app=None via le document
            # sur les 6 pièces malgré §303) : l'app DÉJÀ CONNECTÉE
            # du run (_connecter_sw) est passée en paramètre —
            # même enveloppe que tous les autres appels du run.
            _app302 = sw if sw is not None else _val(doc_plan, "Application")
            if _app302 is None:
                _app302 = _val(doc_plan, "GetApplication")
            _mod302 = _trouver_doc(_app302, _chemin268) \
                if _app302 is not None else None
            journal.append(f"[dimxpert maison] §302B modèle de la vue "
                           f"temporaire : {_decrit(_mod302)} "
                           f"(app={_decrit(_app302)}, chemin={_chemin268!r})")
            if _mod302 is None and _app302 is not None:  # §303 : ouvrir puis re-chercher
                _titres303 = [t for _d, t, _c in _docs_ouverts(_app302)][:8]
                journal.append(f"[dimxpert maison] §303 docs ouverts : "
                               f"{_titres303 or 'aucun'}")
                # Patron éprouvé _ouvrir_doc (typé → byref → simple),
                # plutôt qu'un OpenDoc6 direct à entiers seuls.
                _r303 = _ouvrir_doc(_app302, _chemin268, 1, journal)
                journal.append(f"[dimxpert maison] §303 OpenDoc6 modèle "
                               f"-> {_decrit(_r303)}")
                _mod302 = _r303 or _trouver_doc(_app302, _chemin268)
                journal.append(f"[dimxpert maison] §303 modèle après "
                               f"tentative d'ouverture : {_decrit(_mod302)}")
            # §308 (terrain campagne §307 : ShowNamedView2 err =
            # -2147352561 « Paramètre non facultatif » partout +
            # création muette res=None err=None sur les 3
            # orientations) : DEUX causes documentées — (1)
            # ShowNamedView2 prend (VName, ViewId) : l'appel à 1
            # argument §306 levait DISP_E_PARAMNOTOPTIONAL ;
            # (2) sur SolidWorks localisé (FR), les vues standards
            # du modèle ne s'appellent pas *Front/*Top/*Right et
            # CreateDrawViewFromModelView3 rend None en silence.
            # Résolution §308 ci-dessous : nom réel du modèle
            # (_nom_vue_modele308) ; ShowNamedView2 essayé en
            # (nom, id), ("", id) puis (nom, -1).
            _ids308 = {"*Front": 1, "*Top": 2, "*Right": 3}
            _id302 = _ids308.get(_orient268, 0)
            _nomvue308 = _orient268
            if _mod302 is not None:
                _nom_res308 = _nom_vue_modele308(_mod302, _orient268,
                                                 _id302, journal)
                if _nom_res308:
                    _nomvue308 = _nom_res308
                _vu302 = False
                # §311 sommeil adaptatif ShowNamedView2 (terrain §309 :
                # 0 succès / 720 essais §302B, création de la vue
                # temporaire réussie sans lui dans 120/120 cas) : après
                # une 1re orientation en échec complet sur cette pièce,
                # plus de tentatives sur les suivantes (création directe
                # ci-dessous, journalisée). Réveil : drapeau registre.
                if _show_muet311 and SOMMEIL_EXTRACTIONS.get(
                        "show_named_view2"):
                    journal.append(f"[dimxpert maison] §311 ShowNamedView2 "
                                   f"{_orient268} en sommeil (échecs "
                                   f"complets §302B déjà journalisés sur "
                                   f"cette pièce — création directe)")
                else:
                    for _cand302 in (_mod302, _dynamique(_mod302)):
                        if _cand302 is None:
                            continue
                        _flag(_cand302, "ShowNamedView2")  # §306 CDispatch
                        for _args302 in ((_nomvue308, _id302),
                                         ("", _id302), (_nomvue308, -1)):
                            _r302, _err302b = _essai(
                                _cand302, "ShowNamedView2", *_args302)
                            journal.append(
                                f"[dimxpert maison] §302B ShowNamedView2 "
                                f"{_orient268} nom={_nomvue308!r} "
                                f"id={_id302} args={_args302!r} "
                                f"({_decrit(_cand302)}) "
                                f"-> {_r302!r} err={_err302b!r}")
                            if _r302:
                                _vu302 = True
                                break
                        if _vu302:
                            break
                    if not _vu302 and SOMMEIL_EXTRACTIONS.get(
                            "show_named_view2"):
                        _show_muet311 = True
            if sw is not None:  # §308 : plan actif avant création (le modèle a pu être activé/ouvert §303)
                _titre308 = _texte(_val(doc_plan, "GetTitle"))
                if _titre308:
                    _ok308, _det308 = _active_doc277(sw, _titre308)
                    journal.append(f"[dimxpert maison] §308 plan réactivé avant "
                                   f"création {_orient268} : ok={_ok308} ({_det308[:80]})")
            if vues:  # §306 : vue du plan active avant création
                _activate_view(doc_plan, vues[0].get("nom"))
            for _pos302 in ((0.05, 0.05), (0.15, 0.15)):
                for _n268, _cand268 in enumerate((_dd, _dynamique(_dd),
                                                  doc_plan, _dynamique(doc_plan)), 1):
                    if _cand268 is None:
                        continue
                    _flag(_cand268, "CreateDrawViewFromModelView3")  # §306
                    _res268, _err268 = _essai(
                        _cand268, "CreateDrawViewFromModelView3",
                        _chemin268, _nomvue308, _pos302[0], _pos302[1], 0.0)
                    journal.append(f"[dimxpert maison] §302B création {_orient268} "
                                   f"pos={_pos302} enveloppe#{_n268} "
                                   f"({_decrit(_cand268)}) : "
                                   f"res={_decrit(_res268)} err={_err268!r}")
                    if _res268 is not None:
                        _tvue268 = _res268
                        break
                if _tvue268 is not None:
                    break
            if _tvue268 is None:  # §306 : repli booléen obsolète, borné (1 essai)
                _flag(_dd, "CreateDrawViewFromModelView")  # §306 CDispatch
                _rb306, _eb306 = _essai(_dd, "CreateDrawViewFromModelView",
                                        _chemin268, _orient268, 0.05, 0.05, 0.0)
                journal.append(f"[dimxpert maison] §306 création booléenne "
                               f"{_orient268} -> {_rb306!r} err={_eb306!r}")
                if _rb306:
                    _noms_avant306 = {v.get("nom") for v in (vues or [])}
                    for _v306 in _vues_du_plan(doc_plan, journal):
                        if _v306.get("nom") not in _noms_avant306 \
                                and _v306.get("obj") is not None:
                            _tvue268 = _v306.get("obj")
                            journal.append(f"[dimxpert maison] §306 vue créée "
                                           f"(booléenne) : {_v306.get('nom')!r}")
                            break
            _tobj268 = _cast_typed(_tvue268, "IView") or _tvue268
            _tnom268 = _texte(_call(_tobj268, "GetName2")) or f"temp268{_orient268}"
            if _tvue268 is not None:
                journal.append(f"[dimxpert maison] §268E vue temporaire créée "
                               f"{_orient268} -> {_tnom268!r}")
            else:  # §308 : ne plus affirmer « créée » sur un None (terrain §307)
                journal.append(f"[dimxpert maison] §268E vue temporaire NON créée "
                               f"{_orient268} (création muette — essais §302B/§306 "
                               f"ci-dessus, résolution §308)")
            if _tvue268 is None:
                if _mod302 is None:  # §303 : balayage inutile, rien ne changera aux autres orientations
                    journal.append(f"[dimxpert maison] §303 orientations "
                                   f"suivantes sautées (modèle introuvable, "
                                   f"création {_orient268} muette)")
                    break
                continue
            _activate_view(doc_plan, _tnom268)  # §302B : vue temporaire active avant import
            _selt268 = _call(_ext265, "SelectByID2", _tnom268, "DRAWINGVIEW",
                             0.0, 0.0, 0.0, False, 0, None, 0) \
                if _ext265 is not None else None
            _ann268 = _call(_dd, "InsertModelAnnotations3", 0, 32768, False,
                            False, False, False)
            journal.append(f"[dimxpert maison] §268E import marquées vue temporaire "
                           f"« {_tnom268} » (sélectionnée={bool(_selt268)}) : "
                           f"{len(_seq(_ann268))} annotation(s)")
            _cands268 = []
            for _res268 in _seq(_call(_tobj268, "GetDisplayDimensions")):
                _nm268 = _dim_name(_res268) or ""
                _sg268 = _nm268.split("@")
                _bs268 = _nm268 if _sg268[0].startswith("RD") else \
                    ("@".join(_sg268[:2]) if len(_sg268) > 1 else _nm268)
                if _bs268 and _bs268 not in _marquees258:
                    _cands268.append((_bs268, _res268))
            journal.append(f"[dimxpert maison] §268E candidates vue temporaire "
                           f"« {_tnom268} » : "
                           f"{sorted(_b for _b, _r in _cands268) or 'aucune'}")
            _fait268 = False
            for _bs268, _res268 in _cands268:
                _ann268o = _call(_res268, "GetAnnotation") or _res268
                _call(doc_plan, "ClearSelection2", True)
                _rsel268 = _call(_ann268o, "Select3", False, _seldata268)
                _activ268 = _activate_view(doc_plan, _cible268.get("nom"))
                _rselv268 = _call(_ext265, "SelectByID2", _cible268.get("nom"),
                                  "DRAWINGVIEW", 0.0, 0.0, 0.0, True, 0, None, 0) \
                    if _ext265 is not None else None
                _ratt268 = _call(_dd, "AttachAnnotation", 2)
                journal.append(f"[dimxpert maison] §268E {_bs268} rattachée à "
                               f"« {_cible268.get('nom')} » : "
                               f"Select3={bool(_rsel268)} "
                               f"vue_sélectionnée={bool(_rselv268)} attach={_ratt268!r}")
                if _ratt268:
                    _marquees258.add(_bs268)
                    _fait268 = True
            # §310 (terrain §309 : 120 suppressions tentées, AUCUNE vue
            # partie — « nom_après » via GetName2 ne prouve rien sur un
            # objet COM orphelin ; 2e sélection toujours False après le
            # 1er essai) : vérité terrain = RE-LISTAGE des vues du plan ;
            # plan RÉACTIVÉ avant suppression (le modèle a pu devenir le
            # document actif après ShowNamedView2 §302B — contexte de
            # sélection) ; 2e essai via l'extension de _dd si présente.
            if sw is not None:
                _titre310 = _texte(_val(doc_plan, "GetTitle"))
                if _titre310:
                    _active_doc277(sw, _titre310)
            _activate_view(doc_plan, _tnom268)
            _call(doc_plan, "ClearSelection2", True)
            _rsel310 = _call(_ext265, "SelectByID2", _tnom268, "DRAWINGVIEW",
                             0.0, 0.0, 0.0, False, 0, None, 0) \
                if _ext265 is not None else None
            _rdel310a = _call(doc_plan, "EditDelete")
            _rdel310b = _call(_ext265, "DeleteSelection2", 0)
            _noms310 = [_v310.get("nom")
                        for _v310 in _vues_du_plan(doc_plan, journal=None)]
            _rdel310c = _rdel310d = None
            _rsel310b = None
            if _tnom268 in _noms310:  # §310 : toujours là -> 2e essai via _dd
                _ext310 = _val(_dd, "Extension")
                _call(doc_plan, "ClearSelection2", True)
                _rsel310b = _call(_ext310, "SelectByID2", _tnom268,
                                  "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0,
                                  None, 0) if _ext310 is not None else None
                _rdel310c = _call(_dd, "EditDelete")
                _rdel310d = _call(_ext310, "DeleteSelection2", 0)
                _noms310 = [_v310.get("nom")
                            for _v310 in _vues_du_plan(doc_plan, journal=None)]
            journal.append(f"[dimxpert maison] §268E suppression vue temporaire "
                           f"« {_tnom268} » : sel={_rsel310!r}/{_rsel310b!r} "
                           f"EditDelete={_rdel310a!r}/{_rdel310c!r} "
                           f"DeleteSelection2(0)={_rdel310b!r}/{_rdel310d!r} "
                           f"vue_présente_après={_tnom268 in _noms310} (§310)")
            if _fait268:
                break

    # §308 : après le §268E, le modèle peut être le document actif
    # (ShowNamedView2 §302B, OpenDoc6 §303) — réactiver le plan
    # avant les imports §257 (InsertModelAnnotations3 sur _dd ;
    # patron officiel : plan actif, vue sélectionnée).
    if sw is not None:
        _titre308b = _texte(_val(doc_plan, "GetTitle"))
        if _titre308b:
            _ok308b, _det308b = _active_doc277(sw, _titre308b)
            journal.append(f"[dimxpert maison] §308 plan réactivé avant imports "
                           f"§257 : ok={_ok308b} ({_det308b[:80]})")

    # §257 (doc officielle swInsertAnnotation_e + méthode) :
    # 32768 = cotes marquées pour le plan ; 1048576 = hole
    # callouts (outil « symbole pour le perçage » côté import :
    # SolidWorks génère les callouts et étend les jetons <hw-…> —
    # la création manuelle §256 les laissait bruts, terrain
    # test 4 ; AddHoleCallout2 exige un clic OK humain). 2e appel
    # hidden pour les angles cotés/marques non rendus au 1er
    # (Esquisse8 20°, répétition circulaire) — garde snapshot :
    # hors type3, rien de plus que le 1er import n'entre (§257).
    _types257 = 32768 | 1048576
    _ann = _call(_dd, "InsertModelAnnotations3", 0, _types257, True, False, False, False)
    _nb_ann = len(_seq(_ann))
    journal.append(f"[dimxpert maison] §247 InsertModelAnnotations3 types={_types257} "
                   f"(marquées + hole callouts §257) : {_nb_ann} annotation(s) rendue(s)")

    # §258 (terrain §257 : D1/D2@Esquisse5, marquées, rendues par le
    # seul 2e import — supprimées à tort par la garde snapshot) :
    # l'import des marquées en hidden admet ses nouveautés ; seul
    # l'import général (8) reste filtré aux type3 nouveaux.
    _marquees258 |= _bases258()
    _ann2 = _call(_dd, "InsertModelAnnotations3", 0, 32768, True, False, True, False)
    _nb_ann2 = len(_seq(_ann2))
    _marquees258 |= _bases258()
    journal.append(f"[dimxpert maison] §258 2e import types=32768 hidden : "
                   f"{_nb_ann2} annotation(s) (marquées §258)")
    _ann3 = _call(_dd, "InsertModelAnnotations3", 0, 8, True, False, True, False)
    _nb_ann3 = len(_seq(_ann3))
    journal.append(f"[dimxpert maison] §258 3e import types=8 hidden : "
                   f"{_nb_ann3} annotation(s) (général, angles seuls admis §258)")
    # Angles d'esquisse extraits de l'arbre (§258) : s'ils ne sont
    # pas rendus, une tentative d'import marquées dans la vue pleine
    # avec placement d'esquisse (doc : UsePlacementInSketch reste
    # nécessaire quand la cote n'a pas de placement automatique).
    _angles258 = (faits or {}).get("angles") or []
    if not _angles258:
        journal.append("[dimxpert maison] §260 aucun angle type3 extrait de "
                       "l'arbre (scan esquisses+motifs+fonctions)")
    if _angles258:
        journal.append("[dimxpert maison] §258 angles d'esquisse extraits : "
                       + ", ".join(f"{_a258.get('name')}={_a258.get('value_deg')!r}°"
                                   for _a258 in _angles258))
        _presentes258 = _bases258()
        _manquants258 = [_a258 for _a258 in _angles258
                         if str(_a258.get("name") or "") not in _presentes258]
        if _manquants258:
            _vue_cible258 = next((_v258 for _v258 in vues or []
                                  if not _v258.get("coupe")), (vues or [None])[0])
            if _vue_cible258 is not None:
                _activate_view(doc_plan, _vue_cible258.get("nom"))
            _annp = _call(_dd, "InsertModelAnnotations3", 0, 32768, False, False, True, True)
            _nb_annp = len(_seq(_annp))
            _marquees258 |= _bases258()
            journal.append(f"[dimxpert maison] §258 import placement vue "
                           f"« {_vue_cible258.get('nom') if _vue_cible258 else '?'} » : "
                           f"{_nb_annp} annotation(s) (angles "
                           f"{[str(_a.get('name')) for _a in _manquants258]} §258)")
    if not _nb_pv265 and not _nb_ann and not _nb_ann2 and not _nb_ann3:
        return (False, 0)
    # §248 (règle rappelée par l'utilisateur : pas de doublons
    # entre les vues ; sur les coupes uniquement ce qui est à
    # l'intérieur, rien d'autre) : l'import rend les annotations
    # dans plusieurs vues — extérieur gardé en principale seule,
    # intérieur (features de taraudage interne) en coupe seule,
    # tout le reste supprimé ; insupprimable -> PoseAbort (§175).
    _noms_chamf248 = {str(c.get("source_feature"))
                      for c in (faits or {}).get("chamfers") or []
                      if c.get("source_feature")}
    _noms_int248 = set()
    for _t248 in (faits or {}).get("threads") or []:
        if _t248.get("interne"):
            for _k248 in ("source_feature", "cosmetic_name"):
                _v248 = str(_t248.get(_k248) or "")
                if _v248:
                    _noms_int248.add(_v248)
            for _nm248 in _t248.get("cosmetic_names") or []:
                if str(_nm248):
                    _noms_int248.add(str(_nm248))
    # §253 (règle utilisateur : « pour un enlèvement de
    # matière, on mettra systématiquement la partie enlevée
    # dans une coupe ») : la fonction d'enlèvement ET son
    # esquisse profil ; repli sur le nom seul si l'arbre n'a
    # pas livré le type — détection journalisée (confirmation
    # terrain du type/nom réellement lus sur le modèle).
    # §255 (Q1 confirmée) : seule la FONCTION d'enlèvement est
    # forcée en coupe (§253) — son esquisse profil suit sa vue
    # d'attache (ci-dessous), pas systématiquement la coupe.
    _noms_coupe253 = set()
    for _r253 in (faits or {}).get("removals") or []:
        _v253 = str(_r253.get("source_feature") or "")
        if _v253:
            _noms_coupe253.add(_v253)
    _noms_esq255 = {str(_n255) for _n255 in (faits or {}).get("sketches") or []
                    if str(_n255)}
    journal.append(f"[dimxpert maison] §253 enlèvements de matière détectés : "
                   f"{sorted(_noms_coupe253) if _noms_coupe253 else 'aucun'}")
    def _visible251(_vue251, _info251):
        """Élément intérieur visible dans cette coupe : ses
        génératrices axiales (rayon foret/cosmétique, stations
        du schéma) sont dans la géométrie récoltée de la vue."""
        _g251 = (geoms or {}).get(id(_vue251))
        if not _g251 or not _info251:
            return False
        for _C251 in _g251.get("cercles") or []:  # §252 : trou vu de face (plan5)
            _rc251 = _nombre(_C251.get("rayon"))
            if _rc251 is not None and any(abs(_rc251 - _rr251) <= 0.08
                                          for _rr251 in _info251.get("rayons") or []):
                return True
        _face251 = _info251.get("face")
        _axe251 = _axis_of(_info251.get("spec") or {}, _face251)
        _orig251 = _origin_of(_face251)
        _a251, _b251 = _info251.get("a"), _info251.get("b")
        for _L251 in _lignes_axiales(_g251, _axe251):
            _r251 = _dist_pt_axe(_L251["point"], _orig251, _axe251)
            if not any(abs(_r251 - _rc251) <= 0.08
                       for _rc251 in _info251.get("rayons") or []):
                continue
            if _a251 is not None and _b251 is not None:
                _st251 = _station(_L251["point"], _axe251)
                if not min(_a251, _b251) - 0.1 <= _st251 <= max(_a251, _b251) + 0.1:
                    continue
            return True
        return False

    _groupe248 = {}
    for vue in vues or []:
        _vobj = _cast_typed(vue.get("obj"), "IView") or vue.get("obj")
        for res in _seq(_call(_vobj, "GetDisplayDimensions")):
            _nom248 = _dim_name(res) or "?"
            _seg248 = _nom248.split("@")
            _val248g = _dim_value(res)
            if _seg248[0].startswith("RD"):
                # §314 (terrain run-312, 3506 : RD1@plan2 ET RD1@plan3
                # Ø15 gardés tous deux) : le nom RD embarque la VUE —
                # regroupement par numéro + valeur pour dédupliquer
                # entre vues (deux trous distincts = valeurs
                # distinctes = groupes distincts).
                _base248 = (f"{_seg248[0]}#{round(float(_val248g), 2)}"
                            if isinstance(_val248g, (int, float))
                            else _seg248[0])
            else:
                _base248 = "@".join(_seg248[:2]) if len(_seg248) > 1 else _nom248
            _feat248 = _seg248[1] if len(_seg248) > 1 else ""
            _groupe248.setdefault(_base248, []).append(
                (vue, res, _nom248, _dim_value(res), _val(res, "Type2"),
                 _feat248 in _noms_int248, _feat248 in _noms_chamf248,
                 _dim_text(res, 1), _dim_text(res, 0)))
    # §255 (Q1/Q2 confirmées) : vue d'attache d'une esquisse =
    # celle où son profil est vu en vraie grandeur — proxy
    # matériel : la vue rendant le plus de cotes de l'esquisse ;
    # à égalité, une non-coupe d'abord, puis l'ordre des vues.
    # Toutes ses cotes sont ensuite gardées dans cette vue.
    _home255 = {}
    _compt255 = {}
    for _copies255 in _groupe248.values():
        _f255 = _copies255[0][2].split("@")[1] if "@" in _copies255[0][2] else ""
        if _f255 not in _noms_esq255 and not _est_nom_esquisse(_f255):
            continue
        _c255 = _compt255.setdefault(_f255, {})
        for _cp255 in _copies255:
            _c255[id(_cp255[0])] = _c255.get(id(_cp255[0]), 0) + 1
    for _f255, _c255 in _compt255.items():
        _best255 = None
        for _i255, _v255 in enumerate(vues or []):
            _n255 = _c255.get(id(_v255), 0)
            if not _n255:
                continue
            _cle255 = (-_n255, bool(_v255.get("coupe")), _i255)
            if _best255 is None or _cle255 < _best255[0]:
                _best255 = (_cle255, _v255)
        if _best255 is not None:
            _home255[_f255] = _best255[1]
    # §260 : composantes (absolues, mm) des centres de trous et
    # taraudages lus dans l'arbre — positions cotées en vue pleine.
    _centres260 = set()
    for _t260 in list((faits or {}).get("threads") or []) \
            + list((faits or {}).get("holes") or []):
        for _comp260 in _t260.get("centre_mm") or []:
            _v260 = _nombre(_comp260)
            if _v260 is not None:
                _centres260.add(abs(float(_v260)))
    # §257 : callouts importés (bit 1048576) — groupes à jetons
    # <hw-…>/<HOLE-…> (ou IsHoleCallout) dont la valeur matche une
    # signature de trou : leurs simples sont remplacées (§252
    # étendu) ; sans signature (tuyauterie G…) le callout est
    # écarté et le Ø simple conservé (référence test 4).
    _sigs257 = _callouts_depuis_trous((faits or {}).get("holes") or [],
                                      (faits or {}).get("threads") or [])
    _cibles257 = []
    for _sg257 in _sigs257:
        for _vc257 in _sg257.get("valeurs") or []:
            _cibles257.append((float(_vc257), _sg257["noms_simples"]))
    _callout_bases257, _callout_sans_sig257 = set(), set()
    _sup252 = set()  # §252/§257 : callout présent -> simples remplacées
    _desigs258 = {str(_sg258.get("designation") or "") for _sg258 in _sigs257
                  if _sg258.get("designation")}
    _desigs258 |= {str(_t258.get("designation") or "")
                   for _t258 in (faits or {}).get("threads") or []
                   if _t258.get("designation")}  # §258 S4 : désignation littérale (§252)
    for _base257, _copies257 in _groupe248.items():
        # §258 (terrain §257 : callouts de fentes « 6 X16 » gardés à
        # tort — ni jeton au préfixe ni IsHoleCallout fiable) : à
        # l'import sur copie vierge, un groupe RD… EST un callout
        # généré par SolidWorks ; il ne survit que s'il matche une
        # signature (valeur ou désignation dans ses textes).
        _tok257 = _base257.startswith("RD")
        _match257 = False
        for _c257 in _copies257:
            _pfx257 = str(_c257[7] or "")
            _txt257 = str(_c257[8] or "") if len(_c257) > 8 else ""
            if "<hw-" in _pfx257 or "<HOLE-" in _pfx257 \
                    or "<hw-" in _txt257 or "<HOLE-" in _txt257:
                _tok257 = True
            if not _tok257:
                _res257 = _c257[1]
                for _cand257 in (_cast_typed(_res257, "IDisplayDimension"),
                                 _dynamique(_res257), _res257):
                    if _cand257 is not None and _call(_cand257, "IsHoleCallout"):
                        _tok257 = True
                        break
            _val257 = _nombre(_c257[3])
            if _val257 is not None and any(abs(_val257 - _vc257) <= 0.06
                                           for _vc257, _nn257 in _cibles257):
                _match257 = True
            if _desigs258 and any(_d257 and _d257 in (_pfx257 + " " + _txt257)
                                  for _d257 in _desigs258):
                _match257 = True
        if not _tok257:
            continue
        _callout_bases257.add(_base257)
        if _match257:
            for _c257 in _copies257:
                _val257 = _nombre(_c257[3])
                if _val257 is None:
                    continue
                for _vc257, _nn257 in _cibles257:
                    if abs(_val257 - _vc257) <= 0.06:
                        _sup252 |= set(_nn257)
            # §258 : match par désignation (tuyauterie) — les simples
            # du filetage désigné sont remplacées même si la valeur
            # du callout (foret) diffère des valeurs de signature.
            for _sg258 in _sigs257:
                _des258 = str(_sg258.get("designation") or "")
                if _des258 and any(_des258 in str(_c257[7] or "") + " "
                                   + (str(_c257[8] or "") if len(_c257) > 8 else "")
                                   for _c257 in _copies257):
                    _sup252 |= set(_sg258.get("noms_simples") or set())
        else:
            _callout_sans_sig257.add(_base257)
    # §252 historique : désignation littérale dans le préfixe.
    for _copies252 in _groupe248.values():
        for _c252 in _copies252:
            _pfx252 = str(_c252[7] or "")
            if not _pfx252:
                continue
            for _t252 in (faits or {}).get("threads") or []:
                if not _t252.get("interne"):
                    continue
                _des252 = str(_t252.get("designation") or "")
                if _des252 and _des252 in _pfx252:
                    for _nm252 in [_t252.get("cosmetic_name"), _t252.get("source_feature"),
                                   *(_t252.get("cosmetic_names") or [])]:
                        if _nm252:
                            _sup252.add(str(_nm252))
    _srcs_bc272 = {str(_b.get("source_feature") or "")  # §272/§273 : specs émis seulement
                   for _b in ((faits or {}).get("break_corners") or [])
                   if _nombre(_b.get("distance_mm"))}
    # §314 : numéros RD déjà importés (quel que soit leur nom de vue)
    # — admis §258 par numéro, la déduplication se fait ensuite sur
    # les groupes numéro+valeur ci-dessus (§248).
    _rd_snap258 = {str(_m258).split("@")[0] for _m258 in _marquees258
                   if str(_m258).startswith("RD")}
    if diag_modele:  # §315 : seuil de la garde Ø de construction
        journal.append(f"[dimxpert maison] §315 diagonale modèle "
                       f"{float(diag_modele):.2f} mm (garde Ø de construction)")
    _gardees248 = 0
    _suppr248 = 0
    for _base248, _copies248 in _groupe248.items():
        _interieur248 = any(_c[5] for _c in _copies248)
        _est_chamf248 = any(_c[6] for _c in _copies248)
        # §257 : angles type3 admis (esquisse cotée, répétition) —
        # l'angle de chanfrein reste écarté par sa branche dédiée.
        _hors_ref251 = _copies248[0][4] not in (2, 3, 5, 6)
        _hors_snap257 = _base248 not in _marquees258 \
            and _base248.split("#")[0] not in _rd_snap258 \
            and _copies248[0][4] != 3
        _est_call257 = _base248 in _callout_bases257
        _call_sans_sig257 = _base248 in _callout_sans_sig257
        # §250 : les chanfreins importés (jambe type2 + angle
        # type3) sont écartés — la cote chanfrein est CRÉÉE
        # (type10 jambe×angle pilotée, comme avant §245).
        _feat252 = _copies248[0][2].split("@")[1] if "@" in _copies248[0][2] else ""
        # §295 (terrain §294 pièce test 1 mécano-soudée : 5 cotes
        # @IPE 1201 gardées à tort ; décision utilisateur §294 :
        # aucune cote d'esquisse du profilé) : la feature parente
        # est absente de l'arbre du modèle -> esquisse de profil
        # de bibliothèque (.sldlfp) référencée par un
        # StructuralMember -> écartée partout. Gardes : arbre non
        # lu (ensemble vide) -> inactive ; §299 (campagne §298 :
        # test 3 18->17, test 4 27->23, test 5 Epaisseur@Tôlerie
        # perdue) : les callouts RD obéissent à §257 (leur segment
        # [1] est le nom de la VUE, jamais une feature) et la
        # règle ne s'applique qu'en contexte weldment avéré
        # (weld_members présents) — hors weldment, « Tôlerie »
        # absent de l'arbre ne suffit pas à écarter.
        _noms_feat295 = (faits or {}).get("feature_names") or set()
        _profil_ext295 = bool(_feat252) and bool(_noms_feat295) \
            and _feat252 not in _noms_feat295 and not _est_call257 \
            and bool((faits or {}).get("weld_members"))
        _remplacee252 = _feat252 in _sup252 and not _est_call257
        _enlev253 = _feat252 in _noms_coupe253 or _est_nom_enlevement(_feat252)
        _est_pli90_272 = _pli90_272(_feat252, _copies248[0][4], _copies248[0][3])  # §272
        _bc_leg272 = _feat252 in _srcs_bc272 and _copies248[0][4] == 2  # §272 jambe coin-brisé
        # §315 (terrain run-312, 4111 : D4@Esquisse1 Ø300 gardé en
        # coupe — cercle de construction de l'esquisse de base,
        # Ø supérieur à la diagonale du modèle) : écarté.
        _constr315 = False
        if diag_modele and _copies248[0][4] == 6:
            _vc315 = _nombre(_copies248[0][3])
            _constr315 = _vc315 is not None and float(_vc315) > float(diag_modele) * 1.05
        _repli255 = False  # §255 Q4 : garde par repli (vue non récoltée)
        if _est_chamf248 or _hors_ref251 or _remplacee252 or _hors_snap257 \
                or _call_sans_sig257 or _est_pli90_272 or _bc_leg272 \
                or _profil_ext295 or _constr315:
            _garde248 = None
        elif _enlev253:  # §253 : enlèvement de matière — coupe systématique
            _pref248 = [_c for _c in _copies248 if _c[0].get("coupe")] or list(_copies248)
            _garde248 = _pref248[0] if _pref248 else None
        elif _est_call257:  # §257 : callout importé — vue pleine d'abord
            _pref248 = [_c for _c in _copies248 if not _c[0].get("coupe")] or list(_copies248)
            _garde248 = _pref248[0] if _pref248 else None
        elif _interieur248:  # §254 : coupe visible d'abord, sinon toute vue visible
            _feat251 = _feat252
            _info251 = (interieurs or {}).get(_feat251)
            if _info251 is None:
                _pref248 = [_c for _c in _copies248 if _c[0].get("coupe")]
                if not _pref248:  # §255 Q4 : repli vue non récoltée
                    _pref248 = [_c for _c in _copies248
                                if not (geoms or {}).get(id(_c[0]))]
                    _repli255 = bool(_pref248)
                _pref248 = _pref248 or list(_copies248)
            else:
                # §254 (régression terrain pièce test 2 : §252
                # avait retiré l'exigence « coupe » — les
                # génératrices CACHÉES de la principale passent
                # le test de visibilité et gardaient la copie,
                # la coupe était vidée). La coupe visible prime
                # toujours ; le repli « toute vue visible » ne
                # sert qu'en l'absence de copie visible en
                # coupe (trou vu de face, plan5 pièce test 4).
                _vis254 = [_c for _c in _copies248 if _visible251(_c[0], _info251)]
                _pref248 = [_c for _c in _vis254 if _c[0].get("coupe")] or _vis254
                if not _pref248:  # §255 Q4 : jamais supprimé partout
                    _pref248 = [_c for _c in _copies248
                                if not (geoms or {}).get(id(_c[0]))]
                    _repli255 = bool(_pref248)
            _garde248 = _pref248[0] if _pref248 else None
        elif _feat252 in _home255:  # §255 : esquisse dans sa vue d'attache (Q1/Q2)
            _pref248 = [_c for _c in _copies248 if _c[0] is _home255[_feat252]] \
                or list(_copies248)
            _garde248 = _pref248[0] if _pref248 else None
        else:  # §252 : jamais perdu — rendue seulement en coupe -> gardée en coupe
            _pref248 = [_c for _c in _copies248 if not _c[0].get("coupe")] or list(_copies248)
            _garde248 = _pref248[0] if _pref248 else None
        # §260 (utilisateur : les deux — doublon + positions des
        # centres en plan5) : une cote linéaire d'esquisse dont la
        # valeur est une composante d'un centre de trou/taraudage
        # garde AUSSI sa copie en vue pleine, en plus de sa vue
        # d'attache en coupe (référence D1@Esquisse2=10 en plan5 ET
        # en coupe ; D5=11 hors centres n'est pas doublonnée).
        _doublee260 = set()
        if (_feat252 in _home255 and _home255[_feat252].get("coupe")
                and _garde248 is not None and _garde248[0].get("coupe")
                and _copies248[0][4] == 2):
            _val260 = _nombre(_copies248[0][3])
            if _val260 is not None and any(abs(abs(float(_val260)) - _cc260) <= 0.06
                                           for _cc260 in _centres260):
                _pleines260 = [_c for _c in _copies248 if not _c[0].get("coupe")]
                if _pleines260:
                    _doublee260.add(id(_pleines260[0]))
        for _c248 in _copies248:
            _vue248, _res248, _nom248, _val248, _typ248, _int248, _ch248, _pfx248, _txt248 = _c248
            if _c248 is _garde248 or id(_c248) in _doublee260:
                _gardees248 += 1
                if _typ248 == 5 and _feat252 == "Tôlerie":  # §275 : R de pli recréé sur l'arc
                    if _recree_rayon_pli275(doc_plan, _vue248, _res248,
                                            _val248, geoms, journal):
                        continue
                _suf253 = " (§253 enlèvement gardé en coupe)" \
                    if _enlev253 and _vue248.get("coupe") else ""
                _suf255 = " (§255 repli vue non récoltée)" if _repli255 else ""
                _suf260 = " (§260 position trou/taraudage aussi en vue pleine)" \
                    if id(_c248) in _doublee260 else ""
                _aff248 = _val248
                if _typ248 == 3 and _val248 is not None:  # §258 : rad. bruts -> degrés
                    _aff248 = round(_val248 / 1000.0 * 180.0 / math.pi, 2)
                journal.append(f"[dimxpert maison] §247 import gardé {_nom248} "
                               f"dans « {_vue248.get('nom')} » : valeur={_aff248!r} "
                               f"type={_typ248!r}{_suf253}{_suf255}{_suf260}")
                if _typ248 == 3:  # §259 : angle gardé rendu visible
                    _repositionne_angle259(_res248, _vue248, _nom248, journal)
                continue
            if _profil_ext295:
                _mot248 = "cote d'esquisse de profil externe écartée (§294/§295)"
            elif _constr315:
                _mot248 = "diamètre de construction > diagonale du modèle (§315)"
            elif _est_chamf248:
                _mot248 = "chanfrein importé écarté (§250)"
            elif _est_pli90_272:
                _mot248 = "angle de pli 90° par défaut écarté (§272)"
            elif _bc_leg272:
                _mot248 = "coin-brisé remplacé par le chanfrein plan créé (§272)"
            elif _hors_ref251:
                _mot248 = "type hors référence écarté (§251)"
            elif _remplacee252:
                _mot248 = "remplacé par le callout (§252)"
            elif _hors_snap257:
                _mot248 = "rendue par l'import général seulement, hors cotes marquées (§258)"
            elif _call_sans_sig257:
                _mot248 = "callout hors signatures de trous retenues (§257)"
            elif _enlev253 and _garde248 is None:
                _mot248 = "enlèvement : aucune coupe parmi les vues (§253)"
            elif _enlev253 and not _vue248.get("coupe"):
                _mot248 = ("enlèvement gardé en coupe seule (§253)"
                           if _garde248[0].get("coupe") else "doublon inter-vues")
            elif _enlev253:
                _mot248 = "enlèvement : autre coupe (§253)"
            elif _interieur248 and _garde248 is None:
                _mot248 = "intérieur : élément visible en aucune vue (§252)"
            elif _interieur248 and not _vue248.get("coupe"):
                _mot248 = ("intérieur gardé en coupe seule" if _garde248[0].get("coupe")
                           else "doublon inter-vues")
            elif _interieur248:
                _mot248 = "intérieur : élément non visible dans cette coupe (§254)"
            elif _feat252 in _home255:
                _mot248 = "esquisse gardée dans sa vue d'attache (§255)"
            elif _garde248 is not None:
                _mot248 = "doublon inter-vues"
            else:
                _mot248 = "extérieur : rien d'autre en coupe"
            if (_est_chamf248 or _bc_leg272) and isinstance(geoms, dict):  # §302
                _diag302 = []
                _att302 = _attache_chamfrein302(_res248, _diag302)
                if _att302 is None and _diag302:  # §303 : jamais muet
                    journal.append(f"[dimxpert maison] §303 attache chanfrein "
                                   f"{_feat252} en « {_vue248.get('nom')} » "
                                   f"ILLISIBLE : {_diag302[0]}")
                if _att302 is not None:
                    geoms.setdefault(("attaches302", id(_vue248)), []).append(
                        {"feature": _feat252, "ents": _att302[0],
                         "pt": _att302[1], "pos": _att302[2]})
                    journal.append(f"[dimxpert maison] §302 attache chanfrein "
                                   f"{_feat252} en « {_vue248.get('nom')} » : "
                                   f"{len(_att302[0])} entité(s), leader={_att302[1]!r}, "
                                   f"position={_att302[2]!r} (création §302)")
                    if not _att302[0]:  # §305 : leader seul, picking exact
                        journal.append(f"[dimxpert maison] §305 attache "
                                       f"chanfrein {_feat252} en "
                                       f"« {_vue248.get('nom')} » : aucune "
                                       f"entité attachée, leader seul "
                                       f"capturé (picking §305)")
            _sup248, _det248 = delete_dim(doc_plan, _vue248, _res248)
            _suppr248 += 1
            journal.append(f"[dimxpert maison] §248 supprimée {_nom248} dans "
                           f"« {_vue248.get('nom')} » ({_mot248}) : supprimée={_sup248}")
            if not _sup248:
                raise PoseAbort
    journal.append(f"[dimxpert maison] §248 : {_gardees248} cote(s) gardée(s), "
                   f"{_suppr248} supprimée(s) (règle : pas de doublons entre les vues ; "
                   f"en coupe uniquement l'intérieur ; enlèvements de matière en coupe (§253))")
    return (_gardees248 > 0, _gardees248)
def _dims_vue277(vue):
    """§279 : DisplayDimensions de la vue sur l'enveloppe la plus
    complète (dynamique, brute, cast IView — patron de
    _dim_sources). Terrain §175 : une enveloppe peut rendre un
    re-scan vide alors que les cotes sont présentes ; la purge
    (§277) ne doit pas conclure « 0 cote » sur une seule
    enveloppe muette."""
    meilleur = []
    vus = []
    for cand in (_dynamique(vue.get("obj")), vue.get("obj"),
                 _cast_typed(vue.get("obj"), "IView")):
        if cand is None or any(cand is v for v in vus):
            continue
        vus.append(cand)
        dims = _seq(_call(cand, "GetDisplayDimensions"))
        if len(dims) > len(meilleur):
            meilleur = dims
    return meilleur


def _purge_cotes_existantes(doc_plan, vues, journal, supprimeur=None,
                            supprimeur_bulles=None):
    """§277 (demande utilisateur) : enlever TOUTES les cotes déjà
    présentes sur le plan AVANT de commencer sa cotation — fini
    les réouvertures manuelles et suppressions à la main entre
    deux essais (« j'en ai marre de rouvrir chaque plan et
    supprimer toutes les cotes avant de pouvoir faire de nouveaux
    essais »). Suppression une à une via le patron éprouvé
    delete_dim (revérifiée par re-scan de la vue), comptage final
    par re-scan global des vues. En POSE-TOUT (EXP), delete_dim
    refuse toute suppression (§222) : la purge est la demande
    explicite et prioritaire de l'utilisateur — le drapeau est
    levé le temps de la purge puis restauré. Retourne
    (cotes supprimées, cotes restantes au re-scan).

    §300 (directive utilisateur) : la purge supprime aussi les
    bulles BOM (§296) — une à une, revérifiée par re-listage
    des bulles de chaque vue ; échecs journalisés et comptés en
    restantes, jamais masqués. Même si le plan n'a que des
    bulles (zéro cote), la purge déroule."""
    global POSE_TOUT
    if supprimeur is None:
        supprimeur = delete_dim
    if supprimeur_bulles is None:
        supprimeur_bulles = _supprime_bulle300
    paires = []
    _detail_vues = []
    total_bulles = 0
    for vue in vues or []:
        _dims_v = _dims_vue277(vue)  # §279 : meilleure enveloppe par vue
        paires.extend((vue, res) for res in _dims_v)
        _detail_vues.append(f"{vue.get('nom')}={len(_dims_v)}")
        _diag300 = []  # §303 : diag bulles, une seule ligne au journal
        total_bulles += len(_bulles_vue300(vue, _diag300))  # §300
        if _diag300:
            journal.append(f"[dimxpert maison] §303 bulles vue "
                           f"« {vue.get('nom')} » : {_diag300[0]}")
    total = len(paires)
    journal.append(f"[dimxpert maison] §277 purge demandée : {total} cote(s) "
                   f"et {total_bulles} bulle(s) existante(s) à enlever "
                   f"avant la cotation ({', '.join(_detail_vues)})…")
    if not total and not total_bulles:
        journal.append("[dimxpert maison] §277 purge : plan déjà sans cote "
                       "ni bulle, rien à enlever.")
        return (0, 0)
    _etait_pose = POSE_TOUT
    POSE_TOUT = False
    supprimees = 0
    bulles_supprimees = 0  # §300
    echecs = []
    echecs_bulles = []  # §300
    try:
        for vue, res in paires:
            try:
                ok, _det = supprimeur(doc_plan, vue, res)
            except _SwMort:
                raise
            except Exception:
                ok = False
            if ok:
                supprimees += 1
            else:
                echecs.append(f"{vue.get('nom')}:{_dim_name(res) or '?'}")
        for vue in vues or []:  # §300 : bulles BOM, une à une revérifiée
            for _garde300 in range(50):
                _bulles_avant = _bulles_vue300(vue)
                if not _bulles_avant:
                    break
                _ann300, _note300, _txt300 = _bulles_avant[0]
                try:
                    _ok300 = supprimeur_bulles(doc_plan, vue, _ann300, _note300)
                except _SwMort:
                    raise
                except Exception:
                    _ok300 = False
                _nb_apres300 = len(_bulles_vue300(vue))
                if _ok300 and _nb_apres300 < len(_bulles_avant):
                    bulles_supprimees += 1
                else:
                    echecs_bulles.append(
                        f"{vue.get('nom')}:« {_txt300 or '?'} »")
                    break
    finally:
        POSE_TOUT = _etait_pose
    restantes = sum(len(_dims_vue277(v)) for v in vues or [])
    bulles_restantes = sum(len(_bulles_vue300(v)) for v in vues or [])  # §300
    journal.append(f"[dimxpert maison] §277 purge terminée : {supprimees}/{total} "
                   f"cote(s) supprimée(s), {restantes} restante(s) (re-scan) ; "
                   f"{bulles_supprimees}/{total_bulles} bulle(s) supprimée(s), "
                   f"{bulles_restantes} restante(s) (§300) ; "
                   f"la cotation repart d'un plan vierge de cotes et de bulles.")
    if echecs:
        journal.append("[dimxpert maison] §277 purge : échecs de suppression : "
                       + ", ".join(echecs[:10]))
    if echecs_bulles:  # §300
        journal.append("[dimxpert maison] §277/§300 purge : bulles non "
                       "supprimées : " + ", ".join(echecs_bulles[:10]))
    return (supprimees, restantes)


def _plan_export277(chemin_plan, chemin_modele=None):
    """§277 : destinations d'export à côté du plan — PDF+DXF au nom
    du plan, STEP au nom du modèle référencé (le STEP ne s'exporte
    que depuis le document 3D, pas depuis le plan)."""
    plan = Path(chemin_plan)
    nom_step = Path(chemin_modele).stem if chemin_modele else plan.stem
    return {"pdf": plan.parent / (plan.stem + ".pdf"),
            "dxf": plan.parent / (plan.stem + ".dxf"),
            "png": plan.parent / (plan.stem + ".png"),  # §313
            "step": plan.parent / (nom_step + ".step")}


def _sauve_export277(doc, dest, sw=None, pdf=False, retirer=True):
    """§277+§278+§279 : enregistre doc vers dest (PDF/DXF/STEP) et
    vérifie le fichier produit. Terrains §277-278 (pièce test 2,
    3 échecs) : l'enveloppe typée refuse les VARIANT byref
    (« int() argument ... not 'VARIANT' »), la chaîne vide comme
    ExportData donne DISP_E_TYPEMISMATCH, et surtout SaveAs2 a
    8 paramètres (ReferencePrefixOrSuffixText/AddTextAsPrefix
    entre ExportData et Errors — doc officielle SolidWorks
    §279) : nos 6 arguments tombaient sur le paramètre texte.
    Signatures officielles : SaveAs(Nom, Version, Options,
    ExportData, Errors, Warnings) ; SaveAs2 = SaveAs + (texte,
    préfixe) avant Errors/Warnings ; SaveAs3 = SaveAs +
    AdvancedSaveAsOptions. D'où la matrice de voies ci-dessous :
    SaveAs d'abord (typé+entiers simples comme le Save3 prouvé,
    puis dynamique+byref VARIANT ; ExportData=None hors PDF —
    nul = toutes les feuilles en PDF — données PDF de
    l'enveloppe correspondante), puis SaveAs2 8 arguments, puis
    SaveAs3. Succès = fichier présent non vide après coup
    (retirer=True : l'ancien fichier est retiré d'abord,
    vérification probante ; retirer=False, restauration du
    chemin : le premier appel sans exception fait foi).
    Retourne (ok, détail des tentatives)."""
    dest = Path(dest)
    if retirer:
        try:
            if dest.is_file():
                dest.unlink()
        except Exception:
            pass
    ext = _val(doc, "Extension")
    ext_t = _ext_typee(ext)
    ext_d = _val(_dynamique(doc), "Extension")
    pdf_t = pdf_d = None
    if pdf and sw is not None:
        app_t = _app_typee(sw)
        if app_t is not None:
            try:
                pdf_t = app_t.GetExportPdfData()
                pdf_t.ViewPdfAfterSaving = False
            except Exception:
                pdf_t = None
        pdf_d = _call(sw, "GetExportPdfData")
        if pdf_d is not None:
            try:
                pdf_d.ViewPdfAfterSaving = False
            except Exception:
                pass
    tentatives = []
    _chaine = str(dest)

    def _essaye(etiquette, appel):
        try:
            r = appel()
            tentatives.append(f"{etiquette} -> {str(r)[:100]}")
        except Exception as _exc:
            tentatives.append(f"{etiquette} : {type(_exc).__name__} : {str(_exc)[:120]}")
            return False
        if not retirer:
            return True
        return dest.is_file() and dest.stat().st_size > 0

    _voies = []
    if ext_t is not None:
        _voies.append(("SaveAs typé+entiers",
                       lambda: ext_t.SaveAs(_chaine, 0, 1, pdf_t if pdf else None, 0, 0)))
    if ext_d is not None:
        _voies.append(("SaveAs dynamique+byref",
                       lambda: ext_d.SaveAs(_chaine, 0, 1, pdf_d if pdf else None,
                                            _byref_int(), _byref_int())))
    if ext_t is not None:  # SaveAs2 = 8 parametres (doc officielle §279)
        _voies.append(("SaveAs2 typé 8args",
                       lambda: ext_t.SaveAs2(_chaine, 0, 1, pdf_t if pdf else None,
                                             "", False, 0, 0)))
    if ext_d is not None:
        _voies.append(("SaveAs2 dynamique 8args",
                       lambda: ext_d.SaveAs2(_chaine, 0, 1, pdf_d if pdf else None,
                                             "", False, _byref_int(), _byref_int())))
    if ext_t is not None:  # SaveAs3 (2023+) : AdvancedSaveAsOptions=None
        _voies.append(("SaveAs3 typé",
                       lambda: ext_t.SaveAs3(_chaine, 0, 1, pdf_t if pdf else None,
                                             None, 0, 0)))
    if ext_d is not None:
        _voies.append(("SaveAs3 dynamique",
                       lambda: ext_d.SaveAs3(_chaine, 0, 1, pdf_d if pdf else None,
                                             None, _byref_int(), _byref_int())))
    if pdf and ext_t is not None:  # ExportData nul = toutes les feuilles (doc)
        _voies.append(("SaveAs typé sans données",
                       lambda: ext_t.SaveAs(_chaine, 0, 1, None, 0, 0)))
    if pdf and ext_d is not None:
        _voies.append(("SaveAs dynamique sans données",
                       lambda: ext_d.SaveAs(_chaine, 0, 1, None,
                                            _byref_int(), _byref_int())))
    for _etiquette, _appel in _voies:
        if _essaye(_etiquette, _appel):
            return (True, " ; ".join(tentatives[-2:]))
    return (False, " ; ".join(tentatives)[:700])

# §313 (demande utilisateur) : export PNG haute résolution du plan.
# Constantes swUserPreferenceIntegerValue_e (type-lib SolidWorks ;
# aide API « System Options > Export > TIF/PSD/JPG/PNG ») : le
# défaut « capture écran » limite l'image à la résolution du
# moniteur ; « print capture » + DPI donne une vraie haute
# résolution (dessins uniquement). On règle, on exporte, on RESTAURE
# les valeurs d'origine — relectures journalisées à chaque étape.
_SW_PREF_CAPTURE_IMG313 = 6   # swTiffScreenOrPrintCapture : 0 écran, 1 print
_SW_PREF_DPI_IMG313 = 9       # swTiffPrintDPI (50..2880, print capture)
_PNG_DPI313 = 300


def _png_dimensions313(chemin):
    """§313 : (largeur, hauteur) en pixels d'un PNG, via l'en-tête
    IHDR (signature 8 o + uint32 BE aux octets 16..24). None si
    illisible ou pas un PNG."""
    try:
        with open(chemin, "rb") as _f313:
            _tete313 = _f313.read(24)
        if len(_tete313) < 24 or _tete313[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        _l313 = int.from_bytes(_tete313[16:20], "big")
        _h313 = int.from_bytes(_tete313[20:24], "big")
        return (_l313, _h313) if _l313 and _h313 else None
    except Exception:
        return None


def _envs_app313(sw):
    """§313 : enveloppes ISldWorks (typée puis dynamique) sans doublon."""
    _envs313 = []
    for _c313 in (_app_typee(sw), sw):
        if _c313 is not None and all(_c313 is not _e313
                                    for _e313 in _envs313):
            _envs313.append(_c313)
    return _envs313


def _pref_img313(envs313, slot313):
    """§313 : valeur entière d'une préférence image, None si illisible."""
    for _env313 in envs313:
        _v313 = _call(_env313, "GetUserPreferenceIntegerValue", slot313)
        if isinstance(_v313, (int, float)):
            return int(_v313)
    return None


def _prefs_png313_pose(sw, journal, dpi=_PNG_DPI313):
    """§313 : bascule l'export image en print capture à `dpi` DPI le
    temps de l'export PNG, avec relecture de contrôle journalisée.
    Retourne {slot: valeur_avant} à restaurer (None = non lue), ou
    None si sw est None. N'échoue jamais bruyamment."""
    if sw is None:
        journal.append("[export Alice] PNG §313 : préférences image "
                       "non réglées (pas d'application) — résolution "
                       "des réglages utilisateur.")
        return None
    _envs313 = _envs_app313(sw)
    _avant313 = {s313: _pref_img313(_envs313, s313)
                 for s313 in (_SW_PREF_CAPTURE_IMG313, _SW_PREF_DPI_IMG313)}
    for _slot313, _cible313 in ((_SW_PREF_CAPTURE_IMG313, 1),
                                (_SW_PREF_DPI_IMG313, int(dpi))):
        for _env313 in _envs313:
            if _call(_env313, "SetUserPreferenceIntegerValue",
                     _slot313, _cible313):
                break
    journal.append(f"[export Alice] PNG §313 : capture (slot "
                   f"{_SW_PREF_CAPTURE_IMG313}) "
                   f"{_avant313.get(_SW_PREF_CAPTURE_IMG313)} -> "
                   f"{_pref_img313(_envs313, _SW_PREF_CAPTURE_IMG313)} "
                   f"(1=print) ; DPI (slot {_SW_PREF_DPI_IMG313}) "
                   f"{_avant313.get(_SW_PREF_DPI_IMG313)} -> "
                   f"{_pref_img313(_envs313, _SW_PREF_DPI_IMG313)} "
                   f"(relecture)")
    return _avant313


def _prefs_png313_restaure(sw, etat313, journal):
    """§313 : restaure les préférences image d'avant l'export PNG
    (valeurs None = non lues d'origine, on n'y touche pas)."""
    if not etat313 or sw is None:
        return
    _envs313 = _envs_app313(sw)
    _fait313 = False
    for _slot313, _val313 in etat313.items():
        if _val313 is None:
            continue
        for _env313 in _envs313:
            if _call(_env313, "SetUserPreferenceIntegerValue",
                     _slot313, int(_val313)):
                _fait313 = True
                break
    if _fait313:
        journal.append("[export Alice] PNG §313 : préférences image "
                       "restaurées.")


def _restaure_chemin277(doc, chemin_avant, journal, etiquette):
    """§277 : un SaveAs d'export (PDF/DXF/STEP) peut réassocier le
    document au fichier exporté — si le document était déjà ouvert
    dans la session de l'utilisateur, on le ramène à son fichier
    d'origine pour ne pas piéger la suite (un enregistrement
    ultérieur écrirait dans l'export). Sans effet si le chemin
    n'a pas bougé."""
    apres = _texte(_val(doc, "GetPathName"))
    if apres and chemin_avant and _norm_chemin(apres) != _norm_chemin(chemin_avant):
        ok, det = _sauve_export277(doc, chemin_avant, retirer=False)
        journal.append(f"[export Alice] {etiquette} : le document avait été "
                       f"réassocié à « {Path(apres).name} » par l'export — "
                       f"ramené à « {Path(chemin_avant).name} » (ok={ok} ; {det})")
        return ok
    return True


def _active_doc277(sw, titre):
    """§280 : active le document du modèle avant l'export STEP
    (remarque doc officielle §279). ActivateDoc3 prend 4
    paramètres (nom, préférences utilisateur, options, erreurs) :
    l'essai §279 à 3 arguments rendait « Paramètre non facultatif »
    au terrain — le STEP passait quand même, les documents
    fraîchement ouverts étant déjà actifs. Tentatives : enveloppe
    typée + entiers, puis dynamique + byref. Best-effort :
    retourne (ok, détail journalisé)."""
    app_t = _app_typee(sw)
    detail = []
    if app_t is not None:
        r, err = _essai(app_t, "ActivateDoc3", titre, False, 0, 0)
        detail.append(f"typé -> {str(r)[:60]!r} err={err}")
        if err is None:
            return (True, " ; ".join(detail))
    r, err = _essai(sw, "ActivateDoc3", titre, False, 0, _byref_int())
    detail.append(f"dynamique -> {str(r)[:60]!r} err={err}")
    return (err is None, " ; ".join(detail))


def _exporte_plan277(sw, chemin_plan, journal, formats=("PDF", "DXF", "STEP")):
    """§277 : exporte UN plan en PDF + DXF (depuis le plan) et STEP
    (depuis le modèle référencé par ses vues, seul document
    exportable en STEP). Les documents ouverts par l'export sont
    refermés sans enregistrement ; un document déjà ouvert est
    ramené à son chemin d'origine — sauf la pièce 3D, refermée
    après le STEP même si elle était déjà ouverte (§288).
    Retourne True si tous les
    exports demandés ont produit leur fichier.
    §286 : `formats` = sous-ensemble de (PDF, DXF, STEP) — cases
    à cocher de l'UI Alice ; seuls les formats demandés sont
    tentés (un format non demandé n'est ni produit ni en échec).
    §313 : PNG opt-in (jamais dans le défaut) — image haute
    résolution du plan (print capture 300 DPI, préférences image
    restaurées après coup)."""
    if isinstance(formats, str):  # §286 : tolérance "PDF,STEP"
        formats = formats.split(",")
    formats = tuple(str(f).strip().upper() for f in formats
                    if str(f).strip().upper() in ("PDF", "DXF", "STEP", "PNG"))
    if not formats:
        journal.append(f"[export Alice] {Path(chemin_plan).name} : aucun format "
                       f"demandé (PDF/DXF/STEP/PNG) — export abandonné (§286/§313).")
        return False
    plan = Path(chemin_plan)
    journal.append(f"[export Alice] {plan.name} : ouverture…")
    doc = _trouver_doc(sw, plan)
    ouvert = False
    if doc is None:
        doc = _ouvrir_doc(sw, plan, 3, journal)
        ouvert = doc is not None
    if doc is None:
        journal.append(f"[export Alice] {plan.name} : ouverture impossible, "
                       f"export abandonné.")
        return False
    titre = _texte(_val(doc, "GetTitle"))
    chemin_avant = _texte(_val(doc, "GetPathName")) or str(plan)
    dests = _plan_export277(plan)
    bilan = {}
    try:
        if "PDF" in formats:  # §286 : seuls les formats cochés sont tentés
            ok, det = _sauve_export277(doc, dests["pdf"], sw=sw, pdf=True)
            bilan["pdf"] = ok
            journal.append(f"[export Alice] PDF : {'OK' if ok else 'ÉCHEC'} -> "
                           f"{dests['pdf']} ({det})")
        if "DXF" in formats:  # §286
            ok, det = _sauve_export277(doc, dests["dxf"])
            bilan["dxf"] = ok
            journal.append(f"[export Alice] DXF : {'OK' if ok else 'ÉCHEC'} -> "
                           f"{dests['dxf']} ({det})")
        if "PNG" in formats:  # §313 : image haute résolution (print capture)
            _etat_png313 = _prefs_png313_pose(sw, journal)
            try:
                ok, det = _sauve_export277(doc, dests["png"])
            finally:
                _prefs_png313_restaure(sw, _etat_png313, journal)
            bilan["png"] = ok
            _dims313 = _png_dimensions313(dests["png"]) if ok else None
            _extra313 = (f" ; {_dims313[0]}x{_dims313[1]} px" if _dims313
                         else "")
            _nfeuilles313 = len(_seq(_call(doc, "GetSheetNames")))
            if _nfeuilles313 > 1:  # §313 v1 : feuille active seule en PNG
                _extra313 += (f" ; {_nfeuilles313} feuilles — seule la "
                              f"feuille active est exportée en PNG (§313)")
            journal.append(f"[export Alice] PNG : {'OK' if ok else 'ÉCHEC'} -> "
                           f"{dests['png']} ({det}{_extra313})")
        if "STEP" in formats:  # §286 : bloc STEP seulement si demandé
            vues = _vues_du_plan(doc, journal)
            chemin_modele, ref_doc = _modele_depuis_vues(vues)
            if chemin_modele:
                dest_step = _plan_export277(plan, chemin_modele)["step"]
                doc_mod = ref_doc if ref_doc is not None else _trouver_doc(sw, chemin_modele)
                if doc_mod is None:
                    _type_mod = 2 if str(chemin_modele).lower().endswith(".sldasm") else 1
                    doc_mod = _ouvrir_doc(sw, chemin_modele, _type_mod, journal)
                if doc_mod is not None:
                    _titre_act = _texte(_val(doc_mod, "GetTitle"))
                    if _titre_act:  # §279 doc : STEP exige le document actif
                        _ok_act280, _det_act280 = _active_doc277(sw, _titre_act)
                        journal.append(f"[export Alice] STEP : activation du modèle "
                                       f"« {_titre_act} » -> ok={_ok_act280} ({_det_act280})")
                    _avant_mod = _texte(_val(doc_mod, "GetPathName")) or str(chemin_modele)
                    _titre_mod = _texte(_val(doc_mod, "GetTitle"))
                    ok, det = _sauve_export277(doc_mod, dest_step)
                    bilan["step"] = ok
                    journal.append(f"[export Alice] STEP (modèle {Path(chemin_modele).name}) : "
                                   f"{'OK' if ok else 'ÉCHEC'} -> {dest_step} ({det})")
                    _restaure_chemin277(doc_mod, _avant_mod, journal, "modèle")
                    # §288 (demande utilisateur) : la pièce 3D est
                    # refermée après l'export STEP, qu'elle ait été
                    # ouverte pour l'export ou déjà ouverte dans la
                    # session — sinon elle reste ouverte à l'écran.
                    # Un échec de fermeture est journalisé sans
                    # invalider le STEP déjà produit.
                    if _titre_mod:
                        try:
                            _call(sw, "CloseDoc", _titre_mod)
                            journal.append(f"[export Alice] STEP : modèle "
                                           f"« {_titre_mod} » refermé après l'export (§288).")
                        except Exception as _exc288:
                            journal.append(f"[export Alice] STEP : modèle "
                                           f"« {_titre_mod} » non refermé ({_exc288}) — "
                                           f"le STEP produit reste valide (§288).")
                else:
                    bilan["step"] = False
                    journal.append(f"[export Alice] STEP : modèle "
                                   f"{Path(chemin_modele).name} inouvrable, échec.")
            else:
                journal.append("[export Alice] STEP : aucun modèle référencé par les "
                               "vues — tentative depuis le plan.")
                ok, det = _sauve_export277(doc, dests["step"])
                bilan["step"] = ok
                journal.append(f"[export Alice] STEP (plan) : {'OK' if ok else 'ÉCHEC'} "
                               f"-> {dests['step']} ({det})")
        _restaure_chemin277(doc, chemin_avant, journal, "plan")
    finally:
        if ouvert and titre:
            try:
                _call(sw, "CloseDoc", titre)
                journal.append(f"[export Alice] {plan.name} fermé (ouvert pour "
                               f"l'export, sans enregistrement).")
            except Exception:
                pass
    journal.append("[export Alice] bilan " + plan.name + " : "
                   + ", ".join(f"{k}={'OK' if v else 'ÉCHEC'}" for k, v in bilan.items()))
    return all(bilan.values())


def _formats_export286(argv):  # §286 : --formats=… (défaut PDF/DXF/STEP ; §313 PNG opt-in)
    """Retourne (formats, argv restant) : retire --export et
    --formats=... de la liste, normalise les formats en
    majuscules et ne garde que PDF/DXF/STEP/PNG (§313)."""
    _reste, _fmts = [], ("PDF", "DXF", "STEP")
    for _a in argv:
        if _a == "--export":
            continue
        if _a.startswith("--formats="):
            _fmts = tuple(x.strip().upper()
                          for x in _a.split("=", 1)[1].split(",") if x.strip())
        else:
            _reste.append(_a)
    return (tuple(f for f in _fmts if f in ("PDF", "DXF", "STEP", "PNG")), _reste)


def export_main(argv=None):
    """§277 : mode export (bouton Alice « Exporter », ou
    `dimxpert.py <plan|dossier> --export [--formats=PDF,DXF]`).
    Un dossier = tous ses .SLDDRW au premier niveau, triés par nom
    (sous-dossiers ignorés, §82). Code retour 0 = tout exporté.
    §286 : --formats choisit les formats (défaut PDF+DXF+STEP)."""
    _fmts286, argv = _formats_export286(
        [str(a) for a in (list(sys.argv[1:] if argv is None else argv))])
    if not argv:
        print("Usage : dimxpert.py <plan.sldrw|dossier> --export", flush=True)
        return 2
    journal = Journal()
    cible = Path(argv[0])
    if cible.is_dir():
        plans = sorted((p for p in cible.iterdir()
                        if p.is_file() and p.suffix.lower() == ".slddrw"
                        and not p.name.startswith("~$")),
                       key=lambda p: p.name.lower())
        if not plans:
            journal.append(f"[export Alice] aucun .SLDDRW au premier niveau de "
                           f"{cible} : rien à exporter.")
            return 1
    elif cible.is_file():
        plans = [cible]
    else:
        journal.append(f"[export Alice] introuvable : {cible}")
        return 1
    journal.append(f"[export Alice] §286 démarrage — {' + '.join(_fmts286)} pour "
                   f"{len(plans)} plan(s) ; fichiers déposés à côté de chaque plan.")
    sw = _connecter_sw()
    if sw is None:
        return 1
    resultats = []
    for plan in plans:
        try:
            ok = _exporte_plan277(sw, plan, journal, _fmts286)  # §286
        except _SwMort:
            raise
        except Exception as exc:
            journal.append(f"[export Alice] {plan.name} : erreur inattendue "
                           f"{type(exc).__name__} : {exc}")
            ok = False
        resultats.append((plan.name, ok))
    journal.append("[export Alice] terminé : "
                   + ", ".join(f"{n}={'OK' if ok else 'ÉCHEC'}" for n, ok in resultats))
    return 0 if all(ok for _n, ok in resultats) else 1


def _main_run(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 1:
        print("Usage : dimxpert.py <plan.sldrw>", flush=True)
        return 2
    chemin_plan = Path(argv[0])
    if chemin_plan.is_dir():  # §235 : un dossier n'est pas un plan
        print(f"Usage : dimxpert.py <plan.sldrw> — {chemin_plan} est un "
              f"DOSSIER : en cotation par l'interface Alice, choisis le "
              f"bouton dossier (chaque .SLDDRW du dossier est coté l'un "
              f"après l'autre, sous-dossiers ignorés).", flush=True)
        return 2
    journal = Journal()
    journal.append("[dimxpert maison] démarrage — procédure DimXpert réimplémentée "
                   "(sélection de la fonction dans la vue, ses cotes dans cette vue)")
    global POSE_TOUT
    _flg_run = [str(a) for a in argv[1:]]
    POSE_TOUT = "--pose-tout" in _flg_run
    _postanalyse = "--postanalyse" in _flg_run
    _purge_cotes = "--purge-cotes" in _flg_run  # §277 : case Alice « Effacer les cotes existantes »
    if POSE_TOUT:
        journal.append("[dimxpert maison] mode expérimental POSE-TOUT (§222) : "
                       "toute cote créée est gardée (tri manuel ensuite, "
                       "puis bouton Post-analyse pour le second journal). "
                       "EXP libre (§224) : aucun texte figé imposé en repli — "
                       "toutes les voies API sont tentées, échec = aucune voie. "
                       "§226 EXP totale : toutes les vues, cotes imaginées "
                       "depuis les faces, imports automatiques.")
    if _postanalyse:
        journal.append("[dimxpert maison] mode POST-ANALYSE (§222) : lecture "
                       "seule, énumération des cotes présentes, plan non "
                       "enregistré.")
    sw = _connecter_sw()
    if sw is None:
        return 1
    doc_plan = _trouver_doc(sw, chemin_plan)
    if doc_plan is None:
        ouverts = _docs_ouverts(sw)
        journal.append("[dimxpert maison] documents ouverts dans SolidWorks : "
                       + (", ".join(f"{t or '?'} <{c or '?'}>" for _d, t, c in ouverts) or "(aucun)"))
    ouvert_plan = False
    if doc_plan is None:
        journal.append(f"[dimxpert maison] plan pas ouvert : ouverture ({chemin_plan.name})...")
        doc_plan = _ouvrir_doc(sw, chemin_plan, 3, journal)
        if doc_plan is None:
            journal.append("[dimxpert maison] ouverture du plan impossible.")
            return 1
        ouvert_plan = True
    titre_plan = _texte(_val(doc_plan, "GetTitle"))
    if ouvert_plan:
        time.sleep(1.0)
        _call(_doc_dessin(doc_plan), "ForceRebuild3", False)
    vues = _vues_du_plan(doc_plan, journal)
    journal.append(f"[dimxpert maison] {len(vues)} vue(s) modèle : "
                   + ", ".join(str(v.get("nom")) for v in vues))
    if _postanalyse:
        analyse_post_cotation(doc_plan, vues, journal)
        if ouvert_plan and titre_plan:
            try:
                _call(sw, "CloseDoc", titre_plan)
                journal.append("[dimxpert maison] plan fermé (postanalyse "
                               "lecture seule, sans enregistrement).")
            except Exception:
                pass
        return 0
    deja = sum(len(_seq(_call(v["obj"], "GetDisplayDimensions"))) for v in vues)
    if _purge_cotes and _postanalyse:
        journal.append("[dimxpert maison] §277 : purge demandée mais ignorée en "
                       "post-analyse (lecture seule, §222).")
    elif _purge_cotes:  # §277 : repartir d'un plan sans aucune cote existante
        _purge_cotes_existantes(doc_plan, vues, journal)
    elif deja:
        journal.append(f"[dimxpert maison] attention : {deja} cote(s) déjà affichée(s) — "
                       "aucun nettoyage automatique, les nouvelles cotes s'ajoutent.")
    chemin_modele, ref_doc = _modele_depuis_vues(vues)
    if not chemin_modele:
        journal.append("[dimxpert maison] aucun modèle référencé par les vues : arrêt.")
        return 1
    journal.append(f"[dimxpert maison] modèle référencé : {chemin_modele}")
    if chemin_modele.lower().endswith(".sldasm"):
        if POSE_TOUT:  # §227 EXP : interdit levé — assemblage tenté tel quel
            journal.append("[dimxpert maison] EXP §227 : assemblage référencé — "
                           "interdit levé en EXP, lecture tentée telle quelle.")
        else:
            journal.append("[dimxpert maison] assemblage : fonctions tournées de pièce seule pour l'instant, arrêt.")
            return 1
    doc_modele = ref_doc if ref_doc is not None else _trouver_doc(sw, chemin_modele)
    if doc_modele is None:
        doc_modele = _ouvrir_doc(sw, chemin_modele, 1, journal)
        if doc_modele is None:
            journal.append("[dimxpert maison] ouverture du modèle impossible.")
            return 1
        time.sleep(0.5)
    try:
        _call(doc_modele, "ForceRebuild3", False)
    except Exception:
        pass

    data = read_model(doc_modele)
    journal.append(f"[dimxpert maison] modèle lu : {len(data['cylindrical_faces'])} cylindrique(s), "
                   f"{len(data['conical_faces'])} conique(s), {len(data['toroidal_faces'])} torique(s), "
                   f"{len(data['planar_faces'])} planaire(s), {len(data['feature_tree'])} feature(s)")
    for avt in data.get("avertissements") or []:
        journal.append(f"[dimxpert maison] lecture : {avt}")
    if data.get("bbox_min_mm") is None:
        journal.append("[dimxpert maison] boîte du modèle illisible : arrêt, aucune pose aveugle.")
        return 1

    schema = build_schema(data)
    for n in schema.get("notes") or []:
        journal.append(f"[dimxpert maison] schéma : {n}")
    faits = schema.get("faits") or {}
    journal.append(f"[dimxpert maison] schéma : {len(schema['dimensions'])} cote(s) sur "
                   f"{schema.get('troncons', 0)} tronçon(s) ; filetages arbre : "
                   + (", ".join(t.get("designation") or "?" for t in faits.get("threads") or []) or "(aucun)"))
    for _dt in _diag_threads(data.get("feature_tree")):
        journal.append(f"[dimxpert maison] arbre filetage : {_dt}")
    _schema_vide308 = not schema["dimensions"]
    if _schema_vide308 and not POSE_TOUT:
        # §308 (terrain campagne §307, pièce 3533 : « schéma vide »
        # -> arrêt AVANT l'import §247, pièce pourtant purgée et
        # cosmétiques M6 lus) : repli import-seul — le flux continue,
        # _specs_pose sera vide, seul l'import §247 (copie de la
        # référence gardée) cote la pièce ; aucune création RD.
        journal.append("[dimxpert maison] §308 schéma vide : repli import-seul §247 "
                       "(aucune création RD inventée).")
    if _schema_vide308 and POSE_TOUT:  # §227 EXP : cotes imaginées seules
        journal.append("[dimxpert maison] EXP §227 : schéma vide — cotes imaginées seules tentées.")

    faces = {}
    for lst in (data["cylindrical_faces"], data["conical_faces"],
                data["toroidal_faces"], data["planar_faces"]):
        for f in lst:
            if f.get("face_id"):
                faces[str(f["face_id"])] = f

    def face_of(spec):
        for fid in spec.get("entities") or []:
            f = faces.get(str(fid))
            if f is not None:
                return f
        return None

    vues_ok = []
    for v in vues:
        ok, det = build_projection(v, tuple(data["bbox_min_mm"]), tuple(data["bbox_max_mm"]))
        journal.append(f"[dimxpert maison] projection « {v.get('nom')} » : {det}")
        v["proj_ok"] = bool(ok)  # §252 : jamais exclue — l'import la couvre
        if ok:
            vues_ok.append(v)
        elif POSE_TOUT:  # §227 EXP : toutes les vues, même non projetables
            journal.append(f"[dimxpert maison] EXP §227 : vue « {v.get('nom')} » gardée "
                           f"malgré projection non vérifiée")
            vues_ok.append(v)
        else:  # §252 terrain pièce test 4 : plan5 non vérifiable exclu -> 10 cotes perdues
            journal.append(f"[dimxpert maison] §252 : vue « {v.get('nom')} » gardée pour "
                           f"l'import §247 malgré projection non vérifiée (pas de récolte RD)")
            vues_ok.append(v)
    if not vues_ok:
        journal.append("[dimxpert maison] aucune vue projetable (projection non vérifiée) : arrêt.")
        return 1
    vues = vues_ok

    if titre_plan:
        try:
            _res_actdoc = _call(_cast_typed(sw, "ISldWorks") or sw, "ActivateDoc3",
                                titre_plan, False, 0, 0)
            journal.append(f"[dimxpert maison] activation du plan -> {_decrit(_res_actdoc)}")
        except Exception as _exc_actdoc:
            journal.append(f"[dimxpert maison] activation du plan -> exception "
                           f"{type(_exc_actdoc).__name__}: {str(_exc_actdoc)[:80]}")
    # §198 : le redraw préventif du §197 est retiré (redondant avec
    # celui de harvest après sélection de la vue, et le run terrain
    # §197 est mort pendant cette 1re récolte) ; harvest pose la vue
    # via UpdateViewDisplayGeometry et journalise chaque étape.
    geoms = {}
    for v in vues:
        if not POSE_TOUT and not v.get("proj_ok", True):  # §252
            geoms[id(v)] = {}
            journal.append(f"[dimxpert maison] récolte « {v.get('nom')} » : sautée "
                           f"(projection non vérifiée) — vue gardée pour l'import §252")
            continue
        # §194/§198 : repères streamés — si le processus meurt
        # pendant la récolte, le journal localise vue puis étape.
        def _jalon_rec(etape, _nom=v.get("nom")):
            journal.append(f"[dimxpert maison] récolte « {_nom} » étape : {etape}")

        journal.append(f"[dimxpert maison] récolte « {v.get('nom')} » : début…")
        g = harvest(v, doc_plan, _jalon_rec)
        _essai_rec = 0
        while _recolte_degradee(g) and _essai_rec < 2:
            _essai_rec += 1
            journal.append(
                f"[dimxpert maison] récolte « {v.get('nom')} » : silhouettes "
                f"illisibles ({g.get('_silh_sans')}/{(g.get('_brut') or {}).get('silhouettes')}) "
                f"— redraw + nouvel essai {_essai_rec}…")
            _call(_doc_dessin(doc_plan), "GraphicsRedraw2")
            time.sleep(1.0)
            g = harvest(v, doc_plan, _jalon_rec)
        geoms[id(v)] = g
        journal.append(f"[dimxpert maison] entités « {v.get('nom')} » : {len(g['cercles'])} cercles, "
                       f"{len(g['lignes'])} lignes ({sum(1 for L in g['lignes'] if L.get('silh'))} silhouettes), "
                       f"{len(g['sommets'])} sommets (bruts SW : arêtes={g['_brut'].get('aretes')}, "
                       f"sommets={g['_brut'].get('sommets')}, silhouettes={g['_brut'].get('silhouettes')}"
                       + (f" ; {g['_silh_sans']} silhouette(s) sans courbe" if g.get("_silh_sans") else "")
                       + ")")
        for d in g.get("_diag") or []:
            journal.append(f"[dimxpert maison] récolte « {v.get('nom')} » : {d}")

    posees = 0
    _posees_exp = 0  # §227 : retour EXP sur cotes imaginées aussi
    # §247 (« applique ça à la lettre » : les seules cotes gardées
    # de la postanalyse EXP sont les importées du modèle) : en
    # normal, l'import types=32768 tel quel fait foi — les
    # créations RD ne tournent qu'aux chanfreins (§250) ou si
    # l'import rend vide (repli §246 complet).
    _total247 = len(schema["dimensions"])
    _import247_ok = False
    if not POSE_TOUT:
        _int251 = {}
        for _s251 in schema["dimensions"]:
            if _s251.get("kind") == "thread" and _s251.get("interne"):
                _f251 = face_of(_s251)
                _ray251 = [r / 2.0 for r in (_nombre(_s251.get("drill_diameter_mm")),
                                             _nombre(_s251.get("nominal_mm"))) if r]
                if _f251 is not None and _ray251:
                    _info251 = {"spec": _s251, "face": _f251,
                                "a": _nombre(_s251.get("station_a_mm")),
                                "b": _nombre(_s251.get("station_b_mm")),
                                "rayons": _ray251}
                    for _t251 in faits.get("threads") or []:
                        if _t251.get("interne") and \
                                _t251.get("designation") == _s251.get("designation"):
                            for _nm251 in (str(_t251.get("cosmetic_name") or ""),
                                           str(_t251.get("source_feature") or ""),
                                           *[str(x) for x in (_t251.get("cosmetic_names") or [])]):
                                if _nm251:
                                    _int251[_nm251] = _info251
        try:
            _diag247 = None  # §315 : diagonale du modèle (garde Ø construction)
            try:
                _bmin247 = data.get("bbox_min_mm")
                _bmax247 = data.get("bbox_max_mm")
                if len(_bmin247 or []) == 3 and len(_bmax247 or []) == 3:
                    _diag247 = math.sqrt(sum(
                        (float(_bmax247[_k]) - float(_bmin247[_k])) ** 2
                        for _k in range(3)))
            except (TypeError, ValueError):
                _diag247 = None
            _import247_ok, _nb247 = _import_modele_247(doc_plan, vues, journal, faits, geoms, _int251, sw, diag_modele=_diag247)
        except PoseAbort:
            journal.append("[dimxpert maison] arrêt §248 : une cote importée en doublon ou "
                           "hors de sa vue n'a pas pu être supprimée — plan NON enregistré "
                           "par ce run ; supprimez la cote restante à la main avant de relancer.")
            return 1
        if _import247_ok:
            posees = _nb247
            _total247 = _nb247
            journal.append("[dimxpert maison] §247 : import seul appliqué (copie de la "
                           "référence gardée) — créations RD désactivées en normal "
                           "(§250 : chanfreins créés).")
        # §296 : bulles des profilés soudés (demande utilisateur
        # terrain §295) — annotations ajoutées après les cotes,
        # jamais comptées dans les cotes posées.
        _bulles296 = _pose_bulles_profiles296(doc_plan, vues, journal, faits, data)
        if _bulles296:
            journal.append(f"[dimxpert maison] §296 : {_bulles296} bulle(s) "
                           f"profilé(s) posée(s)")
    # §231 d'abord (insert blanket retiré §230 : doublons), puis
    # §247 : l'import sélectif-total de la référence gardée fait
    # foi en normal ; créations RD ci-dessous en repli si vide.
    vue_par_filetage = {}
    _echoues308 = {}  # §308/§309 : signatures chanfrein déjà en échec complet
    _poses308 = set()  # §314 : signatures chanfrein déjà posées (même spec)
    dernier_save = time.monotonic()
    # §233 (terrain §232 : profondeur jamais prise en coupe) : les
    # cotes segment (profondeur/longueur) se posent AVANT les
    # désignations de filetage — la cote M4 déjà créée en coupe
    # (RD1) concurrençait le picking du segment cosmétique.
    _specs_pose = ([_s for _s in schema["dimensions"]
                    if _s.get("kind") in ("thread_depth", "thread_length")]
                   + [_s for _s in schema["dimensions"]
                      if _s.get("kind") not in ("thread_depth", "thread_length")])
    if _import247_ok:  # §250 : chanfreins créés, le reste vient de l'import
        _specs_pose = [_s for _s in _specs_pose
                       if _s.get("kind") == "chamfer" and not _s.get("double_chamfer")]
        _total247 = posees + len(_specs_pose)
        journal.append("[dimxpert maison] §250 : cotes chanfrein créées (jambe×angle "
                       "type10 comme avant), importées écartées au §248.")
    for spec in _specs_pose:
        # §308 (terrain campagne §307 : 3511 « non posée : 1,5 × 60° »
        # répété 10×, 3521 idem 12×) : une spec chanfrein identique
        # (label, jambe, angle, double/planar) déjà en échec complet
        # (natif + attaches §308 + repli) échouera à l'identique —
        # répétition sautée, journalisée une fois par spec sautée.
        _sig308 = None
        if str(spec.get("kind") or "") == "chamfer":
            _sig308 = (str(spec.get("label") or ""), spec.get("leg_mm"),
                       spec.get("angle_deg"),
                       bool(spec.get("double_chamfer")),
                       bool(spec.get("planar")))
            if _sig308 in _echoues308 and _echoues308[_sig308] > 0:
                _total247 = max(0, _total247 - 1)
                journal.append(f"[dimxpert maison] §308 chanfrein "
                               f"{_label_of(spec)} identique déjà en échec : "
                               f"répétition sautée")
                continue
            if _sig308 in _poses308:
                # §314 (terrain run-312, 4112 : « 1 × 45° » natif posé
                # 5× dans la même coupe B-B) : la même spec réussie
                # ne se repose pas — doublon de plan sans objet.
                _total247 = max(0, _total247 - 1)
                journal.append(f"[dimxpert maison] §314 chanfrein "
                               f"{_label_of(spec)} identique déjà posé : "
                               f"répétition sautée")
                continue
        kind = str(spec.get("kind") or "")
        face = face_of(spec)
        try:
            if kind in ("thread_length", "thread_depth"):
                vp = vue_par_filetage.get(round(float(spec.get("nominal_mm") or -1), 3))
                ok, vue_ok = pose_thread_length(
                    doc_plan, spec, face, vues, geoms, journal, vue_pref=vp,
                    interne=(kind == "thread_depth"))
            else:
                ok, vue_ok = pose_spec(doc_plan, spec, face, vues, geoms, journal)
        except PoseAbort:
            journal.append("[dimxpert maison] arrêt global : une fausse cote n'a pas pu être "
                           "supprimée et reste sur le plan — plan NON enregistré par ce run "
                           "(hors sauvegardes périodiques déjà effectuées entre-temps) ; "
                           "supprimez la cote restante à la main avant de relancer.")
            return 1
        except PoseStop:
            ok, vue_ok = (False, None)
        if not ok and _sig308 is not None:  # §308/§309 : échec complet mémorisé
            _echoues308[_sig308] = _echoues308.get(_sig308, 0) + 1
        if ok and vue_ok is not None:
            if _sig308 is not None:  # §314 : même chanfrein déjà posé
                _poses308.add(_sig308)
            posees += 1
            if kind == "thread":
                vue_par_filetage[round(float(spec.get("nominal_mm") or -1), 3)] = vue_ok
            if time.monotonic() - dernier_save >= 6.0:
                _enregistrer(doc_plan, chemin_plan, journal)
                dernier_save = time.monotonic()
    if POSE_TOUT:  # §226 EXP : cotes imaginées au-delà du schéma, toutes vues
        _specs_exp_list = _specs_exp(data)
        journal.append(f"[dimxpert maison] EXP §226 : {len(_specs_exp_list)} cote(s) imaginée(s) "
                       f"depuis les faces du modèle (toutes vues)")
        _posees_exp = 0
        for _spec_e in _specs_exp_list:
            try:
                _ok_e, _vue_e = pose_spec(doc_plan, _spec_e, face_of(_spec_e),
                                          vues, geoms, journal)
            except PoseAbort:
                journal.append(f"[dimxpert maison] EXP §226 {_spec_e.get('label')} : "
                               f"PoseAbort converti en refus EXP")
                _ok_e = False
            except Exception as _exc_e:  # §226 : jamais d'arrêt sur une cote imaginée
                journal.append(f"[dimxpert maison] EXP §226 {_spec_e.get('label')} : "
                               f"exception {_decrit(_exc_e)[:120]}")
                _ok_e = False
            if _ok_e:
                _posees_exp += 1
        journal.append(f"[dimxpert maison] EXP §226 : {_posees_exp}/{len(_specs_exp_list)} "
                       f"cote(s) imaginée(s) posée(s)")
    journal.append(f"[dimxpert maison] terminé : {posees}/{_total247} cote(s) posée(s)")
    if POSE_TOUT:  # §226 EXP : appels d'import automatique
        exploration_auto(doc_plan, doc_modele, vues, journal)
    if _EXP_GARDEES:  # §222 : les gardées EXP sont explicites au journal
        journal.extend(_EXP_GARDEES)
        _EXP_GARDEES.clear()
    if not _enregistrer(doc_plan, chemin_plan, journal):
        return 1
    if ouvert_plan and titre_plan:
        try:
            _call(sw, "CloseDoc", titre_plan)
            journal.append("[dimxpert maison] plan fermé après enregistrement.")
        except Exception:
            pass
    return 0 if (posees or _posees_exp) else 1


def main(argv=None):
    # §194 : SolidWorks mort en cours de run (crash terrain §193,
    # deux fois de suite) — arrêt net avec message clair au lieu
    # d'un run zombie bouclant sur des appels RPC morts.
    _argv277 = list(sys.argv[1:] if argv is None else argv)
    if "--export" in _argv277:  # §277 : export PDF+DXF+STEP du plan/du dossier
        try:
            return export_main(_argv277)
        except _SwMort as exc:
            print(f"[export Alice] arrêt brutal : SolidWorks est mort pendant "
                  f"l'export ({exc}) — les fichiers déjà exportés sont "
                  f"conservés, relancez SolidWorks puis l'export.", flush=True)
            return 1
    try:
        return _main_run(argv)
    except _SwMort as exc:
        print(f"[dimxpert maison] arrêt brutal : SolidWorks est mort pendant le run "
              f"({exc}) — enregistrement par ce run non garanti, vérifiez l'état du "
              f"fichier plan ; relancez SolidWorks puis le run (plan vierge/copie).",
              flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
