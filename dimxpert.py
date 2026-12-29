# -*- coding: utf-8 -*-
"""Alice — Cotation par la méthode DimXpert officielle (API Dassault).

Feuille vierge (§154) : ce module ne réutilise AUCUN ancien moteur de
cotation. Il applique, par l'API officielle SolidWorks/DIMXPERT, la
procédure de l'outil interactif en deux temps :

1. MODÈLE — `IModelDocExtension.DimXpertManager("Default", True)` puis
   `IDimXpertPart.AutoDimensionScheme(optionParDéfaut)` : SolidWorks
   reconnaît les fonctions manufacturières du modèle (trous, cylindres,
   congés, chanfreins…) et arme leur schéma de cotes taille+position.
   Si un schéma existe déjà, on ne le rejoue pas (pas de doublons).
2. PLAN — pour chaque vue : équivalent API des cases « Importer les
   annotations » + « Annotations DimXpert » du PropertyManager de vue
   (propriétés d'import, sinon InsertModelAnnotations), reconstruction,
   comptage des cotes affichées avant/après, enregistrement DU PLAN.

Le modèle n'est jamais enregistré par ce module : le schéma DimXpert
reste en mémoire dans la pièce (visible au DimXpertManager) ; seul le
plan coté est sauvegardé sur lui-même.

Usage : python dimxpert.py <plan.sldrw>
Journal sur stdout, préfixe [dimxpert officiel].
"""
from __future__ import annotations

import sys
import time
from pathlib import Path


# ---------------------------------------------------------------------------
# Lecture COM défensive (liaison tardive)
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
        print(texte, flush=True)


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
    """Cast typé makepy vers une interface (None si indisponible).

    Indispensable : un document rendu en IModelDoc2 typé n'expose pas
    les méthodes IDrawingDoc (GetFirstView…) — terrain V159 : 0 vue.
    """
    module = _module_sw()
    if module is None or obj is None:
        return None
    cls = getattr(module, interface, None)
    if cls is None:
        return None
    try:
        return cls(_dispatch_propre(obj))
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


def _vues_du_plan(doc_plan):
    """Vues modèle du plan (la première vue retournée est la feuille)."""
    dessin = _doc_dessin(doc_plan)
    vues = []
    vue = _call(dessin, "GetFirstView")
    if vue is None:
        vue = _call(doc_plan, "GetFirstView")
    garde = 0
    while vue is not None and garde < 200:
        garde += 1
        nom = _texte(_val(vue, "GetName2")) or _texte(_call(vue, "GetName2")) or f"vue{garde}"
        ref = _val(vue, "ReferencedDocument")
        vues.append({"obj": vue, "nom": nom, "ref": ref, "rang": garde})
        suiv = _call(vue, "GetNextView")
        if suiv is vue:
            break
        vue = suiv
    # La vue feuille n'a pas de document référencé et arrive en tête.
    return [v for v in vues if v["ref"] is not None] or vues[1:]


def _modele_depuis_vues(vues):
    for v in vues:
        ref = v.get("ref")
        if ref is not None:
            chemin = _texte(_val(ref, "GetPathName"))
            if chemin:
                return chemin, ref
    return "", None


# ---------------------------------------------------------------------------
# Étape 1 (modèle) : schéma DimXpert officiel
# ---------------------------------------------------------------------------

def _manager_dimxpert(doc_modele):
    """(manager, partie DimXpert) ou (None, None) si l'API est absente."""
    ext = _val(doc_modele, "Extension")
    if ext is None:
        return None, None
    schema = _call(ext, "DimXpertManager", "Default", True)
    if schema is None:
        return None, None
    partie = _val(schema, "DimXpertPart")
    if partie is None:
        partie = _call(schema, "GetDimXpertPart")
    return schema, partie


def _nb_features_dimxpert(partie):
    n = _nombre(_call(partie, "GetFeatureCount"))
    if n is None:
        n = _nombre(_val(partie, "FeatureCount"))
    return int(n) if n is not None else 0


