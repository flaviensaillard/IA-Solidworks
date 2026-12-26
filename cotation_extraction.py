"""Alice — extraction géométrie pour la cotation, depuis le plan OUVERT.

Le probe de vérification refuse (par sécurité) d'extraire un plan déjà
ouvert dans SolidWorks : il l'ouvre lui-même en lecture seule. Pour la
cotation, l'utilisateur part au contraire du plan ouvert. Ce module lit
depuis le plan ouvert le CHEMIN du modèle référencé (lectures légères
titre/chemin uniquement), puis ouvre le modèle en liaison tardive
forcee (pattern SolidworksMCP/Millwright : dynamic.Dispatch, OpenDoc6
Silent + sorties byref, pauses settle) pour en extraire la géométrie.
Si le modèle était déjà ouvert, OpenDoc6 rend ce document et on ne le
referme pas ; sinon notre copie est refermée. Rien n'est enregistré.

Il réutilise tel quel ``extract_model_geometry_evidence`` de
``solidworks_model_geometry`` (import, aucune modification de ce
fichier ni du probe) et produit un JSON minimal compatible avec
``cotation_plan.build_cotation_plan`` :

    {
      "drawing_file_name": "...",
      "model_geometry_evidence": {...},   # schéma 1.5.0 du probe
      "extraction_cotation": true,
      "source": "..."
    }

Interface CLI (lancée par l'UI en sous-processus) :
    python cotation_extraction.py <plan.sldrw> <sortie.json>
Sortie : journal texte sur stdout. Code retour 0 = OK, 1 = échec propre.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from solidworks_model_geometry import extract_model_geometry_evidence


# ----------------------------------------------------------------------
# Connexion COM défensive (même posture que cotation_pose)
# ----------------------------------------------------------------------

def _com_get(obj, nom):
    try:
        v = getattr(obj, nom)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    # Piege pywin32 en liaison tardive : un accesseur sans argument peut
    # revenir deja invoque comme objet COM (CDispatch), lui-meme callable
    # via son membre par defaut. Meme parade que Millwright (sw_get) :
    # un objet COM deja obtenu n'est jamais rappele.
    if hasattr(v, "_oleobj_"):
        return v, None
    try:
        return (v() if callable(v) else v), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _flag_members(obj, *noms):
    """Marque des methodes sur un dispatch tardif (CDispatch._FlagAsMethod).

    Pattern SolidworksMCP/Millwright : la liaison tardive forcee evite les
    wrappers makepy qui rejettent les VARIANT byref ; le flagging dit a
    pywin32 quels membres sont des methodes. No-op hors liaison tardive.
    """
    flag = getattr(obj, "_FlagAsMethod", None)
    if not callable(flag):
        return 0
    n = 0
    for nom in noms:
        try:
            flag(nom)
            n += 1
        except Exception:
            pass
    return n


def _late(obj):
    """Enveloppe un objet COM brut en liaison tardive (dynamic.Dispatch).

    Meme role que _as_com chez SolidworksMCP : les objets rendus dans les
    tableaux COM (GetDocuments...) arrivent en PyIDispatch brut, sans
    methodes lisibles ; l'enveloppe dynamique les rend utilisables sans
    passer par les classes generees makepy.
    """
    if obj is None:
        return None
    try:
        import win32com.client

        return win32com.client.dynamic.Dispatch(getattr(obj, "_oleobj_", obj))
    except Exception:
        return obj


def _byref_int(valeur=0):
    """VARIANT(VT_BYREF|VT_I4) pour les parametres [out] COM (OpenDoc6...).

    Pattern Millwright/SolidworksMCP : sous liaison tardive, un entier
    simple est refuse (DISP_E_TYPEMISMATCH) pour les sorties byref.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, int(valeur))
    except Exception:
        return int(valeur)