def appliquer_schema_dans_modele(doc_modele, journal):
    """AutoDimensionScheme officiel si aucun schéma n'existe encore.

    Retourne (ok, nb_features) ; journalise la liste DimXpert relue.
    """
    schema, partie = _manager_dimxpert(doc_modele)
    if partie is None:
        journal.append("[dimxpert officiel] DimXpertManager/DimXpertPart injoignables "
                       "sur ce document (add-in MBD absent ou version sans l'API) : arrêt, "
                       "aucune cote posée au jugé.")
        return False, 0
    nb = _nb_features_dimxpert(partie)
    journal.append(f"[dimxpert officiel] schéma DimXpert du modèle : {nb} fonction(s) avant")
    if nb == 0:
        option = _val(partie, "GetAutoDimSchemeOption")
        if option is None:
            option = _call(partie, "GetAutoDimSchemeOption")
        if option is None:
            journal.append("[dimxpert officiel] GetAutoDimSchemeOption illisible : "
                           "AutoDimensionScheme non lancé (rien n'est deviné).")
            return False, 0
        ok = _call(partie, "AutoDimensionScheme", option)
        journal.append(f"[dimxpert officiel] AutoDimensionScheme(option par défaut) -> {ok}")
        if ok is False:
            journal.append("[dimxpert officiel] le schéma a été refusé par SolidWorks : arrêt.")
            return False, 0
        nb = _nb_features_dimxpert(partie)
        journal.append(f"[dimxpert officiel] schéma DimXpert du modèle : {nb} fonction(s) après")
    if nb == 0:
        journal.append("[dimxpert officiel] aucune fonction manufacturière reconnue par DimXpert "
                       "sur ce modèle : rien à importer dans le plan.")
        return False, 0
    for feat in _seq(_call(partie, "GetFeatures")):
        nom_f = _texte(_val(feat, "Name")) or "?"
        type_f = _val(feat, "Type")
        n_ann = _nombre(_call(feat, "GetAppliedAnnotationCount"))
        if n_ann is None:
            n_ann = _nombre(_val(feat, "AppliedAnnotationCount"))
        journal.append(f"[dimxpert officiel]   fonction : {nom_f} (type {type_f}, "
                       f"{int(n_ann) if n_ann is not None else '?'} annotation(s))")
    return True, nb


# ---------------------------------------------------------------------------
# Étape 2 (plan) : import des annotations DimXpert dans les vues
# ---------------------------------------------------------------------------

_PROPS_IMPORT = ("ImportAnnotations", "ImportDimXpertAnnotations",
                 "DimXpertAnnotations", "ShowDimXpertAnnotations")
_METHODES_IMPORT = ("InsertModelAnnotations3", "InsertModelAnnotations2",
                    "InsertModelAnnotations")


def _nb_cotes(vue_obj):
    return len(_seq(_call(vue_obj, "GetDisplayDimensions")))


def importer_annotations_dimxpert(doc_plan, vues, journal):
    """Importe les annotations DimXpert vue par vue ; retourne le gain total."""
    gain_total = 0
    for v in vues:
        obj = v["obj"]
        avant = _nb_cotes(obj)
        voies = []
        for prop in _PROPS_IMPORT:
            try:
                setattr(obj, prop, True)
                voies.append(prop)
            except Exception:
                pass
        for methode in _METHODES_IMPORT:
            res = _call(doc_plan, methode, obj)
            if res is not None:
                voies.append(methode)
                break
        _call(doc_plan, "ForceRebuild3", False)
        apres = _nb_cotes(obj)
        gain = max(0, apres - avant)
        gain_total += gain
        journal.append(f"[dimxpert officiel] vue « {v.get('nom')} » : cotes {avant} -> {apres} "
                       f"(+{gain}) via {voies or 'aucune voie API confirmée'}")
    return gain_total