def _etape(sw, label):
    """Journal d'etape + controle de vie SolidWorks ; True s'il repond.

    Si SolidWorks meurt pendant une phase, la derniere ligne affichee
    designe cette phase au lieu d'un vague RPC a l'appel suivant.
    """
    rev, err = _com_get(sw, "RevisionNumber") if sw is not None else (None, "pas de session")
    if rev:
        print(f"Étape {label} — SolidWorks répond (rév. {rev}).", flush=True)
        return True
    print(f"Étape {label} — SolidWorks ne répond plus ({err}) : arrêt propre, "
          "aucun nouvel appel ne sera tenté.", flush=True)
    return False


def _pause(secondes=0.25):
    """Pause apres une operation COM (pattern settle de SolidworksMCP).

    SolidWorks termine une partie du travail dans sa boucle idle (UI,
    CommandManager) ; enchaîner les appels COM sans pause re-entre dans
    ce travail en cours — cause documentee de morts du processus.
    """
    try:
        if float(secondes) > 0:
            time.sleep(float(secondes))
    except Exception:
        pass


def _connecter_solidworks():
    try:
        import win32com.client  # import paresseux : module importable sans pywin32
    except Exception as exc:
        return None, f"pywin32 indisponible ({type(exc).__name__})."
    try:
        import pythoncom

        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        except Exception:
            pass
    except Exception:
        pass
    try:
        raw = win32com.client.GetActiveObject("SldWorks.Application")
    except Exception as exc:
        return None, (f"SolidWorks injoignable ({type(exc).__name__} : {exc}). "
                      "Ouvre SolidWorks avec ton plan, puis reessaie.")
    # Liaison tardive forcee (SolidworksMCP/Millwright) : GetActiveObject
    # peut rendre un wrapper genere makepy (cache gen_py) qui rejette les
    # VARIANT byref d'OpenDoc6 ; dynamic.Dispatch ramene tout en tardif.
    sw = _late(raw)
    _flag_members(sw, "GetDocuments", "ActiveDoc", "RevisionNumber",
                  "OpenDoc6", "CloseDoc", "GetOpenDocumentByName")
    # Attendre que le serveur reponde (pattern wait_for_server_ready).
    for _tentative in range(10):
        rev, _err = _com_get(sw, "RevisionNumber")
        if rev:
            break
        _pause(0.5)
    return sw, None


_SLDWORKS_TLB = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_MODULE_SW = None
_MODULE_SW_TENTE = False
_TYPED_SW = None
_TYPED_SW_TENTE = False


def _module_sw():
    """Module d'interfaces SolidWorks genere par makepy (comme le probe)."""
    global _MODULE_SW, _MODULE_SW_TENTE
    if _MODULE_SW_TENTE:
        return _MODULE_SW
    _MODULE_SW_TENTE = True
    try:
        from win32com.client import gencache

        _MODULE_SW = gencache.EnsureModule(*_SLDWORKS_TLB)
    except Exception:
        _MODULE_SW = None
    return _MODULE_SW


def _as_idispatch(obj):
    """IDispatch d'un objet COM (meme logique que le probe)."""
    ole = getattr(obj, "_oleobj_", obj)
    if hasattr(ole, "InvokeTypes"):
        return ole
    query = getattr(ole, "QueryInterface", None)
    if not callable(query):
        return obj
    try:
        import pythoncom

        return query(pythoncom.IID_IDispatch)
    except Exception:
        return obj


def _fabrique_typed():
    """Fabrique typed(obj, interface) du probe, ou None si indisponible.

    Sans elle, extract_model_geometry_evidence travaille en dispatch
    dynamique sur le document reference par les vues — qui refuse
    « Membre introuvable » sur les faces (terrain §37 : 0 face lue).
    """
    global _TYPED_SW, _TYPED_SW_TENTE
    if _TYPED_SW_TENTE:
        return _TYPED_SW
    _TYPED_SW_TENTE = True
    module = _module_sw()
    if module is None:
        _TYPED_SW = None
        return None

    def typed(obj, interface):
        if obj is None:
            return None
        cls = getattr(module, interface, None)
        if cls is None:
            raise AttributeError(f"interface {interface} absente du module genere")
        return cls(_as_idispatch(obj))

    _TYPED_SW = typed
    return typed


def _cast(obj, interface):
    """Cast COM via les classes generees makepy (comme le probe) ; repli = objet tel quel."""
    if obj is None:
        return None
    typed = _fabrique_typed()
    if typed is None:
        return obj
    try:
        return typed(obj, interface)
    except Exception:
        return obj


def _norm_chemin(p: str) -> str:
    return str(p).replace("\\", "/").lower()


def _titre_sans_feuille(titre: str) -> str:
    """'pièce test 3 - Feuille1' -> 'pièce test 3' (comparaison au stem du fichier)."""
    t = str(titre).strip()
    if " - " in t:
        t = t.rsplit(" - ", 1)[0]
    return t.lower()


def _basename_windows(p: str) -> str:
    """Nom de fichier d'un chemin Windows, indépendamment de l'OS courant."""
    s = str(p).replace("/", "\\")
    return s.rsplit("\\", 1)[-1] if "\\" in s else s


def _stem_suffix_windows(p_or_name: str) -> tuple[str, str]:
    base = _basename_windows(p_or_name)
    if "." in base:
        racine, suffixe = base.rsplit(".", 1)
        return racine, "." + suffixe
    return base, ""


def _correspondance(titre_doc: str, chemin_doc: str, chemin_cible: Path) -> bool:
    """Le document ouvert correspond-il au plan cible ? (chemin, nom, titre)

    Tolérant aux chemins courts 8.3 (FLAVIE~1...) : le nom de fichier seul
    suffit en repli ; le titre est comparé sans suffixe « - Feuille… » ni
    extension, en égalité stricte (évite 'pièce test 3' vs 'pièce test 30').
    """
    nom_cible = chemin_cible.name.lower()
    stem_cible = chemin_cible.stem.lower()
    if chemin_doc:
        if _norm_chemin(chemin_doc) == _norm_chemin(str(chemin_cible)):
            return True
        if _basename_windows(chemin_doc).lower() == nom_cible:
            return True
    if titre_doc and _titre_sans_feuille(titre_doc) == stem_cible:
        return True
    return False


def _documents_ouverts(sw):
    """[(doc, titre, chemin), ...] des documents ouverts (diagnostic inclus)."""
    docs, _err = _com_get(sw, "GetDocuments")
    candidats = list(docs) if docs else []
    if not candidats:
        doc, _ = _com_get(sw, "ActiveDoc")
        if doc is not None:
            candidats = [doc]
    out = []
    for d in candidats:
        d = _late(d)
        _flag_members(d, "GetTitle", "GetPathName", "GetType")
        titre, _ = _com_get(d, "GetTitle")
        chemin, _ = _com_get(d, "GetPathName")
        out.append((d, str(titre or ""), str(chemin or "")))
    return out


def _premier_modele_reference(doc_plan):
    """Premier document modèle référencé par les vues du plan (lecture seule).

    Même navigation que le probe : cast IDrawingDoc, puis
    GetFirstView -> ReferencedDocument (cast IView) -> GetNextView.
    """
    drawing = _cast(doc_plan, "IDrawingDoc")
    v_iter, _ = _com_get(drawing, "GetFirstView")
    garde = 0
    while v_iter is not None and garde < 100:
        garde += 1
        vue = _cast(v_iter, "IView")
        rd, _ = _com_get(vue, "ReferencedDocument")
        if rd is not None:
            titre, _ = _com_get(rd, "GetTitle")
            return rd, str(titre or "")
        v_iter, _ = _com_get(vue, "GetNextView")
    return None, ""


def _modele_ouvert_meme_nom(ouverts, chemin_plan: Path):
    """Repli : document modèle (.SLDPRT/.SLDASM) ouvert de même nom que le plan."""
    stem = chemin_plan.stem.lower()
    for doc, _titre, chemin in ouverts:
        if not chemin:
            continue
        racine, suffixe = _stem_suffix_windows(chemin)
        if racine.lower() == stem and suffixe.lower() in (".sldprt", ".sldasm"):
            titre, _ = _com_get(doc, "GetTitle")
            return doc, str(titre or _basename_windows(chemin))
    return None, ""