def _enregistrer(doc, chemin, journal):
    """Enregistre le plan (jamais le modèle). True si une voie a marché."""
    res = _call(doc, "Save3", 1, _byref_int(), _byref_int())
    if res not in (None, False):
        journal.append("[dimxpert officiel] plan enregistré (Save3).")
        return True
    res = _call(doc, "Save")
    if res not in (None, False):
        journal.append("[dimxpert officiel] plan enregistré (Save).")
        return True
    ext = _val(doc, "Extension")
    res = _call(ext, "SaveAs", str(chemin), 0, 1, "", _byref_int(), _byref_int())
    if res not in (None, False):
        journal.append("[dimxpert officiel] plan enregistré (Extension.SaveAs).")
        return True
    journal.append("[dimxpert officiel] ENREGISTREMENT DU PLAN IMPOSSIBLE par les voies API tentées.")
    return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 1:
        print("Usage : dimxpert.py <plan.sldrw>", flush=True)
        return 2
    chemin_plan = Path(argv[0])
    journal = Journal()
    journal.append("[dimxpert officiel] démarrage — méthode DimXpert officielle, "
                   "aucun ancien moteur de cotation")
    sw = _connecter_sw()
    if sw is None:
        return 1
    titres_avant = {t for _d, t, _c in _docs_ouverts(sw) if t}
    doc_plan = _trouver_doc(sw, chemin_plan)
    if doc_plan is None:
        ouverts = _docs_ouverts(sw)
        journal.append("[dimxpert officiel] documents ouverts dans SolidWorks : "
                       + (", ".join(f"{t or '?'} <{c or '?'}>" for _d, t, c in ouverts) or "(aucun)"))
    ouvert_plan = False
    if doc_plan is None:
        journal.append(f"[dimxpert officiel] plan pas ouvert : ouverture ({chemin_plan.name})...")
        doc_plan = _ouvrir_doc(sw, chemin_plan, 3, journal)  # swDocDRAWING=3 (2=assemblage !)
        if doc_plan is None:
            journal.append("[dimxpert officiel] ouverture du plan impossible.")
            return 1
        ouvert_plan = True
    titres_plan_fermer = None
    if ouvert_plan:
        titres_plan_fermer = _texte(_val(doc_plan, "GetTitle"))

    vues = _vues_du_plan(doc_plan)
    journal.append(f"[dimxpert officiel] {len(vues)} vue(s) modèle : "
                   + ", ".join(str(v.get("nom")) for v in vues))
    deja = sum(_nb_cotes(v["obj"]) for v in vues)
    if deja:
        journal.append(f"[dimxpert officiel] attention : {deja} cote(s) déjà affichée(s) dans les vues — "
                       "DimXpert n'efface rien ; l'import s'ajoutera sans nettoyage automatique.")

    chemin_modele, ref_doc = _modele_depuis_vues(vues)
    if not chemin_modele:
        journal.append("[dimxpert officiel] aucun modèle référencé par les vues : arrêt.")
        return 1
    journal.append(f"[dimxpert officiel] modèle référencé : {chemin_modele}")
    if chemin_modele.lower().endswith(".sldasm"):
        journal.append("[dimxpert officiel] assemblage : schéma DimXpert de pièce non applicable ici, arrêt.")
        return 1
    doc_modele = ref_doc if ref_doc is not None else _trouver_doc(sw, chemin_modele)
    if doc_modele is None:
        doc_modele = _ouvrir_doc(sw, chemin_modele, 1, journal)
        if doc_modele is None:
            journal.append("[dimxpert officiel] ouverture du modèle impossible.")
            return 1
        time.sleep(0.5)

    ok, nb = appliquer_schema_dans_modele(doc_modele, journal)
    if not ok:
        return 1

    gain = importer_annotations_dimxpert(_doc_dessin(doc_plan), vues, journal)
    if gain <= 0:
        journal.append("[dimxpert officiel] import sans gain mesuré dans les vues : "
                       "le schéma DimXpert existe dans le modèle ; vérifie sur cette version les cases "
                       "« Importer les annotations / Annotations DimXpert » du PropertyManager de vue, "
                       "puis relance — le journal ci-dessus dit quelle voie l'API a confirmée.")
        return 1
    if not _enregistrer(doc_plan, chemin_plan, journal):
        return 1
    journal.append(f"[dimxpert officiel] terminé : schéma de {nb} fonction(s), "
                   f"{gain} cote(s) importée(s) dans les vues ; modèle NON enregistré.")
    if ouvert_plan and titres_plan_fermer:
        try:
            _call(sw, "CloseDoc", titres_plan_fermer)
            journal.append("[dimxpert officiel] plan fermé après enregistrement.")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