def _ouvre_plan(sw, chemin_plan: Path):
    """Ouvre le plan ferme en Silent|ReadOnly (pattern exact du probe).

    Retourne (doc, titre, detail_erreur). Le probe fait de meme depuis
    toujours sans incident : Alice possede le cycle de vie (ouverture,
    lecture, fermeture) au lieu d'exiger que l'utilisateur ouvre le plan.
    """
    _flag_members(sw, "OpenDoc6", "GetOpenDocumentByName")

    def _ouvre(byref):
        if byref:
            return sw.OpenDoc6(str(chemin_plan), 3, 1 | 2, "",
                               _byref_int(), _byref_int())
        return sw.OpenDoc6(str(chemin_plan), 3, 1 | 2, "", 0, 0)

    tentatives = []
    res_open = None
    for forme, byref in (("byref", True), ("simple", False)):
        try:
            res_open = _ouvre(byref)
        except Exception as exc:
            tentatives.append(f"{forme} : {type(exc).__name__} : {exc}")
            res_open = None
            if "-2147023174" in str(exc) or "-2147023170" in str(exc):
                break
            continue
        if res_open is not None:
            break
        tentatives.append(f"{forme} : retour None")
    doc = res_open[0] if isinstance(res_open, (tuple, list)) else res_open
    if doc is None:
        _pause(1.0)
        try:
            trouve = sw.GetOpenDocumentByName(str(chemin_plan))
        except Exception:
            trouve = None
        if trouve is None:
            return None, "", " ; ".join(tentatives) or "document nul retourne"
        doc = trouve
    doc = _late(doc)
    _flag_members(doc, "GetTitle", "GetPathName", "GetType")
    _pause(1.0)
    p, _ = _com_get(doc, "GetPathName")
    if p and _norm_chemin(str(p)) != _norm_chemin(str(chemin_plan)):
        return None, "", f"chemin relu different : {p}"
    titre, _ = _com_get(doc, "GetTitle")
    return doc, str(titre or ""), ""


# ----------------------------------------------------------------------
# Point d'entrée
# ----------------------------------------------------------------------

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print("Usage : cotation_extraction.py <plan.sldrw> <sortie.json>")
        return 2
    chemin_plan = Path(argv[0])
    sortie = Path(argv[1])

    sw, err = _connecter_solidworks()
    if sw is None:
        print(err)
        return 1
    ouverts = _documents_ouverts(sw)
    doc = None
    for cand_doc, cand_titre, cand_chemin in ouverts:
        if _correspondance(cand_titre, cand_chemin, chemin_plan):
            doc = cand_doc
            break
    plan_ouvert_par_alice = False
    titre_plan_alice = ""
    if doc is None:
        # Alice ouvre elle-meme le plan (cycle de vie du probe) : plus
        # besoin de l'ouvrir a la main. Referme en fin d'extraction.
        print(f"Plan pas encore ouvert : Alice l'ouvre elle-même ({chemin_plan.name})...", flush=True)
        doc, titre_plan_alice, err_open = _ouvre_plan(sw, chemin_plan)
        if doc is None:
            print(f"Ouverture du plan par Alice impossible ({err_open}).")
            print("Documents ouverts : " + (", ".join(t or c for _d, t, c in ouverts) or "(aucun)"))
            print("Dernier recours : ouvre-le manuellement dans SolidWorks, "
                  "puis reclique sur « Coter le plan ».")
            return 1
        plan_ouvert_par_alice = True
    try:
        if not _etape(sw, "1/5 plan ouvert trouvé"):
            return 1
        # Chemin du modele reference (lectures legeres sur le plan ouvert
        # uniquement : titre/chemin). La geometrie sera lue sur le document
        # modele REUTILISE tel quel s'il est deja ouvert (pattern
        # solidworks-automation-toolkit.opened : GetOpenDocumentByName
        # d'abord, jamais de second OpenDoc6 sur un document vivant), sinon
        # sur une copie silencieuse ouverte par Alice puis refermee.
        ref_doc, ref_nom = _premier_modele_reference(doc)
        chemin_modele = ""
        doc_modele_reutilise = None
        if ref_doc is not None:
            chemin_modele, _ = _com_get(ref_doc, "GetPathName")
            chemin_modele = str(chemin_modele or "")
        if not chemin_modele:
            doc_fallback, ref_nom_fallback = _modele_ouvert_meme_nom(ouverts, chemin_plan)
            if doc_fallback is not None:
                ref_nom = ref_nom_fallback
                for cand_doc, _t_cand, cand_chemin in ouverts:
                    if cand_doc is doc_fallback:
                        chemin_modele = cand_chemin
                        doc_modele_reutilise = cand_doc
                        break
                print(f"(Modèle référencé retrouvé parmi les documents ouverts : {ref_nom})", flush=True)
        else:
            for cand_doc, _t_cand, cand_chemin in ouverts:
                if cand_chemin and _norm_chemin(cand_chemin) == _norm_chemin(chemin_modele):
                    doc_modele_reutilise = cand_doc
                    break
        print(f"Étape 2/5 chemin du modèle : {chemin_modele or '(introuvable)'}", flush=True)
        if not _etape(sw, "2/5 traversée des vues terminée"):
            return 1
        if not chemin_modele:
            print("Aucun modèle référencé trouvé dans les vues du plan, et aucun document "
                  "modèle ouvert de même nom (.SLDPRT/.SLDASM) : impossible de coter.")
            print("Documents ouverts : " + (", ".join(t or c for _d, t, c in ouverts) or "(aucun)"))
            return 1

        typed = _fabrique_typed()
        type_doc = 2 if chemin_modele.lower().endswith(".sldasm") else 1
        titres_avant = {t for _d, t, _c in ouverts}
        # Reutilisation d'abord (solidworks-automation-toolkit.opened) : si le
        # modele est deja ouvert, on prend CET objet — aucun OpenDoc6, aucune
        # fermeture. C'est l'OpenDoc6 sur document deja ouvert qui a tue
        # SolidWorks aux essais §39/§40 (les deux formes RPC au journal).
        copie = doc_modele_reutilise
        origine = "document déjà ouvert réutilisé"
        if copie is None:
            _flag_members(sw, "GetOpenDocumentByName")
            trouve, _err_trouve = None, None
            try:
                trouve = sw.GetOpenDocumentByName(chemin_modele)
            except Exception as exc:
                _err_trouve = exc
            if trouve is not None:
                copie = trouve
                origine = "document déjà ouvert retrouvé par GetOpenDocumentByName"
        ouvre_propre = False
        if copie is None:
            # Modele ferme : ouverture copiee de SolidworksMCP.open_model —
            # liaison tardive, Silent seul (1), sorties byref, repli simple ;
            # arret immediat si le serveur est mort (pas de second marteau).
            def _ouvre(byref):
                if byref:
                    return sw.OpenDoc6(chemin_modele, type_doc, 1, "",
                                       _byref_int(), _byref_int())
                return sw.OpenDoc6(chemin_modele, type_doc, 1, "", 0, 0)

            tentatives = []
            res_open = None
            for forme, byref in (("byref", True), ("simple", False)):
                try:
                    res_open = _ouvre(byref)
                except Exception as exc:
                    tentatives.append(f"{forme} : {type(exc).__name__} : {exc}")
                    res_open = None
                    if "-2147023174" in str(exc) or "-2147023170" in str(exc):
                        break  # serveur mort : inutile de retenter
                    continue
                if res_open is not None:
                    break
                tentatives.append(f"{forme} : retour None")
            copie = res_open[0] if isinstance(res_open, (tuple, list)) else res_open
            if copie is None:
                _pause(1.0)
                actif, _err_actif = _com_get(sw, "ActiveDoc")
                chemin_actif, _ = _com_get(actif, "GetPathName") if actif is not None else (None, None)
                if chemin_actif and _norm_chemin(str(chemin_actif)) == _norm_chemin(chemin_modele):
                    copie = actif
                    origine = "document actif de même chemin après OpenDoc6"
                else:
                    detail = " ; ".join(tentatives) or "document nul retourne"
                    print(f"Ouverture silencieuse du modèle impossible ({detail}).", flush=True)
                    return 1
            origine = "copie silencieuse ouverte par Alice"
        copie = _late(copie)
        _flag_members(copie, "GetTitle", "GetPathName", "GetType")
        _pause(1.0)  # settle document (SolidworksMCP : 1 s apres open/close)
        titre_copie, _ = _com_get(copie, "GetTitle")
        ouvre_propre = origine.startswith("copie silencieuse") and str(titre_copie or "") not in titres_avant
        print(f"Étape 3/5 modèle prêt ({origine}) : {titre_copie or ref_nom or '?'}", flush=True)
        if not _etape(sw, "3/5 modèle prêt"):
            return 1
        mg = None
        erreur = None
        try:
            copie_cast = copie
            if typed is not None:
                try:
                    copie_cast = typed(copie, "IModelDoc2")
                except Exception:
                    copie_cast = copie
            _pause(0.25)
            mg = extract_model_geometry_evidence(copie_cast, ref_nom, typed=typed)
        except Exception as exc:
            erreur = exc
        finally:
            _pause(0.25)
            if ouvre_propre and titre_copie:
                try:
                    sw.CloseDoc(str(titre_copie))
                    _pause(1.0)
                except Exception:
                    pass
        if erreur is not None:
            print(f"Lecture de la géométrie du modèle échouée ({type(erreur).__name__} : {erreur}).", flush=True)
            return 1
        print(f"Étape 4/5 lecture géométrie terminée : "
              f"{mg.get('cylindrical_face_count', 0)} cylindrique(s), "
              f"{mg.get('planar_face_count', 0)} planaire(s).", flush=True)
        if not _etape(sw, "4/5 lecture géométrie terminée"):
            return 1
        if (mg.get("bounding_box") or {}).get("status") != "returned":
            print("Lecture du modèle incomplète (boîte englobante non lue) : "
                  "extraction abandonnée — aucun plan dégradé ne sera construit.")
            return 1

    finally:
        if plan_ouvert_par_alice and titre_plan_alice:
            try:
                print(f"Étape 5/5 fermeture du plan ouvert par Alice : {titre_plan_alice}", flush=True)
                sw.CloseDoc(titre_plan_alice)
                _pause(1.0)
            except Exception:
                pass

    data = {
        "drawing_file_name": chemin_plan.name,
        "model_file_name": ref_nom,
        "extraction_cotation": True,
        "source": ("Plan ouvert lu en lecture légère ; modèle réutilisé tel quel "
                   "s'il était déjà ouvert, sinon copie silencieuse ouverte par "
                   "Alice puis refermée (rien n'a été enregistré)."),
        "model_geometry_evidence": mg,
    }
    try:
        sortie.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        print(f"Écriture du JSON de cotation impossible ({exc}).")
        return 1

    bb = (mg.get("bounding_box") or {}).get("size_xyz_mm")
    print(f"Modèle lu : {ref_nom or '?'}")
    print(f"Boîte englobante (mm) : {bb}")
    print(f"{mg.get('cylindrical_face_count', 0)} face(s) cylindrique(s), "
          f"{mg.get('conical_face_count', 0)} conique(s), "
          f"{mg.get('toroidal_face_count', 0)} torique(s), "
          f"{mg.get('model_cosmetic_thread_count', 0)} filetage(s) cosmétique(s).")
    print(f"JSON de cotation écrit : {sortie}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
