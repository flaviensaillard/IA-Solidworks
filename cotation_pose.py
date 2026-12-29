"""Alice — pose des cotes du plan de cotation dans SolidWorks (phase 2).

Se connecte a l'instance SolidWorks DEJA OUVERTE (GetActiveObject en
liaison tardive forcee, pattern SolidworksMCP/Millwright), retrouve et
active le plan (ActivateDoc3 byref verifie par chemin), puis pose chaque
cote du plan produit par ``cotation_plan.py`` dans la vue adaptee :
activation de la vue, pick EDGE puis VERTEX aux points feuille projetes,
creation par methode specialisee (AddDiameterDimension2,
AddHorizontalDimension2...) avec valeur relue, rebuild unique en fin,
puis enregistrement du plan cote sur lui-meme
(demande explicite de l'utilisateur : pas de copie ``_coté``,
l'original est ecrase ; Ctrl+Z dans SolidWorks reste possible).

Chaque cote est posee independamment : un echec est journalise, jamais
fatal. L'utilisateur relit ensuite dans SolidWorks (pose directe).

Interface CLI (lancee par l'UI en sous-processus) :
    python cotation_pose.py <extraction.json> <plan_cotation.json> <plan.sldrw>
Sortie : journal texte sur stdout. Code retour 0 = session terminee
(avec eventuellement des cotes ratees), 1 = SolidWorks/plan introuvable.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from pathlib import Path

# §119 affichait « pose §122 » en titre, codé en dur : figé dès le
# §123, l'utilisateur ne savait jamais quelle construction tournait
# réellement (runs §127 testés en croyant le §128). §130 : la version
# est RÉSOLUE, jamais recopiée à la main —
# - exe gelé : « alice_version.txt » embarqué par alice.spec au build
#   (HEAD git du build, « §129 » -> « V129 ») : c'est le code RÉEL de
#   l'exe, même si le dépôt a été pull ensuite ;
# - source : sujet du HEAD git du dépôt ;
# - repli : constante ci-dessous (à resynchroniser si les deux voies
#   ci-dessus sont indisponibles).
def _version_depuis_sujet(sujet):
    """« §129 : ... » -> « V129 » ; None si aucun numéro de section."""
    _m = re.search(r"§\s*(\d+)", sujet or "")
    return f"V{int(_m.group(1))}" if _m else None


def _resout_version_alice():
    _mp = getattr(sys, "_MEIPASS", None)  # exe PyInstaller uniquement
    if _mp:
        try:
            _v = Path(_mp, "alice_version.txt").read_text(encoding="utf-8").strip()
            if _v:
                return _v
        except Exception:
            pass
    try:
        import subprocess
        _rac = str(Path(__file__).resolve().parent)
        _r = subprocess.run(
            ["git", "-C", _rac, "log", "-1", "--format=%s"],
            capture_output=True, text=True, timeout=5)
        _v = _version_depuis_sujet(_r.stdout or "")
        if _v:
            return _v
    except Exception:
        pass
    return "V130"  # repli (§130)


_ALICE_POSE_VERSION = _resout_version_alice()


# ----------------------------------------------------------------------
# Fonctions pures (testables hors SolidWorks)
# ----------------------------------------------------------------------

def _unitaire(v):
    try:
        n = math.sqrt(float(v[0]) ** 2 + float(v[1]) ** 2 + float(v[2]) ** 2)
    except Exception:
        return None
    if n <= 0:
        return None
    return (float(v[0]) / n, float(v[1]) / n, float(v[2]) / n)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def projette_xy(array_data, p_mm, transpose=False):
    """Point modele (mm) -> coordonnees vue (metres, xy).

    Meme convention que le probe : ArrayData = rotation 3x3 row-major,
    translation, echelle ; p_vue = scale * R @ p + T (p en metres).
    """
    if array_data is None or len(array_data) < 13:
        return None
    try:
        R = [float(x) for x in array_data[:9]]
        if transpose:  # §69 : lecture colonne-major (calibrage contour)
            R = [R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8]]
        T = [float(x) for x in array_data[9:12]]
        s = float(array_data[12])
        p = (float(p_mm[0]) / 1000.0, float(p_mm[1]) / 1000.0, float(p_mm[2]) / 1000.0)
    except Exception:
        return None
    return (
        s * (R[0] * p[0] + R[1] * p[1] + R[2] * p[2]) + T[0],
        s * (R[3] * p[0] + R[4] * p[1] + R[5] * p[2]) + T[1],
    )


def direction_vue(array_data):
    """3e ligne de R = direction de vue en coordonnees modele (unitaire)."""
    if array_data is None or len(array_data) < 13:
        return None
    return _unitaire((array_data[6], array_data[7], array_data[8]))


def _projette_mode(vue, p_mm, mode):
    """Projection modele -> feuille (metres) selon un mode candidat (§69).

    Modes : "actuel" (comportement historique : GetViewXform directe
    ou origine GetXform + echelle), "transpose" (rotation lue en
    colonne-major), "sans_T*" (translation de la matrice ignoree,
    origine GetXform seule) et "origine_direct*" (origine ajoutee a
    la projection directe). Le suffixe "_transpose" combine les deux.
    Le mode retenu par vue est choisi par calibre_vues (contour).
    """
    mtv = vue.get("mtv")
    if mtv is None or len(mtv) < 13:
        return None
    mode = str(mode or "actuel")
    base = projette_xy(mtv, p_mm, transpose=("transpose" in mode))
    if base is None:
        return None
    vx = vue.get("vue_xform")
    origine = None
    ech = None
    if vx is not None and len(vx) >= 3:
        try:
            origine = (float(vx[0]), float(vx[1]))
            ech = float(vx[2])
        except Exception:
            origine = None
    directe = bool(vue.get("mtv_directe"))
    if mode in ("actuel", "transpose"):
        if directe:
            return base
        if origine is None or ech is None:
            return None
        return (origine[0] + base[0] * ech, origine[1] + base[1] * ech)
    if origine is None:
        return None
    k = 1.0 if directe else ech
    if k is None:
        return None
    if mode.startswith("sans_T"):
        try:
            tx, ty = float(mtv[9]), float(mtv[10])
        except Exception:
            tx, ty = 0.0, 0.0
        return (origine[0] + (base[0] - tx) * k,
                origine[1] + (base[1] - ty) * k)
    if mode.startswith("origine_direct"):
        return (origine[0] + base[0] * k, origine[1] + base[1] * k)
    return base


def vers_feuille(vue, p_mm):
    """Point modele (mm) -> coordonnees feuille (metres) pour SelectByID2.

    Mode historique (§35) : matrice GetViewXform directe sur la feuille
    (translation = centre de la vue, echelle incluse) ; repli
    ModelToViewTransform + origine/echelle GetXform. §69 : le mode de
    projection de chaque vue est CALIBRE sur son contour reel
    (IView.GetOutline) par calibre_vues — terrain test2 §68 : les
    points projetes tombaient hors feuille (y=333 mm sur une A3) et
    toutes les selections etaient a zero entite.
    """
    return _projette_mode(vue, p_mm, vue.get("mode_projection") or "actuel")


def _hors_contour(vue, pts_m):
    """True si un point projete sort du contour (GetOutline) de la vue.

    §69 : porte rapide — une variante dont les points sont hors du
    rectangle de la vue ne peut selectionner aucune arete ; on saute
    les appels COM (pauses + tentatives) au lieu de grinder. Marge :
    2 mm mini, 2 % de la plus grande dimension du contour.
    """
    outline = vue.get("outline_mm") if isinstance(vue, dict) else None
    if not outline or len(outline) < 4:
        return False
    try:
        x1, x2 = sorted((float(outline[0]), float(outline[2])))
        y1, y2 = sorted((float(outline[1]), float(outline[3])))
    except Exception:
        return False
    if x2 <= x1 or y2 <= y1:
        return False
    marg = max(2.0, 0.02 * max(x2 - x1, y2 - y1))
    for x, y in pts_m:
        xmm, ymm = float(x) * 1000.0, float(y) * 1000.0
        if xmm < x1 - marg or xmm > x2 + marg or ymm < y1 - marg or ymm > y2 + marg:
            return True
    return False


_MODES_PROJECTION69 = ("actuel", "transpose", "sans_T", "sans_T_transpose",
                       "origine_direct", "origine_direct_transpose")


def calibre_vues(vues, bbox_min, bbox_max):
    """Choisit le mode de projection de chaque vue sur son contour (§69).

    Pour chaque vue avec contour (GetOutline), on projette les 8 coins
    de la boite modele selon chaque mode candidat ; le mode retenu
    minimise l'ecart du centre projete avec le centre du contour
    (+ demi-ecart de taille). "actuel" gagne a egalite (historique
    valide sur test3). Si le mode transpose gagne, la direction de
    vue est relue en colonne 3 de la matrice stockee.
    Retourne les lignes de journal (une par vue calibree).
    """
    lignes = []
    try:
        coins = [(x, y, z)
                 for x in (float(bbox_min[0]), float(bbox_max[0]))
                 for y in (float(bbox_min[1]), float(bbox_max[1]))
                 for z in (float(bbox_min[2]), float(bbox_max[2]))]
    except Exception:
        return lignes
    for vue in vues:
        outline = vue.get("outline_mm")
        if not outline or len(outline) < 4:
            continue
        try:
            x1, x2 = sorted((float(outline[0]), float(outline[2])))
            y1, y2 = sorted((float(outline[1]), float(outline[3])))
        except Exception:
            continue
        if x2 <= x1 or y2 <= y1:
            continue
        cx_o, cy_o = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        w_o, h_o = x2 - x1, y2 - y1
        meilleur = None
        _actuel142 = None  # §142 : score du mode documenté (GetViewXform directe)
        for mode in _MODES_PROJECTION69:
            pts = [_projette_mode(vue, c, mode) for c in coins]
            if any(pt is None for pt in pts):
                continue
            xs = [pt[0] * 1000.0 for pt in pts]
            ys = [pt[1] * 1000.0 for pt in pts]
            cx = (min(xs) + max(xs)) / 2.0
            cy = (min(ys) + max(ys)) / 2.0
            ecart_c = ((cx - cx_o) ** 2 + (cy - cy_o) ** 2) ** 0.5
            ecart_t = abs((max(xs) - min(xs)) - w_o) + abs((max(ys) - min(ys)) - h_o)
            score = ecart_c + 0.5 * ecart_t
            if meilleur is None or score < meilleur[0]:
                meilleur = (score, mode, ecart_c)
            if mode == "actuel":
                _actuel142 = (score, ecart_c)
        if meilleur is None:
            continue
        if (_actuel142 is not None and meilleur[1] != "actuel"
                and _actuel142[1] <= meilleur[2] + 0.5):  # §142 : à centre égal (pièce symétrique, terrain V141 : 0,0 des deux modes), le mode documenté prime sur le transpose gagnant au seul critère de taille d'une boîte vide
            meilleur = (_actuel142[0], "actuel", _actuel142[1])
        vue["mode_projection"] = meilleur[1]
        vue["calib_ecart_mm"] = round(meilleur[2], 1)
        if "transpose" in meilleur[1]:
            mtv = vue.get("mtv") or []
            if len(mtv) >= 9:
                d3 = _unitaire((float(mtv[2]), float(mtv[5]), float(mtv[8])))
                if d3 is not None:
                    vue["dir"] = d3
        lignes.append(
            f"Calibrage « {vue.get('nom')} » : contour=({x1:.1f},{y1:.1f})-"
            f"({x2:.1f},{y2:.1f}) mm ; projection={meilleur[1]} ; "
            f"écart centre={meilleur[2]:.1f} mm")
    return lignes


def choisit_vue(vues, dir_modele, mode):
    """Choisit la vue adaptee a une direction modele.

    mode 'face'   : la direction est alignée avec la direction de vue
                    (|dot| ~ 1, cercle en vraie grandeur) ;
    mode 'profil' : la direction est dans le plan de vue (|dot| ~ 0).
    Retourne la vue retenue ou None (aucune vue orthogonale adaptée).
    """
    u = _unitaire(dir_modele) if dir_modele is not None else None
    if u is None:
        return None
    meilleure, meilleur_score = None, -1.0
    candidates = []
    for v in vues:
        if v.get("dir") is None:
            continue
        d = abs(_dot(u, v["dir"]))
        score = d if mode == "face" else 1.0 - d
        if score > meilleur_score:
            meilleure, meilleur_score = v, score
        if score >= 0.99:
            candidates.append(v)
    if meilleure is None or meilleur_score < 0.99:
        return None
    if mode == "face" and candidates:
        # Les coupes (A-A...) ont la meme normale qu'une vraie vue de
        # face mais les trous y sont vus en long : les limiter aux
        # diametres y a mis des fleches dans le vide (terrain §45).
        # On prefere une vraie vue de face (cercle en vraie grandeur).
        def _est_coupe(v):
            nom = str(v.get("nom") or "").lower()
            return "coupe" in nom or "section" in nom
        for v in candidates:
            if not _est_coupe(v):
                return v
    return meilleure


def vecteur_perpendiculaire(axe):
    """Un vecteur unitaire perpendiculaire a axe (pour pointer un cercle)."""
    a = _unitaire(axe)
    if a is None:
        return None
    base = min(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
               key=lambda e: abs(_dot(a, e)))
    v = (a[1] * base[2] - a[2] * base[1],
         a[2] * base[0] - a[0] * base[2],
         a[0] * base[1] - a[1] * base[0])
    return _unitaire(v)


# ----------------------------------------------------------------------
# Appels COM defensifs
# ----------------------------------------------------------------------

def _com_get(obj, nom):
    try:
        v = getattr(obj, nom)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    # Meme piege que cote extraction (Millwright sw_get) : en liaison
    # tardive, un accesseur sans argument peut revenir deja invoque
    # comme objet COM — jamais le rappeler.
    if hasattr(v, "_oleobj_"):
        return v, None
    try:
        return (v() if callable(v) else v), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


class _ComMort(Exception):
    """SolidWorks ne repond plus (Extension illisible / RPC) : arret propre.

    Terrain §55 : apres 8 cotes posees, _com_get(model, "Extension")
    echoue ("<unknown>.Extension") puis l'enregistrement part en
    RPC unavailable — le serveur COM du document est mort/fige.
    On cesse alors toute pose (au lieu de marteler tous les points)
    et on journalise : les cotes deja posees sont conservees par la
    sauvegarde intermediaire apres chaque pose reussie.
    """


def _est_com_mort(exc) -> bool:
    t = str(exc or "")
    return ("-2147023174" in t or "-2147023170" in t or "RPC" in t)


def _est_com_serveur(exc) -> bool:
    """Rejet serveur COM transitoire (DISP_E_EXCEPTION, terrain test4
    §81 : « Le serveur a généré une exception » sur SelectByID2 dès les
    chanfreins, puis presque chaque sélection). Distinct d'un COM mort :
    un retry après pause/clear passe souvent ; deux rejets d'affilée =
    session wedgée -> arrêt propre (_ComMort)."""
    t = str(exc or "")
    return ("-2147417851" in t or "serveur a généré une exception" in t
            or "-2147418111" in t or "call rejected" in t.lower())


def _flag_members(obj, *noms):
    """Marque des methodes sur un dispatch tardif (SolidworksMCP/Millwright)."""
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

    Pattern _as_com de SolidworksMCP : les objets des tableaux COM
    (GetDocuments, GetViews...) arrivent en PyIDispatch brut illisible ;
    l'enveloppe dynamique force la liaison tardive, seule acceptee par
    les VARIANT byref (OpenDoc6, ActivateDoc3).
    """
    if obj is None:
        return None
    try:
        import win32com.client

        return win32com.client.dynamic.Dispatch(getattr(obj, "_oleobj_", obj))
    except Exception:
        return obj


def _byref_int(valeur=0):
    """VARIANT(VT_BYREF|VT_I4) pour les parametres [out] COM."""
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, int(valeur))
    except Exception:
        return int(valeur)


def _pause(secondes=0.25):
    """Settle apres une operation COM (SolidworksMCP : 0,25 s, 1 s si document)."""
    try:
        if float(secondes) > 0:
            time.sleep(float(secondes))
    except Exception:
        pass


_BUDGET_COTE_S = 20.0
_NB_DLG87 = [0]  # §87 : dialogues d'appel de perçage par cote (terrain test4 : 6 dialogues brûlaient le budget en attente opérateur)  # §84 : budget temps par cote posee (anti-broyage terrain : 35 min / 2 plans)
_DERNIERE_DIM_CREE = [None]  # §112 : derniere cote creee par _pose_dimension (suppression du Ø de perçage nu)


def _items(x):
    """Normalise un SAFEARRAY/tuple COM sans eclater les scalaires.

    Meme forme que _items du probe.
    """
    if x is None:
        return []
    if isinstance(x, (tuple, list)):
        return list(x)
    if isinstance(x, (str, bytes, bytearray)):
        return [x]
    try:
        return list(x)
    except Exception:
        return [x]


def _valeurs(x):
    """Liste de float depuis un tableau COM ou un objet transform.

    Accepte un tuple/list de nombres (retour pywin32 d'un SAFEARRAY)
    ou un objet expose via ArrayData (IMathTransform).
    """
    if isinstance(x, (tuple, list)):
        vals = x
    else:
        vals, _err = _com_get(x, "ArrayData")
    if vals is None:
        return None
    try:
        return [float(i) for i in vals]
    except Exception:
        return None


def _array_data(transform):
    vals = _valeurs(transform)
    return vals if vals is not None and len(vals) >= 13 else None


def _connecter():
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
                      "Ouvre SolidWorks et le plan, puis reessaie.")
    # Liaison tardive forcee : indispensable pour ActivateDoc3 byref
    # (SolidworksMCP/Millwright) ; un wrapper makepy parasite rejette
    # les VARIANT et rend GetActiveObject imprévisible selon le cache.
    sw = _late(raw)
    _flag_members(sw, "GetDocuments", "ActiveDoc", "RevisionNumber",
                  "ActivateDoc3", "SetUserPreferenceToggle")
    for _tentative in range(10):
        rev, _err = _com_get(sw, "RevisionNumber")
        if rev:
            break
        _pause(0.5)
    return sw, None


def _norm_chemin(p: str) -> str:
    return str(p).replace("\\", "/").lower()


def _basename_windows(p: str) -> str:
    """Nom de fichier d'un chemin Windows, independamment de l'OS courant."""
    s = str(p).replace("/", "\\")
    return s.rsplit("\\", 1)[-1] if "\\" in s else s


def _titre_sans_feuille(titre: str) -> str:
    """'piece test 3 - Feuille1' -> 'piece test 3' (compare au stem du fichier)."""
    t = str(titre).strip()
    if " - " in t:
        t = t.rsplit(" - ", 1)[0]
    return t.lower()


def _correspondance_plan(titre_doc, chemin_doc, chemin_cible: Path) -> bool:
    """Le document ouvert est-il le plan cible ? Memes tolerances que
    cotation_extraction : nom de fichier seul (pardon aux chemins courts
    8.3), titre compare sans suffixe feuille ni extension, en egalite
    stricte (pas de confusion 'piece test 3' / 'piece test 30')."""
    if chemin_doc:
        if _basename_windows(chemin_doc).lower() == chemin_cible.name.lower():
            return True
    if titre_doc and _titre_sans_feuille(titre_doc) == chemin_cible.stem.lower():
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


def _est_un_plan(doc) -> bool:
    """True si le document est un plan (swDocDRAWING = 3), ou type illisible.

    Garde-fou : un modele de meme nom de base (« piece.SLDPRT » a cote de
    « piece.SLDDRW ») ne doit JAMAIS matcher le repli titre — travailler
    sur la piece au lieu du plan a fait mourir SolidWorks (terrain §34).
    """
    t, _err = _com_get(doc, "GetType")
    if t is None:
        return True  # illisible : ne pas penaliser (repli)
    try:
        return int(t) == 3
    except Exception:
        return True


def _document_ouvert(sw, chemin: Path):
    """Document ouvert correspondant au plan, chemin exact d'abord.

    La pose ecrit dans le plan : l'egalite de chemin normalise prime ;
    les tolerances (nom de fichier, titre sans feuille) ne viennent
    qu'en repli — et seulement pour un document de type plan.
    """
    ouverts = _documents_ouverts(sw)
    cible = _norm_chemin(str(chemin))
    for doc, _titre, chemin_doc in ouverts:
        if chemin_doc and _norm_chemin(chemin_doc) == cible:
            return doc
    for doc, titre, chemin_doc in ouverts:
        if _est_un_plan(doc) and _correspondance_plan(titre, chemin_doc, chemin):
            return doc
    return None


def _doc_actif_est_le_plan(sw_cast, chemin_plan: Path) -> bool:
    """Le document actif est-il le plan cible ? (comparaison par chemin)"""
    actif, _err = _com_get(sw_cast, "ActiveDoc")
    if actif is None:
        return False
    p, _err2 = _com_get(actif, "GetPathName")
    if p and _norm_chemin(str(p)) == _norm_chemin(str(chemin_plan)):
        return True
    t, _err3 = _com_get(actif, "GetTitle")
    return bool(t) and " - " in str(t)  # titre de plan : « nom - Feuille… »


def _active_le_plan(sw_cast, sw, titre, chemin_plan: Path):
    """Active le document plan ; retourne (ok, detail des essais).

    Methode copiee de SolidworksMCP (activate_document) : raccourci si le
    plan est deja actif, sinon ActivateDoc3 en liaison tardive avec le
    parametre Errors en VARIANT byref, nom = titre complet puis stem puis
    chemin, verification du document reellement actif apres chaque essai
    et pause document (1 s) apres succes. La liaison tardive + byref est
    la forme live-verifiee chez SolidworksMCP/Millwright ; les formes
    §36/§38 (cast 3 args sans byref, None nu, ActivateDoc2) ont toutes
    echoue ou tue SolidWorks au terrain et ne reviennent pas.
    """
    app = sw if sw is not None else sw_cast
    if _doc_actif_est_le_plan(app, chemin_plan):
        return True, "deja actif (aucun appel d'activation)"
    candidats = []
    for cand in (str(titre or ""),
                 str(titre or "").rsplit(" - ", 1)[0],
                 str(chemin_plan)):
        if cand and cand not in candidats:
            candidats.append(cand)

    def _essaie(nom):
        try:
            return app.ActivateDoc3(nom, False, 0, _byref_int())
        except TypeError:
            return app.ActivateDoc3(nom, False, 0, 0)

    essais = []
    for nom in candidats:
        try:
            res = _essaie(nom)
        except Exception as exc:
            essais.append(f"{nom!r} ActivateDoc3-byref: {type(exc).__name__} {str(exc)[:70]}")
            _pause(0.25)
            continue
        ret = res[0] if isinstance(res, (tuple, list)) and res else res
        _pause(0.25)
        ok = _doc_actif_est_le_plan(app, chemin_plan)
        essais.append(f"{nom!r} ActivateDoc3-byref -> {'doc' if ret else ret!r:.40} actif={'plan' if ok else 'non'}")
        if ok:
            _pause(1.0)
            return True, " ; ".join(essais)
    return False, " ; ".join(essais)



_SLDWORKS_TLB = ("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
_MODULE_SW = None
_MODULE_SW_TENTE = False


def _module_sw():
    """Module d'interfaces SolidWorks genere par makepy (comme le probe).

    Mis en cache : EnsureModule ne tourne qu'une fois. None si pywin32
    ou la typelib sont indisponibles (repli = objets bruts).
    """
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


def _cast(obj, interface):
    """Cast COM via les classes generees makepy, comme le probe.

    win32com.client.CastTo echouait ici en silence (objet brut
    PyIDispatch sans methodes) ; le probe instancie la classe
    d'interface du module genere autour de l'IDispatch.
    Repli = objet tel quel (les erreurs sont journalisees).
    """
    if obj is None:
        return None
    module = _module_sw()
    if module is None:
        return obj
    cls = getattr(module, interface, None)
    if cls is None:
        return obj
    try:
        return cls(_as_idispatch(obj))
    except Exception:
        return obj


def _vues_plan(doc):
    """Vues du plan et leurs matrices (modele->vue, vue->feuille).

    Casts d'interface comme le probe (IDrawingDoc puis IView) — sans
    cast, les vues peuvent rester inaccessibles sur l'objet brut.
    GetViews rend un groupe par feuille (1er element = vue feuille,
    pattern du probe) ; repli GetFirstView/GetNextView. Matrices
    lues comme le probe : GetViewXform (modele->vue), GetXform
    (vue->feuille).
    Retourne (vues, erreurs) pour diagnostic.
    """
    vues = []
    erreurs = []
    drawing = _cast(doc, "IDrawingDoc")
    nom_feuille = ""
    sheet, _ = _com_get(drawing, "GetCurrentSheet")
    if sheet is not None:
        nom_feuille, _ = _com_get(_cast(sheet, "ISheet"), "GetName")
        nom_feuille = str(nom_feuille or "")

    def ajoute(v_iter, etiquette):
        v = _cast(v_iter, "IView")
        nom, _ = _com_get(v, "GetName2")
        nom = str(nom or etiquette)
        if nom_feuille and nom == nom_feuille:
            return
        # Matrices lues comme le probe (valide sur poste reel) :
        # GetViewXform (13 valeurs) projette le modele directement sur
        # la feuille (translation = centre de la vue, terrain §35) ;
        # GetXform ([origine_x, origine_y, echelle], en metres) ne sert
        # qu'au repli. Repli : propriete ModelToViewTransform (ArrayData,
        # modele->vue sans placement, origine GetXform a ajouter).
        tx_mtv, e_mtv = _com_get(v, "GetViewXform")
        mtv = _array_data(tx_mtv)
        mtv_directe = mtv is not None
        if mtv is None:
            tp_mtv, e_prop = _com_get(v, "ModelToViewTransform")
            mtv = _array_data(tp_mtv)
            mtv_directe = False
            if not e_mtv:
                e_mtv = e_prop
        tx_vx, e_vx = _com_get(v, "GetXform")
        vx_vals = _valeurs(tx_vx)
        vx = vx_vals[:3] if vx_vals is not None and len(vx_vals) >= 3 else None
        if mtv is None:
            erreurs.append(f"{nom} : matrice modele-vue illisible ({e_mtv or 'valeurs absentes'})")
        if vx is None:
            erreurs.append(f"{nom} : matrice vue-feuille illisible ({e_vx or 'valeurs absentes'})")
        pos_vals = _valeurs(_com_get(v, "Position")[0])
        pos_mm = ([pos_vals[0] * 1000.0, pos_vals[1] * 1000.0]
                  if pos_vals is not None and len(pos_vals) >= 2 else None)
        outline_vals = _valeurs(_com_get(v, "GetOutline")[0])
        outline_mm = (tuple(float(x) * 1000.0 for x in outline_vals[:4])
                      if outline_vals is not None and len(outline_vals) >= 4 else None)
        ech_brut, _e_ech = _com_get(v, "ScaleDecimal")
        try:
            echelle = float(ech_brut) if ech_brut is not None else None
        except Exception:
            echelle = None
        vues.append({
            "nom": nom,
            "objet": v,
            "mtv": mtv,
            "vue_xform": vx,
            "dir": direction_vue(mtv) if mtv else None,
            "mtv_directe": mtv_directe,
            "pos_mm": pos_mm,
            "outline_mm": outline_mm,
            "echelle": echelle,
        })

    raw, err = _com_get(drawing, "GetViews")
    if raw:
        # GetViews rend un groupe par feuille, dont le premier element
        # est la vue feuille elle-meme (pattern du probe, valide sur
        # poste reel). Si plusieurs feuilles, ne garder que la courante
        # quand elle est identifiable par son nom.
        groupes = []
        for g in _items(raw):
            if isinstance(g, (tuple, list)):
                elements = _items(g)
                feuille = elements[0] if elements else None
                groupes.append((feuille, elements[1:]))
            else:
                groupes.append((None, [g]))
        retenus = groupes
        if nom_feuille and len(groupes) > 1:
            courants = []
            for feuille, elements in groupes:
                nom_f = ""
                if feuille is not None:
                    nom_f, _ = _com_get(_cast(feuille, "IView"), "GetName2")
                if str(nom_f or "") == nom_feuille:
                    courants.append((feuille, elements))
            if courants:
                retenus = courants
        for _feuille, elements in retenus:
            for i, v in enumerate(elements):
                ajoute(v, f"Vue {i}")
    if not vues:
        if err:
            erreurs.append(f"GetViews : {err}")
        v_iter, err2 = _com_get(drawing, "GetFirstView")
        if err2:
            erreurs.append(f"GetFirstView : {err2}")
        garde = 0
        while v_iter is not None and garde < 100:
            garde += 1
            ajoute(v_iter, f"Vue {garde}")
            v_iter, _ = _com_get(_cast(v_iter, "IView"), "GetNextView")
    return vues, erreurs


def _callout_vide():
    """VARIANT(VT_DISPATCH, None) pour les parametres Callout COM.

    Un None nu est refuse par SelectByID2 (DISP_E_TYPEMISMATCH) —
    piege documente et contourne par Millwright (leur P26/P87) :
    le Callout doit etre un VARIANT dispatch nul explicite.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_DISPATCH, None)
    except Exception:
        return None


def _selectionne(model, x_m, y_m, append: bool, vertex_dabord: bool = False,
                 avec_decalages: bool = True):
    """SelectByID2 d'une arete, sinon d'un sommet ; (ok, detail d'echec).

    Methode SolidworksMCP._pack_pick : a un point feuille donne, on essaie
    d'abord "EDGE" puis "VERTEX" — une extremite de cote tombe souvent sur
    un coin (sommet), pas sur le milieu d'une arete ; ne tenter que EDGE
    faisait echouer toute la pose au terrain (§36).

    §83 terrain test1/test4 : EDGE/VERTEX False sur des points pourtant
    dans le contour et sur l'arête visée (projection mtv exacte à
    ~1 mm près, tolérance de picking SolidWorks plus stricte) —
    après l'échec au point exact, quatre décalages de ±0,8 mm sont
    tentés dans la même direction de type. §84 : avec_decalages=False
    = point exact seul (phase 1 de _pose_dimension) — les décalages
    partout multipliaient par 5 le coût des échecs. La valeur relue de la
    cote créée garde le contrôle (§47) : un mauvais voisinage est
    supprimé, jamais laissé tel quel. Le rejet serveur COM garde
    la quarantaine §81 (1 retry, puis _ComMort)."""
    model = _late(model)
    ext, err_ext = _com_get(model, "Extension")
    if ext is None:
        raise _ComMort(f"Extension illisible ({err_ext})")
    ext = _late(ext)
    _flag_members(ext, "SelectByID2")
    _decalages83 = ([(0.0, 0.0), (0.0008, 0.0), (-0.0008, 0.0),
                     (0.0, 0.0008), (0.0, -0.0008)]
                    if avec_decalages else [(0.0, 0.0)])  # §84 phase exacte
    details = []

    def _un_sel83(kind, _x83, _y83):
        """(résultat, détail) ; _ComMort se propage (§81)."""
        try:
            res = ext.SelectByID2(
                "", kind, float(_x83), float(_y83), 0.0,
                bool(append), 0, _callout_vide(), 0)
            return bool(res), ("" if res else f"{kind}: False")
        except Exception as exc:
            if _est_com_mort(exc):
                raise _ComMort(f"{kind}: {exc}")
            if _est_com_serveur(exc):
                _pause(0.75)
                try:
                    _clear(model)
                except Exception:
                    pass
                try:
                    res = ext.SelectByID2(
                        "", kind, float(_x83), float(_y83), 0.0,
                        bool(append), 0, _callout_vide(), 0)
                except Exception as exc2:
                    if _est_com_mort(exc2) or _est_com_serveur(exc2):
                        raise _ComMort(
                            f"{kind} rejeté deux fois par le serveur COM "
                            f"({exc2}) — arrêt §81")
                    return False, f"{kind}: {type(exc2).__name__} {str(exc2)[:60]}"
                return bool(res), ("" if res else f"{kind}: False (après rejet serveur)")
            return False, f"{kind}: {type(exc).__name__} {str(exc)[:60]}"

    for kind in (("VERTEX", "EDGE") if vertex_dabord else ("EDGE", "VERTEX")):
        _det_kind83 = ""
        for _dx83, _dy83 in _decalages83:
            _ok83, _det83 = _un_sel83(kind, float(x_m) + _dx83,
                                      float(y_m) + _dy83)
            if _ok83:
                return True, ""
            if _dx83 == 0.0 and _dy83 == 0.0:
                _det_kind83 = _det83
        details.append(_det_kind83)
    return False, " ; ".join(details)
_VUE_ACTIVE69 = [None]  # (id_modele, nom_vue, ref_modele) : vue COURANTE seule


def _active_vue(model, nom_vue, force: bool = False) -> None:
    """Active la vue du plan (IDrawingDoc.ActivateView) avant de pointer.

    Pattern de l'exemple officiel Dassault « Add Reference Dimension » et
    de SolidworksMCP.insert_model_dimensions : la selection par
    coordonnees feuille se fait dans le contexte de la vue active.
    §69 : cache de la vue courante — reactiver la meme vue a chaque
    variante coutait ~0,5 s d'attente COM par essai (lot dossier lent) ;
    force=True (second essai apres echec de selection) reactive quand
    meme. La reference au modele est conservee pour eviter la
    reutilisation d'un id() libere.
    """
    if not nom_vue:
        return False
    courant = _VUE_ACTIVE69[0]
    if (not force and courant is not None and courant[0] == id(model)
            and courant[1] == str(nom_vue)):
        return False  # §72 : vue déjà active — l'appelant saute la pause
    try:
        drawing = _late(model)
        _flag_members(drawing, "ActivateView")
        fn = getattr(drawing, "ActivateView", None)
        if callable(fn):
            fn(str(nom_vue))
            # Vue courante seule : revenir a une vue precedente doit
            # REACTIVER (sinon selections dans la mauvaise vue, test59).
            _VUE_ACTIVE69[0] = (id(model), str(nom_vue), model)
            _pause(0.25)
            return True  # §72 : l'appelant peut temporiser (contexte changé)
    except Exception:
        pass
    return False


def _cree_dimension(model, kind, pts, cx, cy, methode_forcee=None):
    """Cree la cote par la methode specialisee (pattern SolidworksMCP).

    diametre -> AddDiameterDimension2, rayon -> AddRadialDimension2,
    segment horizontal/vertical -> AddHorizontal/VerticalDimension2,
    sinon AddDimension2 aligne ; repli AddDimension2. La valeur est
    relue sur l'objet cree (GetDimension2(0).SystemValue), comme
    SolidworksMCP.add_dimension. Retourne (ok, detail valeur relue).
    """
    methodes = []
    if methode_forcee and len(pts) == 1:
        # Diamètre en un point imposé (chanfrein Ø embouchure et Ø
        # profil en vue de côté, §62) : AddDiameterDimension2 sur
        # l'arête circulaire vue de chant.
        methodes = [methode_forcee, "AddDimension2"]
    elif methode_forcee and len(pts) >= 2:
        # Méthode imposée par la direction mesurée projetée sur la feuille
        # (§56) : une cote linéaire horizontale/verticale explicite, jamais
        # l'angulaire que AddDimension2 choisit entre deux arêtes
        # perpendiculaires (terrain §55 : 1570,80 mm = 90 degrés).
        if methode_forcee in ("AddHorizontalDimension2", "AddVerticalDimension2"):  # §144 : l'autre orientation en 2e essai (angulaire écartée puis relancée, V143 M6 face)
            _autre144 = "AddVerticalDimension2" if methode_forcee == "AddHorizontalDimension2" else "AddHorizontalDimension2"
            methodes = [methode_forcee, _autre144, "AddDimension2"]
        else:
            methodes = [methode_forcee, "AddDimension2"]
    elif len(pts) == 1:
        if kind in ("diameter", "thread", "diameter_profil"):  # §145 : diamètre sur cercle de profil (vue de face) = retour vide terrain V144 (M6) — H/V dimensionnent alors la largeur projetée de l'arête sélectionnée
            methodes = ["AddDiameterDimension2", "AddHorizontalDimension2", "AddVerticalDimension2", "AddDimension2"]
        elif kind == "radius":
            methodes = ["AddRadialDimension2", "AddHorizontalDimension2", "AddVerticalDimension2", "AddDimension2"]  # §145 : idem après le radial
        else:
            methodes = ["AddDimension2"]
    else:
        dx = pts[-1][0] - pts[0][0]
        dy = pts[-1][1] - pts[0][1]
        if abs(dy) <= 1e-7 + 0.01 * abs(dx):
            methodes = ["AddHorizontalDimension2", "AddVerticalDimension2", "AddDimension2"]  # §144 : cascade orientations (angulaire écartée, jamais laissée)
        elif abs(dx) <= 1e-7 + 0.01 * abs(dy):
            methodes = ["AddVerticalDimension2", "AddHorizontalDimension2", "AddDimension2"]
        else:
            methodes = ["AddHorizontalDimension2", "AddVerticalDimension2", "AddDimension2"]
    model = _late(model)  # creation en liaison tardive (meme raison que _selectionne)
    # retourne (ok, detail, valeur_relue_mm, objet_cree)
    dernier = ""
    for nom_methode in methodes:
        fn = getattr(model, nom_methode, None)
        if not callable(fn):
            dernier = f"{nom_methode}: absente"
            continue
        try:
            res = fn(float(cx), float(cy), 0.0)
        except Exception as exc:
            dernier = f"{nom_methode}: {type(exc).__name__} {str(exc)[:60]}"
            continue
        if res is None or res is False:
            dernier = f"{nom_methode}: retour vide"
            continue
        detail = ""
        valeur = None
        try:
            dim = res.GetDimension2(0)
            val, _err = _com_get(dim, "SystemValue")
            if isinstance(val, (int, float)):
                valeur = float(val) * 1000.0
                detail = f"{nom_methode}, {valeur:.2f} mm relue"
        except Exception:
            detail = nom_methode
        # §87 terrain test1 (§55) : AddDimension2 entre deux arêtes
        # perpendiculaires crée une ANGULAIRE lue 1570,80 (= π/2 rad×1000)
        # — jamais la linéaire attendue : supprimer et tenter la
        # méthode suivante plutôt que brûler les variantes.
        if kind != "angle":
            _t287, _e87 = _com_get(res, "Type2")
            if _t287 == 3:
                try:
                    _supprime_dimension(model, res)
                except Exception:
                    pass
                dernier = f"{nom_methode}: dimension angulaire écartée (Type2=3, §87)"  # §144 : supprimée, méthode suivante essayée (avant : abandon immédiat, V143)
                continue
        return True, detail, valeur, res
    return False, dernier, None, None


def _clear(model) -> None:
    try:
        _late(model).ClearSelection2(True)
    except Exception:
        pass


def _nb_selectionnes(model):
    """Nombre d'entites selectionnees (diagnostic ; None si illisible).

    Essaie l'objet brut puis son cast makepy ISelectionMgr (le terrain
    §35 rendait None sur l'objet cast IModelDoc2 seul).
    """
    sm, _err = _com_get(_late(model), "SelectionManager")
    if sm is None:
        return None
    sm = _late(sm)
    _flag_members(sm, "GetSelectedObjectCount2", "GetSelectedObjectCount")
    for cible in (sm, _cast(sm, "ISelectionMgr")):
        if cible is None:
            continue
        fn2 = getattr(cible, "GetSelectedObjectCount2", None)
        if callable(fn2):
            try:
                return int(fn2(-1))
            except Exception:
                pass
        fn1 = getattr(cible, "GetSelectedObjectCount", None)
        if callable(fn1):
            try:
                return int(fn1())
            except Exception:
                pass
    return None


def _fmt_val(v: float) -> str:
    """Nombre court (§72) : 3 decimales max, zeros retires — meme regle
    que cotation_plan._fmt, pour les textes litteraux poses sur les
    cotes (repli texte entier, suffixe « prof. » des filetages)."""
    try:
        v = float(v)
    except Exception:
        return str(v)
    if abs(v - round(v)) <= 1e-9:
        return str(int(round(v)))
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _decompose_texte83(tout, attendu_mm):
    """§83 (demande utilisateur) : un texte entier demandé (« Ø4,4 »,
    « M6x1.0 », « 10 × 45° ») est décomposé en (préfixe, suffixe)
    AUTOUR de la valeur dynamique <DIM> — jamais écrit en littéral
    par SetText(0) : si l'utilisateur change la 3D (cote, forme,
    profondeur), la cote du plan suit automatiquement. Le nombre
    du texte doit égaler la valeur attendue (±0,05) ; sinon
    (None, None) : aucun texte imposé, la cote reste paramétrique
    nue (mieux qu'un « M6x1,06,00 » collé ou une valeur figée)."""
    _t83 = str(tout or "").strip()
    if not _t83:
        return None, None
    _m83 = re.match(r"^(.*?)([0-9]+(?:[.,][0-9]+)?)(.*)$", _t83, re.DOTALL)
    if not _m83:
        return _t83, ""
    _pf83, _nb83, _sf83 = _m83.group(1), _m83.group(2), _m83.group(3)
    if attendu_mm is not None:
        try:
            if abs(float(_nb83.replace(",", ".")) - float(attendu_mm)) > 0.05:
                return None, None
        except (TypeError, ValueError):
            return None, None
    return _pf83, _sf83


def _force_lineaire131(cree):
    """§131 : IDisplayDimension.DisplayAsLinear (doc Dassault : « Gets
    or sets whether this diameter dimension is displayed as a linear
    dimension ») posé PUIS relu. Journal-17 (§130) : « M Ø6x1.0 prof. 3 »
    au PNG alors que le journal §128 affirmait « filetage en linéaire
    forcé (pas de Ø parasite) » sans aucun contrôle — la propriété
    était posée sur le mauvais objet et l'échec avalé. Chaîne essayée :
    cast IDisplayDimension, GetFirst3(), annotation. Le détail
    retourné n'est revendiqué que si la relecture confirme True."""
    # §133 (journal-18 : « DisplayAsLinear illisible » malgré la chaîne §131) : les objets COM bruts de Add*Dimension2/GetFirst3 sont des dispatch « unknown » sans membres — TOUT candidat est enveloppé par _late() (liaison tardive) avant pose/relecture, et la source GetFirst3/GetAnnotation part aussi de l'objet enveloppé.
    _cands131 = []
    _cree_late131 = _late(cree)
    try:
        _c131 = _cast(cree, "IDisplayDimension")
        if _c131 is not None:
            _cands131.append(_late(_c131))
    except Exception:
        pass
    for _nom131 in ("GetFirst3", "GetDisplayDimension", "DisplayDimension"):
        try:
            if _nom131 == "GetFirst3":
                _o131 = _com_get(_cree_late131, _nom131)[0]
            elif _nom131 == "GetDisplayDimension":
                _an131 = _com_get(_cree_late131, "GetAnnotation")[0]
                _o131 = _com_get(_late(_an131), _nom131)[0] if _an131 is not None else None
            else:  # propriété DisplayDimension éventuelle selon version
                _o131 = _com_get(_cree_late131, _nom131)[0]
            if _o131 is not None:
                _cands131.append(_late(_o131))
        except Exception:
            pass
    _cands131.append(_cree_late131)
    for _disp131 in _cands131:
        if _disp131 is None:
            continue
        try:
            _disp131.DisplayAsLinear = True
            if bool(_disp131.DisplayAsLinear):
                return " ; filetage en linéaire forcé (DisplayAsLinear relu)"
        except Exception:
            continue
    return " ; Ø parasite NON retiré (DisplayAsLinear illisible)"


def _disp_lin_direct138(disp):
    """§138 : pose/relecture DisplayAsLinear SUR l'objet casté, sans
    ré-enveloppe _late (dynamic.Dispatch perd le typage)."""
    try:
        disp.DisplayAsLinear = True
        return bool(disp.DisplayAsLinear)
    except Exception:
        return False


def _force_lineaire138(cree, vue=None, attendu_mm=None):
    """§138 (pivot débloqué par l'utilisateur) : DisplayAsLinear via
    cast DIRECTS (pattern probe prouvé : classe d'interface makepy
    autour de l'IDispatch, sans _late). Chaîne : (1) cast direct de
    la cote ; (2) sources GetDisplayDimension /
    GetFirstDisplayDimension(5) sur casts IDimension puis IAnnotation
    (propriété ou méthode selon version — _com_get couvre les deux) ;
    (3) chaîne historique §131/§133 en liaison tardive complète.
    Revendiqué seulement si la relecture directe confirme True."""
    _cands138 = []
    try:
        _cd138 = _cast(cree, "IDisplayDimension")
        if _cd138 is not None:
            _cands138.append(_cd138)
    except Exception:
        pass
    _sources138 = []
    try:
        _dc138 = _cast(cree, "IDimension")
        if _dc138 is not None:
            _sources138.append(_dc138)
    except Exception:
        pass
    try:
        _an138 = _com_get(_late(cree), "GetAnnotation")[0]
        if _an138 is not None:
            try:
                _ac138 = _cast(_an138, "IAnnotation")
                if _ac138 is not None:
                    _sources138.append(_ac138)
            except Exception:
                pass
            _sources138.append(_late(_an138))
    except Exception:
        pass
    for _src138 in _sources138:
        for _nom138 in ("GetDisplayDimension", "GetFirstDisplayDimension", "GetFirstDisplayDimension5"):
            _o138, _e138 = _com_get(_src138, _nom138)
            if _o138 is None:
                continue
            for _cand138 in (_cast(_o138, "IDisplayDimension"), _o138):
                if _cand138 is not None:
                    _cands138.append(_cand138)
    _vus138 = set()
    for _disp138 in _cands138:
        if _disp138 is None or id(_disp138) in _vus138:
            continue
        _vus138.add(id(_disp138))
        if _disp_lin_direct138(_disp138):
            return " ; filetage en linéaire forcé (DisplayAsLinear relu §138)"
    _legacy138 = _force_lineaire131(cree)
    if "NON retiré" not in _legacy138:
        return _legacy138
    return " ; Ø parasite NON retiré (DisplayAsLinear illisible)"


def _set_text_litteral138(cree, texte):
    """§138 : texte intégral littéral SetText(0) — exception §83
    réservée aux désignations (pas de valeur numérique à lier) :
    ancrage foret taraudage + repli DisplayAsLinear illisible."""
    if cree is None or not texte:
        return False
    try:
        _disp = _late(cree)
        _flag_members(_disp, "SetText")
        _disp.SetText(0, str(texte))
        return True
    except Exception:
        return False


def _recalibre_paires138(paires, rayon_cible):
    """§138 : paires de génératrices opposées (même station, milieu =
    point sur l'axe) ramenées au rayon_cible autour de leur milieu."""
    out138 = []
    for _paire in paires or []:
        if not _paire or len(_paire) < 2:
            continue
        _p1, _p2 = _paire[0], _paire[1]
        _mid = tuple((float(_p1[k]) + float(_p2[k])) / 2.0 for k in range(3))
        _r = math.sqrt(sum((float(_p1[k]) - _mid[k]) ** 2 for k in range(3)))
        if _r <= 1e-9 or abs(_r - rayon_cible) <= 0.01:
            out138.append([tuple(float(x) for x in _p1), tuple(float(x) for x in _p2)])
            continue
        _f138 = rayon_cible / _r
        out138.append([tuple(_mid[k] + (float(_p1[k]) - _mid[k]) * _f138 for k in range(3)),
                       tuple(_mid[k] + (float(_p2[k]) - _mid[k]) * _f138 for k in range(3))])
    return out138


def _texte_cote(cree, prefixe=None, suffixe=None, tout=None,
                attendu_mm=None) -> bool:
    """Ecrit prefixe/suffixe sur une cote fraichement creee (callout).

    IDisplayDimension.SetText(index, texte) — l'index suit l'enumeration
    swDimensionText (probe, _TEXT_PARTS) : 1 = prefixe, 2 = suffixe.
    Sert aux filetages : « G1/8 » + « prof. 19,46 » SUR la cote Ø8.8,
    comme le callout du plan de reference — l'analyseur ne lit la
    profondeur que dans le texte des COTES (une note separee ne
    compte pas, simulation §50 : MACHINING_DEPTH_MISSING residuel).

    §83 : SetText(0, littéral) SUPPRIMÉ partout (demandé par
    l'utilisateur : ne jamais remplacer <DIM> — une cote figée ne
    suivrait plus une modification 3D). `tout` est décomposé par
    _decompose_texte83 ; indécomposable = aucun texte imposé.
    """
    if cree is None:
        return False
    disp = _late(cree)
    _flag_members(disp, "SetText")
    ok = False
    if tout:
        _p83, _s83 = _decompose_texte83(tout, attendu_mm)
        if _p83 is None:
            return False
        if prefixe is None:
            prefixe = _p83
        if suffixe is None:
            suffixe = _s83
    try:
        if prefixe:
            disp.SetText(1, str(prefixe))
            ok = True
    except Exception:
        pass
    try:
        if suffixe:
            disp.SetText(2, str(suffixe))
            ok = True
    except Exception:
        pass
    return ok


def _dim_presente145(model, ext, sel_name) -> bool:
    """§145 : True si une cote répond encore au nom de sélection. Le terrain
    V144 a laissé un « 7,2 » sur le plan alors que le journal annonçait la
    cote rejetée « supprimée » : DeleteSelection2 peut rapporter un succès
    sans rien supprimer. Toute suppression se vérifie désormais."""
    if not sel_name:
        return False
    try:
        _clear(model)
        _flag_members(ext, "SelectByID2")
        _present = bool(ext.SelectByID2(str(sel_name), "DIMENSION", 0.0, 0.0, 0.0,
                                         False, 0, _callout_vide(), 0))
        _clear(model)
        _pause(0.25)
        return _present
    except Exception:
        return False


def _supprime_dimension(model, display) -> bool:
    """Supprime une cote creee mais fausse : chaine d'essais (§47).

    1) directe : appelee juste apres la creation, la cote est encore
       l'unique selection -> DeleteSelection2 immediat ;
    2) IAnnotation.Select2(False, 0) (Select3 ne selectionne rien en
       liaison tardive — pitfall SolidworksMCP #30) ;
    3) SelectByID2(nom de GetNameForSelection, "DIMENSION") puis
       DeleteSelection2 — pattern pitfall #30.
    Le terrain §46 a vu la methode 3 seule echouer 3 fois
    (« NON supprimable ») : les Ø100 et le 70,34 etaient RESTES
    sur le plan. Sans suppression fiable, aucun rejet ne sert.
    """
    if display is None:
        return False
    model = _late(model)
    ext, _err = _com_get(model, "Extension")
    if ext is None:
        return False
    ext = _late(ext)
    _flag_members(ext, "DeleteSelection2")
    _nom145 = None  # §145 : nom de sélection capturé AVANT suppression (vérification ensuite)
    try:
        _nom145 = display.GetNameForSelection()
    except Exception:
        _nom145 = None
    if not _nom145:
        try:
            _an145 = display.GetAnnotation()
            _sp145 = _an145.GetSpecificAnnotation() if _an145 is not None else None
            _nom145 = _sp145.GetNameForSelection() if _sp145 is not None else None
        except Exception:
            _nom145 = None
    # 1) directe : la cote creee est encore selectionnee
    try:
        if (_nb_selectionnes(model) or 0) == 1 and bool(ext.DeleteSelection2(0)):
            _clear(model)
            _pause(0.25)
            if not _nom145 or not _dim_presente145(model, ext, _nom145):  # §145 : succès vérifié (sinon on continue les voies)
                return True
    except Exception:
        pass
    # 2) Select2 sur l'annotation de la cote
    try:
        an = _late(display).GetAnnotation()
        if an is not None:
            an = _late(an)
            _flag_members(an, "Select2")
            if an.Select2(False, 0) and (_nb_selectionnes(model) or 0) >= 1:
                _pause(0.25)
                if bool(ext.DeleteSelection2(0)):
                    _clear(model)
                    _pause(0.25)
                    if not _nom145 or not _dim_presente145(model, ext, _nom145):  # §145 : vérifié
                        return True
    except Exception:
        pass
    # 3) nom de selection (pattern pitfall #30)
    sel_name = None
    try:
        sel_name = display.GetNameForSelection()
    except Exception:
        sel_name = None
    if not sel_name:
        try:
            an = display.GetAnnotation()
            spec = an.GetSpecificAnnotation() if an is not None else None
            sel_name = spec.GetNameForSelection() if spec is not None else None
        except Exception:
            sel_name = None
    if not sel_name:
        return False
    _flag_members(ext, "SelectByID2")
    for _essai in range(2):
        try:
            _clear(model)
            _pause(0.25)
            if not ext.SelectByID2(str(sel_name), "DIMENSION", 0.0, 0.0, 0.0,
                                   False, 0, _callout_vide(), 0):
                continue
            _pause(0.25)
            ok = bool(ext.DeleteSelection2(0))
            _clear(model)
            _pause(0.25)
            if ok and not _dim_presente145(model, ext, sel_name):  # §145 : succès vérifié sur le nom de sélection
                return True
        except Exception:
            pass
    return False

def nettoyage_cotes(model, noms, journal) -> None:
    """Supprime les cotes doublons designees par l'analyseur (§70).

    Passe 2 de la strategie terrain « poser, analyser, nettoyer » :
    l'analyseur designe les doublons EXACTS (meme valeur, memes
    references — meme cylindre entre vues inclus) avec
    a_conserver/a_supprimer ; ici on retrouve l'annotation par son
    nom (IView.GetAnnotations -> GetName) dans chaque vue et on la
    supprime (Select2 puis DeleteSelection2, repli chaine
    _supprime_dimension). Les surcotations de chaine
    (OVERDIMENSIONED_CHAIN) ne sont PAS supprimees automatiquement :
    retirer le mauvais maillon creerait une sous-cotation — elles
    restent signalees au journal d'analyse pour relecture manuelle.
    """
    vues_net, _err_net = _vues_plan(model)
    index = {}
    for _v in vues_net:
        brut, _e = _com_get(_v.get("objet"), "GetAnnotations")
        for _an in _items(brut):
            _nm, _e2 = _com_get(_an, "GetName")
            if _nm and str(_nm) not in index:
                index[str(_nm)] = _an
    model_l = _late(model)
    ext_net, _e_ext = _com_get(model_l, "Extension")
    ext_net = _late(ext_net) if ext_net is not None else None
    if ext_net is not None:
        _flag_members(ext_net, "DeleteSelection2")
    for nom in noms:
        nom = str(nom or "").strip()
        if not nom:
            continue
        an = index.get(nom)
        if an is None:
            journal.append(f"[nettoyage impossible] {nom} : annotation introuvable dans les vues")
            continue
        supprimee = False
        # Voie directe : Select2 sur l'annotation PUIS DeleteSelection2.
        try:
            _clear(model)
            _pause(0.25)
            an_l = _late(an)
            _flag_members(an_l, "Select2")
            if an_l.Select2(False, 0) and (_nb_selectionnes(model) or 0) >= 1:
                _pause(0.25)
                supprimee = bool(ext_net.DeleteSelection2(0)) if ext_net is not None else False
                _clear(model)
                _pause(0.25)
        except Exception:
            supprimee = False
        if not supprimee:
            # Repli : chaine historique sur l'objet specifique (§47).
            try:
                spec, _e_spec = _com_get(an, "GetSpecificAnnotation")
            except Exception:
                spec = None
            _clear(model)
            _pause(0.25)
            supprimee = _supprime_dimension(model, spec if spec is not None else an)
        if supprimee:
            journal.append(f"[nettoyée] {nom} supprimée (doublon — cote conservée)")
        else:
            journal.append(
                f"[nettoyage impossible] {nom} : suppression refusée "
                "(à retirer à la main dans SolidWorks)")


def _place_texte(vue, pts, rang):
    """Position du texte de cote (metres feuille), hors de la vue si possible.

    Sans contour connu : decalage perpendiculaire historique (8 mm +).
    Avec outline (GetOutline) : on pousse le texte perpendiculairement
    au segment, du cote oppose au centre de la vue, jusqu'a sortir du
    contour + 8 mm (+ 4 mm par rang) — les cotes d'encombrement ne
    traversent plus la piece (terrain §44 : textes au milieu des vues).
    """
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    if len(pts) == 1:
        # Diametre/filetage/rayon : texte juste a l'exterieur du cercle,
        # dans le prolongement centre->point. L'ancien repli nord-ouest
        # (8 mm + 4 mm/rang) envoyait les leaders en diagonale geante
        # a travers la vue (terrain §45).
        dist = min(0.012 + 0.003 * rang, 0.024)
        outline = vue.get("outline_mm") if isinstance(vue, dict) else None
        if outline and len(outline) >= 4:
            dx = pts[0][0] * 1000.0 - (outline[0] + outline[2]) / 2.0
            dy = pts[0][1] * 1000.0 - (outline[1] + outline[3]) / 2.0
            norme = math.hypot(dx, dy)
            if norme > 1e-9:
                return (pts[0][0] + dx / norme * dist,
                        pts[0][1] + dy / norme * dist)
        return pts[0][0] + dist * 0.7, pts[0][1] + dist * 0.7
    dec = 0.008 + 0.004 * rang
    outline = vue.get("outline_mm") if isinstance(vue, dict) else None
    if len(pts) >= 2 and outline and len(outline) >= 4:
        dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
        norme = math.hypot(dx, dy)
        if norme > 1e-12:
            # tout en mm pour le calcul de sortie de contour
            mxmm, mymm = mx * 1000.0, my * 1000.0
            px, py = -dy / norme, dx / norme
            cxo, cyo = (outline[0] + outline[2]) / 2.0, (outline[1] + outline[3]) / 2.0
            if px * (mxmm - cxo) + py * (mymm - cyo) < 0:
                px, py = -px, -py
            t_sortie = None
            for pcomp, mcomp, bornee in ((px, mxmm, outline[2] if px > 0 else outline[0]),
                                         (py, mymm, outline[3] if py > 0 else outline[1])):
                if abs(pcomp) > 1e-12:
                    t = (bornee - mcomp) / pcomp
                    if t >= 0 and (t_sortie is None or t < t_sortie):
                        t_sortie = t
            if t_sortie is not None:
                dist_mm = t_sortie + 6.0 + 4.0 * min(rang, 5)  # §142 : rang global par vue, niveaux bornés 6..26 mm
                return mx + px * dist_mm / 1000.0, my + py * dist_mm / 1000.0
    if len(pts) >= 2:
        dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
        norme = math.hypot(dx, dy)
        if norme > 1e-12:
            return mx - (dy / norme) * dec, my + (dx / norme) * dec
        return mx, my + dec
    return mx - dec * 0.7, my + dec * 0.7


def _appel_percage(model, pt_m):
    """Vrai appel de perçage SolidWorks (IDrawingDoc.AddHoleCallout2) :
    l'arête de l'alésage préalablement sélectionnée reçoit le callout
    natif Ø + profondeur. SW ouvre le PropertyManager : l'utilisateur
    clique OK (outil « symbole pour le perçage », demande §61 —
    pose interactive via le bouton). Retourne la display dimension
    créée ou None (API indisponible / annulation)."""
    x, y = float(pt_m[0]), float(pt_m[1])
    for cible in (_late(model), _cast(model, "IDrawingDoc")):
        if cible is None:
            continue
        fn = getattr(cible, "AddHoleCallout2", None)
        if callable(fn):
            try:
                return fn(float(x) + 0.03, float(y) + 0.02, 0.0)
            except Exception:
                continue
    return None


def _paires_generatrices_face140(face, rayon, vue):
    """§140 : paires de génératrices opposées aux stations RÉELLES de
    la face (origine ± boîte axiale et milieu), directions feuille de
    la vue projetées dans le plan ⟂ axe — variantes Ø/filetage dont
    les points sont physiquement DANS la face (les stations §57,
    assignées par optimisation, peuvent flotter hors face :
    journal-23 Ø10 face « plus proche à 12,5 mm », M6 face flaky)."""
    a = _unitaire(face.get("axis")) if face else None
    origine = face.get("origin_mm") if face else None
    if a is None or not origine or not isinstance(rayon, (int, float)) or rayon <= 0:
        return []
    o = [float(x) for x in origine]
    _box140 = face.get("face_box_size_mm") or []
    _ax140 = max(range(3), key=lambda kk: abs(a[kk]))
    _lax140 = float(_box140[_ax140]) if len(_box140) == 3 and isinstance(_box140[_ax140], (int, float)) else 0.0
    _dirs140 = _dirs_feuille(vue) or [vecteur_perpendiculaire(a)]
    _stats140 = [0.0]
    if _lax140 > 0.05:
        _stats140 += [_lax140, -_lax140, _lax140 / 2.0, -_lax140 / 2.0]
    _out140 = []
    for _w140 in _dirs140:
        if _w140 is None:
            continue
        _wu140 = _unitaire(_w140)
        if _wu140 is None:
            continue
        _coef140 = _dot(_wu140, a)
        if abs(_coef140) > 0.5:
            continue  # direction axiale feuille : pas une génératrice
        _wr140 = _unitaire(tuple(_wu140[k] - _coef140 * a[k] for k in range(3)))
        if _wr140 is None:
            continue
        for _s140 in _stats140:
            _c140 = tuple(o[k] + _s140 * a[k] for k in range(3))
            _out140.append([tuple(_c140[k] + rayon * _wr140[k] for k in range(3)),
                            tuple(_c140[k] - rayon * _wr140[k] for k in range(3))])
    return _out140


def _points_longueur_thread(face, pts_profil, profondeur_mm, bbox_min, bbox_max, vue=None, rayon_cible=None):  # §132 : rayon_cible = rayon du foret (arêtes réelles) quand les paires du plan sont au nominal
    """Paires axiales entrée -> fond fileté pour la cote de longueur
    d'un taraudage interne en coupe (§61) : mêmes génératrices que
    les paires Ø du plan ; station d'entrée = extrémité du tronçon
    la plus proche de l'extérieur de la pièce (bbox)."""
    a = _unitaire(face.get("axis"))
    origine = face.get("origin_mm")
    if a is None or not origine or not pts_profil:
        return []
    o = [float(x) for x in origine]

    def _s_rel(p):
        return sum((float(p[k]) - o[k]) * a[k] for k in range(3))

    def _rad_rel(p):
        sp = _s_rel(p)
        return tuple(float(p[k]) - o[k] - sp * a[k] for k in range(3))

    _stats = [_s_rel(_var[0]) for _var in pts_profil if _var]
    if not _stats:
        return []
    _smin_b = sum((float(bbox_min[k]) - o[k]) * a[k] for k in range(3))
    _smax_b = sum((float(bbox_max[k]) - o[k]) * a[k] for k in range(3))
    _s_entree = min(_stats, key=lambda sv: min(abs(sv - _smin_b), abs(sv - _smax_b)))
    _lo145, _hi145 = min(_smin_b, _smax_b), max(_smin_b, _smax_b)  # §145 : _smin_b/_smax_b s'inversent quand l'axe de la face est négatif (boss M6 : axe -X) — l'ancienne règle partait alors HORS pièce (-8 -> -11)

    def _sens145(sv):
        """§145 : sens (+1/-1 le long de l'axe) de l'entrée vers l'intérieur de la pièce."""
        return 1.0 if abs(sv - _lo145) <= abs(sv - _hi145) else -1.0

    _sens_in = _sens145(_s_entree)
    # §140 : entrées candidates = station §57 + extrémités RÉELLES de
    # la face (origine ± boîte axiale, dans la bbox) — les stations
    # assignées par optimisation peuvent flotter hors de la face
    # physique (profondeur M4 en budget, journal-23).
    _box140 = face.get("face_box_size_mm") or []
    _ax140 = max(range(3), key=lambda kk: abs(a[kk]))
    _lax140 = float(_box140[_ax140]) if len(_box140) == 3 and isinstance(_box140[_ax140], (int, float)) else 0.0
    _entrees140 = []
    for _s140 in (_s_entree, 0.0, _smax_b, _smin_b, _lax140, -_lax140):  # §145 : station d'origine (0) et extrêmes de bbox inclus — l'entrée RÉELLE du filetage extérieur est la face libre (boss : s=0), absente des candidats avant §145
        if _lo145 - 0.1 <= _s140 <= _hi145 + 0.1 \
                and all(abs(_s140 - _e140) > 0.05 for _e140 in _entrees140):
            _entrees140.append(float(_s140))
    _f_lo145, _f_hi145 = max(_lo145, -_lax140), min(_hi145, _lax140)  # §145 : intervalle axial de la face (origine ± boîte)
    if _f_hi145 < _f_lo145:
        _f_lo145 = _f_hi145 = 0.0

    def _cle_entree145(sv):  # §145 : stations de la face d'abord, extrémité libre (bbox) en départage — le budget par cote ne doit plus mourir sur les stations fantômes des points du plan
        _d_face = 0.0 if _f_lo145 <= sv <= _f_hi145 else min(abs(sv - _f_lo145), abs(sv - _f_hi145))
        return (_d_face, min(abs(sv - _lo145), abs(sv - _hi145)))

    _entrees140.sort(key=_cle_entree145)
    _pairs = []
    _vus = set()
    for _s_e140 in _entrees140:
        _sens140 = _sens145(_s_e140)  # §145 : sens unifié vers l'intérieur (avant : inversé sur axe négatif)
        for _var in pts_profil:
            if not _var:
                continue
            _rad_v = _rad_rel(_var[0])
            if rayon_cible:  # §132 : ramener la génératrice au rayon du foret (les paires au nominal flotteraient hors matière)
                _nl132 = math.sqrt(sum(x * x for x in _rad_v))
                if _nl132 > 1e-9:
                    _rad_v = tuple(x * float(rayon_cible) / _nl132 for x in _rad_v)
            _cle = (tuple(round(x, 3) for x in _rad_v), round(float(_s_e140), 3))
            if _cle in _vus:
                continue
            _vus.add(_cle)
            _p1 = tuple(o[k] + _s_e140 * a[k] + _rad_v[k] for k in range(3))
            _p2 = tuple(o[k] + (_s_e140 + _sens140 * float(profondeur_mm)) * a[k] + _rad_v[k] for k in range(3))
            _pairs.append([_p1, _p2])
    # §63 : paires alignées feuille en tête (terrain test2 : les
    # génératrices du plan projetaient sur l'axe de la coupe).
    if vue is not None and _pairs:
        _r_l = float(rayon_cible) if rayon_cible else math.sqrt(sum(x * x for x in _rad_rel(pts_profil[0][0])))
        _s0_145 = _entrees140[0] if _entrees140 else _s_entree  # §145 : ancrage feuille sur l'entrée libre prioritaire (boss : s=0 -> fin s=3, le segment cosmétique dessiné)
        _s_fin = _s0_145 + _sens145(_s0_145) * float(profondeur_mm)
        _pv = _paires_vue(vue, o, a, _r_l,
                          min(_s0_145, _s_fin), max(_s0_145, _s_fin))
        if _pv:
            _pairs = _pv + _pairs
    return _pairs


def _points_longueur_thread139(face, pts_profil, profondeur_mm, bbox_min, bbox_max, vue, cote, rayon_face):
    """§139 : paires de profondeur aux rayons candidats dans l'ordre —
    foret de l'arbre (drill_diameter_mm/2), face associée, nominal.
    Le matcher essaie les variantes dans l'ordre : le rayon qui est
    sur une vraie génératrice sélectionnable gagne (journal-22 :
    profondeur M4 en échec budget au seul rayon face)."""
    _rayons139 = []
    _cos143 = (cote or {}).get("cosmetic_diameter_mm")  # §143 : rayon mineur du filetage REPRESENTE (arbre) — la longueur filetée se dimensionne sur les lignes cosmétiques dessinées (face -> fin cosmétique), invisibles dans GetVisibleEntities2 (V142 diag)
    if isinstance(_cos143, (int, float)) and _cos143 > 0:
        _rayons139.append(float(_cos143) / 2.0)
    else:
        _pitch143 = (cote or {}).get("pitch_mm")
        _nom143 = (cote or {}).get("nominal_mm")
        if (isinstance(_pitch143, (int, float)) and isinstance(_nom143, (int, float))
                and _pitch143 > 0 and _nom143 > _pitch143):
            _rayons139.append((float(_nom143) - 1.08253 * float(_pitch143)) / 2.0)  # mineur ISO extérieur de base
    _dr139 = (cote or {}).get("drill_diameter_mm")
    if isinstance(_dr139, (int, float)) and _dr139 > 0:
        _rayons139.append(float(_dr139) / 2.0)
    if isinstance(rayon_face, (int, float)) and rayon_face > 0 \
            and all(abs(float(rayon_face) - _r) > 0.01 for _r in _rayons139):
        _rayons139.append(float(rayon_face))
    _nom139 = (cote or {}).get("nominal_mm")
    if isinstance(_nom139, (int, float)) and _nom139 > 0:
        _rn139 = float(_nom139) / 2.0
        if all(abs(_rn139 - _r) > 0.01 for _r in _rayons139):
            _rayons139.append(_rn139)
    _out139, _vus139 = [], set()
    for _rc139 in _rayons139:
        for _paire139 in _points_longueur_thread(
                face, pts_profil, profondeur_mm, bbox_min, bbox_max, vue,
                rayon_cible=_rc139):
            _cle139 = tuple(tuple(round(float(_x), 3) for _x in _p) for _p in _paire139)
            if _cle139 in _vus139:
                continue
            _vus139.add(_cle139)
            _out139.append(_paire139)
    return _out139


def _dirs_feuille(vue):
    """Directions MODELE des axes feuille (lignes 2 puis 1 de R) :
    points décalés le long de ces directions = sur les silhouettes /
    génératrices PROJETÉES de cette vue (§63, terrain test2 : les
    directions Y/Z du plan projetaient sur l'axe dans la coupe)."""
    mtv = (vue or {}).get("mtv") or []
    if len(mtv) < 6:
        return []
    out = []
    for _row in (mtv[3:6], mtv[0:3]):
        _d = _unitaire([float(x) for x in _row])
        if _d is not None and _d not in out:
            out.append(_d)
    return out


def _paires_vue(vue, origine, axe, rayon, s0, s1):
    """Paires axiales (s0->s1 le long de l'axe, à rayon constant)
    sur les génératrices alignées feuille : direction sheet_y puis
    sheet_x projetées dans le plan ⟂ axe, coins puis halo/rentrées
    (§63 tronçons intérieurs / thread_length en coupe)."""
    a = _unitaire(axe)
    if a is None or origine is None or rayon is None:
        return []
    o = [float(x) for x in origine]
    _pairs = []
    _etapes = [(float(s0), float(s1))]
    if s1 - s0 > 0.35:
        _etapes.append((float(s0) + 0.15, float(s1) - 0.15))
    _ins = min(0.6, 0.15 * (s1 - s0)) if s1 - s0 > 0 else 0.0
    if _ins > 0.05 and s1 - s0 > 2.0 * _ins + 0.05:
        _etapes.append((float(s0) + _ins, float(s1) - _ins))
    for _w in _dirs_feuille(vue):
        _d = _dot(_w, a)
        _perp = tuple(_w[k] - _d * a[k] for k in range(3))
        _n = math.sqrt(sum(x * x for x in _perp))
        if _n < 0.2:
            continue
        _u = tuple(x / _n for x in _perp)
        for _sgn in (1.0, -1.0):
            for (_sa, _sb) in _etapes:
                _pairs.append([
                    tuple(o[k] + _sa * a[k] + _sgn * float(rayon) * _u[k] for k in range(3)),
                    tuple(o[k] + _sb * a[k] + _sgn * float(rayon) * _u[k] for k in range(3))])
    return _pairs


def _nettoie_appel(dim):
    """Convention maison sur l'appel de perçage natif (§63 terrain
    test3 : SW rend « G1/8 - 6H ↧19,46 » + ligne Ø foret ↧22,18 ;
    l'entreprise ne met JAMAIS la classe et ne garde qu'une ligne).
    Retire « - 6H/- 6g » de la désignation (partie 1) et vide la
    ligne du foret (parties 3/4 avec <MOD-DIAM>) quand une
    désignation de filetage est présente. True si modifié."""
    if dim is None:
        return False
    disp = _late(dim)

    def _get(i):
        try:
            return disp.GetText(i) or ""
        except Exception:
            return ""
    mod = False
    # §77 (point 2, demande utilisateur) : usinage traversant (perçage,
    # taraudage, Ø, R...) — on ne mentionne JAMAIS « à travers tout »
    # sur le plan (« Ø10 A TRAVERS TOUT » terrain test5 : texte d'appel
    # natif SolidWorks). Nettoyage de TOUTES les parties, sans condition
    # de désignation de filetage.
    _pat_trav77 = re.compile(
        r"\s*[-\u2013\u2014]?\s*(?:[\u00e0a]\s*travers\s*tout|traversant"
        r"|thru\s*all|through\s*all)\b", re.IGNORECASE)
    for _idx77 in range(8):  # §79 : toutes les parties (0..7)
        _t77 = _get(_idx77)
        if not _t77:
            continue
        _tn77 = _pat_trav77.sub("", _t77)
        _tn77 = re.sub(r" {2,}", " ", _tn77).strip()
        if _tn77.endswith(("-", "\u2013", "\u2014")):
            _tn77 = _tn77[:-1].strip()
        if _tn77 != _t77:
            try:
                disp.SetText(_idx77, _tn77)
                mod = True
            except Exception:
                pass
    p1 = _get(1)
    if not re.search(r"(^|\s)(M\d|G\d|Tr\d|B\d|R\d)", p1):
        return mod
    p1n = re.sub(r"\s*-\s*6[HhGg]\b", "", p1)
    if p1n != p1:
        try:
            disp.SetText(1, p1n)
            mod = True
        except Exception:
            pass
    for idx in (3, 4):
        if "<MOD-DIAM>" in _get(idx):
            try:
                disp.SetText(idx, "")
                mod = True
            except Exception:
                pass
    return mod


# Cotes linéaires qui ne doivent jamais porter de préfixe Ø : SW en
# ajoute un (<MOD-DIAM>) à certaines cotes entre arcs (rainure test3,
# terrain §60) — on le retire après création réussie.
_KINDS_SANS_PREFIXE = frozenset({
    "overall", "position", "spacing", "slot_width", "pocket_depth",
    "pocket_size", "pocket_gap", "chamfer_flat", "shoulder_pos",
    "turned_segment", "thread_length", "radial_hole_pos",
    "radial_hole_depth", "flat_width", "flat_height"})


def _texte_all_nettoye(texte_all, attendu_mm):
    """§79 (terrain test2 : « ØØ4,4 » / « ØØ10 » sur le PNG) : un
    texte_all qui n'est QUE « Ø<valeur attendue> » est redondant —
    SolidWorks préfixe son propre <MOD-DIAM> devant, d'où le double
    Ø. On le retire : SW affichera dynamiquement « Ø<valeur> »."""
    if not texte_all or attendu_mm is None:
        return texte_all
    try:
        _m79 = re.fullmatch(r"\s*Ø\s*([0-9]+(?:[.,][0-9]+)?)\s*",
                            str(texte_all))
        if _m79 and abs(float(_m79.group(1).replace(",", "."))
                        - float(attendu_mm)) <= 0.05:
            return None
    except Exception:
        pass
    return texte_all


def _lire_textes_cote(cree):
    """(texte entier, préfixe, suffixe) d'une cote fraîchement créée."""
    disp = _late(cree)
    if disp is None:
        return "", "", ""
    _flag_members(disp, "GetText")

    def _g(i):
        try:
            return disp.GetText(i) or ""
        except Exception:
            return ""

    return _g(0), _g(1), _g(2)


def _nb_diam_rendus(texte) -> int:
    """Symboles Ø EFFECTIVEMENT rendus par un texte de cote : « Ø »
    littéral + jetons <MOD-DIAM> (chacun rend un Ø). « Ø<MOD-DIAM> »
    (préfixe Ø forcé devant le jeton, terrain test2) en compte 2."""
    t = str(texte or "")
    return t.count("Ø") + t.count("<MOD-DIAM>")


def _verifie_diam_unique(cree, attendu_mm, imposer: bool = False) -> str:
    """§81/§83 terrain test2 : « ØØ4,4 » / « ØØ10 » sur le PNG et « 15 »
    muet pour l'encombrement Ø15 — le texte est RELU après pose et
    corrigé (détail journal seulement si une correction a tenu à la
    relecture, philosophie §63). imposer=True : Ø VOULU par le plan
    (encombrement radial tournage) — l'ajouter s'il manque.

    §83 : travail sur la PARTIE 1 (préfixe) seule — GetText(0) est
    invalide (swDimensionTextAll refusé en lecture, probe) et
    SetText(0, littéral) figerait la valeur <DIM> (interdit :
    demande utilisateur, la cote doit suivre la 3D). Le Ø parasite
    est un « Ø » littéral devant le jeton <MOD-DIAM> du préfixe
    (« Ø<MOD-DIAM> » au probe) : on retire les Ø littéraux, le
    jeton — donc le Ø dynamique de SolidWorks — reste seul."""
    if cree is None:
        return ""
    try:
        disp = _late(cree)
        _flag_members(disp, "GetText", "SetText")

        def _pfx83():
            try:
                return disp.GetText(1) or ""
            except Exception:
                return ""

        _p83 = _pfx83()
        _n83 = _nb_diam_rendus(_p83)
        if _n83 == 1:
            # §86 terrain test2 : un Ø LITTÉRAL seul en préfixe est lu
            # "1" à la pose, mais SolidWorks matérialise le <MOD-DIAM>
            # à la sauvegarde/reprise -> « ØØ » au plan rouvert.
            # Normaliser en jeton maintenant (rendu identique, dynamique).
            if "Ø" in _p83 or "⌀" in _p83:
                try:
                    disp.SetText(1, _p83.replace("Ø", "<MOD-DIAM>").replace("⌀", "<MOD-DIAM>"))
                except Exception:
                    pass
                if _nb_diam_rendus(_pfx83()) == 1:
                    return " ; Ø normalisé en jeton <MOD-DIAM> (relu) — évite le ØØ à la reprise"
            return ""
        if _n83 > 1:
            _net83 = _p83.replace("Ø", "").replace("⌀", "")
            if "<MOD-DIAM>" in _net83:
                # préfixe « Ø<MOD-DIAM> » : ne garder que le jeton.
                try:
                    disp.SetText(1, _net83)
                except Exception:
                    pass
                if _nb_diam_rendus(_pfx83()) == 1:
                    return " ; double Ø retiré (préfixe relu, valeur dynamique conservée)"
            else:
                # Ø littéraux seulement : un seul, le reste intact.
                try:
                    disp.SetText(1, "Ø" + _net83)
                except Exception:
                    pass
                if _nb_diam_rendus(_pfx83()) == 1:
                    return " ; Ø unique en préfixe (relu, valeur dynamique conservée)"
            return " ; ØØ parasite NON retiré (à corriger à la main)"
        # _n83 == 0 : aucun Ø dans le préfixe
        if imposer:
            try:
                disp.SetText(1, "Ø" + _p83)
            except Exception:
                pass
            if _nb_diam_rendus(_pfx83()) == 1:
                return " ; Ø ajouté en préfixe (relu, valeur dynamique conservée)"
            return " ; Ø voulu NON ajouté (à corriger à la main)"
        return ""
    except Exception:
        return ""
def _pose_chamfer_natif(model, vue, face, cote, bbox_min, bbox_max, deadline=None):
    """§79 : vraie cote de chanfrein SolidWorks (swChamferDimension=10
    via IModelDocExtension.AddSpecificDimension) — demande
    utilisateur : la cote de chanfrein native pour TOUS les
    chanfreins, quelle que soit la pièce. Sélection : arête du
    chanfrein (milieu de génératrice) + arête d'entrée (génératrice
    du cylindre adjacent ; repli : face plane adjacente), comme
    l'outil interactif. Relecture SystemValue contre les grandeurs
    du cône (jambe axiale, jambe radiale, Ø d'embouchure).
    Retourne (ok, detail) ; tout échec -> repli Ø d'embouchure."""
    try:
        _a = _unitaire(face.get("axis"))
        _orig = face.get("origin_mm")
        _r_ref = face.get("reference_radius_mm")
        _half = face.get("half_angle_rad")
        if (_a is None or _orig is None
                or not isinstance(_r_ref, (int, float))):
            return False, ""
        _o = [float(x) for x in _orig]
        _box = face.get("face_box_size_mm") or []
        _ax = max(range(3), key=lambda kk: abs(_a[kk]))
        _boxax = (float(_box[_ax]) if len(_box) == 3
                  and isinstance(_box[_ax], (int, float)) else 0.0)
        if _boxax <= 0.02:
            return False, ""
        _tan = (math.tan(float(_half))
                if isinstance(_half, (int, float)) and _half else 0.0)
        # §81 terrain test2 : rayon d'embouchure = Ø du plan (§81 :
        # petit rayon de la bande pour un chanfrein externe) ; à
        # défaut petit rayon de la boîte transverse. Avant :
        # r_ref + boîte*tan dépassait tout diamètre réel (Ø7,6 pour
        # le chanfrein Ø4,4 — points de sélection hors face).
        _rmax_b79 = float(_r_ref)
        if len(_box) == 3:
            _trans79 = [float(_box[kk]) for kk in range(3) if kk != _ax]
            if _trans79 and max(_trans79) > 0:
                _rmax_b79 = max(_trans79) / 2.0
        _rmin_b79 = max(0.0, _rmax_b79 - _boxax * _tan)
        _val_ch79 = cote.get("value_mm") if isinstance(cote, dict) else None
        _r_grand = (float(_val_ch79) / 2.0
                    if isinstance(_val_ch79, (int, float)) and float(_val_ch79) > 0
                    else _rmin_b79)
        _r_autre79 = _rmin_b79 + _rmax_b79 - float(_r_ref)
        _s_org = _dot(_o, _a)
        _sens = (1.0 if (_dot(bbox_max, _a) - _s_org)
                 <= (_s_org - _dot(bbox_min, _a)) else -1.0)
        _dir = None
        for _w in (_dirs_feuille(vue) + [vecteur_perpendiculaire(_a)]):
            _wu = _unitaire(_w)
            if _wu is not None and abs(_dot(_wu, _a)) < 0.9:
                _dir = _wu
                break
        if _dir is None:
            return False, ""

        def _pt79(s_rel, rayon):
            return tuple(_o[k] + _sens * s_rel * _a[k] + rayon * _dir[k]
                         for k in range(3))

        _p_chamf = _pt79(_boxax / 2.0,
                         (float(_r_ref) + _r_autre79) / 2.0)  # §81 : milieu de bande relu
        _p_lead1 = _pt79(-min(1.0, _boxax * 0.5 + 0.3), float(_r_ref))
        _p_lead2 = _pt79(_boxax, _r_autre79 + min(1.0, max(0.3, _r_autre79)))  # §81
        _f_chamf = vers_feuille(vue, _p_chamf)
        _f_axe = vers_feuille(vue, _pt79(0.0, 0.0))
        if _f_chamf is None or _f_axe is None:
            return False, ""
        _dx = float(_f_chamf[0]) - float(_f_axe[0])
        _dy = float(_f_chamf[1]) - float(_f_axe[1])
        _ln = math.hypot(_dx, _dy)
        if _ln < 1e-9:
            _dx, _dy, _ln = 0.0, 1.0, 1.0
        _tx = float(_f_chamf[0]) + 0.012 * _dx / _ln
        _ty = float(_f_chamf[1]) + 0.012 * _dy / _ln
        _ang79 = cote.get("angle_deg") if isinstance(cote, dict) else None
        if not isinstance(_ang79, (int, float)):
            _ang79 = math.degrees(float(_half)) if isinstance(_half, (int, float)) else 45.0
        _attendus79 = (_boxax, abs(_r_autre79 - float(_r_ref)), 2.0 * _r_grand,
                       math.radians(180.0 - float(_ang79)) * 1000.0)  # §81 + §115 : angle supplémentaire relu (2356 = 135°)
        for _p_lead in (_p_lead1, _p_lead2):
            if deadline is not None and time.monotonic() > deadline:
                return False, ""  # §84 : budget de la cote épuisé
            _f_lead = vers_feuille(vue, _p_lead)
            if _f_lead is None:
                continue
            _clear(model)
            _pause(0.25)
            if _active_vue(model, vue.get("nom"), force=True):
                _pause(0.5)
            _ok1, _d1 = _selectionne(model, float(_f_chamf[0]),
                                     float(_f_chamf[1]), append=False)
            if not _ok1:
                continue
            _ok2, _d2 = _selectionne(model, float(_f_lead[0]),
                                     float(_f_lead[1]), append=True)
            if not _ok2:
                continue
            _nb79 = _nb_selectionnes(model)
            if _nb79 is not None and _nb79 < 2:
                continue
            _ext79, _err79 = _com_get(_late(model), "Extension")
            if _ext79 is None:
                return False, ""
            _ext79 = _late(_ext79)
            _flag_members(_ext79, "AddSpecificDimension")
            try:
                _dd79 = _ext79.AddSpecificDimension(
                    float(_tx), float(_ty), 0.0, 10, _byref_int(0))
            except _ComMort:
                raise
            except Exception:
                # §81 quarantaine : l'essai natif peut laisser la
                # session en commande active (terrain test4 : cascade
                # com_error dès les chanfreins) — clear + pause avant
                # tout repli, jamais d'enchaînement à chaud.
                _clear(model)
                _pause(0.75)
                continue
            if _dd79 is None:
                continue
            if deadline is not None and time.monotonic() > deadline:  # §122 : jamais laisser une cote créée non vérifiée sur le plan (terrain journal-12 : RD3 fantôme 2356,19 = angle 135° d'un essai natif mort par budget, suppression d'échec silencieuse)
                try:
                    _active_vue(model, vue.get("nom"), force=True)
                except Exception:
                    pass
                _supprime_dimension(model, _dd79)
                _clear(model)
                return False, ""
            _val79 = None
            try:
                _val79 = float(_late(_dd79).GetDimension2(0).SystemValue) * 1000.0
            except Exception:
                _val79 = None
            # §115 (terrain test2 : « 5,09 × 45° » acceptée sur mauvaise
            # arête) : l'angle seul ne suffit pas (même 135°) — la jambe
            # lue dans le texte de la cote créée doit être celle du cône.
            _jambe79 = None
            _txt79 = ""
            for _ip79 in (0, 1, 2, 3, 4):  # §120 : par index (un index invalide ne tue pas la lecture — avant, GetText(0) en exception = jambe None = acceptée sur le seul angle, terrain journal-10 « 5,09 × 45° »)
                try:
                    _txt79 += (str(_late(_dd79).GetText(_ip79) or "") + " ")
                except Exception:
                    pass
            _m79 = re.search(r"([0-9]+(?:[.,][0-9]+)?)", _txt79)
            if _m79:
                _jambe79 = float(_m79.group(1).replace(",", "."))
            _ok79 = _val79 is not None and any(
                abs(_val79 - _at79) <= 0.06 for _at79 in _attendus79)
            if _ok79:  # §120 : jambe illisible = refus (repli Ø d'embouchure) — jamais acceptée sans preuve
                _ok79 = _jambe79 is not None and any(
                    abs(_jambe79 - _jb79) <= 0.06
                    for _jb79 in (_boxax, abs(_r_autre79 - float(_r_ref))))
            if not _ok79:
                _suppr_ok79 = False
                for _tent79 in (1, 2):  # §122 : une suppression d'échec silencieuse laissait la cote fausse sur le plan (phantom)
                    try:
                        _active_vue(model, vue.get("nom"), force=True)
                    except Exception:
                        pass
                    _clear(model)
                    _pause(0.25)
                    _suppr_ok79 = bool(_supprime_dimension(model, _dd79))
                    if not _suppr_ok79:  # §124 (terrain journal-13 : fantôme 2356,19 recréé — la suppression par la DisplayDimension échoue sur AddSpecificDimension) : tentative par l'annotation (SelectByID2 nom flagué, §121)
                        try:
                            _an79 = _late(_dd79).GetAnnotation()
                        except Exception:
                            _an79 = None
                        if _an79 is not None:
                            _suppr_ok79 = bool(_supprime_annotation(model, _an79, vue.get("nom")))
                    if _suppr_ok79:
                        break
                _clear(model)
                _pause(0.25)
                continue
            _clear(model)  # §81 : sélection libérée avant retour
            _pause(0.25)
            _det79 = "cote de chanfrein native (AddSpecificDimension)"
            if _val79 is not None:
                _det79 += f", {float(_val79):.2f} mm relue"
            return True, _det79
        return False, ""
    except _ComMort:
        raise  # §81 : un COM serveur wedgé ne se déguise pas en repli
    except Exception:
        return False, ""


def _filtre_paires_collapsees87(vue, toutes):
    """§87 terrain test2 : paires de points opposées le long de la
    normale de vue -> même point feuille (301.5, 188.3)×2 — sélection
    de la même entité deux fois (bascule) puis échec systématique.
    Écarte les variantes (≥2 points) dont la projection feuille
    col­lap­se deux points consécutifs (< 0,05 mm). Si tout est
    écarté, la liste d'origine est conservée (mieux vaut essayer)."""
    _ok87 = []
    for _var87 in toutes or []:
        if not _var87 or len(_var87) < 2:
            _ok87.append(_var87)
            continue
        _projs87 = []
        _inconnu87 = False
        for _p87 in _var87:
            _f87 = vers_feuille(vue, _p87)
            if _f87 is None:
                _inconnu87 = True
                break
            _projs87.append(_f87)
        if _inconnu87:
            _ok87.append(_var87)
            continue
        _col87 = any(
            math.hypot((float(_projs87[_i87 + 1][0]) - float(_projs87[_i87][0])) * 1000.0,
                       (float(_projs87[_i87 + 1][1]) - float(_projs87[_i87][1])) * 1000.0) < 0.05
            for _i87 in range(len(_projs87) - 1))
        if not _col87:
            _ok87.append(_var87)
    return _ok87 if _ok87 else list(toutes or [])


def _applique_texte_pose141(cree, vue, kind, attendu_mm, texte_prefix,
                            texte_suffix, texte_all, litteral):  # §141 : bloc texte extrait tel quel de _pose_dimension
    """Application du texte d'une cote créée (§81/§83/§128/§138) — partagée par
    la boucle historique de _pose_dimension et le moteur entités §141.
    Retourne le suffixe de détail à journaliser."""
    _det141 = ""
    # §81 : intention Ø explicite de l'appelant (texte_all « Ø15 »
    # tournage, préfixe « Ø » des Ø en profil) — capturée AVANT le
    # nettoyage §79 qui retire le texte_all redondant : §79 se
    # contredisait (« Ø15 » voulu, retiré, puis traqué comme
    # parasite ; ØØ4,4/ØØ10 jamais relus, terrain test2).
    _veut_diam81 = bool(
        (texte_all and str(texte_all).strip().startswith("Ø"))
        or (texte_prefix and str(texte_prefix).strip() == "Ø"))
    texte_all = _texte_all_nettoye(texte_all, attendu_mm)  # §79 anti « ØØ »
    if litteral and texte_all and _set_text_litteral138(cree, texte_all):  # §138 : désignation littérale (foret)
        _det141 += " ; texte de cote posé (littéral §138)"
    elif texte_all or texte_prefix or texte_suffix:
        if str(kind or "") == "thread":  # §128 : linéaire AVANT le texte (journal-15 : « M Ø6x1.0 prof. 3 » malgré le forçage après coup — le rendu Ø de la valeur se décide à la création/au texte)
            _force_lineaire138(cree, vue, attendu_mm)  # §138 : cast direct d'abord (relève §131)
        if _texte_cote(cree, texte_prefix, texte_suffix, tout=texte_all,
                       attendu_mm=attendu_mm):
            _det141 += " ; texte de cote posé"
        if str(kind or "") == "thread":  # §128 : relecture du préfixe — un Ø résiduel y est retiré une fois, la relecture est journalisée ; §138 : cast direct relu, repli littéral si illisible
            _det138 = _force_lineaire138(cree, vue, attendu_mm)
            _det141 += _det138
            _lit138 = False
            if "NON retiré" in _det138 and texte_all and _set_text_litteral138(cree, texte_all):
                _det141 += " ; texte littéral §138 (DisplayAsLinear illisible)"
                _lit138 = True
            if not _lit138:
                try:
                    _disp_t128 = _cast(cree, "IDisplayDimension") or _late(cree)
                    _pf128 = _disp_t128.GetText(1) or ""
                    if "Ø" in _pf128:
                        _disp_t128.SetText(1, _pf128.replace("Ø", ""))
                        _det141 += f" ; Ø retiré du préfixe relu « {_pf128} »"
                except Exception:
                    pass
        if _veut_diam81:
            _det141 += _verifie_diam_unique(cree, attendu_mm)
    elif kind in _KINDS_SANS_PREFIXE and _veut_diam81:
        # §81 : Ø VOULU par le plan (encombrement radial tournage
        # « Ø15 » §79, retiré par _texte_all_nettoye) — on l'impose
        # et on le RELIT au lieu de le traquer comme parasite
        # (terrain test2 : « 15 » muet au PNG).
        _det141 += _verifie_diam_unique(cree, attendu_mm, imposer=True)
    elif kind in _KINDS_SANS_PREFIXE:
        # Préfixe Ø parasite (§60/§61 terrain : SetText(1, "")
        # seul est RÉGÉNÉRÉ par SW au rechargement — le Ø était
        # toujours rendu malgré le journal « retiré » §61).
        # §63 : DisplayAsLinear via cast IDisplayDimension PUIS
        # RELU (le forçage doit tenir) ; repli texte entier
        # littéral (valeur masquée, prouvé §60) sinon.
        _disp = _cast(cree, "IDisplayDimension")
        if _disp is None:
            _disp = _late(cree)
        _pfx0 = ""
        try:
            _pfx0 = _disp.GetText(1) or ""
        except Exception:
            _pfx0 = ""
        _lin = False
        if _pfx0:
            try:
                _disp.DisplayAsLinear = True
            except Exception:
                pass
            try:
                _lin = bool(_late(cree).DisplayAsLinear)
            except Exception:
                _lin = False
        if _pfx0 and _lin:
            try:
                _disp.SetText(1, "")
            except Exception:
                pass
            _pfx2 = "?"
            try:
                _pfx2 = _disp.GetText(1) or ""
            except Exception:
                _pfx2 = "?"
            if not _pfx2:
                _det141 += " ; Ø parasite retiré (DisplayAsLinear)"
                _pfx0 = ""
        if _pfx0:
            # §83 : plus de repli « texte entier littéral » — il
            # figeait la valeur <DIM> (interdit, demande
            # utilisateur). DisplayAsLinear + SetText(1) ci-dessus
            # sont les seuls correctifs paramétriques ; sinon on
            # le signale honnêtement (§63).
            _det141 += " ; Ø parasite NON retiré (à corriger à la main)"
        # sinon préfixe déjà propre : rien à faire ni à journaliser
    elif kind == "radius":
        # §72 (terrain : « certains rayons cotés avec des Ø ») : un
        # rayon ne s'affiche jamais en Ø. Si SW a rendu un préfixe Ø
        # malgré AddRadialDimension2, on force « R » et on RELIT —
        # revendiqué seulement si la relecture le confirme (§63).
        _disp72 = _cast(cree, "IDisplayDimension")
        if _disp72 is None:
            _disp72 = _late(cree)
        _pfx72 = ""
        try:
            _pfx72 = _disp72.GetText(1) or ""
        except Exception:
            _pfx72 = ""
        if "Ø" in _pfx72:
            try:
                _disp72.SetText(1, "R")
            except Exception:
                pass
            _pfx72b = "?"
            try:
                _pfx72b = _disp72.GetText(1) or ""
            except Exception:
                _pfx72b = "?"
            _det141 += (" ; préfixe R forcé (était Ø)" if "Ø" not in _pfx72b
                            else " ; préfixe Ø NON retiré d'un rayon (à corriger à la main)")
    return _det141


def _geom_entites141(model, vue):
    """Géométrie MODÈLE (mm) des entités visibles de la vue (§141) : cercles
    (centre/axe/rayon), lignes (point/direction, extrémités bornées si
    silhouette), sommets (point) — depuis les params de courbe, les
    extrémités de silhouette et GetPoint, tous en espace modèle (vérifié
    terrain §133 : brutes m = stations modèle). Aucune projection : le
    plan parle en modèle, les entités aussi. Cache sur la vue."""
    if not isinstance(vue, dict):
        return None
    cache141 = vue.get("_geom141")
    if cache141 is not None:
        return cache141
    if vue.get("objet") is None:
        return None  # pas d'objet COM (tests) : aucun candidat, repli historique
    cache = _entites_vue85(model, vue)
    cercles, lignes, sommets = [], [], []
    for ent in (cache.get("edges") or []) + (cache.get("silh") or []):
        typ, par = _params_courbe85(ent, cache)
        if typ == "circle" and par and len(par) >= 7 and par[6] > 0:
            cercles.append({"ent": ent,
                            "centre": (par[0] * 1000.0, par[1] * 1000.0, par[2] * 1000.0),
                            "axe": _unitaire((par[3], par[4], par[5])),
                            "rayon": float(par[6]) * 1000.0})
        elif typ == "line" and par and len(par) >= 6:
            d = _unitaire((par[3], par[4], par[5]))
            if d is None:
                continue
            ends = _extremites_silh85(ent, cache)
            if ends:
                e0 = (ends[0][0] * 1000.0, ends[0][1] * 1000.0, ends[0][2] * 1000.0)
                e1 = (ends[1][0] * 1000.0, ends[1][1] * 1000.0, ends[1][2] * 1000.0)
                d_e = _unitaire(tuple(e1[k] - e0[k] for k in range(3)))
                if d_e is not None:
                    lignes.append({"ent": ent, "point": e0, "dir": d_e, "ends": (e0, e1), "par": par})
                    continue
            lignes.append({"ent": ent,
                           "point": (par[0] * 1000.0, par[1] * 1000.0, par[2] * 1000.0),
                           "dir": d, "ends": None, "par": par})
    for ent in cache.get("verts") or []:
        vals = _valeurs(_com_get(ent, "GetPoint")[0])
        if vals and len(vals) >= 3:
            sommets.append({"ent": ent,
                            "point": (float(vals[0]) * 1000.0, float(vals[1]) * 1000.0,
                                      float(vals[2]) * 1000.0)})
    cache141 = {"cercles": cercles, "lignes": lignes, "sommets": sommets}
    vue["_geom141"] = cache141
    return cache141


def _candidats_entites141(geom, points_mm, attendu_mm, kind, plafond=10.0):
    """Candidats §141 (score, [entités], [points]) triés par score croissant.

    Appariement par la VALEUR mesurée SUR les entités réelles de la vue
    (±0,06 mm — la valeur que SolidWorks relira) ; les points du plan ne
    servent qu'à départager (distance modèle aux entités, rejet > 10 mm).
    C'est l'inversion du moteur historique (points projetés cherchant une
    entité à 2 mm feuille) : une station intermédiaire ou un rayon nominal
    ne font plus échouer la sélection. Retourne au plus 3 candidats."""
    cand = []
    if geom is None or attendu_mm is None:
        return cand
    try:
        att = float(attendu_mm)
        pts = [tuple(float(x) for x in p) for p in (points_mm or [])
               if p is not None and len(p) >= 3]
    except Exception:
        return cand
    if att <= 0 or not pts:
        return cand

    def _d_pt_droite(P, L):
        if L.get("dir") is None:
            return 1e18
        rel = tuple(P[k] - L["point"][k] for k in range(3))
        t = _dot(rel, L["dir"])
        return math.sqrt(max(0.0, _dot(rel, rel) - t * t))

    def _d_pt_cercle(P, C):
        if C.get("axe") is None:
            return 1e18
        rel = tuple(P[k] - C["centre"][k] for k in range(3))
        s_ = _dot(rel, C["axe"])
        rad = math.sqrt(max(0.0, _dot(rel, rel) - s_ * s_))
        # §141 : écart AXIAL sans effet en projection (station libre) —
        # seul l'écart radial départage ; axial en faible tie-break.
        return abs(rad - C["rayon"]) + 0.1 * abs(s_)

    _vus = set()

    def _ajoute(score, ents, pts_m):
        cle = tuple(id(e) for e in ents)
        if cle not in _vus and score <= plafond and len(set(cle)) == len(cle):  # §142 : plafond (tier 30 mm) ; jamais la même entité deux fois (bascule §87)
            _vus.add(cle)
            cand.append((float(score), list(ents), [tuple(p) for p in pts_m]))

    if len(pts) == 1:
        _P = pts[0]
        for C in geom["cercles"]:
            _val = C["rayon"] if kind == "radius" else 2.0 * C["rayon"]
            if abs(_val - att) <= 0.06:
                _ajoute(_d_pt_cercle(_P, C), [C["ent"]], [_P])
    if len(pts) >= 2 and kind != "radius":
        _P0, _P1 = pts[0], pts[1]
        _lignes = geom["lignes"]
        # (a) paires de lignes parallèles : Ø en profil (deux génératrices)
        for _i in range(len(_lignes)):
            _L1 = _lignes[_i]
            if _L1.get("dir") is None:
                continue
            for _j in range(_i + 1, len(_lignes)):
                _L2 = _lignes[_j]
                if _L2.get("dir") is None or abs(_dot(_L1["dir"], _L2["dir"])) < 0.998:
                    continue
                _rel = tuple(_L2["point"][k] - _L1["point"][k] for k in range(3))
                _t = _dot(_rel, _L1["dir"])
                _sep = math.sqrt(max(0.0, _dot(_rel, _rel) - _t * _t))
                if abs(_sep - att) > 0.06:
                    continue
                _s_a = _d_pt_droite(_P0, _L1) + _d_pt_droite(_P1, _L2)
                _s_b = _d_pt_droite(_P0, _L2) + _d_pt_droite(_P1, _L1)
                _ajoute(min(_s_a, _s_b), [_L1["ent"], _L2["ent"]], [_P0, _P1])
        # (b) paires mesurées le long de la direction visée : profondeurs,
        # longueurs axiales, encombrements (lignes perpendiculaires + sommets)
        _axe = _unitaire(tuple(_P1[k] - _P0[k] for k in range(3)))
        if _axe is not None:
            _items = []
            for _L in _lignes:
                if _L.get("dir") is not None and abs(_dot(_L["dir"], _axe)) < 0.3:
                    _items.append((_dot(_L["point"], _axe), _L["ent"]))
            for _S in geom["sommets"]:
                _items.append((_dot(_S["point"], _axe), _S["ent"]))
            for _C in geom["cercles"]:  # §142 : cercle vu de chant = repère de station (encombrements x=0/-20, filetage x=0/-3...)
                _items.append((_dot(_C["centre"], _axe), _C["ent"]))
            for _L in _lignes:  # §142 : extrémités de génératrices = stations réelles (la relecture garde la valeur)
                if _L.get("ends"):
                    for _e142 in _L["ends"]:
                        _items.append((_dot(_e142, _axe), _L["ent"]))
            _a0, _a1 = _dot(_P0, _axe), _dot(_P1, _axe)
            _amid = (_a0 + _a1) / 2.0
            for _i in range(len(_items)):
                for _j in range(_i + 1, len(_items)):
                    if abs(abs(_items[_i][0] - _items[_j][0]) - att) > 0.06:
                        continue
                    _score = (abs((_items[_i][0] + _items[_j][0]) / 2.0 - _amid)
                              + 0.25 * (abs(_items[_i][0] - _a0) + abs(_items[_j][0] - _a1)))
                    _ajoute(_score, [_items[_i][1], _items[_j][1]], [_P0, _P1])
    cand.sort(key=lambda c: c[0])
    return cand[:3]


def _essai_entites141(model, vue, points_mm, rang, kind, attendu_mm,
                      texte_prefix, texte_suffix, texte_all,
                      methode_forcee, litteral, deadline):
    """§141 — moteur « entités d'abord » : trouve les entités RÉELLES de la
    vue dont la valeur mesurée égale la valeur attendue, les sélectionne
    par l'objet (SelectData.View), crée la cote et la vérifie par
    relecture (±0,05 mm, sinon suppression — doctrine inchangée).
    Retourne ("ok"/"budget", pts_feuille, nb, détail) ou None si aucun
    candidat (la boucle historique de _pose_dimension prend le relais)."""
    if attendu_mm is None or not points_mm:
        return None
    if not isinstance(vue, dict) or vue.get("objet") is None:
        return None
    try:
        geom = _geom_entites141(model, vue)
    except Exception:
        return None
    if not geom or not (geom["cercles"] or geom["lignes"] or geom["sommets"]):
        return None
    _diams141 = sorted(round(2.0 * _c["rayon"], 2) for _c in geom["cercles"])
    if not vue.get("_diag141"):
        vue["_diag141"] = True
        _print_sur(f"[diag entités §141] « {vue.get('nom')} » : cercles Ø{_diams141[:14]} ; "
                   f"{len(geom['lignes'])} lignes ; {len(geom['sommets'])} sommets")
    cand = _candidats_entites141(geom, points_mm, attendu_mm, kind)
    if not cand:  # §142 tier 2 : les points-indices du planner peuvent être faux (thread_length test2 : [-10,55;-8,45] vs stations réelles) — valeur mesurée + relecture gardent la justesse
        cand = _candidats_entites141(geom, points_mm, attendu_mm, kind, plafond=30.0)
        if cand:
            _print_sur(f"[entités §142] {kind} valeur {float(attendu_mm):.2f} dans "
                       f"« {vue.get('nom')} » : candidat(s) au plafond relâché 30 mm (indices du plan éloignés)")
    if not cand:
        try:
            _diag142 = (f"[entités §142 diag] {kind} valeur {float(attendu_mm):.2f} dans « {vue.get('nom')} » : aucun candidat ±0,06 mm ; "
                        f"points={[[round(float(x), 2) for x in p] for p in (points_mm or [])]} "
                        f"cercles={[( [round(c, 1) for c in _C141['centre']], round(2 * _C141['rayon'], 2)) for _C141 in geom['cercles'][:12]]} "
                        f"lignes={[( [round(c, 1) for c in _L141['point']], [round(c, 2) for c in _L141['dir']] if _L141.get('dir') else None) for _L141 in geom['lignes'][:24]]} "
                        f"sommets={len(geom['sommets'])} — repli moteur historique")
        except Exception:
            _diag142 = f"[entités §142 diag] {kind} valeur {attendu_mm} : aucun candidat (diag illisible)"
        _print_sur(_diag142)
        return None
    obj = vue.get("objet")
    _rep141 = {}  # §142 : point représentatif de chaque entité (placement de la cote ancré sur l'entité, pas sur le point-indice)
    for _C141 in geom["cercles"]:
        _rep141[id(_C141["ent"])] = _C141["centre"]
    for _L141 in geom["lignes"]:
        _rep141[id(_L141["ent"])] = (tuple((_L141["ends"][0][k] + _L141["ends"][1][k]) / 2.0
                                          for k in range(3)) if _L141.get("ends") else _L141["point"])
    for _S141 in geom["sommets"]:
        _rep141[id(_S141["ent"])] = _S141["point"]
    _lignes141 = {id(_L141["ent"]): _L141 for _L141 in geom["lignes"]}  # §144
    _refus141 = []
    for _score141, _ents141, _pts141 in cand:
        if deadline is not None and time.monotonic() > deadline:
            return ("budget", [], None,
                    "budget temps par cote atteint (§141 entités)")
        _clear(model)
        _pause(0.25)
        if _active_vue(model, vue.get("nom")):
            _pause(0.5)
        _ok141 = True
        for _j141, _ent141 in enumerate(_ents141):
            if not _select_entite_objet85(model, obj, _ent141, append=(_j141 > 0)):
                _ok141 = False
                break
        if not _ok141:
            _refus141.append("sélection objet refusée")
            continue
        _nb141 = _nb_selectionnes(model)
        if _nb141 is not None and _nb141 < len(_ents141):
            _refus141.append(f"nb sélection {_nb141}<{len(_ents141)}")
            continue
        _pts_src141 = []
        for _j141, _e141 in enumerate(_ents141):
            _hint141 = _pts141[_j141] if _j141 < len(_pts141) else (_pts141[0] if _pts141 else None)
            _pt141 = None
            _L141 = _lignes141.get(id(_e141))
            if _L141 is not None and not _L141.get("ends") and _hint141 is not None and _L141.get("par"):
                _foot141 = _ligne_foot85(_L141["par"], _hint141)  # §144 : pied au droit de l'indice (le point de params est arbitraire le long de la droite — Ø15 en haut de coupe au V143)
                if _foot141 is not None:
                    _pt141 = _foot141[1]
            _pts_src141.append(_pt141 or _rep141.get(id(_e141)) or _hint141)  # §142 : ancrage entité
        _pts_f141 = []
        _proj141 = True
        for _p141 in _pts_src141:
            _f141 = vers_feuille(vue, _p141)
            if _f141 is None:
                _proj141 = False
                break
            _pts_f141.append(_f141)
        if not _proj141:
            _refus141.append("projection repère refusée")
            continue
        _cx141, _cy141 = _place_texte(vue, _pts_f141, rang)
        _mf141 = methode_forcee
        if len(_ents141) == 1:  # §145 : aucun forcage — §144 imposait le diamètre (retour vide sur cercle de profil, V144 M6 face) ; la cascade par kind de _cree_dimension essaie diamètre/rayon puis H/V, l'angulaire éventuelle étant écartée (§87)
            _mf141 = None
        _okc, _detc, _val, _cree = _cree_dimension(
            model, kind, _pts_f141, _cx141, _cy141, methode_forcee=_mf141)
        if not _okc:
            _refus141.append(f"création refusée ({_detc})")
            continue
        if _val is not None and abs(_val - float(attendu_mm)) > 0.05:
            _sup141 = _supprime_dimension(model, _cree)
            if not _sup141:
                try:
                    _sup141 = _supprime_annotation(model, _late(_cree).GetAnnotation())
                except Exception:
                    pass
            _clear(model)
            _pause(0.25)
            _refus141.append(f"valeur relue {_val:.2f} != {float(attendu_mm):.2f}")
            continue
        _clear(model)
        _pause(0.25)
        _det141 = _detc + _applique_texte_pose141(
            _cree, vue, kind, attendu_mm, texte_prefix, texte_suffix,
            texte_all, litteral)
        _det141 += " ; sélection par entité de vue (§85B) ; moteur entités §141"
        _DERNIERE_DIM_CREE[0] = _cree
        return ("ok", _pts_f141, _nb141, _det141)
    _print_sur(f"[entités §141] {kind} valeur {float(attendu_mm):.2f} dans "
               f"« {vue.get('nom')} » : candidats refusés {_refus141[:3]} "
               f"— repli moteur historique")  # §142 : motifs journalisés (Ø10 face V141 : refus muet)
    return None


def _pose_dimension(model, vue, points_mm, rang: int, kind="overall",
                    attendu_mm=None, variantes=None,
                    texte_prefix=None, texte_suffix=None, texte_all=None,
                    vertex_dabord=False, methode_forcee=None,
                    appel_percage=False, deadline=None, litteral=False):  # §138 : texte intégral littéral (désignations)
    """Projette les points modele en feuille, les selectionne, insere la cote.

    Sequence SolidworksMCP.add_dimension en liaison tardive, avec deux
    durcissements terrain (§44 : 98,00 au lieu de 100, Ø68 au lieu de
    Ø10) : (1) variantes de points essayées dans l'ordre (autres points
    du cercle, autres positions le long de la face extrême) jusqu'à une
    sélection complète ; (2) valeur relue comparée à la valeur attendue
    du plan — écart > 0,05 mm : la cote créée est supprimée et la
    variante suivante est tentée, jamais laissée sur le plan.
    §84 : budget temps par cote (deadline, défaut _BUDGET_COTE_S) et
    sélection en 2 phases — points exacts pour toutes les variantes,
    décalages ±0,8 mm (§83) seulement en repli sur les 3 premières ;
    3 échecs identiques d'affilée abandonnent la phase exacte
    (anti-broyage par signature, terrain : 35 min / 2 plans).
    Retourne (statut, pts_feuille_m, nb_selectionnes, detail) ;
    statut "budget" si l'échéance est atteinte avant succès.
    """
    model = _late(model)  # toute la sequence en liaison tardive (§44)
    toutes = list(variantes) if variantes else [list(points_mm)]
    toutes = _filtre_paires_collapsees87(vue, toutes)  # §87 : paires collapsées en projection écartées
    # §66 : budget de tentatives par cote — §63 a multiplié les
    # variantes (multi-vues × grille × paires vue × second essai) :
    # une cote en échec pouvait grinder des minutes (« tourne en
    # rond » terrain pièces tournées). Sèche au-delà de 18 essais :
    # les variantes sont ordonnées par probabilité de succès.
    if len(toutes) > 18:
        toutes = toutes[:18]
    dernier_statut, dernier_detail, dernier_nb = "selection", "", None
    _zero72 = 0  # §72 : variantes consécutives à zéro sélection (anti-grind)
    # §84 : 2 phases — exacte (toutes les variantes, point seul) puis
    # décalages §83 sur les 3 premières ; signature d'échec répétée
    # 3 fois -> phase exacte abandonnée (le compteur §72 seul se
    # remettait à zéro sur sélection partielle : broyage sans fin).
    _t0_84 = time.monotonic()  # §139 : durée réelle du budget journalisée (deadline frais 8 s libellé « 20 s » sinon)
    _dl84 = deadline if deadline is not None else time.monotonic() + _BUDGET_COTE_S
    _seq84 = [(p84, False) for p84 in toutes] + [(p84, True) for p84 in toutes[:3]]
    _skip_exact84 = False
    _sig84_prev, _sig84_run = None, 0

    def _sig84_update(statut84, nb84):
        nonlocal _sig84_prev, _sig84_run, _skip_exact84
        _sig = (statut84, nb84)
        if _sig == _sig84_prev:
            _sig84_run += 1
        else:
            _sig84_prev, _sig84_run = _sig, 1
        if _sig84_run >= 3:
            _skip_exact84 = True
        return _skip_exact84

    if not appel_percage:  # §141 : moteur entités d'abord (None -> boucle historique)
        _res141 = _essai_entites141(model, vue, points_mm, rang, kind, attendu_mm,
                                    texte_prefix, texte_suffix, texte_all,
                                    methode_forcee, litteral, _dl84)
        if _res141 is not None:
            return _res141
    for points, _avec_dec84 in _seq84:
        if _skip_exact84 and not _avec_dec84:
            continue  # §84 : phase exacte abandonnée -> repli décalages
        if time.monotonic() > _dl84:
            return ("budget", [], dernier_nb,
                    f"budget temps par cote atteint ({max(0.0, _dl84 - _t0_84):.0f} s, §84) ; points modèle essai courant : {[[round(float(_x), 2) for _x in _p] for _p in (points or [])[:2]]}")  # §140 diag
        pts = []
        projection_ok = True
        for p in points:
            f = vers_feuille(vue, p)
            if f is None:
                projection_ok = False
                break
            pts.append(f)
        if not projection_ok:
            dernier_statut, dernier_detail = "projection", ""
            continue
        if _hors_contour(vue, pts):
            # §69 : point projete hors du contour de la vue — repere de
            # projection faux (terrain test2 : selections a zero entite
            # et minutes perdues par cote). Aucun appel COM : echec net.
            dernier_statut = "selection"
            dernier_detail = "point(s) hors contour de la vue (repère de projection à vérifier)"
            dernier_nb = 0
            continue
        _clear(model)
        _pause(0.25)
        if _active_vue(model, vue.get("nom")):
            _pause(0.5)  # §72 : pause seulement si la vue a vraiment changé
        echec_sel = None
        _via_ent85 = False  # §85 B : au moins un point sélectionné par entité de vue
        _ents85_sel = []  # §87 anti-bascule : entités §85B déjà sélectionnées sur cette variante
        _nb_dialogues83 = 0  # §86 : cap des dialogues d'appel de perçage par cote
        try:
            if (appel_percage and len(pts) == 1 and _NB_DLG87[0] < 2  # §87 cap par cote
                    and time.monotonic() <= _dl84):  # §87 : jamais de dialogue quand l'échéance est dépassée
                # Appel de perçage natif (§61) : arête de l'alésage
                # sélectionnée -> AddHoleCallout2 (dialogue OK côté
                # utilisateur). Échec/annulation -> repli cote Ø
                # classique ci-dessous (texte littéral du plan).
                _ok_e, _det_e = _selectionne_entite85(
                    model, vue, points[0], pts[0], append=False,
                    vertex_dabord=False, deadline=_dl84)
                if not _ok_e:
                    _ok_e, _det_e = _selectionne(
                        model, pts[0][0], pts[0][1], append=False,
                        vertex_dabord=False, avec_decalages=_avec_dec84)
                if _ok_e:
                    _via_ent85 = True
                if _ok_e:
                    # §65 : annonce AVANT le dialogue modal (journal
                    # streamé dans Alice) — sans ça, attente muette
                    # prise pour un plantage (« tourne en rond »).
                    _print_sur("[appel] dialogue d'appel de perçage ouvert : clique OK dans SolidWorks…", flush=True)
                    _nb_dialogues83 += 1
                    _NB_DLG87[0] += 1
                    _dim_c = _appel_percage(model, pts[0])
                    if _dim_c is not None:
                        _val_c = None
                        try:
                            _val_c = float(
                                _late(_dim_c).GetDimension2(0).SystemValue) * 1000.0
                        except Exception:
                            _val_c = None
                        if (attendu_mm is None or _val_c is None
                                or abs(_val_c - float(attendu_mm)) <= 0.05):
                            _net_c = _nettoie_appel(_dim_c)
                            # §79 : repli si l'appel natif nettoyé garde
                            # « traversant » ou n'est plus qu'un « R… »
                            # (trou tronqué au bord d'une bride :
                            # SW formate « R5 A TRAVERS TOUT »,
                            # terrains test5/test4) -> Ø classique.
                            _txt_c = ""
                            try:
                                for _ip79 in range(8):
                                    _txt_c += (_late(_dim_c).GetText(_ip79)
                                               or "") + " "
                            except Exception:
                                _txt_c = ""
                            _ko_c79 = bool(re.search(
                                r"travers|thru\s*all|through\s*all",
                                _txt_c, re.IGNORECASE)) or (
                                attendu_mm is not None and bool(
                                    re.fullmatch(r"\s*R[0-9]+(?:[.,][0-9]+)?\s*",
                                                 _txt_c)))
                            if _ko_c79:
                                _supprime_dimension(model, _dim_c)
                                _clear(model)
                                _pause(0.25)
                            else:
                                _nb_c = _nb_selectionnes(model)
                                _clear(model)
                                _pause(0.25)
                                _det_c = (f"AddHoleCallout2, {_val_c:.2f} mm relue ; appel de perçage natif posé"
                                          if _val_c is not None else
                                          "AddHoleCallout2 ; appel de perçage natif posé")
                                if _net_c:
                                    _det_c += " ; convention maison (sans classe ni ligne foret)"
                                _det_c += " ; texte nettoyé vérifié (§79)"
                                _DERNIERE_DIM_CREE[0] = _dim_c  # §112
                                return "ok", pts, _nb_c, _det_c
                        _supprime_dimension(model, _dim_c)
                        _clear(model)
                        _pause(0.25)
            for j, (x, y) in enumerate(pts):
                # §85 B : entité réelle de la vue d'abord (handle), picking
                # par coordonnées (§84) seulement en repli.
                _ok_ent85, _det_ent85 = _selectionne_entite85(
                    model, vue, points[j], pts[j], append=(j > 0),
                    vertex_dabord=vertex_dabord, deadline=_dl84,
                    exclure=set(id(_e85) for _e85 in _ents85_sel),
                    _sortie_ent=_ents85_sel)
                if _ok_ent85:
                    ok_sel, detail_sel = True, ""
                    _via_ent85 = True
                elif _det_ent85 == "budget §85":
                    # §86 : échéance atteinte pendant l'appariement —
                    # inutile de brûler les essais coordonnées ; la
                    # variante suivante rendra le statut "budget".
                    echec_sel = "budget §85 (appariement d'entité interrompu par l'échéance)"
                    break
                else:
                    ok_sel, detail_sel = _selectionne(
                        model, x, y, append=(j > 0), vertex_dabord=vertex_dabord,
                        avec_decalages=_avec_dec84)
                if not ok_sel:  # §63 : second essai tous kinds (avant : position/spacing seuls)
                    # Sélections intermittentes terrain (§48/§55) : un
                    # second essai après réactivation de la vue.
                    _active_vue(model, vue.get("nom"), force=True)
                    _pause(0.5)
                    _ok_ent85, _det_ent85 = _selectionne_entite85(
                        model, vue, points[j], pts[j], append=(j > 0),
                        vertex_dabord=vertex_dabord, deadline=_dl84)
                    if _ok_ent85:
                        ok_sel, detail_sel = True, ""
                        _via_ent85 = True
                    else:
                        ok_sel, detail_sel = _selectionne(
                            model, x, y, append=(j > 0), vertex_dabord=vertex_dabord,
                            avec_decalages=_avec_dec84)
                if not ok_sel:
                    # §86 : le détail du matcher d'entité survit au journal (sinon impossible de savoir pourquoi §85B a échoué).
                    echec_sel = detail_sel + (f" ; {_det_ent85}" if _det_ent85 else "")
                    break
                # §84 : pas de pause entre points d'une même sélection
                # (les pauses utiles sont après création/suppression/
                # changement de vue — rebuild — pas entre SelectByID2).
        except _ComMort as exc:
            return "com_mort", pts, None, str(exc)
        if echec_sel is not None:
            _clear(model)
            dernier_statut = "selection"
            dernier_detail = echec_sel
            dernier_nb = _nb_selectionnes(model)
            if dernier_nb == 0:
                # §72 anti-grind : 8 variantes d'affilée sans AUCUNE
                # entité sélectionnée = points systématiquement hors
                # arêtes ; les variantes suivantes de la même famille
                # n'y changent rien (terrain test4 : 13-44 s/cote).
                _zero72 += 1
                if _zero72 >= 8:
                    dernier_detail = (echec_sel + " ; abandon après 8 variantes à zéro sélection (§72 anti-grind)")
                    break
            else:
                _zero72 = 0
            # §84 anti-broyage par signature (§72 conservé ci-dessus
            # pour le zéro pur) : même (statut, nb) 3 fois de suite =
            # échec systématique de la famille — phase exacte abandonnée.
            if _sig84_update("selection", dernier_nb):
                dernier_detail = (echec_sel + " ; 3 échecs identiques — phase exacte abandonnée (§84 anti-broyage)")
            continue
        nb = _nb_selectionnes(model)
        if nb is not None and nb < len(pts):
            _clear(model)
            dernier_statut, dernier_detail, dernier_nb = "selection", "", nb
            _zero72 = 0  # sélection partielle : pas un zéro systématique
            # §84 : partiel répété = broyage (point 2 jamais
            # sélectionnable, §72 sans cesse remis à zéro).
            if _sig84_update("selection", nb):
                dernier_detail = "sélection partielle répétée — phase exacte abandonnée (§84 anti-broyage)"
            continue
        cx, cy = _place_texte(vue, pts, rang)
        ok_crea, detail_crea, valeur, cree = _cree_dimension(model, kind, pts, cx, cy, methode_forcee=methode_forcee)
        if (ok_crea and attendu_mm is not None and valeur is not None
                and abs(valeur - float(attendu_mm)) > 0.05):
            # AVANT tout _clear (§47) : la cote fraichement creee est
            # encore l'unique selection — suppression directe possible.
            supprimee = _supprime_dimension(model, cree)
            if not supprimee:
                # §83 (terrain test4 : 5 appels Ø4.5 laissés sur le
                # plan) : un appel de perçage natif est une annotation
                # — tenter sa suppression directe avant d'abandonner.
                try:
                    supprimee = _supprime_annotation(
                        model, _late(cree).GetAnnotation())
                except Exception:
                    pass
            _clear(model)
            _pause(0.25)
            etat = "supprimée" if supprimee else "NON supprimable (à retirer à la main)"
            dernier_statut = "insertion"
            dernier_detail = (f"valeur relue {valeur:.2f} mm != attendue "
                              f"{float(attendu_mm):.2f} mm — cote {etat} [{detail_crea}]")  # §87 : méthode de création conservée (diagnostic ×2 chanfrein)
            dernier_nb = nb
            _sig84_update("insertion", nb)  # §84 : même valeur fausse 3× -> phase exacte abandonnée
            continue
        _clear(model)
        _pause(0.25)
        if not ok_crea:
            dernier_statut, dernier_detail, dernier_nb = "insertion", detail_crea, nb
            _sig84_update("insertion", nb)  # §84
            continue
        detail_crea += _applique_texte_pose141(
            cree, vue, kind, attendu_mm, texte_prefix, texte_suffix,
            texte_all, litteral)  # §141 : bloc texte factorisé (inchangé)
        if _via_ent85:
            detail_crea += " ; sélection par entité de vue (§85B)"
        _DERNIERE_DIM_CREE[0] = cree  # §112 : cote créée (Ø de perçage nu à retirer si texte impossible)
        return "ok", pts, nb, detail_crea
    # pts du journal : ceux de la derniere variante projetee, si possible
    pts_r = []
    for p in (toutes[-1] if toutes else []):
        f = vers_feuille(vue, p)
        if f is not None:
            pts_r.append(f)
    return dernier_statut, pts_r, dernier_nb, dernier_detail

def _note_texte(model, vue, point_mm, texte: str, centre_vue: bool = False) -> bool:
    """Note de plan (filetage §50, bulle profilé, note tôlerie).

    Mode strict (défaut) : InsertNote(texte) dans la vue activée puis
    IAnnotation.SetPosition au point voulu avec RELECTURE GetPosition
    (§77 : divergence >20 mm = échec, terrain test1 note invisible
    malgré « posée » au journal).
    Mode centre_vue (§79, bulle profilé + note tôlerie) : la vue
    cible est activée puis ZOOMÉE sur son contour (ViewZoomTo2)
    avant InsertNote : la note naît au centre écran = centre de la
    vue, visible sur la feuille par construction. SetPosition reste
    tenté ; sa relecture n'est qu'informative (un échec de placement
    ne fait plus échouer la note, déjà visible au centre de la vue).
    """
    f = vers_feuille(vue, point_mm)
    if f is None or not texte:
        return False
    # Decalage a l'exterieur du cercle pour ne pas recouvrir le trou.
    outline = vue.get("outline_mm") if isinstance(vue, dict) else None
    nx, ny = float(f[0]) + 0.015, float(f[1]) + 0.015
    if outline and len(outline) >= 4:
        dx = float(f[0]) * 1000.0 - (outline[0] + outline[2]) / 2.0
        dy = float(f[1]) * 1000.0 - (outline[1] + outline[3]) / 2.0
        norme = math.hypot(dx, dy)
        if norme > 1e-9:
            nx = float(f[0]) + dx / norme * 0.015
            ny = float(f[1]) + dy / norme * 0.015
    if outline and len(outline) >= 4 and float(outline[2]) > float(outline[0]) \
            and float(outline[3]) > float(outline[1]):
        # §113 (terrain test2 : note « Longueur filetage » tombée sous
        # le cadre de la feuille) : cible bornée DANS le contour de la
        # vue hôte, marge 10 mm — une note ne part jamais hors feuille.
        _mx113, _my113 = 0.010, 0.010
        nx = min(max(nx, float(outline[0]) / 1000.0 + _mx113), float(outline[2]) / 1000.0 - _mx113)
        ny = min(max(ny, float(outline[1]) / 1000.0 + _my113), float(outline[3]) / 1000.0 - _my113)
    # §77/§79 : activer la vue CIBLE avant InsertNote (une note créée
    # dans la mauvaise vue hôte peut rester invisible sur la feuille).
    _nom_vue77 = vue.get("nom") if isinstance(vue, dict) else None
    if _nom_vue77:
        try:
            _active_vue(model, _nom_vue77, force=True)
        except Exception:
            pass
    if centre_vue and outline and len(outline) >= 4:
        # §79 : zoom sur le contour de la vue (coordonnées feuille, m)
        try:
            _ml79 = _late(model)
            _flag_members(_ml79, "ViewZoomTo2")
            _ml79.ViewZoomTo2(float(outline[0]) / 1000.0,
                              float(outline[1]) / 1000.0,
                              float(outline[2]) / 1000.0,
                              float(outline[3]) / 1000.0)
            _pause(0.4)
        except Exception:
            pass
    model = _late(model)
    try:
        _clear(model)
        _pause(0.25)
        note = model.InsertNote(str(texte))
    except Exception:
        return False
    if note is None:
        return False
    try:  # la note existe : la placer pres du trou, puis RELIRE (mode strict)
        an = _late(note).GetAnnotation()
        if an is not None:
            an = _late(an)
            _flag_members(an, "SetPosition", "GetPosition")
            if centre_vue:
                # §118 (terrain test2 journal-8, run §116 : les deux
                # notes filetage naissent empilées hors des vues, en
                # bas à gauche de la feuille) : l'hypothèse §79/§114
                # « la note naît au centre écran de la vue zoomée » est
                # fausse sur ce poste. On place donc explicitement à
                # la cible bornée DANS le contour (§113 : nx,ny déjà
                # clampées sur le point de la feature) et on RELIT :
                # hors contour après deux essais = note supprimée et
                # False (l'appelant journalise « à écrire à la main »
                # plutôt qu'une orpheline illisible sur le plan).
                # Position illisible = acceptée (tolérance §79 : aucune
                # preuve qu'elle soit hors vue).
                _clear(model)  # §121 : termine l'édition de texte d'InsertNote (SetPosition ignoré tant que la note est en cours d'édition — terrain journal-11 : lectures toujours hors contour)
                _pause(0.25)
                _place118 = False
                # §120 (terrain journal-10 : SetPosition en coordonnées
                # feuille relue HORS contour, notes retrouvées sur le
                # plan malgré suppression) : le repère de SetPosition
                # d'une note attachée à une vue semble relatif au
                # centre de la vue sur ce poste. On essaie les deux
                # repères (feuille, puis relatif au centre du contour)
                # et on garde celui dont la RELECTURE tombe dans le
                # contour — aucun des deux ne peut « réussir » à tort.
                _cands120 = [(float(nx), float(ny))]
                if outline and len(outline) >= 4:
                    _cands120.append((float(nx) - (float(outline[0]) + float(outline[2])) / 2000.0,
                                      float(ny) - (float(outline[1]) + float(outline[3])) / 2000.0))
                for _cand120 in _cands120:
                    for _essai118 in (1, 2):
                        try:
                            an.SetPosition(float(_cand120[0]), float(_cand120[1]), 0.0)
                        except Exception:
                            pass
                        _pr118 = None
                        try:
                            _pr118 = an.GetPosition()
                        except Exception:
                            _pr118 = None
                        if _pr118 is None or len(_pr118) < 2:
                            _place118 = True
                            break
                        if not (outline and len(outline) >= 4):
                            _place118 = True
                            break
                        _px118 = float(_pr118[0]) * 1000.0
                        _py118 = float(_pr118[1]) * 1000.0
                        if (float(outline[0]) - 5.0 <= _px118 <= float(outline[2]) + 5.0
                                and float(outline[1]) - 5.0 <= _py118 <= float(outline[3]) + 5.0):
                            _place118 = True
                            break
                    if _place118:
                        break
                if not _place118:
                    _supprime_annotation(model, an, _nom_vue77)
                    return False
            else:
                an.SetPosition(float(nx), float(ny), 0.0)
            if not centre_vue:
                _pr77 = None
                try:
                    _pr77 = an.GetPosition()
                except Exception:
                    _pr77 = None
                if _pr77 is not None and len(_pr77) >= 2:
                    _div77 = (abs(float(_pr77[0]) - float(nx)) > 0.02
                              or abs(float(_pr77[1]) - float(ny)) > 0.02)
                    _hors77 = False
                    if outline and len(outline) >= 4:  # §83 : toujours calculé (divergence ou non)
                        # §81 : position relue DANS le contour de la vue
                        # (terrain test1 : notes « posées » éparpillées
                        # sur toute la feuille, jamais rattachées).
                        _px77, _py77 = float(_pr77[0]) * 1000.0, float(_pr77[1]) * 1000.0
                        _hors77 = not (
                            float(outline[0]) - 5.0 <= _px77 <= float(outline[2]) + 5.0
                            and float(outline[1]) - 5.0 <= _py77 <= float(outline[3]) + 5.0)
                    # §83 : une note relue DANS le contour de la vue
                    # est acceptée même si sa position diffère de la
                    # cible (terrain test1/test5 : SetPosition ne tient
                    # pas toujours la cible au mm près, mais la note
                    # créée dans la vue activée y est rattachée et
                    # visible — l'exiger au mm près la supprimait).
                    # Sans contour connu, la divergence reste juge.
                    _echoue77 = _hors77 if (outline and len(outline) >= 4) else _div77
                    if _echoue77:
                        # §81 : la note d'essai est SUPPRIMÉE — avant, elle
                        # restait sur le plan à chaque run (17 « UPE 140 »
                        # orphelines au PNG test1 du lot §81).
                        _supprime_annotation(model, an)
                        return False
    except Exception:
        try:
            _supprime_annotation(model, _late(note).GetAnnotation(), _nom_vue77)
        except Exception:
            pass
        return False  # §118 : placement non vérifié = pas d'orpheline sur le plan
    _pause(0.25)
    return True


def _supprime_annotation(model, an, vue_nom=None) -> bool:  # §121 : vue_nom = vue hôte à réactiver avant sélection
    """§120 : supprime une annotation (note) — mêmes 3 stratégies que
    _supprime_dimension (§47) : 1) directe si unique sélection,
    2) IAnnotation.Select2, 3) SelectByID2 par nom (« NOTE »).
    Avant : Select2 seul, insuffisant au terrain journal-10 (notes
    refusées §118 retrouvées sur le plan dans l'extraction-18)."""
    if an is None:
        return False
    try:
        model_l = _late(model)
        ext, _e = _com_get(model_l, "Extension")
        if ext is None:
            return False
        ext = _late(ext)
        _flag_members(ext, "DeleteSelection2")
        if vue_nom:  # §121 : la sélection d'une note de vue exige sa vue active (terrain journal-11 : notes refusées introuvables par Select2, retrouvées sur le plan)
            try:
                _active_vue(model, vue_nom, force=True)
            except Exception:
                pass
            _pause(0.25)
        try:
            if (_nb_selectionnes(model) or 0) == 1 and bool(ext.DeleteSelection2(0)):
                _clear(model)
                _pause(0.25)
                return True
        except Exception:
            pass
        try:
            an_l = _late(an)
            _flag_members(an_l, "Select2")
            _clear(model)
            _pause(0.25)
            if an_l.Select2(False, 0) and (_nb_selectionnes(model) or 0) >= 1:
                _pause(0.25)
                if bool(ext.DeleteSelection2(0)):
                    _clear(model)
                    _pause(0.25)
                    return True
        except Exception:
            pass
        _nom120 = None
        try:
            _an120 = _late(an)
            _flag_members(_an120, "GetNameForSelection")
            _nom120 = _an120.GetNameForSelection()
        except Exception:
            _nom120 = None
        if not _nom120:
            try:
                _spec120 = _late(an).GetSpecificAnnotation()
                if _spec120 is not None:
                    _flag_members(_late(_spec120), "GetNameForSelection")
                    _nom120 = _spec120.GetNameForSelection()
            except Exception:
                _nom120 = None
        if not _nom120:
            return False
        _flag_members(ext, "SelectByID2")
        for _essai120 in range(2):
            try:
                _clear(model)
                _pause(0.25)
                if not ext.SelectByID2(str(_nom120), "NOTE", 0.0, 0.0, 0.0,
                                       False, 0, _callout_vide(), 0):
                    continue
                _pause(0.25)
                _ok120 = bool(ext.DeleteSelection2(0))
                _clear(model)
                _pause(0.25)
                if _ok120:
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return False


def _notes_objets_vue83(obj):
    """§83 : annotations IAnnotation de type note d'une vue — d'abord
    GetAnnotations (type 6), repli GetNotes -> GetAnnotation (API du
    probe). Liste vide si illisible."""
    out = []
    brut, _e = _com_get(obj, "GetAnnotations")
    for _an in _items(brut):
        try:
            _tp, _e3 = _com_get(_an, "GetType")
            if _tp is not None and int(_tp) != 6:  # 6 = swNote
                continue
        except Exception:
            pass
        out.append(_an)
    if not out:
        brut2, _e2 = _com_get(obj, "GetNotes")
        for _nt in _items(brut2):
            _an2, _e3 = _com_get(_nt, "GetAnnotation")
            if _an2 is not None:
                out.append(_an2)
    return out


def _texte_annotation83(an) -> str:
    _txt = ""
    _spec, _e = _com_get(an, "GetSpecificAnnotation")
    if _spec is not None:
        _txt, _e = _com_get(_spec, "GetText")
    if not _txt:
        _txt, _e = _com_get(an, "GetText")
    return " ".join(str(_txt or "").split()).casefold()


def _cle_annotation83(an, txt83):
    """Clé de déduplication d'énumération : nom SolidWorks si lisible
    (« Objet de détail776 »...), sinon texte + position arrondie —
    deux énumérations de la même note (vue + feuille) se recoupent,
    deux notes superposées ont des noms distincts."""
    _nm, _e = _com_get(an, "GetNameForSelection")
    if _nm:
        return ("n", str(_nm))
    # §86 terrain test1 : sans nom lisible, PAS de clé position — les
    # doublons empilés au même endroit (bulle centre_vue, 31× « UPE 140 »)
    # se confondaient en une seule note et survivaient au nettoyage.
    return None


def _nettoie_notes_doublons(model, texte, journal) -> int:
    """§81/§83 terrain test1/test5 : avant de poser la bulle/note,
    supprime les notes de même texte déjà sur le plan (accumulation
    des runs et des essais échoués §77/§79 : 17 « UPE 140 »
    orphelines, note tôlerie test5 égarée au coin de la feuille).

    §83 : énumération de TOUTES les vues (feuille incluse via la
    chaîne GetFirstView) + repli GetNotes ; plusieurs passes (les
    objets COM d'énumération peuvent se déconnecter après une
    suppression) ; une occurrence n'est CONSERVÉE que si sa position
    relue est dans le contour d'une vue — les orphelines hors
    contour sont supprimées toutes, la pose qui suit en recrée une
    propre. Journal honnête si des doublons sont vus mais aucune
    suppression ne tient (diagnostic terrain)."""
    _cible = " ".join(str(texte or "").split()).casefold()
    if not _cible:
        return 0
    contours = []
    objs = []
    try:
        vues_n, _err_n = _vues_plan(model)
    except Exception:
        vues_n = []
    for _v in vues_n or []:
        if isinstance(_v, dict):
            _o = _v.get("objet")
            if _o is not None:
                objs.append(_o)
            _ol = _v.get("outline_mm")
            if _ol and len(_ol) >= 4:
                contours.append(_ol)
    try:
        _drawing = _cast(model, "IDrawingDoc") or _late(model)
        _cur, _e = _com_get(_drawing, "GetFirstView")
        _garde = 0
        while _cur is not None and _garde < 60:
            _garde += 1
            _nom_v, _e = _com_get(_cur, "GetName2")
            if not any(_nm2 == str(_nom_v or "")
                       for _nm2 in (_com_get(_o, "GetName2")[0] for _o in objs)):
                objs.append(_cur)
            _cur, _e = _com_get(_cur, "GetNextView")
    except Exception:
        pass

    def _dedans83(an):
        if not contours:
            return True
        _pos, _e = _com_get(an, "GetPosition")
        try:
            _px, _py = float(_pos[0]) * 1000.0, float(_pos[1]) * 1000.0
        except Exception:
            return True
        return any(float(_o83[0]) - 5.0 <= _px <= float(_o83[2]) + 5.0
                   and float(_o83[1]) - 5.0 <= _py <= float(_o83[3]) + 5.0
                   for _o83 in contours)

    _suppr = 0
    _vus = 0
    _notes_total87 = 0  # §87 : toutes les notes énumérées (diagnostic « nettoyage muet » test1)
    for _passe83 in range(8):  # §86 : tant qu'une passe supprime, on continue (terrain test1 : 31 notes)
        _trouvees = []
        _cles = set()
        for _o in objs:
            for _an in _notes_objets_vue83(_o):
                _notes_total87 += 1
                _t83 = _texte_annotation83(_an)
                if _t83 != _cible:
                    continue
                _cle83 = _cle_annotation83(_an, _t83)
                if _cle83 is not None and _cle83 in _cles:
                    continue
                if _cle83 is not None:
                    _cles.add(_cle83)
                _trouvees.append(_an)
        _vus = len(_trouvees)
        _gardee83 = False
        _progress83 = False
        for _an in _trouvees:
            if not _gardee83 and _dedans83(_an):
                _gardee83 = True
                continue
            if _supprime_annotation(model, _an):
                _suppr += 1
                _progress83 = True
        if not _progress83:
            break
    journal.append(
        f"[nettoyage notes §87] {_notes_total87} note(s) énumérée(s) sur les vues, "
        f"{_vus} au texte « {texte} », {_suppr} suppression(s)")  # §87 : bilan toujours journalisé
    if _suppr:
        journal.append(
            f"[nettoyées] {_suppr} note(s) « {texte} » en double ou orpheline(s) "
            "supprimée(s) avant pose (§83)")
    if _vus > 1:
        journal.append(
            f"[nettoyées] {_vus} note(s) « {texte} » encore en double après nettoyage "
            "(§86) — énumération/suppression COM limitée, doublons restants à retirer à la main")
    return _suppr

# ---------------------------------------------------------------------------
# §85 B+C (recherche RECHERCHE_COTATION_AUTO.md) :
#   C — socle par import natif Model Items (InsertModelAnnotations3) : les
#       cotes importées alimentent un pool consommé par la boucle de pose
#       (une cote du planner déjà importée n'est pas reposée) ; celles qui
#       doublent une cote DÉJÀ sur le plan sont écartées immédiatement
#       (contrainte terrain : ne jamais reposer une cote existante).
#   B — sélection par HANDLE d'entité de vue (GetVisibleEntities2 +
#       SelectEntity/Select4) au lieu du picking par coordonnées
#       (_selectionne reste le repli). Matchers : cercle par paramètres de
#       courbe (espace modèle), ligne par pied de perpendiculaire vérifié
#       en feuille, tessellation au plus proche (méthode prouvée terrain
#       par le projet byanishsh/solidworks-drawing, SW2026), sommets.
# AutoDimension (IDrawingDoc) : §86, une fois B validé sur le poste — il
# réutilisera ce même appariement d'entités pour ses présélections marquées.
_REBUILD85 = [False]  # ForceRebuild3 unique par plan (§85, cf. _entites_vue85)


def _classe_dim85(type2):
    """Classe de pool d'un type de cote (IDisplayDimension.Type2,
    swDimensionType_e — SW2026 : IDimension.GetType() rend 0 partout,
    Type2 est la lecture fiable, projet byanishsh)."""
    _t = int(type2)
    if _t == 6:
        return "diam"
    if _t == 5:
        return "radius"
    if _t == 10:
        return "chamfer"
    if _t in (2, 11, 12):
        return "lin"
    return None  # angulaires (3, 16), appels (17?)... : jamais consommés


def _type_valeur_dim85(disp):
    """(classe, valeur_mm) d'un IDisplayDimension, ou None si illisible."""
    try:
        d = _late(disp)
        _t2 = None
        for _nom in ("Type2", "Type"):
            try:
                _t2 = getattr(d, _nom)
                if callable(_t2):
                    _t2 = _t2()
                if _t2 is not None:
                    break
            except Exception:
                _t2 = None
        if _t2 is None:
            try:
                _t2 = d.GetType()
            except Exception:
                _t2 = None
        _val = float(d.GetDimension2(0).SystemValue) * 1000.0
        if _t2 is None or not (0.0 < _val < 1e6):
            return None
        _cl = _classe_dim85(_t2)
        if _cl is None and int(_t2) in (4, 5, 6):
            _cl = "diam"  # famille Ø/R (variantes observées 4/5/6) : Diametric tranche
        if _cl != "chamfer":
            # §109 (terrain test2, extraction pièce test 2-9) : les Ø
            # natifs portent le préfixe « <MOD-DIAM> » alors que
            # Diametric=False et Type2/GetType=2 (« lin ») — les Ø de
            # face ressortaient en linéaires et se faisaient supprimer
            # comme des sommes de tronçons (Ø10 = 5+5). Le texte relu
            # (partie 1, même lecture que le probe) est la preuve ;
            # Diametric reste un signal suffisant mais pas nécessaire.
            _pfx109 = ""
            try:
                _flag_members(d, "GetText")
                _gt109 = getattr(d, "GetText", None)
                if callable(_gt109):
                    _pfx109 = str(_gt109(1) or "")
            except Exception:
                _pfx109 = ""
            if "<MOD-DIAM>" in _pfx109.upper() or "Ø" in _pfx109 or "⌀" in _pfx109:
                return ("diam", _val)
            _dia109, _err109 = _com_get(d, "Diametric")
            if _err109 is None and _dia109 is not None and bool(_dia109):
                return ("diam", _val)
        if _cl is None:
            return None
        if _cl in ("diam", "radius"):
            # §103 : le code type Ø/R est ambigu selon les versions
            # (GetType rend 5 pour un Ø30 comme pour un R12 — terrain
            # test1) : Diametric est la source fiable, sinon on garde
            # la classe du code (6=diam, 5=radius).
            _dia, _err_dia = _com_get(d, "Diametric")
            if _err_dia is None and _dia is not None:
                _cl = "diam" if bool(_dia) else "radius"
        return (_cl, _val)
    except Exception:
        return None


def _dims_existantes85(vues):
    """Cotes déjà sur le plan : [[classe, valeur_mm, nom_vue], ...] via
    IView.GetDisplayDimensions (exemple officiel Dassault)."""
    out = []
    for vue in vues or []:
        if not isinstance(vue, dict):
            continue
        obj = vue.get("objet")
        if obj is None:
            continue
        nom = str(vue.get("nom") or "")
        try:
            _dims = _items(_com_get(obj, "GetDisplayDimensions")[0])
        except Exception:
            continue
        for _dd in _dims:
            _disp = _cast(_dd, "IDisplayDimension") or _dd
            _tv = _type_valeur_dim85(_disp)
            if _tv is not None:
                out.append([_tv[0], _tv[1], nom])
    return out


def _pool_consomme85(pool, classe, valeur):
    """Consomme (pop) une entrée du pool §85 au (classe, valeur ±0,05 mm) ; retourne l'entrée ou None."""
    for _i85, _e85 in enumerate(pool):
        if _e85[0] == classe and abs(float(_e85[1]) - float(valeur)) <= 0.05:
            return pool.pop(_i85)
    return None


def _pool_pour_cote85(pool, cote, classe, valeur):
    """§86 : consommation pool pour une cote du planner — pour un
    encombrement (overall), l'importé peut être de l'autre classe
    (Ø100 importé « diam » là où le planner attend un linéaire) :
    même caractéristique, même valeur -> on consomme en croisé."""
    _e = _pool_consomme85(pool, classe, valeur)
    if _e is None and str((cote or {}).get("kind") or "") == "overall":
        _e = _pool_consomme85(pool, "diam" if classe == "lin" else "lin", valeur)
    return _e


def _classe_cote85(cote):
    """Classe de pool d'une cote du planner (§85 C) — None = jamais sautée
    (chanfreins et filetages restent posés par les branches actuelles)."""
    kind = str((cote or {}).get("kind") or "")
    if kind in ("diameter", "diameter_profil"):
        return "diam"
    if kind == "radius":
        return "radius"
    if kind == "overall" and str(cote.get("texte_all") or "").lstrip().lstrip("(").startswith("Ø"):  # §137 : « (Ø15) » parenthésé = diam classe
        return "diam"
    if kind in ("overall", "position", "spacing", "slot_width", "pocket_size",
                "pocket_gap", "pocket_depth", "shoulder_pos", "turned_segment"):
        return "lin"
    return None


def _importe_model_items85(model, vues, journal):
    """§85 C : import natif des cotes du modèle (Model Items), toutes vues,
    doublons éliminés par SW. Types (swInsertAnnotation_e, aide 2024) :
    marquées pour le plan (32768) SEULEMENT (§122, doc officielle
    InsertModelAnnotations3 : swInsertDimensionsMarkedForDrawing —
    inclure les non marquées (524288) inondait le plan de cotes
    d'esquisse jamais destinées au plan : Ø3,3, Ø4 nominal, angles
    45°/118°, profondeurs §85/§120) + localisations
    HoleWizard (131072) + profils HoleWizard (65536). Les appels HoleWizard
    (1048576) sont EXCLUS en v1 : le planner les pose (dialogue §61) —
    les importer en plus créerait des doublons de texte.
    Les cotes importées qui doublent une cote DÉJÀ sur le plan sont
    supprimées aussitôt (jamais toucher à l'existant). Retourne le pool
    [[classe, valeur, vue], ...] consommable par la boucle de pose."""
    pool = []
    try:
        _existantes85 = _dims_existantes85(vues)
    except Exception:
        _existantes85 = []
    try:
        drawing = _cast(model, "IDrawingDoc") or _late(model)
        _flag_members(_late(drawing), "InsertModelAnnotations3")
        _types85 = 32768 | 131072 | 65536  # §122 : marquées pour le plan + HoleWizard (loc + profils) uniquement
        _res85 = _late(drawing).InsertModelAnnotations3(
            0, _types85, True, True, False, False)
    except Exception as exc:
        journal.append(f"[import §85] Model Items impossible ({type(exc).__name__}) — pose intégrale classique")
        return pool
    _annots85 = _items(_res85)
    if not _annots85:
        journal.append("[import §85] aucune cote importée du modèle (modèle sans cotes d'esquisse exploitables ?) — pose intégrale classique")
        return pool
    _pause(0.5)
    _ecartees85 = 0
    for _an85 in _annots85:
        _spec85 = _com_get(_an85, "GetSpecificAnnotation")[0]
        _disp85 = _cast(_spec85, "IDisplayDimension") or _spec85
        _tv85 = _type_valeur_dim85(_disp85) if _disp85 is not None else None
        if _tv85 is None:
            continue
        _cl85, _val85 = _tv85
        _vue85 = ""
        _vobj85 = _com_get(_an85, "GetView")[0]
        if _vobj85 is not None:
            _vue85 = str(_com_get(_vobj85, "GetName2")[0] or "")
        if (_cl85 in ("lin", "diam", "radius")
                and _pool_consomme85(_existantes85, _cl85, _val85) is not None):
            if _supprime_annotation(model, _an85):
                _ecartees85 += 1
            continue
        pool.append([_cl85, _val85, _vue85])
    journal.append(f"[import §85] {len(pool)} cote(s) importée(s) du modèle (Model Items), {_ecartees85} doublon(s) d'existant écarté(s)")
    return pool


def _entites_vue85(model, vue):
    """Cache par vue des entités sélectionnables (§85 B) :
    arêtes visibles (1), sommets (2), silhouettes (4) via
    IView.GetVisibleEntities2 — les silhouettes portent les génératrices
    des Ø en profil. ForceRebuild3 une fois par plan avant énumération
    (sinon entités visibles incomplètes — retour terrain SW2026)."""
    cache = vue.get("_ent85") if isinstance(vue, dict) else None
    if cache is not None:
        return cache
    cache = {"edges": [], "verts": [], "silh": [], "tess": {}, "params": {}}
    obj = vue.get("objet") if isinstance(vue, dict) else None
    if obj is not None:
        if not _REBUILD85[0]:
            _REBUILD85[0] = True
            try:
                _late(model).ForceRebuild3(False)
            except Exception:
                pass
        _comp85 = None
        try:
            _comps85 = _items(_com_get(obj, "GetVisibleComponents")[0])
            if _comps85:
                _comp85 = _comps85[0]
        except Exception:
            _comp85 = None
        for _typ85, _cle85 in ((1, "edges"), (2, "verts"), (4, "silh")):
            try:
                cache[_cle85] = list(_items(_late(obj).GetVisibleEntities2(_comp85, _typ85)))
            except Exception:
                cache[_cle85] = []
    if isinstance(vue, dict):
        vue["_ent85"] = cache
    return cache


def _courbe_entite85(ent, cache):
    """Courbe COM d'une entité de vue (§131). Les silhouettes des vues
    de dessin implémentent ISilhouetteEdge : sans cast typé,
    GetCurve est muet en liaison tardive (constat du probe, §482) —
    params/tess vides, _match_lignes85 et _match_segments_feuille85
    aveugles en face (journal-17 §130 : refus inchangés « plus proche
    à 12,5 mm », le matcher segments §128 ne recevait rien)."""
    _cle85 = ("curve", id(ent))
    if _cle85 in cache:
        return cache[_cle85]
    _cr85 = _com_get(ent, "GetCurve")[0]
    if _cr85 is None:
        try:
            _sil85 = _cast(ent, "ISilhouetteEdge")
            if _sil85 is not None:
                _cr85 = _com_get(_sil85, "GetCurve")[0]
        except Exception:
            _cr85 = None
    cache[_cle85] = _cr85
    return _cr85


def _point_xyz85(obj):
    """XYZ (m) d'un point COM : tableau de nombres, ArrayData ou X/Y/Z."""
    _vals = _valeurs(obj)
    if _vals and len(_vals) >= 3:
        return tuple(_vals[:3])
    try:
        _x = _com_get(obj, "X")[0]
        _y = _com_get(obj, "Y")[0]
        _z = _com_get(obj, "Z")[0]
        if _x is not None and _y is not None and _z is not None:
            return (float(_x), float(_y), float(_z))
    except Exception:
        pass
    return None


def _extremites_silh85(ent, cache):
    """(début, fin) modèle en m d'une silhouette ISilhouetteEdge
    (§131) : GetStartPoint/GetEndPoint, voie éprouvée par le probe
    (échantillonnage de courbe §901+). None sinon."""
    _cle85 = ("ends", id(ent))
    if _cle85 in cache:
        return cache[_cle85]
    _res85 = None
    try:
        _sil85 = _cast(ent, "ISilhouetteEdge")
        _p85 = _point_xyz85(_com_get(_sil85, "GetStartPoint")[0]) if _sil85 is not None else None
        _q85 = _point_xyz85(_com_get(_sil85, "GetEndPoint")[0]) if _sil85 is not None else None
        if _p85 is not None and _q85 is not None:
            _res85 = (_p85, _q85)
    except Exception:
        _res85 = None
    cache[_cle85] = _res85
    return _res85


def _diag_silhouettes85(vue, cache):
    """§133 : diagnostic borné des silhouettes d'une vue (journal-18 :
    matchers toujours aveugles en face malgré le cast §131 — on lit
    enfin ce que GetCurve/extrémités/tess renvoient RÉELLEMENT
    (lisibilité + exemple d'extrémités brutes et en feuille)."""
    _n_c = _n_e = _n_t = 0
    _ex = ""
    for _ent in cache.get("silh") or []:
        if _courbe_entite85(_ent, cache) is not None:
            _n_c += 1
        _ends = _extremites_silh85(_ent, cache)
        if _ends:
            _n_e += 1
            if not _ex:
                _f1 = vers_feuille(vue, (_ends[0][0] * 1000.0, _ends[0][1] * 1000.0, _ends[0][2] * 1000.0))
                _f2 = vers_feuille(vue, (_ends[1][0] * 1000.0, _ends[1][1] * 1000.0, _ends[1][2] * 1000.0))
                if _f1 is not None and _f2 is not None:
                    _ex = (f" ex. extrémités brutes m ({_ends[0][0]:.3f},{_ends[0][1]:.3f},{_ends[0][2]:.3f})"
                           f"->({_ends[1][0]:.3f},{_ends[1][1]:.3f},{_ends[1][2]:.3f}) feuille mm "
                           f"({float(_f1[0]) * 1000:.1f},{float(_f1[1]) * 1000:.1f})->({float(_f2[0]) * 1000:.1f},{float(_f2[1]) * 1000:.1f})")
        if _tess_feuille85(vue, _ent, cache):
            _n_t += 1
    _nom_vue = vue.get("nom") if isinstance(vue, dict) else "?"
    return (f"[diag silhouettes §133] « {_nom_vue} » : "
            f"{len(cache.get('silh') or [])} silhouettes, courbes {_n_c}, extrémités {_n_e}, tess pts {_n_t};{_ex}")


def _params_courbe85(ent, cache):
    """('circle'|'line', params modèle en m) de la courbe d'une arête de
    vue, cachés par id(entité). CircleParams = [centre, axe, rayon] ;
    LineParams = [point, direction]."""
    _cle85 = id(ent)
    if _cle85 in cache["params"]:
        return cache["params"][_cle85]
    _res85 = (None, None)
    try:
        _cr85 = _courbe_entite85(ent, cache)  # §131 : cast ISilhouetteEdge si besoin
        if _cr85 is not None:
            if _com_get(_cr85, "IsCircle")[0]:
                _res85 = ("circle", _valeurs(_com_get(_cr85, "CircleParams")[0]))
            elif _com_get(_cr85, "IsLine")[0]:
                _res85 = ("line", _valeurs(_com_get(_cr85, "LineParams")[0]))
    except Exception:
        _res85 = (None, None)
    if _res85[0] is None:  # §131 : silhouette sans courbe -> droite synthétique entre ses extrémités (mi-ligne appariée par _match_lignes85)
        _ends85 = _extremites_silh85(ent, cache)
        if _ends85 and math.dist(_ends85[0], _ends85[1]) > 1e-9:
            _res85 = ("line", [_ends85[0][0], _ends85[0][1], _ends85[0][2],
                               _ends85[1][0] - _ends85[0][0],
                               _ends85[1][1] - _ends85[0][1],
                               _ends85[1][2] - _ends85[0][2]])
    cache["params"][_cle85] = _res85
    return _res85


def _cercle_touche85(par, P):
    """Le point modèle P (mm) est-il SUR le cercle (params en m) ? Test
    exact dans le plan du cercle, tolérance 0,15 mm."""
    if not par or len(par) < 7:
        return False
    _C = (par[0] * 1000.0, par[1] * 1000.0, par[2] * 1000.0)
    _A = _unitaire((par[3], par[4], par[5]))
    _R = par[6] * 1000.0
    if _A is None or _R <= 0.01:
        return False
    _rel = (P[0] - _C[0], P[1] - _C[1], P[2] - _C[2])
    _s = _dot(_rel, _A)
    _rad = math.sqrt(max(0.0, _dot(_rel, _rel) - _s * _s))
    return abs(_rad - _R) < 0.15 and abs(_s) < 0.15


def _ligne_foot85(par, P):
    """(distance_mm, pied_mm_modèle) du point P à la droite (params m), ou None."""
    if not par or len(par) < 6:
        return None
    _D = _unitaire((par[3], par[4], par[5]))
    if _D is None:
        return None
    _L0 = (par[0] * 1000.0, par[1] * 1000.0, par[2] * 1000.0)
    _rel = (P[0] - _L0[0], P[1] - _L0[1], P[2] - _L0[2])
    _t = _dot(_rel, _D)
    _foot = tuple(_L0[k] + _t * _D[k] for k in range(3))
    _dist = math.sqrt(max(0.0, _dot(_rel, _rel) - _t * _t))
    return (_dist, _foot)


def _tess_feuille85(vue, ent, cache):
    """Points de tessellation d'une arête, transformés en feuille (m),
    cachés par id(entité) — méthode du projet de référence SW2026 :
    GetTessPts de la courbe, points modèle mappés par la transformée
    de vue (ici vers_feuille, qui fait la même projection)."""
    _cle85 = id(ent)
    if _cle85 in cache["tess"]:
        return cache["tess"][_cle85]
    _pts85 = []
    # §138 (pivot débloqué) : extrémités D'ABORD — espace modèle prouvé
    # (§133 diag : brutes m -> feuille cohérent), alors que GetTessPts
    # peut déjà être en espace vue (double projection -> distances
    # fausses type « plus proche à 12,5 mm », journals 17-21). Tess en
    # repli (courbes : corde entre extrémités, écart < tolérance 2 mm).
    _ends138 = None
    try:
        _ends138 = _extremites_silh85(ent, cache)
    except Exception:
        _ends138 = None
    if _ends138:
        for _pe138 in _ends138:
            _se138 = vers_feuille(vue, (_pe138[0] * 1000.0, _pe138[1] * 1000.0, _pe138[2] * 1000.0))
            if _se138 is not None:
                _pts85.append(_se138)
        if len(_pts85) == 2 and math.hypot((_pts85[1][0] - _pts85[0][0]) * 1000.0,
                                           (_pts85[1][1] - _pts85[0][1]) * 1000.0) < 0.5:
            _pts85 = []  # cercle fermé : extrémités confondues -> tess/échantillonnage ci-dessous
    if len(_pts85) >= 2:
        cache["tess"][_cle85] = _pts85
        return _pts85
    try:
        _cr85 = _courbe_entite85(ent, cache)  # §131 : cast ISilhouetteEdge si besoin
        _brut85 = None
        for _src85 in (_cr85, ent):
            if _src85 is None or _brut85 is not None:
                continue
            for _args85 in ((), (0,)):
                try:
                    _brut85 = _late(_src85).GetTessPts(*_args85)
                    if _brut85 is not None:
                        break
                except Exception:
                    _brut85 = None
        _vals85 = _valeurs(_brut85)
        if _vals85 and len(_vals85) >= 6:
            for _i85 in range(0, len(_vals85) - 2, 3):
                _s85 = vers_feuille(vue, (_vals85[_i85] * 1000.0,
                                          _vals85[_i85 + 1] * 1000.0,
                                          _vals85[_i85 + 2] * 1000.0))
                if _s85 is not None:
                    _pts85.append(_s85)
        if len(_pts85) < 2:  # §131 : extrémités de la silhouette (segment exact pour une droite — le matcher segments §128 a enfin de quoi mordre)
            _ends85 = _extremites_silh85(ent, cache)
            if _ends85:
                for _pe85 in _ends85:
                    _se85 = vers_feuille(vue, (_pe85[0] * 1000.0,
                                               _pe85[1] * 1000.0,
                                               _pe85[2] * 1000.0))
                    if _se85 is not None:
                        _pts85.append(_se85)
                if len(_pts85) == 2 and math.hypot((_pts85[1][0] - _pts85[0][0]) * 1000.0,
                                                   (_pts85[1][1] - _pts85[0][1]) * 1000.0) < 0.5:
                    _pts85 = []  # cercle fermé : extrémités confondues, pas un segment
        if len(_pts85) < 2:
            # §87 terrain : GetTessPts muet sur certaines vues (matcher
            # tesselle toujours vide -> « aucun candidat » malgré un
            # cache plein). Échantillonnage déterministe des cercles
            # depuis les paramètres de courbe déjà cachés (72 points,
            # espacés < 1 mm de feuille pour un Ø100 à 1:1).
            _typ87, _par87 = _params_courbe85(ent, cache)
            if _typ87 == "circle" and _par87 and len(_par87) >= 7:
                _C87 = (_par87[0] * 1000.0, _par87[1] * 1000.0, _par87[2] * 1000.0)
                _A87 = _unitaire((_par87[3], _par87[4], _par87[5]))
                _R87 = float(_par87[6]) * 1000.0
                _U87 = vecteur_perpendiculaire(_A87) if _A87 else None
                if _A87 is not None and _U87 is not None and _R87 > 0.01:
                    _V87 = _unitaire((_A87[1] * _U87[2] - _A87[2] * _U87[1],  # V = A × U
                                       _A87[2] * _U87[0] - _A87[0] * _U87[2],
                                       _A87[0] * _U87[1] - _A87[1] * _U87[0]))
                    if _V87 is not None:
                        for _k87 in range(72):
                            _ang87 = 2.0 * math.pi * _k87 / 72.0
                            _ca87, _sa87 = math.cos(_ang87), math.sin(_ang87)
                            _p87 = tuple(_C87[_j87] + _R87 * (_ca87 * _U87[_j87] + _sa87 * _V87[_j87])
                                         for _j87 in range(3))
                            _s87 = vers_feuille(vue, _p87)
                            if _s87 is not None:
                                _pts85.append(_s87)
    except Exception:
        _pts85 = []
    cache["tess"][_cle85] = _pts85
    return _pts85


def _select_entite_objet85(model, obj_vue, ent, append):
    """Sélectionne une entité de vue par son handle (§85 B).

    §143 : échelle constatée par le compteur de sélection — entité brute
    Select4(seldata) (exemple officiel Dassault : les entités de
    GetVisibleEntities2 sont déjà en contexte de vue), cast
    ISilhouetteEdge Select2 puis Select (les silhouettes ne répondent PAS
    à Select4 : terrain V142, vue de face « sélection objet refusée » sur
    M6/R1/Ø10/tronçons alors que la coupe passait), Select4 sur le cast,
    IView.SelectEntity, replis sans data. SelectData.View = la vue quand
    elle est créable."""
    _avant85 = None
    try:
        _avant85 = _nb_selectionnes(model)
    except Exception:
        _avant85 = None

    def _constate85():
        if _avant85 is None:
            return False
        try:
            _a85 = _nb_selectionnes(model)
            return _a85 is not None and _a85 > _avant85
        except Exception:
            return False

    _sel_data143 = None
    try:
        _sm143, _ = _com_get(_late(model), "SelectionManager")
        if _sm143 is not None:
            _fn_sd143 = getattr(_late(_sm143), "CreateSelectData", None)
            if callable(_fn_sd143):
                _sel_data143 = _fn_sd143()
                if _sel_data143 is not None and obj_vue is not None:
                    try:
                        _late(_sel_data143).View = obj_vue
                    except Exception:
                        pass
    except Exception:
        _sel_data143 = None
    _sil143 = None
    try:
        _sil143 = _cast(ent, "ISilhouetteEdge")
    except Exception:
        _sil143 = None
    _datas143 = [_sel_data143, None] if _sel_data143 is not None else [None]
    _seq143, _vues143 = [], set()
    for _data143 in _datas143:
        _cibles143 = [(_late(ent), "Select4")]
        if _sil143 is not None:
            _cibles143 += [(_sil143, "Select2"), (_sil143, "Select"), (_sil143, "Select4")]
        for _cible143, _nom143 in _cibles143:
            _cle143 = (id(_cible143), _nom143, _data143 is not None)
            if _cle143 not in _vues143:
                _vues143.add(_cle143)
                _seq143.append((_cible143, _nom143, _data143))
    for _cible143, _nom143, _data143 in _seq143:
        _fn143 = getattr(_cible143, _nom143, None)
        if not callable(_fn143):
            continue
        try:
            _r143 = bool(_fn143(bool(append), _data143))
        except Exception:
            continue
        if _r143 or _constate85():
            return True
    try:
        if bool(_late(obj_vue).SelectEntity(ent, bool(append))) or _constate85():
            return True
    except Exception:
        pass
    return _constate85()

def _selectionne_entite85(model, vue, point_mm, pt_feuille, append=False,
                          vertex_dabord=False, deadline=None,
                          exclure=None, _sortie_ent=None):
    """§85 B : sélectionne l'entité RÉELLE de la vue correspondant au
    point modèle visé — aucun picking par coordonnées. Ordre : sommets
    près (si vertex_dabord), cercles par paramètres, lignes par pied
    vérifié en feuille, tessellation au plus proche (< 2 mm feuille),
    sommets. Retourne (ok, détail) ; l'appelant retombe sur
    _selectionne (coordonnées, §84) en cas d'échec."""
    try:
        if deadline is not None and time.monotonic() > deadline:
            return False, "budget §85"
        cache = _entites_vue85(model, vue)
        obj = vue.get("objet") if isinstance(vue, dict) else None
        if obj is None:
            return False, "entité §85: vue sans objet COM"
        P = tuple(float(x) for x in point_mm)

        def _sel85(_ent):
            _ok85 = _select_entite_objet85(model, obj, _ent, append)
            if _ok85 and _sortie_ent is not None:
                _sortie_ent.append(_ent)  # §87 : l'appelant exclura cette entité au point suivant
            return _ok85

        def _excl85(_ent):  # §87 anti-bascule (même arête deux fois = désélection SW)
            return bool(exclure) and id(_ent) in exclure

        def _match_sommets85():
            _best, _bd = None, 1e18
            for _ev in cache["verts"]:
                if _excl85(_ev):
                    continue
                _vals = _valeurs(_com_get(_ev, "GetPoint")[0])
                if not _vals or len(_vals) < 3:
                    continue
                _s = vers_feuille(vue, (_vals[0] * 1000.0, _vals[1] * 1000.0,
                                        _vals[2] * 1000.0))
                if _s is None:
                    continue
                _d = math.hypot((_s[0] - pt_feuille[0]) * 1000.0,
                                (_s[1] - pt_feuille[1]) * 1000.0)
                if _d < _bd:
                    _bd, _best = _d, _ev
            return (_best, _bd) if (_best is not None and _bd < 2.0) else (None, _bd)

        _budget85 = [False]  # §86 : échéance atteinte pendant un matcher

        def _match_cercles85():
            for _ent in cache["edges"]:
                if _excl85(_ent):
                    continue
                if deadline is not None and time.monotonic() > deadline:
                    _budget85[0] = True
                    return None
                _typ, _par = _params_courbe85(_ent, cache)
                if _typ == "circle" and _cercle_touche85(_par, P):
                    return _ent
            return None

        def _match_lignes85():
            _best, _bd = None, 1e18
            for _ent in cache["edges"] + cache["silh"]:
                if _excl85(_ent):
                    continue
                if deadline is not None and time.monotonic() > deadline:
                    _budget85[0] = True
                    return None
                _typ, _par = _params_courbe85(_ent, cache)
                if _typ != "line":
                    continue
                _sc = _ligne_foot85(_par, P)
                if _sc is None:
                    continue
                # §87 terrain test5/test4 : le pied modèle peut être loin
                # en profondeur (point calculé sur la face, arête réelle
                # derrière) — le critère qui compte est la distance EN
                # FEUILLE au point visé ; la valeur relue tranche ensuite.
                _sf = vers_feuille(vue, _sc[1])
                if _sf is None:
                    continue
                _d = math.hypot((_sf[0] - pt_feuille[0]) * 1000.0,
                                (_sf[1] - pt_feuille[1]) * 1000.0)
                if _d < _bd:
                    _bd, _best = _d, _ent
            return _best if (_best is not None and _bd < 2.0) else None

        def _match_segments_feuille85():  # §128
            _best, _bd = None, 1e18
            _tx, _ty = float(pt_feuille[0]) * 1000.0, float(pt_feuille[1]) * 1000.0
            for _ent in cache["edges"] + cache["silh"]:
                if _excl85(_ent):
                    continue
                if deadline is not None and time.monotonic() > deadline:
                    _budget85[0] = True
                    return None, _bd
                _pts = _tess_feuille85(vue, _ent, cache)
                for _i in range(len(_pts) - 1):
                    _ax, _ay = float(_pts[_i][0]) * 1000.0, float(_pts[_i][1]) * 1000.0
                    _bx, _by = float(_pts[_i + 1][0]) * 1000.0, float(_pts[_i + 1][1]) * 1000.0
                    _dx, _dy = _bx - _ax, _by - _ay
                    _L2 = _dx * _dx + _dy * _dy
                    _t = 0.0 if _L2 <= 0 else max(0.0, min(1.0, ((_tx - _ax) * _dx + (_ty - _ay) * _dy) / _L2))
                    _d = math.hypot(_tx - (_ax + _t * _dx), _ty - (_ay + _t * _dy))
                    if _d < _bd:
                        _bd, _best = _d, _ent
            return (_best, _bd) if (_best is not None and _bd < 2.0) else (None, _bd)

        def _match_tess85():
            _best, _bd = None, 1e18
            for _ent in cache["edges"] + cache["silh"]:
                if _excl85(_ent):
                    continue
                if deadline is not None and time.monotonic() > deadline:
                    _budget85[0] = True
                    break
                for _s in _tess_feuille85(vue, _ent, cache):
                    _d = math.hypot((_s[0] - pt_feuille[0]) * 1000.0,
                                    (_s[1] - pt_feuille[1]) * 1000.0)
                    if _d < _bd:
                        _bd, _best = _d, _ent
            return (_best, _bd) if (_best is not None and _bd < 2.0) else (None, _bd)

        _plus_pro85 = [None]
        if vertex_dabord:
            _b85, _bd85 = _match_sommets85()
            if _b85 is not None and _sel85(_b85):
                return True, "sommet §85"
        _b85 = _match_cercles85()
        if _b85 is not None and _sel85(_b85):
            return True, "cercle §85"
        _b85 = _match_lignes85()
        if _b85 is not None and _sel85(_b85):
            return True, "ligne §85"
        _b85, _bd85 = _match_segments_feuille85()  # §128 : silhouettes par distance aux SEGMENTS de tessellation en feuille (les points seuls sont les extrémités — journal-15 : plus proche à 5-13 mm)
        if _b85 is not None and _sel85(_b85):
            return True, "segment feuille §85"
        if _bd85 < 1e17 and (_plus_pro85[0] is None or _bd85 < _plus_pro85[0]):
            _plus_pro85[0] = _bd85
        _b85, _bd85 = _match_tess85()
        if _bd85 < 1e17 and (_plus_pro85[0] is None or _bd85 < _plus_pro85[0]):
            _plus_pro85[0] = _bd85
        if _b85 is not None and _sel85(_b85):
            return True, "tess §85"
        if _budget85[0]:
            return False, "budget §85"  # §86 : échéance atteinte en pleine recherche d'entité
        if not vertex_dabord:
            _b85, _bd85 = _match_sommets85()
            if _b85 is not None and _sel85(_b85):
                return True, "sommet §85"
        if _plus_pro85[0] is not None:
            return False, f"entité §85: plus proche à {_plus_pro85[0]:.1f} mm (seuil 2)"
        return False, "entité §85: aucun candidat"
    except Exception as exc:
        return False, f"entité §85 illisible ({type(exc).__name__})"


def _faces_par_id(extraction: dict) -> dict:
    mg = extraction.get("model_geometry_evidence") or {}
    out = {}
    for cle in ("cylindrical_faces", "conical_faces", "toroidal_faces", "planar_faces"):
        for f in mg.get(cle) or []:
            if f.get("face_id"):
                out[f["face_id"]] = f
    return out


def _bbox(extraction: dict):
    mg = extraction.get("model_geometry_evidence") or {}
    bb = mg.get("bounding_box") or {}
    mn = bb.get("min_mm") or [0.0, 0.0, 0.0]
    size = bb.get("size_xyz_mm") or [0.0, 0.0, 0.0]
    mx = [float(mn[i]) + float(size[i]) for i in range(3)]
    return [float(x) for x in mn], mx


def _point_sur_cercle(face, rayon: float):
    origine = face.get("origin_mm")
    axe = face.get("axis")
    u = vecteur_perpendiculaire(axe) if axe else None
    if origine is None or u is None:
        return None
    return (float(origine[0]) + rayon * u[0],
            float(origine[1]) + rayon * u[1],
            float(origine[2]) + rayon * u[2])


def _points_sur_cercle(face, rayon: float):
    """4 points du cercle (0/90/180/270 deg autour de l'axe) : variantes de pick."""
    origine = face.get("origin_mm")
    axe = _unitaire(face.get("axis")) if face.get("axis") else None
    u = vecteur_perpendiculaire(axe) if axe else None
    if origine is None or u is None or axe is None:
        return []
    v = _unitaire((axe[1] * u[2] - axe[2] * u[1],
                   axe[2] * u[0] - axe[0] * u[2],
                   axe[0] * u[1] - axe[1] * u[0]))
    if v is None:
        return []
    pts = []
    d = 0.7071067811865476
    for a, b in ((1.0, 0.0), (d, d), (0.0, 1.0), (-d, d),
                 (-1.0, 0.0), (-d, -d), (0.0, -1.0), (d, -d)):
        pts.append(tuple(float(origine[i]) + float(rayon) * (a * u[i] + b * v[i])
                         for i in range(3)))
    return pts


def _points_profil_depuis_face(face, rayon: float):
    """§81 : paires de génératrices opposées d'un cylindre (centre ±
    rayon·w) pour les vues de profil — repli Ø de face quand la vue
    de face reste muette (terrain test1 : Ø30 de l'âme du profilé,
    8 points de cercle refusés dans la vue principale)."""
    origine = face.get("origin_mm") if face else None
    axe = _unitaire(face.get("axis")) if face and face.get("axis") else None
    u = vecteur_perpendiculaire(axe) if axe else None
    if origine is None or u is None or axe is None or rayon is None:
        return []
    v = _unitaire((axe[1] * u[2] - axe[2] * u[1],
                   axe[2] * u[0] - axe[0] * u[2],
                   axe[0] * u[1] - axe[1] * u[0]))
    if v is None:
        return []
    c = [float(x) for x in origine]
    r = float(rayon)
    d = 0.7071067811865476
    paires = []
    for w in (u, v, (u[0] * d + v[0] * d, u[1] * d + v[1] * d, u[2] * d + v[2] * d),
              (u[0] * d - v[0] * d, u[1] * d - v[1] * d, u[2] * d - v[2] * d)):
        paires.append([tuple(c[k] + r * w[k] for k in range(3)),
                       tuple(c[k] - r * w[k] for k in range(3))])
    return paires


def _rayon_face(face):
    r = face.get("radius_mm") if face else None
    if isinstance(r, (int, float)):
        return float(r)
    d = face.get("diameter_mm") if face else None
    return float(d) / 2.0 if isinstance(d, (int, float)) else None


def _callout88():
    """§88b : paramètre Callout de SelectByID2 en VARIANT VT_DISPATCH
    None — un None Python brut y provoque DISP_E_TYPEMISMATCH
    (terrain test3 : spike en erreur sur les 3 vues). Repli None."""
    try:
        import pythoncom
        from win32com.client import VARIANT
        return VARIANT(pythoncom.VT_DISPATCH, None)
    except Exception:
        return None


def _consomme_existant89(registre, cote, vues_coupe=None):
    """§89 : consomme une cote du planner contre le registre des
    cotes DÉJÀ sur le plan (classes/valeurs lues par
    _dims_existantes85) — créé par AutoDimension (§88) ou posé
    avant la session. Même sémantique que le pool §85/§86
    (multi-ensemble ±0,05 mm, croisement overall lin↔diam) ;
    None si le kind n'est pas consommable ou rien ne correspond.
    §115 : le chanfrein se consomme PAR CLASSE (sa valeur relue est
    l'angle x1000, incomparable au Ø d'embouchure du planner —
    sinon il était reposé en double) ; avec `vues_coupe`, une cote
    extérieure ne consomme pas une native de coupe (et inversement)
    — elle sera reposée dans la bonne vue (doctrine §113)."""
    if not isinstance(cote, dict) or not registre:
        return None
    _kind89 = str(cote.get("kind") or "")
    if _kind89 == "chamfer":
        for _i89, _e89 in enumerate(registre):
            if _e89 and _e89[0] == "chamfer":
                return registre.pop(_i89)
        return None
    _cl89 = _classe_cote85(cote)
    _v89 = cote.get("value_mm")
    if not _cl89 or not isinstance(_v89, (int, float)):
        return None
    _classes89 = [_cl89]
    if _kind89 == "overall":
        _classes89.append("diam" if _cl89 == "lin" else "lin")
    _cands89 = [(_i89, _e89) for _i89, _e89 in enumerate(registre)
                if _e89 and _e89[0] in _classes89
                and isinstance(_e89[1], (int, float))
                and abs(float(_e89[1]) - float(_v89)) <= 0.05]
    if not _cands89:
        return None
    if vues_coupe is not None:
        _interieur89 = bool(cote.get("section_only")) or bool(cote.get("interne"))
        _pref89 = [(_i89, _e89) for _i89, _e89 in _cands89
                   if (str(_e89[2]) in vues_coupe) == _interieur89]
        if not _pref89:
            # §118 (terrain journal-8 : R1 natif gardé en coupe RD17,
            # puis R1 du planner reposé en coupe RD6 = doublon
            # signalé par l'analyseur) : pour les Ø/R, le poseur vise
            # lui-même la coupe quand aucune vue axiale n'existe
            # (§114 coupe_defaut) — refuser la native de coupe
            # provoque le doublon. Les linéaires (tronçons) gardent
            # le refus : la repose hors coupe reste voulue (§115).
            if _cl89 not in ("diam", "radius"):
                return None
        else:
            _cands89 = _pref89
    return registre.pop(_cands89[0][0])


# ---------------------------------------------------------------------------
# §92 : pipeline natif EN OPT-IN depuis §117 (ALICE_SPIKE_AUTODIM=1
# seul ; décision utilisateur après bilan spike §91 puis reversal
# terrain test2 §§109-116) — AutoDimension d'abord, suppression des
# redondances/surcotations TOUTES VUES (chaînes du planner : segments
# consécutifs + encombrement), réanalyse implicite (registre rafraîchi),
# puis pose des seuls manques. Une cote existante n'est supprimée que si
# la couverture de sa chaîne reste complète sans elle (tous ses
# tronçons présents sur le plan, toutes vues confondues) : la
# suppression ne crée jamais de sous-cotation.
# ---------------------------------------------------------------------------

_SEGMENTS92 = ("position", "spacing", "turned_segment")
_PROTEGEES92 = ("shoulder_pos", "pocket_depth", "pocket_size",
                "pocket_gap", "slot_width")


def _spike_defaut92() -> bool:
    """§117 BASE SAINE (reversal du défaut §92, décision utilisateur
    terrain test2 : « même en repartant propre, les cotes insérées
    sont n'importe quoi ») : AutoDimension n'est PLUS jamais
    automatique — il crée des chaînes baseline illisibles (radiales
    en coupe, doublons inter-vues) que sept runs de suppression
    (§§109-115) n'ont jamais fini de rattraper. La base saine est
    la pose déterministe du planner seule (chaque cote choisie sur
    les entités de la vue, valeur relue, supprimée si fausse).
    AutoDimension reste joignable en OPT-IN explicite uniquement :
    ALICE_SPIKE_AUTODIM=1 (pipeline §92 complet de poser_cotes),
    ou outil `autodimension` de Cotation 3 à la demande du LLM.
    Nom conservé : point de branchement unique (main, outil LLM)."""
    return os.environ.get("ALICE_SPIKE_AUTODIM", "") == "1"


def _chaines_plan92(plan):
    """Chaînes linéaires du planner : {axe: {'segments': [...],
    'positions': [...], 'overall': valeur|None}} + valeurs protégées
    (cotes autonomes du planner — épaulements, poches, largeurs :
    jamais supprimées) + section de profilé écartée (§100) PAR AXE
    (§104 : ``lin_axes`` = [(axe, valeur)]) et bords d'usinage §104
    (``bords`` = [(axe, bord, centre, overall|None)] : positions
    centre±rayon des Ø du planner, depuis les deux datums — un Ø
    est défini par son centre et son Ø, pas par ses bords).
    """
    chaines = {}
    protegees = []
    _bnd109 = {}  # §109 : coordonnées axiales des frontières de tronçons tournés
    for _c in (plan or {}).get("dimensions") or []:
        if not isinstance(_c, dict):
            continue
        _kind = str(_c.get("kind") or "")
        _val = _c.get("value_mm")
        _axe = str(_c.get("axis") or "")
        if not isinstance(_val, (int, float)) or not _axe:
            continue
        _val = float(_val)
        if _kind in _SEGMENTS92:
            _ch = chaines.setdefault(_axe, {"segments": [], "positions": [], "overall": None})
            _ch["segments"].append(_val)
            if _kind == "position":
                _ch["positions"].append(_val)
            if _kind == "turned_segment":
                # §109 : frontières axiales (points_mm modèle) ->
                # positions cumulées depuis l'extrémité min (règle 5').
                _mi109 = ((plan.get("frame") or {}).get("model_axes_for_local") or {}).get(_axe)
                for _pt109 in _c.get("points_mm") or []:
                    if isinstance(_mi109, int) and isinstance(_pt109, (list, tuple)) and len(_pt109) == 3 \
                            and isinstance(_pt109[_mi109], (int, float)):
                        _bnd109.setdefault(_axe, set()).add(round(float(_pt109[_mi109]), 3))
        elif _kind == "overall" and _classe_cote85(_c) == "lin":
            chaines.setdefault(_axe, {"segments": [], "positions": [], "overall": None})["overall"] = _val
        elif _kind in _PROTEGEES92:
            protegees.append(_val)
    for _axe109, _coords109 in _bnd109.items():
        _ch109 = chaines.get(_axe109)
        if _ch109 and _ch109["overall"] is not None and _coords109:
            _mn109 = min(_coords109)
            for _o109 in sorted(round(_c109 - _mn109, 3) for _c109 in _coords109):
                if 0.05 < _o109 < _ch109["overall"] - 0.05 \
                        and not any(abs(_o109 - _p109) <= 0.05 for _p109 in _ch109["positions"]):
                    _ch109["positions"].append(_o109)
    profil100 = {"lin": [], "radius": [], "lin_axes": [], "bords": [], "slot_radii": [], "stations": {}}  # §100/§104/§105 : section de profilé + rayons de rainure écartés ; §110 : stations axiales des tronçons tournés
    for _axe110, _coords110 in _bnd109.items():
        if not _coords110:
            continue
        _mn110 = min(_coords110)
        _offs110 = {round(_c110 - _mn110, 3) for _c110 in _coords110}
        _ch110 = chaines.get(_axe110)
        if _ch110 and _ch110["overall"] is not None:
            _offs110.add(round(float(_ch110["overall"]), 3))
        profil100["stations"][_axe110] = sorted(_offs110)
    for _c in (plan or {}).get("profile_section_dims") or []:
        if not isinstance(_c, dict):
            continue
        _k100 = str(_c.get("kind") or "")
        _v100 = _c.get("value_mm")
        _a100 = str(_c.get("axis") or "")
        if not isinstance(_v100, (int, float)):
            continue
        if _k100 == "radius":
            profil100["radius"].append(float(_v100))
        elif _k100 in ("overall", "shoulder_pos", "position", "spacing"):  # §102/§103 : positions et écarts de section
            profil100["lin"].append(float(_v100))
            profil100["lin_axes"].append((_a100, float(_v100)))
    # §104 : bords centre±rayon des diamètres du planner (même entité
    # qu'une position de centre) — positions natives des bords du trou
    # depuis les deux datums (terrain test1 : 75/105 depuis le haut,
    # centre couvert par le 90 natif).
    _sizes104 = (((plan or {}).get("frame") or {}).get("sizes_local_mm") or {})
    _dims104 = [_c104 for _c104 in (plan or {}).get("dimensions") or [] if isinstance(_c104, dict)]
    for _d104 in _dims104:
        if str(_d104.get("kind") or "") not in ("diameter", "diameter_profil"):
            continue
        _vd104 = _d104.get("value_mm")
        _ent104 = set(_d104.get("entities") or [])
        if not isinstance(_vd104, (int, float)) or not _ent104:
            continue
        _r104 = abs(float(_vd104)) / 2.0
        for _p104 in _dims104:
            if str(_p104.get("kind") or "") != "position":
                continue
            if not (_ent104 & set(_p104.get("entities") or [])):
                continue
            _vp104, _ap104 = _p104.get("value_mm"), str(_p104.get("axis") or "")
            if not isinstance(_vp104, (int, float)) or not _ap104:
                continue
            _O104 = _sizes104.get(_ap104)
            _O104 = float(_O104) if isinstance(_O104, (int, float)) else None
            for _bord104 in (float(_vp104) - _r104, float(_vp104) + _r104):
                if _bord104 > 0.05:
                    profil100["bords"].append((_ap104, _bord104, float(_vp104), _O104))
                if _O104 is not None and _O104 - _bord104 > 0.05:
                    profil100["bords"].append((_ap104, _O104 - _bord104, float(_vp104), _O104))
    rayons100 = [float(_c.get("value_mm"))
                 for _c in (plan or {}).get("dimensions") or []
                 if isinstance(_c, dict) and _c.get("kind") == "radius"
                 and isinstance(_c.get("value_mm"), (int, float))]
    # §105 : demi-largeurs de rainure du planner — les rayons natifs
    # des bouts de rainure (2×R4 terrain) sont remplacés par la cote
    # de largeur (demande utilisateur, test1).
    profil100["slot_radii"] = [abs(float(_c.get("value_mm"))) / 2.0
                               for _c in (plan or {}).get("dimensions") or []
                               if isinstance(_c, dict) and _c.get("kind") == "slot_width"
                               and isinstance(_c.get("value_mm"), (int, float))]
    return chaines, protegees, profil100, rayons100



def _pas_filet111(cote):
    """§111 : pas d'un filetage métrique du planner — `pitch_mm` si
    fourni, sinon le pas lu dans la désignation (« M4x0.7 » -> 0,7).
    None si illisible (filetages G/B : règle foret non appliquée)."""
    _p = (cote or {}).get("pitch_mm")
    if isinstance(_p, (int, float)) and float(_p) > 0:
        return float(_p)
    _m = re.match(r"\s*[A-Za-z]+\d+(?:[.,]\d+)?\s*[x\u00d7]\s*(\d+(?:[.,]\d+)?)",
                  str((cote or {}).get("designation") or ""))
    if _m:
        try:
            return float(_m.group(1).replace(",", "."))
        except Exception:
            return None
    return None


def _cibles_suppression92(plan, existantes, natif_seul=False, coupe_noms=None, hors_coupe=False, face_axiale=False):
    """Indices (dans `existantes`) des cotes linéaires redondantes —
    règles §92, toutes vues confondues. `existantes` =
    [[classe, valeur, vue, axe_local|None], ...] (axe §104, None =
    illisible -> repli valeur seule historique) :
    0. (§100/§104) cote de section de profilé écartée par le planner,
       PAR AXE quand l'axe natif est lu (terrain test1 : le 140 de la
       coupe = hauteur de section, le 140 de dessous = position
       légitime d'axe X — même valeur, axes différents) ;
    0b. (§104) bord centre±rayon d'un Ø du planner, seulement si le
       centre est couvert nativement (terrain : 75/105, centre par 90) ;
    1. encombrement d'un axe dont TOUS les segments sont présents ;
    2. somme de tronçons consécutifs dont tous les tronçons sont présents ;
    3. copie excédentaire d'un segment déjà couvert (doublon inter-vues) ;
    5'. (§107, corrige §104) datum opposé redondant : si
       l'encombrement O et la position p sont présents, la copie
       O-p (même point coté depuis l'autre bord) part — on garde
       encombrement + positions depuis UN datum (terrain : 210
       gardé avec 30, 180 supprimé ; §104 supprimait le 210, que
       l'analyseur réclame ensuite en erreur).
    Jamais : une valeur autonome du planner (protégée), une valeur
    gardée du même axe, ni l'encombrement d'un axe incomplet (sauf
    règle 5, qui exige la couverture des deux bords). Tolérances :
    segment ±0,05 mm, somme ±0,1 mm. Pure — testable hors COM."""
    _chaines, _protegees, _profil100, _rayons100 = _chaines_plan92(plan)
    if not _chaines and not _profil100["lin"] and not _profil100["radius"] \
            and not _profil100.get("bords") and not _profil100.get("slot_radii"):
        return []
    _tol_seg, _tol_somme = 0.05, 0.1

    def _axe_de(_e):
        try:
            return _e[3] if _e is not None and len(_e) > 3 else None
        except Exception:
            return None

    def _valeur_dans(_v, _vals):
        return any(abs(_v - _p) <= _tol_seg for _p in _vals)

    # Affectation gloutonne des segments attendus aux cotes existantes :
    # même axe d'abord (§104), puis axe inconnu, puis repli tout axe.
    _assign = {}   # (axe, idx_segment) -> indice dans existantes
    _pris = set()
    for _axe, _ch in _chaines.items():
        for _i, _v in enumerate(_ch["segments"]):
            _trouve = None
            for _passe in (0, 1, 2):
                for _j, _e in enumerate(existantes):
                    if _j in _pris or not _e or _e[0] != "lin":
                        continue
                    _ax = _axe_de(_e)
                    if _passe == 0 and _ax != _axe:
                        continue
                    if _passe == 1 and _ax is not None and _ax != _axe:
                        continue
                    if abs(float(_e[1]) - _v) <= _tol_seg:
                        _trouve = _j
                        break
                if _trouve is not None:
                    break
            if _trouve is not None:
                _assign[(_axe, _i)] = _trouve
                _pris.add(_trouve)

    def _couvert(_axe):
        _segs = _chaines[_axe]["segments"]
        return bool(_segs) and all((_axe, _i) in _assign for _i in range(len(_segs)))

    _valeurs_segments = [_v for _ch in _chaines.values() for _v in _ch["segments"]]

    def _protegee(_v):
        return _valeur_dans(_v, _protegees)

    def _overall_porteur(_v, _ax_c=None):
        for _axe, _ch in _chaines.items():
            if _ax_c and _axe != _ax_c:
                continue
            if _ch["overall"] is not None and not _couvert(_axe) \
                    and abs(_v - _ch["overall"]) <= _tol_somme:
                return True
        return False

    def _garde_pour(_ax_c):
        if _ax_c:
            _vals = list(_protegees)
            _ch = _chaines.get(_ax_c)
            if _ch:
                _vals += _ch["segments"]
                if _ch["overall"] is not None:
                    _vals.append(_ch["overall"])
            return _vals
        return list(_valeurs_segments) + list(_protegees) + [
            _ch["overall"] for _ch in _chaines.values() if _ch["overall"] is not None]

    def _present(_v, _axe, _excl):
        """(indice, axe) d'une cote lin existante ≈ _v, hors _excl :
        même axe ou axe inconnu d'abord, repli tout axe. (None, None)
        si absente."""
        for _passe in (0, 1):
            for _j, _e in enumerate(existantes):
                if _j == _excl or not _e or _e[0] != "lin":
                    continue
                _ax = _axe_de(_e)
                if _passe == 0 and _ax is not None and _axe is not None and _ax != _axe:
                    continue
                if abs(float(_e[1]) - _v) <= _tol_seg:
                    return (_j, _ax)
        return (None, None)

    _lin_axes = _profil100.get("lin_axes") or []
    # §109 : doublons de Ø entre vues (terrain test2 : Ø15 en face ET
    # en coupe). Copies autorisées = cotes Ø du planner de même valeur
    # (min 1) ; les suivantes (ordre des vues) sont supprimées.
    _nb_diam109 = {}
    _dims109 = [_c109 for _c109 in (plan or {}).get("dimensions") or [] if isinstance(_c109, dict)]
    for _c109 in _dims109:
        _k109 = str(_c109.get("kind") or "")
        _v109 = _c109.get("value_mm")
        if not isinstance(_v109, (int, float)):
            continue
        if _k109 in ("diameter", "diameter_profil") or \
                (_k109 == "overall" and _classe_cote85(_c109) == "diam"):
            _nb_diam109[round(float(_v109), 3)] = _nb_diam109.get(round(float(_v109), 3), 0) + 1
    # §111 : foret de taraudage et nominal de filetage extérieur.
    # Le diamètre de perçage avant taraudage ne se cote JAMAIS (il est
    # défini par la désignation du filetage, terrain test2 : Ø3,3 du
    # M4x0,7) ; le nominal extérieur (Ø6 du M6) est remplacé par
    # l'appel de filetage posé par l'exception §111 (ou la pipeline
    # complète) — jamais deux cotes du même cylindre.
    _forets111 = []
    _nom_ext111 = []
    for _c111 in _dims109:
        if str(_c111.get("kind") or "") != "thread":
            continue
        _nom111 = _c111.get("nominal_mm")
        if not isinstance(_nom111, (int, float)):
            continue
        if _c111.get("interne"):
            _pas111 = _pas_filet111(_c111)
            if _pas111:
                _forets111.append(round(float(_nom111) - _pas111, 3))
        elif _c111.get("interne") is False:
            _nom_ext111.append(round(float(_nom111), 3))
    # §112 : Ø d'embouchure de chanfrein (valeur planner) — le Ø natif
    # sur le cercle de chanfrein est défini par le chanfrein lui-même
    # (inutile) ; doublons de cotes de chanfrein (deux faces de la
    # même dépouille en coupe) au-delà du nombre planner.
    _chamf112 = [round(float(_c112["value_mm"]), 3) for _c112 in _dims109
                 if str(_c112.get("kind") or "") == "chamfer"
                 and isinstance(_c112.get("value_mm"), (int, float))]
    _nb_chamf112 = len(_chamf112)
    # §113 (demande utilisateur) : doctrine coupe/extérieur en
    # natif-seul — une cote EXTÉRIEURE native située dans une vue en
    # coupe (alors qu'une vue non coupée existe) est supprimée si le
    # planner la couvre (elle sera reposée hors coupe par le
    # mini-plan extérieurs) ; une valeur aussi portée par l'intérieur
    # (tronçon intérieur de même longueur) est gardée — pas de
    # sous-cotation. L'intérieur reste en coupe, jamais touché ici.
    _ext_diam113 = [round(float(_c113["value_mm"]), 3) for _c113 in _dims109
                    if str(_c113.get("kind") or "") in ("diameter", "diameter_profil")
                    and not _c113.get("section_only")
                    and isinstance(_c113.get("value_mm"), (int, float))]
    _ext_r113 = [round(float(_c113["value_mm"]), 3) for _c113 in _dims109
                 if str(_c113.get("kind") or "") == "radius"
                 and isinstance(_c113.get("value_mm"), (int, float))]
    _ext_lin113 = [(round(float(_c113["value_mm"]), 3), str(_c113.get("axis") or ""))
                   for _c113 in _dims109
                   if str(_c113.get("kind") or "") in ("overall", "turned_segment", "position", "shoulder_pos")
                   and not _c113.get("section_only")
                   and isinstance(_c113.get("value_mm"), (int, float))]
    _int_lin113 = [round(float(_c113["value_mm"]), 3) for _c113 in _dims109
                   if str(_c113.get("kind") or "") == "turned_segment"
                   and _c113.get("section_only")
                   and isinstance(_c113.get("value_mm"), (int, float))]
    # §115 : rayons (distance transverse max des points) des tronçons
    # extérieurs/intérieurs du planner — la signature radiale d'une
    # native linéaire tranche l'ambiguïté de valeur (les deux « 5 »).
    _idx_r115, _centre_r115 = _axe_tourne_et_centre(plan)
    _rayons_ext115, _rayons_int115 = [], []
    if _idx_r115 is not None and _centre_r115 is not None:
        _trans_r115 = [k for k in range(3) if k != _idx_r115]
        for _c115 in _dims109:
            if str(_c115.get("kind") or "") != "turned_segment":
                continue
            _pr115 = []
            for _src115 in (_c115.get("points_mm"), *[_v for _v in (_c115.get("points_variantes_mm") or [])]):
                if isinstance(_src115, (list, tuple)):
                    for _p115 in _src115:
                        if isinstance(_p115, (list, tuple)) and len(_p115) >= 3 \
                                and all(isinstance(_p115[k], (int, float)) for k in range(3)):
                            _pr115.append(_p115)
            if not _pr115:
                continue
            _ray115 = max(math.hypot(float(_p115[_trans_r115[0]]) - _centre_r115[_trans_r115[0]],
                                     float(_p115[_trans_r115[1]]) - _centre_r115[_trans_r115[1]])
                          for _p115 in _pr115)
            (_rayons_int115 if _c115.get("section_only") else _rayons_ext115).append(round(float(_ray115), 3))
    # §109 : cotes radiales LINÉAIRES en tournage — l'AutoDimension de
    # coupe les crée en positions depuis la silhouette (14, 12.5, 9.7…)
    # alors que la pièce tournée se cote en Ø. Valeurs suspectes :
    # (O±D)/2 et D/2 pour O = encombrement radial, D = Ø planner/natif.
    _tourn109 = str((plan or {}).get("type_piece") or "") == "tournage" or any(
        str(_c.get("kind") or "") in ("turned_segment", "diameter_profil") for _c in _dims109)
    _radiales109 = set()
    _axial109 = "X"
    if _tourn109:
        _comptes_ax109 = {}
        for _c109 in _dims109:
            if str(_c109.get("kind") or "") == "turned_segment":
                _a109 = str(_c109.get("axis") or "")
                _comptes_ax109[_a109] = _comptes_ax109.get(_a109, 0) + 1
        if _comptes_ax109:
            _axial109 = max(_comptes_ax109, key=lambda _a: _comptes_ax109[_a])
        _diams109 = set(_nb_diam109) | {round(float(_e[1]), 3) for _e in existantes
                                        if _e and _e[0] == "diam" and isinstance(_e[1], (int, float))}
        _sizes109 = (((plan or {}).get("frame") or {}).get("sizes_local_mm") or {})
        for _axr109, _sz109 in _sizes109.items():
            if _axr109 == _axial109 or not isinstance(_sz109, (int, float)):
                continue
            for _D109 in _diams109:
                for _cand109 in ((_sz109 + _D109) / 2.0, abs(_sz109 - _D109) / 2.0, _D109 / 2.0):
                    if _cand109 > 0.05:
                        _radiales109.add(round(_cand109, 3))
    # §110 : valeurs axiales exploitables d'un tournage — segments,
    # positions, encombrement, protégées et DIFFS DE STATIONS
    # (frontières axiales des tronçons, offsets 0..overall). Une cote
    # hors de cet ensemble n'est rattachée à aucune station réelle.
    _stations109 = ((_profil100.get("stations") or {}).get(_axial109) or []) if _tourn109 else []
    _diffs109 = {round(abs(_a109 - _b109), 3)
                 for _i109, _a109 in enumerate(_stations109)
                 for _b109 in _stations109[_i109 + 1:]}
    _axial_garde109 = list(_protegees) + list(_diffs109)
    _ch_ax109 = _chaines.get(_axial109) or {}
    _axial_garde109 += list(_ch_ax109.get("segments") or [])
    _axial_garde109 += list(_ch_ax109.get("positions") or [])
    if _ch_ax109.get("overall") is not None:
        _axial_garde109.append(_ch_ax109["overall"])
    _sizes_rad109 = [float(_v109) for _k109, _v109 in
                     ((((plan or {}).get("frame") or {}).get("sizes_local_mm") or {}).items())
                     if _k109 != _axial109 and isinstance(_v109, (int, float))]
    def _ext_lin_couverte113(_v113, _ax113, _sig113=None):
        # §113 : couverte = valeur d'encombrement/tronçon extérieur du
        # planner OU station axiale dérivée de ses tronçons (§110) —
        # jamais une valeur aussi portée par un tronçon intérieur.
        # §115 : la signature radiale (générateur attaché) tranche
        # l'ambiguïté : rattachée à un rayon extérieur -> couverte ;
        # à un rayon intérieur -> jamais supprimée ici.
        if _sig113 is not None and _rayons_ext115 and _rayons_int115:
            _sig_ext115 = _valeur_dans(float(_sig113), _rayons_ext115)
            _sig_int115 = _valeur_dans(float(_sig113), _rayons_int115)
            if _sig_ext115 and not _sig_int115:
                return True
            if _sig_int115 and not _sig_ext115:
                return False
        if _valeur_dans(_v113, _int_lin113):
            return False
        if _stations109 and _valeur_dans(_v113, _stations109):
            return True
        if _axial_garde109 and _valeur_dans(_v113, _axial_garde109):
            return True  # §113 : locateur axial dérivé des tronçons (7, 15 terrain) — les tronçons reposés hors coupe le couvrent
        return any(abs(_ve113 - _v113) <= _tol_seg and (not _axe113 or _ax113 is None or _axe113 == _ax113)
                   for _ve113, _axe113 in _ext_lin113)
    _cibles = []
    for _j, _e in enumerate(existantes):
        if _e and _e[0] == "lin" and natif_seul and hors_coupe and _e[2] in (coupe_noms or set()) \
                and _ext_lin_couverte113(float(_e[1]), _axe_de(_e), _e[4] if len(_e) > 4 else None):
            _cibles.append(_j)  # §115 : linéaire extérieure en coupe (signature radiale décisive) — même si segment affecté (_pris), elle sera reposée hors coupe par le mini-plan extérieurs
            continue
        if _j in _pris or not _e:
            continue
        if _e[0] == "radius":  # §100 : rayon de section du profilé (congés) ; §105 : bout de rainure (remplacé par la largeur)
            _v = float(_e[1])
            if (_valeur_dans(_v, _profil100["radius"])
                    or _valeur_dans(_v, _profil100.get("slot_radii") or [])) \
                    and not _valeur_dans(_v, _rayons100):
                _cibles.append(_j)
            elif natif_seul and hors_coupe and face_axiale and _e[2] in (coupe_noms or set()) \
                    and _valeur_dans(_v, _ext_r113):  # §125 : idem Ø (§113 strict) (vue axiale requise)
                _cibles.append(_j)  # §113 : rayon extérieur en coupe -> reposé hors coupe
            continue
        if _e[0] == "diam":  # §109 : doublon de Ø entre vues
            _v = float(_e[1])
            # §110 : Ø dérivé non coté par le planner — tangente de
            # congé (terrain test2 : Ø13 = Ø15 - 2xR1, défini par le
            # Ø15 et le R1 déjà sur le plan) -> inutile. Un vrai
            # cylindre Ø13 serait dans les Ø attendus du planner.
            if _valeur_dans(_v, _forets111) and not _valeur_dans(_v, list(_nb_diam109)):
                _cibles.append(_j)  # §111 : foret avant taraudage, jamais coté
                continue
            if _valeur_dans(_v, _nom_ext111) and not _valeur_dans(_v, list(_nb_diam109)):
                _cibles.append(_j)  # §111 : nominal extérieur remplacé par l'appel M6
                continue
            if natif_seul and _valeur_dans(_v, _chamf112):  # §112 borné natif-seul : en Cotation 2 le planner repose la gorge, la passe « après pose » ne doit pas la re-supprimer
                _cibles.append(_j)  # §112 : Ø entre chanfreins d'entrée, défini par le chanfrein (inutile)
                continue
            if natif_seul and hors_coupe and face_axiale and _e[2] in (coupe_noms or set()) \
                    and _valeur_dans(_v, _ext_diam113):  # §114 : Ø extérieur en coupe seulement si une vue axiale permet de le reposer hors coupe (sinon la coupe est sa place)
                _cibles.append(_j)  # §113 : Ø extérieur en coupe -> reposé hors coupe
                continue
            if _tourn109 and _rayons100 \
                    and not _valeur_dans(_v, list(_nb_diam109)) \
                    and any(abs(_v - (_O110 - 2.0 * _r110)) <= _tol_seg
                            for _O110 in _sizes_rad109 for _r110 in _rayons100):
                _cibles.append(_j)
                continue
            _copies109 = [_j2 for _j2, _e2 in enumerate(existantes)
                          if _e2 and _e2[0] == "diam" and isinstance(_e2[1], (int, float))
                          and abs(float(_e2[1]) - _v) <= _tol_seg]
            _aut109 = max(1, sum(_n109 for _pv109, _n109 in _nb_diam109.items()
                                 if abs(_pv109 - _v) <= _tol_seg))
            if _j in _copies109[_aut109:]:
                _cibles.append(_j)
            continue
        if _e[0] == "chamfer" and natif_seul and hors_coupe and face_axiale and _e[2] in (coupe_noms or set()) and _chamf112:  # §114 : idem (vue axiale requise)
            _cibles.append(_j)  # §113 : chanfrein extérieur en coupe -> reposé hors coupe
            continue
        if _e[0] == "chamfer":  # §112 : doublon de chanfrein (même dépouille des 2 côtés en coupe)
            _v = float(_e[1])
            _copies112 = [_j2 for _j2, _e2 in enumerate(existantes)
                          if _e2 and _e2[0] == "chamfer" and isinstance(_e2[1], (int, float))
                          and abs(float(_e2[1]) - _v) <= _tol_seg]
            _nb_near112 = sum(1 for _m112 in _chamf112 if abs(_m112 - _v) <= _tol_seg)
            if _j in _copies112[max(1, _nb_near112):]:
                _cibles.append(_j)
            continue
        if _e[0] != "lin":
            continue
        _v = float(_e[1])
        _ax_c = _axe_de(_e)
        if natif_seul and hors_coupe and _e[2] in (coupe_noms or set()) \
                and _ext_lin_couverte113(_v, _ax_c, _e[4] if len(_e) > 4 else None):  # §115 : signature radiale
            _cibles.append(_j)  # §113 : longueur/position extérieure en coupe -> reposée hors coupe
            continue
        if _protegee(_v):
            continue
        _porteur = _overall_porteur(_v, _ax_c)
        _garde = _garde_pour(_ax_c)
        if _tourn109 and _valeur_dans(_v, _radiales109) and not _valeur_dans(_v, _garde):
            # §109/§110 : radiale doublant un Ø. Axe radial lu -> sûr ;
            # axe illisible (terrain test2 §110 : 8/26 lus) -> sûr
            # seulement si la valeur n'est AUCUNE valeur axiale gardée
            # (segment/position/station) : sinon elle peut être axiale.
            if (_ax_c and _ax_c != _axial109) or \
                    (not _ax_c and not _valeur_dans(_v, _axial_garde109)):
                _cibles.append(_j)
                continue
        if _tourn109 and _stations109 and not _porteur \
                and (not _ax_c or _ax_c == _axial109) \
                and not _valeur_dans(_v, _axial_garde109):
            # §110 : axiale hors stations (terrain test2 : 6,5 centre
            # de congé, 7,491 pointe de forêt, 14,2 tangente) — ne
            # correspond à aucune station du profil, inexploitable.
            # Les diffs de stations et segments restent gardés : la
            # couverture axiale ne peut pas régresser.
            _cibles.append(_j)
            continue
        if not _porteur:
            if _ax_c:
                _pvals = [_vv for (_aa, _vv) in _lin_axes if _aa == _ax_c]
            else:
                _pvals = list(_profil100["lin"])
            if _valeur_dans(_v, _pvals) and not _valeur_dans(_v, _garde):
                _cibles.append(_j)  # 0. section de profilé (par axe si lu)
                continue
            _bord_sup = False  # 0b. bords centre±rayon (centre couvert requis)
            for (_ba, _bord, _centre, _O) in _profil100.get("bords") or []:
                if _ax_c and _ba != _ax_c:
                    continue
                if not _valeur_dans(_v, [_bord]) or _valeur_dans(_v, _garde):
                    continue
                _j1, _a1 = _present(_centre, _ba, _j)
                _j2, _a2 = (None, None)
                if _j1 is None and _O is not None:
                    _j2, _a2 = _present(_O - _centre, _ba, _j)
                if _j1 is not None or _j2 is not None:
                    _bord_sup = True
                    break
            if _bord_sup:
                _cibles.append(_j)
                continue
        _sup = False
        for _axe, _ch in _chaines.items():
            if _ax_c and _axe != _ax_c:
                continue
            _segs = _ch["segments"]
            if _ch["overall"] is not None and _couvert(_axe) \
                    and abs(sum(_segs) - _ch["overall"]) <= _tol_somme \
                    and abs(_v - _ch["overall"]) <= _tol_somme:  # §101 : somme exigée
                _sup = True  # 1. encombrement redondant (chaîne complète)
                break
            for _d in range(len(_segs)):  # 2. cumulées de tronçons consécutifs
                _s = 0.0
                for _f in range(_d, len(_segs)):
                    _s += _segs[_f]
                    if _f > _d and abs(_v - _s) <= _tol_somme and \
                            all((_axe, _k) in _assign for _k in range(_d, _f + 1)):
                        _sup = True
                        break
                if _sup:
                    break
            if _sup:
                break
            if _ch["overall"] is not None:
                # 5'. datum opposé : candidat ≈ overall - p alors que
                # l'encombrement et p sont présents -> le candidat part
                # (axe lu sur au moins une des trois cotes — sinon le
                # repli valeur seule confondrait les axes, §101).
                for _p in _ch.get("positions") or []:
                    _opp = _ch["overall"] - _p
                    if _p <= _tol_seg or _opp <= _tol_seg:
                        continue
                    if abs(_v - _opp) > _tol_somme or _valeur_dans(_v, _garde):
                        continue
                    _jo, _ao = _present(_ch["overall"], _axe, _j)
                    _j1, _a1 = _present(_p, _axe, _j)
                    _connu = (_ax_c == _axe) or (_ao == _axe) or (_a1 == _axe)
                    if _connu and _jo is not None and _j1 is not None and _j1 != _jo:
                        _sup = True
                        break
                if _sup:
                    break
        if not _sup and not _valeur_dans(_v, _profil100["lin"]):
            if _ax_c:
                _segs_c = [_s for _a2, _ch2 in _chaines.items() if _a2 == _ax_c
                           for _s in _ch2["segments"]]
            else:
                _segs_c = _valeurs_segments
            if any(abs(_v - _s) <= _tol_seg for _s in _segs_c):
                _sup = True  # 3. copie excédentaire (§101/§104 : jamais si section de profilé)
        if _sup:
            _cibles.append(_j)
    return _cibles



def _axe_local_cote92(type2, vue, inv_axes):
    """§104 : axe local (X/Y/Z du planner) d'une cote native depuis
    son type feuille (11 = horizontale, 12 = verticale) et la
    matrice de la vue (direction modèle de l'axe feuille mesuré,
    lecture lignes ou colonnes selon le mode de projection calibré
    §69). None si illisible (Type2 autre, matrice absente) : la
    suppression retombe alors sur le matching par valeur (§92-§103).
    """
    try:
        _t = int(type2)
    except Exception:
        return None
    if _t == 11:
        _rang = 0
    elif _t == 12:
        _rang = 1
    else:
        return None
    _mtv = (vue or {}).get("mtv") or []
    if len(_mtv) < 9:
        return None
    try:
        if "transpose" in str((vue or {}).get("mode_projection") or ""):
            _vec = [float(_mtv[_rang]), float(_mtv[_rang + 3]), float(_mtv[_rang + 6])]
        else:
            _vec = [float(_mtv[3 * _rang]), float(_mtv[3 * _rang + 1]), float(_mtv[3 * _rang + 2])]
    except Exception:
        return None
    _k = max(range(3), key=lambda i: abs(_vec[i]))
    if abs(_vec[_k]) < 0.5:
        return None
    return (inv_axes or {}).get(_k)


def _point_mm92(obj):
    """Point modèle (mm) d'un sommet : IVertex.GetPoint (mètres)."""
    if obj is None:
        return None
    _vals = _valeurs(_com_get(obj, "GetPoint")[0])
    if _vals is None or len(_vals) < 3:
        return None
    try:
        return [float(_vals[k]) * 1000.0 for k in range(3)]
    except Exception:
        return None


def _point_entite92(ent):
    """Point représentatif (mm) d'une entité attachée à une cote :
    milieu des extrémités pour une arête (IEdge -> IVertex ->
    GetPoint, pattern du probe), le point pour un sommet. None si
    illisible (face, silhouette...)."""
    if ent is None:
        return None
    _pts = []
    for _nom in ("GetStartVertex", "GetEndVertex"):
        _v, _e = _com_get(ent, _nom)
        if _e is None and _v is not None:
            _p = _point_mm92(_cast(_v, "IVertex") or _v)
            if _p is not None:
                _pts.append(_p)
    if _pts:
        return [sum(_p[k] for _p in _pts) / len(_pts) for k in range(3)]
    return _point_mm92(_cast(ent, "IVertex") or ent)


def _axe_depuis_points92(points, valeur_mm, inv_axes):
    """§105 : axe local d'une cote linéaire déduit des points
    représentatifs de ses deux premières entités attachées (datum,
    mesurée) : l'écart dominant doit égaler la valeur de la cote
    (sinon illisible -> None, repli valeur seule). Le type feuille
    Type2 ne distingue pas H/V sur SW2026 (rend 2 partout, terrain
    §104 : « axes locaux lus : 0/25 ») — les entités sont la source
    fiable (l'analyseur les lit déjà)."""
    if not points or len(points) < 2:
        return None
    try:
        _p0, _p1 = points[0], points[1]
        _d = [abs(float(_p1[k]) - float(_p0[k])) for k in range(3)]
        _val = abs(float(valeur_mm))
    except Exception:
        return None
    _k = max(range(3), key=lambda i: _d[i])
    if _d[_k] <= 0.05:
        return None
    if abs(_d[_k] - _val) > max(0.5, 0.02 * _val):
        return None
    return (inv_axes or {}).get(_k)


def _axe_tourne_et_centre(plan):
    """§115 : (idx_modele, centre) de l'axe de tournage du planner —
    axe dominant des tronçons tournés et centre transverse déduit de
    leurs points (milieu min/max). (None, None) si indéterminable."""
    _comptes115 = {}
    _pts115 = []
    for _c115 in ((plan or {}).get("dimensions") or []):
        if not isinstance(_c115, dict) or str(_c115.get("kind") or "") != "turned_segment":
            continue
        _a115 = str(_c115.get("axis") or "")
        _comptes115[_a115] = _comptes115.get(_a115, 0) + 1
        for _src115 in (_c115.get("points_mm"), *[_v for _v in (_c115.get("points_variantes_mm") or [])]):
            if isinstance(_src115, (list, tuple)):
                for _p115 in _src115:
                    if isinstance(_p115, (list, tuple)) and len(_p115) >= 3 \
                            and all(isinstance(_p115[k], (int, float)) for k in range(3)):
                        _pts115.append(_p115)
    if not _comptes115 or not _pts115:
        return None, None
    _axloc115 = max(_comptes115, key=lambda _a: _comptes115[_a])
    _idx115 = (((plan or {}).get("frame") or {}).get("model_axes_for_local") or {}).get(_axloc115)
    if not isinstance(_idx115, int) or not (0 <= _idx115 <= 2):
        return None, None
    _centre115 = [0.0, 0.0, 0.0]
    for _k115 in range(3):
        if _k115 == _idx115:
            continue
        _vals115 = [float(_p115[_k115]) for _p115 in _pts115]
        _centre115[_k115] = (min(_vals115) + max(_vals115)) / 2.0
    return _idx115, tuple(_centre115)


def _dims_objets92(vues, plan=None):
    """Comme _dims_existantes85 mais garde l'objet IDisplayDimension
    (suppression §92) + axe local lu (§104) :
    [[classe, valeur, vue, disp, axe|None], ...]."""
    _inv = {}
    for _loc, _idx in (((plan or {}).get("frame") or {}).get("model_axes_for_local") or {}).items():
        try:
            _inv[int(_idx)] = _loc
        except Exception:
            pass
    _idx_ax115, _centre115 = _axe_tourne_et_centre(plan)  # §115 : signature radiale des linéaires
    _trans115 = [k for k in range(3) if k != _idx_ax115] if _idx_ax115 is not None else []
    out = []
    for vue in vues or []:
        if not isinstance(vue, dict):
            continue
        obj = vue.get("objet")
        if obj is None:
            continue
        nom = str(vue.get("nom") or "")
        try:
            _dims = _items(_com_get(obj, "GetDisplayDimensions")[0])
        except Exception:
            continue
        for _dd in _dims:
            _disp = _cast(_dd, "IDisplayDimension") or _dd
            _tv = _type_valeur_dim85(_disp)
            if _tv is not None:
                _t2, _e2 = _com_get(_disp, "Type2")
                _axe = _axe_local_cote92(_t2, vue, _inv) if _e2 is None else None
                _sig115 = None
                if _tv[0] == "lin":
                    # §105 : Type2 muet (SW2026 rend 2 pour H et V) ->
                    # axe déduit des entités attachées (annotation).
                    # §115 : même lecture -> signature radiale (distance
                    # transverse max des points attachés à l'axe de
                    # tournage) : classe extérieur/intérieur un linéaire
                    # de valeur ambiguë (les deux « 5 » de test2).
                    _ann, _ea = _com_get(_disp, "GetAnnotation")
                    if _ann is not None and _ea is None:
                        _pts = []
                        for _ent in _items(_com_get(_ann, "GetAttachedEntities3")[0]):
                            _pt = _point_entite92(_ent)
                            if _pt is not None:
                                _pts.append(_pt)
                        if _axe is None:
                            _axe = _axe_depuis_points92(_pts, float(_tv[1]), _inv)
                        if _centre115 is not None and len(_trans115) == 2 and _pts:
                            _sig115 = max(
                                math.hypot(float(_pt[_trans115[0]]) - _centre115[_trans115[0]],
                                           float(_pt[_trans115[1]]) - _centre115[_trans115[1]])
                                for _pt in _pts)
                out.append([_tv[0], _tv[1], nom, _disp, _axe, _sig115])
    return out



def _supprime_redondantes92(model, vues, plan, journal, phase) -> int:
    """§92 : supprime les cotes redondantes/surcotées du plan (chaînes du
    planner, toutes vues) — voir _cibles_suppression92. Journalise chaque
    suppression. Jamais d'exception propagée : un échec se journalise et
    la pose continue."""
    _n = 0
    try:
        _objs = _dims_objets92(vues, plan)
        _plaines = [[_o[0], _o[1], _o[2], _o[4] if len(_o) > 4 else None,
                     _o[5] if len(_o) > 5 else None] for _o in _objs]  # §115 : + signature radiale
        # §103 : diagnostic terrain (« aucun changement » après §102) —
        # le journal montre ce que le planner a écarté comme section de
        # profilé et comment les cotes natives ont été classées.
        _ch103, _pr103, _pf103, _ra103 = _chaines_plan92(plan)
        _nb103 = {}
        for _o in _plaines:
            _nb103[_o[0]] = _nb103.get(_o[0], 0) + 1
        _naxes103 = sum(1 for _o in _plaines if _o[3])
        journal.append(
            f"[suppression §92/{phase}] cotes natives lues : {_nb103 or 'aucune'} "
            f"(axes locaux lus : {_naxes103}/{len(_plaines)}) ; "
            f"section de profilé écartée par le planner : "
            f"lin={sorted({round(float(_v), 3) for _v in _pf103['lin']})} mm, "
            f"rayons={sorted({round(float(_v), 3) for _v in _pf103['radius']})} mm, "
            f"demi-largeurs de rainure={sorted({round(float(_v), 3) for _v in _pf103.get('slot_radii') or []})} mm")
        # §112 (terrain test2) : préfixe natif « 2 X R1 » en tournage —
        # un même rayon de profil révolué ne se multiplie pas ; on
        # retire le multiplicateur (texte relu après écriture).
        _tourn112 = str((plan or {}).get("type_piece") or "") == "tournage" or any(
            str(_c.get("kind") or "") == "turned_segment"
            for _c in ((plan or {}).get("dimensions") or []) if isinstance(_c, dict))
        if _tourn112:
            for _o112 in _objs:
                if _o112[0] != "radius":
                    continue
                try:
                    _disp112 = _late(_o112[3])
                    _pfx112 = str(_disp112.GetText(1) or "")
                except Exception:
                    continue
                if re.match(r"^\s*2\s*[xX×]\s*R", _pfx112):
                    try:
                        _disp112.SetText(1, "R")
                        _pfx112b = str(_disp112.GetText(1) or "")
                    except Exception:
                        _pfx112b = "?"
                    if re.fullmatch(r"\s*R\s*", _pfx112b):
                        journal.append(f"[rayon §112] préfixe « {_pfx112.strip()} » retiré en tournage (même rayon de profil) : R{_o112[1]:g} dans « {_o112[2]} »")
                    else:
                        journal.append(f"[rayon §112 impossible] préfixe « {_pfx112.strip()} » non retiré d'un R{_o112[1]:g} dans « {_o112[2]} » (à corriger à la main)")
        _noms_coupe113 = {str(_v113.get("nom") or "") for _v113 in (vues or [])
                          if isinstance(_v113, dict)
                          and ("coupe" in str(_v113.get("nom") or "").lower()
                               or "section" in str(_v113.get("nom") or "").lower())}
        _hors113 = any(isinstance(_v113, dict) and str(_v113.get("nom") or "") not in _noms_coupe113
                       for _v113 in (vues or []))
        # §114 : vue axiale = une vue regardant le long de l'axe de
        # tournage (axe dominant des tronçons, comme §109) — sans elle,
        # les Ø/R extérieurs restent en coupe (leur place en tournage).
        _comptes_ax114 = {}
        for _c114 in ((plan or {}).get("dimensions") or []):
            if isinstance(_c114, dict) and str(_c114.get("kind") or "") == "turned_segment":
                _a114 = str(_c114.get("axis") or "")
                _comptes_ax114[_a114] = _comptes_ax114.get(_a114, 0) + 1
        _axloc114 = max(_comptes_ax114, key=lambda _a: _comptes_ax114[_a]) if _comptes_ax114 else "X"
        _idx114 = (((plan or {}).get("frame") or {}).get("model_axes_for_local") or {}).get(_axloc114)
        _face_axiale114 = False
        if isinstance(_idx114, int) and 0 <= _idx114 <= 2:
            for _v114 in (vues or []):
                if not isinstance(_v114, dict):
                    continue
                _dir114 = _unitaire(_v114.get("dir"))
                if _dir114 is not None and abs(float(_dir114[_idx114])) >= 0.99:
                    _face_axiale114 = True
                    break
        _cib112 = _cibles_suppression92(plan, _plaines, natif_seul=(phase == "natif seul"),
                                        coupe_noms=_noms_coupe113, hors_coupe=_hors113,
                                        face_axiale=_face_axiale114)  # §113/§114 : doctrine coupe/extérieur
        for _j in _cib112:
            _o = _objs[_j]
            _clear(model)
            _pause(0.25)
            if _supprime_dimension(model, _o[3]):
                _n += 1
                journal.append(f"[suppression §92/{phase}] cote redondante {_o[1]:g} mm (« {_o[2]} ») supprimée")
            else:
                journal.append(f"[suppression §92/{phase} impossible] cote redondante {_o[1]:g} mm (« {_o[2]} ») non supprimable")
    except Exception as _ex:
        journal.append(f"[suppression §92/{phase}] passe ignorée ({type(_ex).__name__}: {_ex})")
    if _n:
        journal.append(f"[suppression §92/{phase}] {_n} cote(s) redondante(s) supprimée(s)")
    return _n


def _nettoie_tout116(model, vues, journal) -> int:
    """§116 REPARTIR PROPRE (demande utilisateur : « sur le plan ça
    devient n'importe quoi, il faut repartir sur des bases saines ») :
    supprime TOUTES les cotes (GetDisplayDimensions) et TOUTES les
    notes de vues (GetAnnotations type note / GetNotes via
    `_notes_objets_vue83`) de chaque vue, AVANT AutoDimension/pose.
    Les runs répétés sur un plan déjà coté accumulaient orphelines
    et doublons que les règles par valeurs ne rattrapent pas (les
    notes n'y figurent même pas). Le cartouche (TitleBlock) n'est
    jamais touché. Journal par vue + bilan ; échecs comptés
    (« à retirer à la main »), jamais d'exception propagée."""
    _nd116 = _nn116 = _ne116 = 0
    for _vue116 in vues or []:
        if not isinstance(_vue116, dict):
            continue
        _obj116 = _vue116.get("objet")
        if _obj116 is None:
            continue
        _nom116 = str(_vue116.get("nom") or "")
        try:
            _active_vue(model, _nom116, force=True)
        except Exception:
            pass
        _pause(0.25)
        _nd_v116 = 0
        try:
            _dims116 = list(_items(_com_get(_obj116, "GetDisplayDimensions")[0]))
        except Exception:
            _dims116 = []
        for _dd116 in _dims116:
            _disp116 = _cast(_dd116, "IDisplayDimension") or _dd116
            if _supprime_dimension(model, _disp116):
                _nd_v116 += 1
            else:
                _ne116 += 1
        _nn_v116 = 0
        try:
            _notes116 = list(_notes_objets_vue83(_obj116))
        except Exception:
            _notes116 = []
        for _an116 in _notes116:
            if _supprime_annotation(model, _an116):
                _nn_v116 += 1
            else:
                _ne116 += 1
        _nd116 += _nd_v116
        _nn116 += _nn_v116
        if _nd_v116 or _nn_v116:
            journal.append(f"[repartir propre §116] « {_nom116} » : {_nd_v116} cote(s) + {_nn_v116} note(s) supprimée(s)")
    journal.append(f"[repartir propre §116] feuille vierge : {_nd116} cote(s) et {_nn116} note(s) supprimée(s)"
                   + (f" ; {_ne116} échec(s) à retirer à la main" if _ne116 else ""))
    return _nd116 + _nn116


def _spike_autodim88(model, vues, journal) -> int:
    """§88 SPIKE (§92 : actif par défaut, ALICE_SPIKE_AUTODIM=0 pour
    désactiver) : cotation native
    AutoDimension par vue — proposition terrain « SW cotationne
    d'abord, Alice supprime le trop et pose les manques ». Enums
    vérifiés doc Dassault 2024 : entités All=1, schéma Baseline=1,
    placement H Above=1 / V Right=1, statut succès=0 (même appel que
    l'exemple officiel « Autodimension Selected Drawing View »).
    Datums par défaut (gauche/bas) : aucun mark nécessaire. Le spike
    journalise statut + comptage avant/après par vue, puis laisse
    la pipeline normale (import Model Items + pool + pose des
    manques) se poursuivre — les cotes AutoDimension présentes
    sont lues comme existantes par la dédup §85. Jamais d'exception
    propagée : un échec se journalise et la pose continue."""
    _ok88 = 0
    try:
        _drawing88 = _cast(model, "IDrawingDoc") or _late(model)
        _drawing88 = _late(_drawing88)
        _flag_members(_drawing88, "AutoDimension")
    except Exception as _ex88:
        journal.append(f"[spike autodim §88] document illisible ({_ex88}) — pipeline normale")
        return 0
    model_l88 = _late(model)
    for _vue88 in vues or []:
        _nom88 = _vue88.get("nom") if isinstance(_vue88, dict) else None
        try:
            _avant88 = len(_dims_existantes85([_vue88]))
            _active_vue(model, _nom88, force=True)
            _ext88, _e88 = _com_get(model_l88, "Extension")
            _sel88 = False
            _err_sel88 = ""
            if _ext88 is not None and _nom88:
                try:
                    _flag_members(_late(_ext88), "SelectByID2")
                    _sel88 = bool(_late(_ext88).SelectByID2(
                        str(_nom88), "DRAWINGVIEW", 0.0, 0.0, 0.0, False, 0,
                        _callout88(), 0))
                except Exception as _exs88:
                    _err_sel88 = f"{type(_exs88).__name__}: {_exs88}"
            if not _sel88:
                journal.append(f"[spike autodim §88] « {_nom88} » : vue non sélectionnable (DRAWINGVIEW{_err_sel88 and ' — ' + _err_sel88}) — ignorée")
                continue
            try:
                _ret88 = _drawing88.AutoDimension(1, 1, 1, 1, 1)
            except Exception as _exa88:
                journal.append(f"[spike autodim §88] « {_nom88} » : AutoDimension en erreur ({type(_exa88).__name__}: {_exa88}) — ignorée")
                continue
            _apres88 = len(_dims_existantes85([_vue88]))
            if _ret88 == 0 or _apres88 > _avant88:
                _ok88 += 1  # §89 terrain : statut=1 observé AVEC cotes créées — le comptage tranche
            journal.append(
                f"[spike autodim §88] « {_nom88} » : statut={_ret88} "
                f"(0 = succès doc), cotes {_avant88} -> {_apres88} "
                f"({_apres88 - _avant88:+d})")
            _clear(model)
            _pause(0.25)
        except Exception as _ex88:
            journal.append(f"[spike autodim §88] « {_nom88} » en erreur : {_ex88} — vue ignorée, pipeline normale")
            try:
                _clear(model)
            except Exception:
                pass
    return _ok88


def poser_cotes(model, vues, plan: dict, faces: dict, bbox_min, bbox_max, journal: list[str], sauvegarde=None, spike_autodim: bool = False, importer_model_items: bool = False, centres_init: dict = None) -> None:  # §120 : import §85 OFF par défaut (voir ci-dessous)
    frame = plan.get("frame") or {}
    axes_modele = frame.get("model_axes_for_local") or {"X": 0, "Y": 1, "Z": 2}
    centre_bbox = [(bbox_min[i] + bbox_max[i]) / 2.0 for i in range(3)]
    if plan.get("type_piece"):  # §80 : type détecté par le plan (§79)
        journal.append(f"[pose] type de pièce : {plan['type_piece']}")
    rangs: dict[tuple, int] = {}

    def rang_suivant(nom_vue, kind):
        cle = (nom_vue, kind)
        r = rangs.get(cle, 0)
        rangs[cle] = r + 1
        return r

    def unite_modele(axe_local):
        idx = axes_modele.get(axe_local)
        if idx is None:
            return None
        v = [0.0, 0.0, 0.0]
        v[int(idx)] = 1.0
        return tuple(v)

    def _est_coupe(v):
        nom = str(v.get("nom") or "").lower()
        return "coupe" in nom or "section" in nom

    def _vues_contenant(dir_modele):
        u = _unitaire(dir_modele) if dir_modele is not None else None
        if u is None:
            return []
        return [v for v in vues
                if v.get("dir") is not None and abs(_dot(u, v["dir"])) <= 0.01]

    def _vues_face(dir_modele):
        u = _unitaire(dir_modele) if dir_modele is not None else None
        if u is None:
            return []
        return [v for v in vues
                if v.get("dir") is not None and abs(_dot(u, v["dir"])) >= 0.99]

    def _doctrine_vues(cands, interne, coupe_defaut=False):
        """§113 (demande utilisateur) : quand une vue en coupe existe,
        l'INTÉRIEUR (taraudage, alésage, tronçon intérieur) se cote en
        coupe uniquement ; l'EXTÉRIEUR se cote sur une vue non coupée
        d'abord (la coupe ne reste qu'en dernier recours, mieux vaut
        la cote que rien). Si la coupe est la seule vue, tout y va."""
        if not cands:
            return cands
        _cps113 = [v for v in cands if _est_coupe(v)]
        _hps113 = [v for v in cands if not _est_coupe(v)]
        if interne:
            return _cps113 if _cps113 else list(cands)
        if coupe_defaut:
            # §114 (terrain test2) : sans vue axiale (regardant le long
            # de l'axe), un Ø/R projeté en profil extérieur se lit faux
            # (silhouettes : Ø8,80 lu pour un chanfrein Ø4,4) — la coupe
            # d'abord pour les cotes Ø ; les linéaires restent hors coupe.
            return _cps113 + _hps113
        return _hps113 + _cps113

    def _methode_depuis_mesure(vue, dir_modele):
        # Direction feuille de la mesure (lignes 1/2 de R) -> méthode
        # horizontale/verticale forcée (§56, anti-angulaire).
        mtv = vue.get("mtv")
        u = _unitaire(dir_modele) if dir_modele is not None else None
        if mtv is None or len(mtv) < 6 or u is None:
            return None
        try:
            dx = float(mtv[0]) * u[0] + float(mtv[1]) * u[1] + float(mtv[2]) * u[2]
            dy = float(mtv[3]) * u[0] + float(mtv[4]) * u[1] + float(mtv[5]) * u[2]
        except Exception:
            return None
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return None
        return "AddHorizontalDimension2" if abs(dx) >= abs(dy) else "AddVerticalDimension2"

    def face_de(cote):
        for fid in cote.get("entities") or []:
            if fid in faces:
                return faces[fid]
        return None

    def echec(cote, raison):
        journal.append(f"[non posée] {cote.get('label')} ({cote.get('kind')}) : {raison}")

    def _note_txt122(model_, vue_, pt_, texte_, centre_vue=False):  # §122 : un même texte de note ne se pose qu'une fois par session (notes filetage dupliquées face+coupe, journal-12)
        _norm122 = " ".join(str(texte_ or "").split()).casefold()
        if _norm122 and _norm122 in _notes_posees122:
            journal.append(f"[note déjà présente §122] « {texte_} » (texte identique déjà posé dans cette session — doublon évité)")
            return True
        # §124 (terrain journal-13 : notes « non ajoutées » présentes DEUX fois en bas de feuille — _note_texte échoue sa suppression d'orpheline et le registre §122 ne mémorisait que les succès) :
        # pré-scan des notes réelles des vues ; en cas d'échec, nettoyage des orphelines puis mémorisation de la tentative (une seule tentative par texte et par session, quoi qu'il arrive).
        def _present124():
            try:
                for _v124 in vues or []:
                    _obj124 = _v124.get("objet") if isinstance(_v124, dict) else None
                    if _obj124 is None:
                        continue
                    for _an124 in _notes_objets_vue83(_obj124):
                        if _texte_annotation83(_an124) == _norm122:
                            return True
            except Exception:
                pass
            return False
        if _norm122 and _present124():
            _notes_posees122.add(_norm122)
            journal.append(f"[note déjà présente §124] « {texte_} » (texte déjà sur le plan, relevé par énumération — doublon évité)")
            return True
        _ok122 = _note_texte(model_, vue_, pt_, texte_, centre_vue=centre_vue)
        if _ok122 and _norm122:
            _notes_posees122.add(_norm122)
            return _ok122
        if _norm122:
            _notes_posees122.add(_norm122)  # §124 : tentative mémorisée même en échec (la note a pu fuiter malgré le refus)
            if _present124():  # orpheline créée puis refusée : nettoyage des hors-contour (§83)
                try:
                    _nettoie_notes_doublons(model_, texte_, journal)
                except Exception:
                    pass
                _ok122 = _present124()  # une occurrence gardée dans un contour = note effectivement présente
                if _ok122:
                    journal.append(f"[note récupérée §124] « {texte_} » (occurrence en contour conservée après nettoyage §83)")
        return _ok122

    _last_save72 = [time.monotonic()]  # §72/§84 : throttle des sauvegardes (15 s)
    _dl_holder84 = [None]  # §84 : échéance budget de la cote en cours (remise à chaque cote)
    _REBUILD85[0] = False  # §85 : ForceRebuild3 unique par plan (premier cache d'entités)
    if spike_autodim:  # §88/§92 : AutoDimension natif AVANT l'import (les cotes créées seront lues comme existantes)
        _spike_autodim88(model, vues, journal)
    # §89 : registre des cotes déjà sur le plan (AutoDimension §88 ou
    # préexistantes) — consommé par la boucle comme le pool, pour ne
    # poser QUE les manques. Snapshot AVANT l'import : les cotes
    # importées ensuite ne sont pas dans ce registre (dédup §85 les
    # écarte si elles doublent celles-ci) -> ensembles disjoints.
    _pool_existant89 = _dims_existantes85(vues)
    _registre_pose122 = set()  # §122 : (vue, kind, valeur, extrémités feuille arrondies) déjà posées dans cette session — RD5/RD7 doublons à empreintes identiques (journal-12) : même valeur + mêmes extrémités projetées dans la même vue = même cote, jamais reposée
    _notes_posees122 = set()  # §122 : textes de notes déjà posés (normalisés) — notes filetage/longueur dupliquées entre vues (journal-12)
    _noms_coupe89 = {str(_v89.get("nom") or "") for _v89 in (vues or [])
                     if isinstance(_v89, dict)
                     and ("coupe" in str(_v89.get("nom") or "").lower()
                          or "section" in str(_v89.get("nom") or "").lower())}  # §115 : doctrine §89
    if spike_autodim:
        journal.append(f"[registre §89] {len(_pool_existant89)} cote(s) existante(s) sur le plan (consommables sans reposage)")
    # §85 C : socle Model Items, consommé par la boucle — désactivable
    # (§106 : mini-plan rainure du natif-seul, qui ne doit RIEN importer :
    # l'import §105 a ramené 210 et R12 supprimés + pollué la coupe).
    # §120 (terrain journal-10, run §119 planner-seul : 17 cotes
    # importées = TOUTES les cotes d'esquisse du modèle — angles
    # 45°/118° géants, Ø3,3, profondeur 11,5, Ø4 nominal — posées
    # par SW où il veut, et le planner les croyant « déjà présentes »
    # ne posait plus rien à leur place) : l'import est OFF par
    # défaut partout ; le planner pose chaque cote à sa place.
    if importer_model_items:
        _pool85 = _importe_model_items85(model, vues, journal)
    else:
        _pool85 = []
        journal.append("[import §85] désactivé (§120) — aucun Model Item importé, le planner pose toutes ses cotes lui-même")
    # §86 : énumération des entités par vue AVANT la boucle (le coût
    # ForceRebuild/énumération ne tombe plus dans le budget d'une cote)
    # + journal de diagnostic (une énumération vide se voit tout de suite).
    for _vue85 in vues or []:
        try:
            _c85 = _entites_vue85(model, _vue85)
            journal.append(f"[entités §85] {_vue85.get('nom')}: {len(_c85['edges'])} arêtes, {len(_c85['verts'])} sommets, {len(_c85['silh'])} silhouettes")
            if _c85.get("silh"):  # §133 : une ligne de diagnostic par vue à silhouettes (transitoire, bornée)
                try:
                    journal.append(_diag_silhouettes85(_vue85, _c85))
                except Exception:
                    pass
        except Exception:
            pass

    def pose(cote, vue, points, note_extra=None, variantes=None, attendu=None,
             texte_prefix=None, texte_suffix=None, texte_all=None,
             vertex_dabord=False, methode_forcee=None, journaliser=True,
             appel_percage=False, deadline=None, litteral=False):  # §138
        rang = rang_suivant(vue["nom"], "_g")  # §142 : rang global par vue (textes espacés entre cotes, pas seulement par type)
        if attendu is None and isinstance(cote.get("value_mm"), (int, float)):
            attendu = float(cote["value_mm"])
        # §122 (recherche DimXpert/AutoDimension borné : un même
        # couple valeur+entités ne se dimensionne qu'une fois) :
        # extrémités projetées dans CETTE vue, arrondies au 0,1 mm.
        _cle122 = None
        try:
            _proj122 = []
            for _p122 in (points or []):
                _f122 = vers_feuille(vue, _p122)
                _proj122.append(tuple(round(float(_f122[k]), 4) for k in range(2))
                                if _f122 is not None else
                                tuple(round(float(_p122[k]), 1) for k in range(3)))
            _cle122 = (vue.get("nom"), str(cote.get("kind") or ""),
                       round(float(attendu), 2) if isinstance(attendu, (int, float)) else None,
                       tuple(sorted(_proj122)))
        except Exception:
            _cle122 = None
        if _cle122 is not None and _cle122 in _registre_pose122:
            journal.append(f"[déjà présente §122] {cote.get('label')} dans « {vue['nom']} » (même valeur, mêmes extrémités — doublon RD5/RD7 évité)")
            return True, "déjà présente §122"
        _t0_69 = time.monotonic()
        statut, pts, nb, detail = _pose_dimension(
            model, vue, points, rang, kind=str(cote.get("kind") or ""),
            attendu_mm=attendu, variantes=variantes,
            texte_prefix=texte_prefix, texte_suffix=texte_suffix,
            texte_all=texte_all,
            vertex_dabord=vertex_dabord, methode_forcee=methode_forcee,
            appel_percage=appel_percage, litteral=litteral,  # §138
            deadline=(deadline if deadline is not None else _dl_holder84[0]))
        if statut == "ok":
            extra = f" — {note_extra}" if note_extra else ""
            if detail:
                extra += f" [{detail}]"
            extra += f" ({time.monotonic() - _t0_69:.1f} s)"
            journal.append(f"[posée] {cote.get('label')} dans « {vue['nom']} »{extra}")
            if _cle122 is not None:  # §122 : mémorisée pour la garde ci-dessus
                _registre_pose122.add(_cle122)
            # §121 (terrain journal-11 : Ø4,4 de gorge RD9 reposé sur
            # les MÊMES génératrices que le repli chanfrein RD3 —
            # empreintes identiques extraction-19) : les Ø de profil
            # et replis chanfrein déjà posés rejoignent le registre
            # §89 de session — une seconde cote Ø de profil de même
            # valeur/vue ne sera pas reposée sur les mêmes arêtes.
            # (Linéaires exclus : trois tronçons L5 légitimes en coupe.)
            if str(cote.get("kind") or "") in ("diameter_profil", "chamfer") \
                    and isinstance(cote.get("value_mm"), (int, float)):
                _pool_existant89.append(["diam", float(cote["value_mm"]), vue["nom"]])
            if sauvegarde is not None and time.monotonic() - _last_save72[0] >= 6.0:
                # §72/§84 : au plus une sauvegarde toutes les 6 s (le save
                # final reste dans main) — §139 (journal-22 : mort RPC
                # COM à ~22 s avec throttle 15 s -> disque revenu au
                # seul « 20 » malgré M6/M4/Ø15 posées en session).
                _last_save72[0] = time.monotonic()
                try:  # sauvegarde intermediaire : une mort COM ulterieure ne perd rien
                    sauvegarde()
                except Exception:
                    pass
            return True, detail
        if statut == "com_mort":
            journal.append(
                f"[arrêt pose] {cote.get('label')} : SolidWorks ne répond plus "
                f"({detail}) — pose interrompue pour ne pas aggraver l'état COM ; "
                "les cotes déjà posées sont sauvées au fil de l'eau.")
            raise _ComMort(str(detail))
        if statut == "budget":
            raison = f"{detail} dans « {vue['nom']} »"  # §139 : detail porte la durée réelle (_dl84-_t0_84)
        elif statut == "selection":
            coords = " ; ".join(f"({x * 1000:.1f}, {y * 1000:.1f})" for x, y in pts)
            nb_txt = f"{nb} entité(s) sélectionnée(s) sur {len(pts)} ; " if nb is not None else ""
            det_txt = f" ; {detail}" if detail else ""
            raison = f"sélection impossible dans « {vue['nom']} » ({nb_txt}points feuille mm : {coords}{det_txt})"
        elif statut == "projection":
            raison = f"projection impossible dans « {vue['nom']} »"
        else:
            raison = f"creation de la cote refusée dans « {vue['nom']} » ({detail})"
        _dt_pose = time.monotonic() - _t0_69
        raison += f" ({_dt_pose:.1f} s)"
        # §86 : diagnostic durée — un échec quasi instantané sur une
        # cote dont la durée tourne autour du budget signale un cache
        # froid / une autre cause que le temps (terrain test4).
        if _dt_pose < 0.2:
            try:
                _ent85 = _entites_vue85(model, vue)
                journal.append(f"[diag §86] {cote.get('label')} échouée en {_dt_pose:.1f} s ; entités vue « {vue.get('nom')} » : {len(_ent85['edges'])} arêtes, {len(_ent85['verts'])} sommets (budget {_BUDGET_COTE_S:.0f} s — cache §85 froid ?)")
            except Exception:
                pass
        if journaliser:
            echec(cote, raison)
        else:  # §126 : trace par vue (journal-14 : les échecs en vue de face étaient invisibles, seul le repli coupe était journalisé)
            journal.append(f"[essai §126] {cote.get('label')} refusée dans « {vue['nom']} » ({raison})")
        return False, detail

    # axe local -> dernier centre (positions) ; §107 : amorçable
    # (mini-plan rainure : le spacing part du centre de la position
    # d'origine NON posée, sinon il calcule depuis le bord -> refus)
    centres_precedents: dict[str, tuple] = dict(centres_init or {})
    for cote in plan.get("dimensions") or []:
        kind = cote.get("kind")
        _dl_holder84[0] = time.monotonic() + _BUDGET_COTE_S  # §84 : budget par cote, toutes vues/tentatives confondues
        _NB_DLG87[0] = 0  # §87 : plafond dialogues par cote (pas par appel)
        # §85 C : cote déjà importée du modèle dans cette session -> ne pas reposer
        if kind == "chamfer":  # §118 : consommé PAR CLASSE (§115) — _classe_cote85 vaut None pour les chanfreins, le garde-fou §85/§89 ci-dessous ne les atteignait jamais (doublon journal-8 : natif RD20 gardé + chanfrein planner RD5)
            _ech118 = _consomme_existant89(_pool_existant89, cote, vues_coupe=_noms_coupe89)
            if _ech118 is not None:
                journal.append(f"[déjà présente] {cote.get('label')} — chanfrein existant sur le plan (§89 registre par classe, non reposé)")
                continue
        _cl85 = _classe_cote85(cote)
        _v85 = cote.get("value_mm")
        if _cl85 and isinstance(_v85, (int, float)):
            _e85 = _pool_pour_cote85(_pool85, cote, _cl85, float(_v85))
            if _e85 is not None:
                _src85 = f" en « {_e85[2]} »" if _e85[2] else ""
                journal.append(f"[déjà présente] {cote.get('label')} — import Model Items §85 ({_e85[0]} {_e85[1]:.2f} mm{_src85}, non reposée)")
                if kind in ("position", "spacing"):
                    # §85 : mêmes livres de centres que la branche
                    # (les spacing suivants chaînent dessus).
                    try:
                        _f85 = face_de(cote)
                        if _f85 is not None:
                            centres_precedents[cote.get("axis")] = (
                                tuple(float(x) for x in (_f85.get("origin_mm") or (0, 0, 0))),
                                _f85)
                    except Exception:
                        pass
                continue
            # §89 : cote du planner déjà couverte par une cote sur le
            # plan (AutoDimension ou préexistante) -> ne pas reposer.
            _e89 = _consomme_existant89(_pool_existant89, cote, vues_coupe=_noms_coupe89)  # §115 : préférence de vue (doctrine)
            if _e89 is not None:
                _src89 = f" en « {_e89[2]} »" if len(_e89) > 2 and _e89[2] else ""
                journal.append(f"[déjà présente] {cote.get('label')} — cote existante sur le plan (§89 registre : {_e89[0]} {_e89[1]:.2f} mm{_src89}, non reposée)")
                if kind in ("position", "spacing"):
                    try:
                        _f89 = face_de(cote)
                        if _f89 is not None:
                            centres_precedents[cote.get("axis")] = (
                                tuple(float(x) for x in (_f89.get("origin_mm") or (0, 0, 0))),
                                _f89)
                    except Exception:
                        pass
                continue
        try:
            if kind == "overall":
                idx = int(axes_modele.get(cote["axis"], 0))
                _vues_ov = _doctrine_vues(_vues_contenant(unite_modele(cote["axis"])), False)  # §113 : encombrement extérieur hors coupe d'abord
                if not _vues_ov:
                    echec(cote, "aucune vue de profil pour cet axe")
                    continue
                # Variantes le long des faces extremes : le centre de la
                # face peut tomber sur un evidencia (encoche) sans arete
                # selectionnable, ou sur mauvaise arete (98 au lieu de
                # 100, terrain §44) — la valeur relue tranche.
                variantes = []
                _fracs = [0.5, 0.25, 0.75, 0.1, 0.9]
                for frac in _fracs:
                    q1, q2 = list(centre_bbox), list(centre_bbox)
                    for j in range(3):
                        if j != idx:
                            val = bbox_min[j] + frac * (bbox_max[j] - bbox_min[j])
                            q1[j] = val; q2[j] = val
                    q1[idx] = bbox_min[idx]; q2[idx] = bbox_max[idx]
                    variantes.append([tuple(q1), tuple(q2)])
                # Paires diagonales (§62 terrain test2) : stations
                # différentes en haut et en bas — les points tombent
                # sur les extrémités des silhouettes (sélectionnables)
                # plutôt que deux points du même cercle d'épaulement.
                for _fa62 in (0.25, 0.5, 0.75):
                    for _fb62 in (0.25, 0.5, 0.75):
                        if _fa62 == _fb62:
                            continue
                        _qa62, _qb62 = list(centre_bbox), list(centre_bbox)
                        for j in range(3):
                            if j != idx:
                                _qa62[j] = bbox_min[j] + _fa62 * (bbox_max[j] - bbox_min[j])
                                _qb62[j] = bbox_min[j] + _fb62 * (bbox_max[j] - bbox_min[j])
                        _qa62[idx] = bbox_max[idx]; _qb62[idx] = bbox_min[idx]
                        variantes.append([tuple(_qa62), tuple(_qb62)])
                # §66 : grille 1/20 en DERNIER (après primaires et
                # diagonales) — et seulement sur la première vue ;
                # les vues suivantes ne reçoivent que les 11
                # variantes primaires (budget temps total).
                _grille66 = [round(_i / 20.0, 2) for _i in range(1, 20)
                             if all(abs(_i / 20.0 - _f0) > 0.02 for _f0 in _fracs)]
                for _frac66 in _grille66:
                    q1, q2 = list(centre_bbox), list(centre_bbox)
                    for j in range(3):
                        if j != idx:
                            val = bbox_min[j] + _frac66 * (bbox_max[j] - bbox_min[j])
                            q1[j] = val; q2[j] = val
                    q1[idx] = bbox_min[idx]; q2[idx] = bbox_max[idx]
                    variantes.append([tuple(q1), tuple(q2)])
                # §63 : toutes les vues de profil candidates
                # (terrain test2 : l'encombrement 15 Z échouait en
                # vue de face alors que la coupe passait).
                _ok_ov = False
                for _i_ov, _vue_ov in enumerate(_vues_ov):
                    _vars_ov = variantes if _i_ov == 0 else variantes[:11]
                    _ok_ov, _det_ov = pose(
                        cote, _vue_ov, _vars_ov[0], variantes=_vars_ov,
                        texte_all=cote.get("texte_all"),  # §79 : « Ø15 » tournage
                        journaliser=False,  # §129 : refus par vue journalisés ([essai §126]), échec final ci-dessous
                        deadline=min(_dl_holder84[0] or float("inf"), time.monotonic() + 10.0))  # §129 : plafond par vue (la coupe ne doit pas hériter d'un budget brûlé en face)
                    if _ok_ov:
                        break
                if not _ok_ov:
                    echec(cote, "encombrement refusé dans toutes les vues candidates (§129)")

            elif kind in ("diameter", "diameter_profil"):
                # Ø classique sur cercle (vue de face) ; à défaut, Ø en
                # profil entre génératrices opposées (points du plan §57,
                # préfixe Ø — les plans tournés n'ont souvent que la vue
                # de côté). Alésages internes : profil en coupe seulement.
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                _pts_profil = cote.get("points_variantes_mm") or (
                    [cote.get("points_mm")] if cote.get("points_mm") else [])
                _pts_profil = [[tuple(float(x) for x in p) for p in var]
                               for var in _pts_profil if var]
                _a_profil = bool(_pts_profil)
                _vues_prof = _vues_contenant(face.get("axis"))
                if cote.get("plane_dir_mm"):
                    _up57 = _unitaire(cote.get("plane_dir_mm"))
                    if _up57 is not None:
                        _vues_prof = [v for v in _vues_prof
                                      if abs(_dot(_up57, v["dir"])) <= 0.01]
                if cote.get("section_only"):
                    _vues_prof = [v for v in _vues_prof if _est_coupe(v)]
                # §113 : alésage/perçage intérieur -> coupe uniquement ;
                # Ø extérieur (bosses, gorge) -> hors coupe d'abord.
                _interne_d113 = bool(cote.get("section_only")) or bool(re.search(
                    r"hole|cut|perçage|perfor|taraud|alésage",
                    f"{face.get('source_feature_type') or ''} {face.get('source_feature_name') or ''}",
                    re.IGNORECASE))
                _vues_prof = _doctrine_vues(_vues_prof, _interne_d113,
                                            coupe_defaut=False)  # §125 : §113 strict — Ø extérieur hors coupe d'abord (retour demande utilisateur)
                _gen140d = _paires_generatrices_face140(  # §140 : stations réelles de la face en tête
                    face,
                    float(cote["value_mm"]) / 2.0 if isinstance(cote.get("value_mm"), (int, float)) else _rayon_face(face),
                    _vues_prof[0] if _vues_prof else None)
                if _gen140d:
                    _pts_profil = _gen140d + _pts_profil
                    _a_profil = True
                vue = choisit_vue(vues, face.get("axis"), "face")
                if _interne_d113 and any(_est_coupe(_v) for _v in _vues_prof):
                    vue = None  # §113 : pas de tentative en face pour un alésage intérieur
                _pose_ok = False
                pts_cercle = []
                if vue is not None:
                    pts_cercle = _points_sur_cercle(face, float(cote["value_mm"]) / 2.0)
                    if pts_cercle:
                        # Perçage en vue de face (§61) : appel de
                        # perçage natif ; les bosses gardent la Ø.
                        _tdoc61 = str(face.get("source_feature_type") or "").lower()
                        _appel_d61 = ("hole" in _tdoc61 or _tdoc61 == "ice"
                                      or "cut" in _tdoc61
                                      or bool(re.search(
                                          r"perçage|perfor|taraud",
                                          str(face.get("source_feature_name") or ""),
                                          re.IGNORECASE)))
                        _pose_ok, _det = pose(
                            cote, vue, [pts_cercle[0]],
                            variantes=[[p] for p in pts_cercle],
                            appel_percage=_appel_d61,
                            journaliser=not _a_profil or not _vues_prof)
                if not _pose_ok and not _a_profil:
                    # §81 terrain test1 : Ø de face sans aucun point de
                    # profil au plan — synthèse des génératrices et
                    # vues de profil (coupes d'abord).
                    _syn81 = _points_profil_depuis_face(
                        face, float(cote["value_mm"]) / 2.0)
                    if _syn81:
                        _pts_profil = _syn81
                        _a_profil = True
                        _vues_prof = sorted(
                            _vues_prof,
                            key=lambda _v81: (0 if _est_coupe(_v81) else 1) if _interne_d113
                            else (1 if _est_coupe(_v81) else 0))  # §113 : doctrine aussi en synthèse §81
                if not _pose_ok and _a_profil and _vues_prof:
                    # §126 (terrain journal-14 : « Ø10 qui ne fait rien » — leader 1pt
                    # AddDiameterDimension2 sur une génératrice) : la paire de
                    # génératrices opposées D'ABORD (vraie cote Ø entre les deux
                    # lignes), le 1pt en dernier recours (§62 : paire refusée sur
                    # le même cercle d'épaulement, terrain test2 Ø15).
                    for _i_v, _vue_p in enumerate(_vues_prof):
                        if _pose_ok:
                            break
                        _ok_p, _det_p = pose(
                            cote, _vue_p, _pts_profil[0], variantes=_pts_profil,
                            vertex_dabord=True,
                            methode_forcee=_methode_depuis_mesure(
                                _vue_p, cote.get("measure_dir_mm")),
                            texte_prefix="Ø",
                            journaliser=False)
                        if _ok_p:
                            _pose_ok = True
                            break
                    if not _pose_ok:
                        _points_1pt62 = []
                        for _var62 in _pts_profil:
                            for _p62 in _var62:
                                if _p62 not in _points_1pt62:
                                    _points_1pt62.append(_p62)
                        for _i_v, _vue_p in enumerate(_vues_prof):
                            if _pose_ok:
                                break
                            _ok_p, _det_p = pose(
                                cote, _vue_p, [_points_1pt62[0]],
                                variantes=[[p] for p in _points_1pt62],
                                attendu=float(cote["value_mm"]),
                                vertex_dabord=True,
                                methode_forcee="AddDiameterDimension2",
                                texte_prefix="Ø",
                                journaliser=False)
                            if _ok_p:
                                _pose_ok = True
                                break
                        if not _pose_ok:  # §126 : échec final journalisé une fois (les refus par vue sont en [essai §126])
                            echec(cote, "Ø en profil refusé dans toutes les vues candidates")
                if not _pose_ok:
                    if _a_profil and not _vues_prof:
                        echec(cote, "aucune vue de profil adaptée pour le Ø en profil (§57)")
                    elif vue is None and not _a_profil:
                        echec(cote, "aucune vue de face pour cet axe")
                    elif not pts_cercle and not _a_profil:
                        echec(cote, "point de sélection indéterminé")

            elif kind == "thread":
                face = face_de(cote)
                # Cylindre du groupe le plus proche du nominal du filetage.
                nominal = cote.get("nominal_mm")
                cands = [faces[fid] for fid in (cote.get("entities") or []) if fid in faces]
                if cands and nominal:
                    # Perçage avant taraudage (diamètre <= nominal) plutôt
                    # que le contre-alésage le plus proche (§59 test2 M4).
                    _sous = [f for f in cands if float(f.get("diameter_mm") or 0) <= float(nominal) + 0.05]
                    face = (max(_sous, key=lambda f: float(f.get("diameter_mm") or 0)) if _sous
                            else min(cands, key=lambda f: abs(float(f.get("diameter_mm") or 0) - float(nominal))))
                if face is None:
                    echec(cote, "aucun cylindre associé")
                    continue
                rayon = _rayon_face(face)
                if rayon is None:
                    echec(cote, "rayon du cylindre indéterminé")
                    continue
                desig = cote.get("designation") or ""
                appel_hw = cote.get("thread_callout_literal") or None
                suffixe = ""
                if cote.get("depth_mm") and not cote.get("profondeur_en_longueur"):  # §132 : profondeur en cote axiale séparée (référence : « M6x1.0 »/« M4x0.7 » nus) — « prof. » seulement si aucune cote axiale ne la porte
                    prof_txt = _fmt_val(cote["depth_mm"]).replace(".", ",")
                    suffixe = f" prof. {prof_txt}"
                # Secours profil (§57 : plans tournés sans vue de face) :
                # points du plan (génératrices du trou/filetage) si fournis.
                _pts_profil = cote.get("points_variantes_mm") or (
                    [cote.get("points_mm")] if cote.get("points_mm") else [])
                _pts_profil = [[tuple(float(x) for x in p) for p in var]
                               for var in _pts_profil if var]
                _a_profil = bool(_pts_profil)
                _vues_prof = _vues_contenant(face.get("axis"))
                if cote.get("plane_dir_mm"):
                    _up57 = _unitaire(cote.get("plane_dir_mm"))
                    if _up57 is not None:
                        _vues_prof = [v for v in _vues_prof
                                      if abs(_dot(_up57, v["dir"])) <= 0.01]
                if cote.get("section_only"):
                    _vues_prof = [v for v in _vues_prof if _est_coupe(v)]
                _vues_prof = _doctrine_vues(_vues_prof, bool(cote.get("interne")),
                                            coupe_defaut=False)  # §125 : §113 strict — Ø de filetage extérieur hors coupe d'abord
                _r140t = rayon  # §140 : paires aux stations réelles de la face en tête
                if cote.get("interne") and isinstance(cote.get("drill_diameter_mm"), (int, float)):
                    _r140t = float(cote["drill_diameter_mm"]) / 2.0
                _gen140t = _paires_generatrices_face140(face, _r140t, _vues_prof[0] if _vues_prof else None)
                if _gen140t:
                    _pts_profil = _gen140t + _pts_profil
                    _a_profil = True
                _court_p = desig
                for _pref61 in ("Trou taraudé ", "Filetage ", "Taraudage "):
                    if _court_p.startswith(_pref61):
                        _court_p = _court_p[len(_pref61):].strip()
                        break
                # §113 (terrain test2 post-§112 : Ø3,3 reposé car sa
                # suppression échouait, sélection déjà vidée) : le texte
                # de l'appel interne (« M4x0.7 » autour du foret Ø3,3) ne
                # se décompose jamais (§83) — on ne crée pas le Ø nu du
                # tout, l'appel complet part directement en note.
                _DERNIERE_DIM_CREE[0] = None
                _att113 = float(nominal) if (cote.get("interne") and nominal) else rayon * 2.0  # §132 : « M4x0.7 » se décompose autour du nominal 4,0 (M + 4 + x0.7)
                _pf113, _sf113 = _decompose_texte83(_court_p or appel_hw or "", _att113)
                _appel_sans_texte113 = bool(cote.get("interne")) and bool(_court_p or appel_hw) and _pf113 is None
                vue = choisit_vue(vues, face.get("axis"), "face")
                ok_pose, det_pose = False, ""
                pt = None
                if vue is not None and not _appel_sans_texte113 and not cote.get("section_only"):  # §113 : pas de Ø de perçage nu en face non plus ; §132 : taraudage au nominal = coupe uniquement (référence)
                    pts_cercle = _points_sur_cercle(face, rayon)
                    if pts_cercle:
                        pt = pts_cercle[0]
                        # §63 : texte entier (valeur masquée) plutôt
                        # que préfixe+suffixe — SW ajoutait <MOD-DIAM>
                        # au préfixe (« M6x1,06,00 » collé, terrain).
                        ok_pose, det_pose = pose(
                            cote, vue, [pt], variantes=[[p] for p in pts_cercle],
                            attendu=rayon * 2.0,
                            texte_all=appel_hw or ((_court_p + suffixe) if _court_p else None),  # §126 : profondeur portée par le texte de la cote (l'analyseur ne la lit que là)
                            appel_percage=bool(appel_hw),
                            journaliser=not _a_profil or not _vues_prof)
                if not ok_pose and _a_profil and _vues_prof:
                    for _i_v, _vue_p in enumerate(_vues_prof):
                        if cote.get("interne") and _appel_sans_texte113:
                            # §113 : aucun Ø créé — ok_pose factice, la
                            # note d'appel complet est posée ci-dessous.
                            ok_pose, det_pose = True, "appel en note §113 (Ø de perçage nu évité)"
                            break
                        if cote.get("interne"):
                            # Coupe (§61, demande utilisateur) : Ø du
                            # perçage portant la désignation + cote de
                            # longueur à la profondeur filetée — pas
                            # d'appel de perçage en coupe.
                            # §138 (pivot débloqué) : foret lu dans l'arbre
                            # (drill_diameter_mm §136) -> ancrage sur les
                            # génératrices RÉELLES du foret (relue = foret,
                            # sélectionnable) + inscription littérale de la
                            # désignation. Sans foret connu : §132 nominal.
                            _dr138 = cote.get("drill_diameter_mm")
                            _att138 = float(nominal) if nominal else rayon * 2.0
                            _pts138 = _pts_profil
                            _lit138 = False
                            if isinstance(_dr138, (int, float)) and nominal \
                                    and 0 < float(_dr138) < float(nominal):
                                _att138 = float(_dr138)
                                _pts138 = _recalibre_paires138(
                                    _pts_profil, float(_dr138) / 2.0) or _pts_profil
                                _lit138 = bool(_court_p)
                            ok_pose, det_pose = pose(
                                cote, _vue_p, _pts138[0], variantes=_pts138,
                                attendu=_att138,
                                texte_all=_court_p or None, litteral=_lit138,
                                vertex_dabord=True,
                                methode_forcee=_methode_depuis_mesure(
                                    _vue_p, cote.get("measure_dir_mm")),
                                journaliser=(_i_v == len(_vues_prof) - 1))
                            if ok_pose and cote.get("depth_mm") and "texte de cote posé" in (det_pose or "") and not cote.get("interne"):  # §145 (demande utilisateur, run V144) : profondeur de taraudage interne non dimensionnée en cote axiale séparée — le « 8 » posé mesurait un écart sommet/chanfrein alors que l'extrémité filetée cosmétique n'est pas une face réelle ; désignation nue seule  # §112 : sans texte, l'appel en note (§112 ci-dessous) porte la profondeur — pas de thread_length vouée à l'échec
                                _pts_long = _points_longueur_thread139(
                                    face, _pts_profil, float(cote["depth_mm"]),
                                    bbox_min, bbox_max, _vue_p, cote, rayon)  # §139 : rayons foret/face/nominal
                                if _pts_long:
                                    _cote_long = dict(cote)
                                    _cote_long["kind"] = "thread_length"
                                    _cote_long["label"] = (
                                        f"{_court_p} prof. {_fmt_val(cote['depth_mm'])}")
                                    pose(_cote_long, _vue_p, _pts_long[0],
                                         variantes=_pts_long,
                                         attendu=float(cote["depth_mm"]),
                                         vertex_dabord=True,
                                         methode_forcee=_methode_depuis_mesure(
                                             _vue_p, face.get("axis")),
                                         deadline=time.monotonic() + 15.0,  # §139 : budget frais 15 s (8 s insuffisant, journal-22)
                                         journaliser=True)
                        else:
                            ok_pose, det_pose = pose(
                                cote, _vue_p, _pts_profil[0], variantes=_pts_profil,
                                attendu=rayon * 2.0,
                                texte_all=appel_hw or ((_court_p + suffixe) if _court_p else None),  # §126 : idem (prof. dans le texte)
                                vertex_dabord=True,
                                methode_forcee=_methode_depuis_mesure(
                                    _vue_p, cote.get("measure_dir_mm")),
                                journaliser=(_i_v == len(_vues_prof) - 1))
                        if ok_pose:
                            break
                    if ok_pose and cote.get("interne") and \
                            "texte de cote posé" not in (det_pose or ""):
                        # §132 : Ø nominal créé sans texte (SetText COM en échec) — jamais de Ø nu seul : on supprime, le repli note ci-dessous prend alors l'inscription exacte.
                        _dim132 = _DERNIERE_DIM_CREE[0]
                        if _dim132 is not None and "relue" in (det_pose or ""):
                            _supprime_dimension(model, _dim132)
                        ok_pose = False
                        det_pose = (det_pose or "") + " ; Ø nominal sans texte supprimé (§132)"
                    if not ok_pose and cote.get("interne") and _a_profil and _court_p:
                        # §132 (référence test2 + demande utilisateur : ni « prof. », ni « · Ø3,3 » — les replis §112/§126 « M4x0.7, prof. 8 » / préfixe sur le Ø du foret sont RETIRÉS) : repli inscription exacte « M4x0.7 » en note centrée en coupe + profondeur axiale essayée sur les génératrices du foret.
                        _vf132 = _vues_prof[0] if _vues_prof else vue
                        _pt132 = _pts_profil[0][0] if _pts_profil else None
                        _fait132 = False
                        if _vf132 is not None and _pt132 is not None \
                                and _note_txt122(model, _vf132, _pt132, _court_p, centre_vue=True):  # §114 : centre_vue sans déplacement (visible au centre de la coupe)
                            journal.append(f"[note taraudage §132] « {_court_p} » dans « {_vf132.get('nom')} » (cote au nominal refusée partout — inscription de référence en note)")
                            _fait132 = True
                        if cote.get("depth_mm") and _vf132 is not None and not cote.get("interne"):  # §145 : idem (repli note §132) — pas de cote axiale de profondeur interne
                            _pts_long132 = _points_longueur_thread139(
                                face, _pts_profil, float(cote["depth_mm"]),
                                bbox_min, bbox_max, _vf132, cote, rayon)  # §139
                            if _pts_long132:
                                _cote_long132 = dict(cote)
                                _cote_long132["kind"] = "thread_length"
                                _cote_long132["label"] = f"{_court_p} prof. {_fmt_val(cote['depth_mm'])}"
                                pose(_cote_long132, _vf132, _pts_long132[0],
                                     variantes=_pts_long132,
                                     attendu=float(cote["depth_mm"]),
                                     vertex_dabord=True,
                                     methode_forcee=_methode_depuis_mesure(
                                         _vf132, face.get("axis")),
                                     deadline=time.monotonic() + 15.0,  # §139 : idem
                                     journaliser=True)
                        if _fait132:
                            ok_pose = True
                            det_pose = (det_pose or "") + " ; texte de cote posé (note §132)"
                    pt = _pts_profil[0][0]
                if not ok_pose:
                    if _a_profil and not _vues_prof:
                        echec(cote, "aucune vue de profil adaptée pour le filetage (§57)")
                    elif vue is None and not _a_profil:
                        echec(cote, "aucune vue de face pour cet axe")
                    continue
                if ok_pose and vue is not None and pt is not None \
                        and "texte de cote posé" not in det_pose:
                    # Repli §112 : l'appel complet en NOTE (arête visible
                    # avec la désignation = jamais le Ø de perçage nu).
                    texte_note = desig + suffixe.replace(" prof.", ", prof.")
                    if not _note_txt122(model, vue, pt, texte_note, centre_vue=True):  # §114 : idem (visible dans sa vue)
                        journal.append(f"  (note filetage « {texte_note} » non ajoutée : à écrire à la main)")

            elif kind == "chamfer":
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "profil")
                # §113 : chanfrein extérieur — vue non coupée d'abord
                # (doctrine), coupe seulement si le natif y refuse partout.
                _vues_ch113 = _doctrine_vues(_vues_contenant(face.get("axis")), bool(cote.get("interne")),
                                             coupe_defaut=False)  # §125 : §113 strict — idem Ø ; §137 : chanfrein interne (planner) -> coupe d'abord
                if not _vues_ch113 and vue is not None:
                    _vues_ch113 = [vue]
                if not _vues_ch113:
                    echec(cote, "aucune vue de profil pour cet axe")
                    continue
                vue = _vues_ch113[0]
                # §79 : d'abord la vraie cote de chanfrein native
                # (demande utilisateur, tous les chanfreins) ; repli
                # historique Ø d'embouchure × angle si elle refuse.
                try:  # §139 : sauvegarde forcée AVANT l'outil natif (journal-22 : mort RPC pendant la sélection EDGE du chanfrein)
                    if sauvegarde is not None:
                        sauvegarde()
                        _last_save72[0] = time.monotonic()
                except Exception:
                    pass
                _ok_nat79, _det_nat79 = False, ""
                for _vue_ch113 in _vues_ch113:
                    _ok_nat79, _det_nat79 = _pose_chamfer_natif(
                        model, _vue_ch113, face, cote, bbox_min, bbox_max,
                        deadline=min(_dl_holder84[0] or float("inf"), time.monotonic() + 6.0))  # §126 : plafond natif par vue — le repli Ø d'embouchure garde son budget (journal-14 : 20 s brûlées en face, repli mort à 0,0 s)
                    if _ok_nat79:
                        vue = _vue_ch113
                        break
                if _ok_nat79:
                    journal.append(
                        f"[posée] {cote.get('label')} dans « {vue['nom']} » [{_det_nat79}]")
                    _pool_existant89.append(["chamfer", 0.0, vue["nom"]])  # §121 : registre de session (classe)
                    continue
                _a_c = _unitaire(face.get("axis"))
                u = vecteur_perpendiculaire(face.get("axis"))
                origine = face.get("origin_mm")
                r_ref = face.get("reference_radius_mm")
                if _a_c is None or u is None or origine is None or not isinstance(r_ref, (int, float)):
                    echec(cote, "géométrie du cône incomplète")
                    continue
                _v_c = _unitaire((_a_c[1] * u[2] - _a_c[2] * u[1],
                                  _a_c[2] * u[0] - _a_c[0] * u[2],
                                  _a_c[0] * u[1] - _a_c[1] * u[0]))
                _half_c = face.get("half_angle_rad")
                _box_c = face.get("face_box_size_mm") or []
                _ax_c = max(range(3), key=lambda kk: abs(_a_c[kk]))
                _boxax_c = float(_box_c[_ax_c]) if len(_box_c) == 3 and isinstance(_box_c[_ax_c], (int, float)) else 0.0
                # §81 : embouchure = rayon du Ø du plan (corrigé §81 :
                # petit rayon de la bande pour un chanfrein externe —
                # avant, r_ref + boîte*tan donnait Ø7,6 au lieu de
                # Ø4,4 terrain test2). Station : plan de l'origine si
                # r_ref y est déjà l'embouchure, sinon autre extrémité.
                _s_org = _dot([float(x) for x in origine], _a_c)
                _val_mouth_c = cote.get("value_mm")
                _r_grand = (float(_val_mouth_c) / 2.0
                            if isinstance(_val_mouth_c, (int, float))
                            and float(_val_mouth_c) > 0
                            else float(r_ref))
                if abs(float(r_ref) - _r_grand) <= 0.06:
                    _station_c = tuple(float(x) for x in origine)
                else:
                    _sens_c = 1.0 if (_dot(bbox_max, _a_c) - _s_org) <= (_s_org - _dot(bbox_min, _a_c)) else -1.0
                    _station_c = tuple(float(origine[k]) + _sens_c * _boxax_c * _a_c[k] for k in range(3))
                _dirs_c = [u] + ([_v_c] if _v_c is not None else [])
                _variantes_c = [[tuple(_station_c[k] + _r_grand * _w[k] for k in range(3)),
                                  tuple(_station_c[k] - _r_grand * _w[k] for k in range(3))]
                                 for _w in _dirs_c]
                _ang_c = cote.get("angle_deg")
                if not isinstance(_ang_c, (int, float)) and isinstance(_half_c, (int, float)):
                    _ang_c = math.degrees(float(_half_c))
                _sfx_c = (f" × {_ang_c:g}°" if isinstance(_ang_c, (int, float)) else None)
                # §137 Phase C : repli Ø d'embouchure essayé PAR VUE
                # dans l'ordre doctrine (avant : vue[0] seule — la
                # coupe n'était jamais tentée quand la face refusait,
                # journal-20 test2 : chanfrein interne jamais coté).
                # D'abord le diamètre en un point sur l'arête
                # circulaire d'embouchure (§62 : la paire sur le même
                # cercle est refusée par SW, terrain test2 chanfrein).
                _fb_ok137 = False
                for _vue_fb137 in _vues_ch113:
                    _points_rim_c = []
                    # §63 : directions feuille d'abord (haut/bas du cercle
                    # projeté = sur l'arête dans CETTE vue ; terrain
                    # test2 : le point méridien lisait Ø8,80).
                    _dirs_rim_c = []
                    for _w in (_dirs_feuille(_vue_fb137) + _dirs_c):
                        _wu_c = _unitaire(_w)
                        if _wu_c is not None and _wu_c not in _dirs_rim_c:
                            _dirs_rim_c.append(_wu_c)
                    for _w in _dirs_rim_c:
                        for _sgn_c in (1.0, -1.0):
                            _points_rim_c.append(tuple(
                                _station_c[k] + _sgn_c * _r_grand * _w[k] for k in range(3)))
                    if not _points_rim_c:
                        continue
                    _ok_c, _det_c = pose(
                        cote, _vue_fb137, [_points_rim_c[0]],
                        variantes=[[p] for p in _points_rim_c],
                        attendu=2.0 * _r_grand,
                        methode_forcee="AddDiameterDimension2",
                        texte_prefix="Ø", texte_suffix=_sfx_c,
                        deadline=time.monotonic() + 8.0,  # §133 : budget FRAIS pour le repli (journal-18 : l'essai natif avait mangé les 20 s de la cote, repli tué à 0,0 s)
                        note_extra="diamètre d'embouchure × angle")
                    if not _ok_c:
                        _ok_c, _det_c = pose(
                            cote, _vue_fb137, _variantes_c[0], variantes=_variantes_c,
                            texte_prefix="Ø", texte_suffix=_sfx_c,
                            deadline=time.monotonic() + 8.0,  # §133 : idem
                            note_extra="diamètre d'embouchure × angle")
                    if _ok_c:
                        _fb_ok137 = True
                        break
                if not _fb_ok137:
                    journal.append(f"[non posée] {cote.get('label')} (chamfer) : natif refusé + repli Ø refusé sur {len(_vues_ch113)} vue(s) (§137)")

            elif kind == "radius":
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                # L'arc d'un congé cylindrique est dans le plan
                # perpendiculaire a l'axe (vue de face) ; celui d'un
                # tore (congé circulaire) dans un plan radial (profil).
                mode_vue_r = ("profil" if isinstance(face.get("major_radius_mm"), (int, float))
                              else "face")
                vue = choisit_vue(vues, face.get("axis"), mode_vue_r)
                if vue is None:
                    echec(cote, f"aucune vue ({mode_vue_r}) pour cet axe")
                    continue
                if isinstance(face.get("major_radius_mm"), (int, float)):
                    # Tore : points sur l'arc du congé (plan radial).
                    # Le milieu d'arc est sur l'arête de l'arc ; les
                    # points tangents tomberaient sur les cercles des
                    # cylindres voisins — la relecture tranche (§59).
                    _a_r = _unitaire(face.get("axis"))
                    _u_r = vecteur_perpendiculaire(_a_r) if _a_r else None
                    _v_r = (_unitaire((_a_r[1] * _u_r[2] - _a_r[2] * _u_r[1],
                                       _a_r[2] * _u_r[0] - _a_r[0] * _u_r[2],
                                       _a_r[0] * _u_r[1] - _a_r[1] * _u_r[0]))
                            if _a_r is not None and _u_r is not None else None)
                    _o_r = face.get("origin_mm")
                    _maj_r = float(face["major_radius_mm"])
                    _min_r = float(cote["value_mm"])
                    _pts_r = []
                    if _a_r is not None and _u_r is not None and _v_r is not None and _o_r is not None:
                        # §63 : quadrant du patch seul (origine = point
                        # tangent au cylindre ; le sens axial va vers
                        # le plan tangent, côté centre de la pièce) —
                        # terrain test2 : moitié des points hors face,
                        # lus sur le cercle tangent Ø13. Coupes
                        # d'abord (l'arc de section est une vraie
                        # arête, pas une silhouette).
                        _sens_r = _a_r
                        _ctr_r = [(float(bbox_min[k]) + float(bbox_max[k])) / 2.0 for k in range(3)]
                        if sum((_ctr_r[k] - float(_o_r[k])) * _a_r[k] for k in range(3)) < 0:
                            _sens_r = tuple(-x for x in _a_r)
                        _vues_r = _vues_contenant(face.get("axis"))
                        _vues_r.sort(key=lambda v: (1 if _est_coupe(v) else 0))  # §125 : §113 strict — congé extérieur hors coupe d'abord, coupe en recours
                        if not _vues_r and vue is not None:
                            _vues_r = [vue]
                        _pose_r_ok = False  # §133
                        for _i_rv, _vue_rv in enumerate(_vues_r):
                            _ws_r = []
                            for _w_r in (_dirs_feuille(_vue_rv)
                                         + [_u_r, tuple(-x for x in _u_r),
                                            _v_r, tuple(-x for x in _v_r)]):
                                if _w_r is None:
                                    continue
                                _wu_r = _unitaire(_w_r)
                                if _wu_r is None:
                                    continue
                                if any(abs(_dot(_wu_r, _wv_r)) > 0.999 for _wv_r in _ws_r):
                                    continue
                                _ws_r.append(_wu_r)
                            _pts_r = []
                            for _w_r in _ws_r:
                                _c_r = tuple(float(_o_r[k]) + _maj_r * _w_r[k] for k in range(3))
                                for _ang_r in (45.0, 65.0, 25.0):
                                    _ca_r = math.cos(math.radians(_ang_r))
                                    _sa_r = math.sin(math.radians(_ang_r))
                                    _pts_r.append(tuple(
                                        _c_r[k] + _min_r * (_ca_r * _w_r[k] + _sa_r * _sens_r[k])
                                        for k in range(3)))
                                _pts_r.append(tuple(_c_r[k] + _min_r * _w_r[k] for k in range(3)))
                                _pts_r.append(tuple(_c_r[k] + _min_r * _sens_r[k] for k in range(3)))
                            if _pts_r:
                                _ok_r, _det_r = pose(
                                    cote, _vue_rv, [_pts_r[0]],
                                    variantes=[[p] for p in _pts_r],
                                    journaliser=False,  # §133 : refus par vue en [essai §126], échec final ci-dessous
                                    deadline=min(_dl_holder84[0] or float("inf"), time.monotonic() + 8.0))  # §133 : plafond par vue (journal-18 : 17,7 s brûlées en face, coupe affamée)
                                if _ok_r:
                                    _pose_r_ok = True
                                    break
                    if not _pts_r:
                        echec(cote, "point de sélection indéterminé")
                        continue
                    elif not _pose_r_ok:  # §133
                        echec(cote, "rayon refusé dans toutes les vues candidates (§133)")
                else:
                    rayon_ext = float(cote["value_mm"])
                    pts_cercle = _points_sur_cercle(face, rayon_ext)
                    if not pts_cercle:
                        echec(cote, "point de sélection indéterminé")
                        continue
                    pose(cote, vue, [pts_cercle[0]],
                         variantes=[[p] for p in pts_cercle])

            elif kind in ("position", "spacing"):
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "face")
                if vue is None:
                    echec(cote, "aucune vue de face pour cet axe")
                    continue
                centre = tuple(float(x) for x in (face.get("origin_mm") or (0, 0, 0)))
                axe_local = cote.get("axis")
                prev = centres_precedents.get(axe_local)
                if kind == "position" or prev is None:
                    idx = int(axes_modele.get(axe_local, 0))
                    bord = list(centre); bord[idx] = bbox_min[idx]
                    source = tuple(bord)
                    source_face = None
                else:
                    source, source_face = prev
                centres_precedents[axe_local] = (centre, face)
                # Variantes bord-a-bord : le centre d'un trou est dans
                # le vide (rien a selectionner) — pour les espacements,
                # les deux points sont pris sur les circonferences,
                # dans la meme direction (distance inchangee, et la
                # valeur relue verifie de toute facon).
                variantes = []
                rayon_cible = _rayon_face(face)
                rayon_source = _rayon_face(source_face) if source_face else None
                if rayon_source is not None and rayon_cible is not None:
                    for p_s, p_c in zip(_points_sur_cercle(source_face, rayon_source),
                                        _points_sur_cercle(face, rayon_cible)):
                        variantes.append([p_s, p_c])
                if rayon_cible is not None:
                    for p_rim in _points_sur_cercle(face, rayon_cible):
                        variantes.append([source, p_rim])
                if rayon_source is not None:
                    for p_rim in _points_sur_cercle(source_face, rayon_source):
                        variantes.append([p_rim, centre])
                if rayon_source is not None and rayon_cible is not None:
                    _im = int(axes_modele.get(axe_local, 0))
                    for _sgn in (1.0, -1.0):
                        variantes.append([
                            tuple(float(source[k]) + _sgn * rayon_source * (1.0 if k == _im else 0.0) for k in range(3)),
                            tuple(float(centre[k]) + _sgn * rayon_cible * (1.0 if k == _im else 0.0) for k in range(3)),
                        ])
                if kind == "spacing" and rayon_source is not None and rayon_cible is not None:
                    # Paires CROISEES aux extremes le long de la mesure :
                    # milieux des arcs d'extremite de rainure. Les
                    # variantes meme-angle tombent dans le vide de la
                    # rainure ou sur les jonctions arc/ligne ambigues
                    # (terrain test3 §58 : entraxe 16 jamais selectionne) ;
                    # SolidWorks cote les centres des arcs/cercles designe.
                    _im2 = int(axes_modele.get(axe_local, 0))
                    _ps2 = _points_sur_cercle(source_face, rayon_source)
                    _pc2 = _points_sur_cercle(face, rayon_cible)
                    if _ps2 and _pc2:
                        _slo = min(_ps2, key=lambda pp: pp[_im2])
                        _shi = max(_ps2, key=lambda pp: pp[_im2])
                        _clo = min(_pc2, key=lambda pp: pp[_im2])
                        _chi = max(_pc2, key=lambda pp: pp[_im2])
                        variantes[0:0] = [[_slo, _clo], [_slo, _chi],
                                          [_shi, _clo], [_shi, _chi]]
                variantes.append([source, centre])
                pose(cote, vue, variantes[0], variantes=variantes)

            elif kind in ("slot_width", "pocket_depth", "pocket_size",
                          "pocket_gap", "chamfer_flat", "shoulder_pos",
                          "sheet_flange",  # §79 : longueur de bride §77
                          "turned_segment", "thread_length",
                          "radial_hole_pos", "radial_hole_depth",
                          "flat_width", "flat_height"):
                # Formes §53/§56 : points calculés par le plan, vues
                # candidates CLASSÉES avec la règle « pas de cote sur des
                # lignes cachées » — on essaie les vues où la forme est
                # visible (coupe pour la profondeur, face du côté ouvert
                # pour les côtés/positions de poche...), jamais une vue où
                # les arêtes visées sont en pointillés. Picks sommet
                # d'abord + méthode linéaire forcée par la direction
                # mesurée (anti-angulaire §55).
                variantes = cote.get("points_variantes_mm") or (
                    [cote.get("points_mm")] if cote.get("points_mm") else [])
                variantes = [[tuple(float(x) for x in p) for p in var]
                             for var in variantes if var]
                if not variantes:
                    echec(cote, "points de pose absents du plan")
                    continue
                if kind == "thread_length" and len(variantes) > 1:  # §128 : la profondeur se mesure arête d'entrée -> ligne de fond ; les variantes rentrées (§123) sur la même génératrice font relire la pleine longueur (journal-15 : 7,20 != 3,00)
                    _md128 = cote.get("measure_dir_mm") or []
                    if len(_md128) == 3:
                        def _span128(_v128):
                            return abs(_dot(_v128[0], _md128) - _dot(_v128[1], _md128)) if len(_v128) >= 2 else 1e9
                        variantes.sort(key=lambda _v128: abs(_span128(_v128) - float(cote.get("value_mm") or 0.0)))
                mdir = cote.get("measure_dir_mm")
                if cote.get("face_normal_mm"):
                    # Méplat largeur : vue de face de la normale du méplat.
                    cands = _vues_face(cote.get("face_normal_mm"))
                elif cote.get("plane_dir_mm"):
                    # Mesure dans un plan précis (radiaux §57 : axe + plan du
                    # trou ; méplat hauteur : normale + axe).
                    _up57 = _unitaire(cote.get("plane_dir_mm"))
                    cands = [v for v in _vues_contenant(mdir)
                             if _up57 is not None and abs(_dot(_up57, v["dir"])) <= 0.01]
                elif cote.get("section_only"):
                    # Alésage intérieur tourné (§57) : coupe uniquement.
                    cands = [v for v in _vues_contenant(mdir) if _est_coupe(v)]
                    if not cands:
                        echec(cote, "aucune vue de coupe contenant la mesure "
                                    "intérieure — pas de cote sur lignes cachées")
                        continue
                elif kind == "pocket_depth":
                    cands = [v for v in _vues_contenant(mdir) if _est_coupe(v)]
                    if not cands:
                        echec(cote, "aucune vue de coupe contenant la profondeur "
                                    "de poche — pas de cote sur lignes cachées")
                        continue
                elif kind in ("pocket_size", "pocket_gap"):
                    fdir = cote.get("face_dir_mm")
                    u_f = _unitaire(fdir) if fdir else None
                    cands = []
                    if u_f is not None:
                        # Vue de face du côté ouvert (l'observateur est du
                        # côté d'ouverture : poche visible en pleins traits).
                        # Convention SW (§58, terrain test3 plan3) :
                        # v["dir"] = 3e ligne de R = direction DE VUE
                        # (observateur -> modele) ; observateur du cote
                        # ouvert <=> dot(face_dir, dir) < 0.
                        cands += [v for v in _vues_face(fdir)
                                  if _dot(u_f, v["dir"]) < 0]
                    cands += [v for v in _vues_contenant(mdir) if _est_coupe(v)]
                    if not cands:
                        echec(cote, "ni vue du côté ouvert de la poche ni coupe "
                                    "contenant la mesure — pas de cote sur "
                                    "lignes cachées")
                        continue
                elif kind == "slot_width":
                    f0 = face_de(cote)
                    cands = _vues_face(f0.get("axis") if f0 else None)
                    if not cands:
                        cands = _vues_contenant(mdir)
                elif kind == "chamfer_flat":
                    f0 = face_de(cote)
                    n_ch = _unitaire(f0.get("normal")) if f0 else None
                    cands = []
                    if n_ch is not None:
                        k_ch = min(range(3), key=lambda kk: abs(n_ch[kk]))
                        k_dir = [0.0, 0.0, 0.0]
                        k_dir[k_ch] = 1.0
                        cands += _vues_face(tuple(k_dir))
                    for v in _vues_contenant(mdir):
                        if v not in cands:
                            cands.append(v)
                else:  # shoulder_pos : marches extérieures, vues de profil
                    cands = _vues_contenant(mdir)
                _int_t113 = bool(cote.get("section_only")) or \
                    (kind == "thread_length" and bool(cote.get("interne")))
                cands = _doctrine_vues(cands, _int_t113)  # §113 : intérieur en coupe, extérieur hors coupe
                if not cands:
                    echec(cote, "aucune vue adaptée avec lignes visibles")
                    continue
                for _i_v, vue in enumerate(cands):
                    _var_vue = variantes
                    if kind in ("turned_segment", "thread_length"):
                        # §63 : paires sur les génératrices alignées
                        # feuille en tête (terrain test2 : tronçons
                        # intérieurs Ø3,30/Ø6,00 et longueur M6 en
                        # sélection impossible — les directions du
                        # plan projetaient sur l'axe de la coupe).
                        _face_v = face_de(cote)
                        if _face_v is not None and isinstance(_face_v.get("diameter_mm"), (int, float)):
                            _a_v = _unitaire(_face_v.get("axis"))
                            _o_v = _face_v.get("origin_mm")
                            if _a_v is not None and _o_v is not None:
                                _o3_v = [float(x) for x in _o_v]
                                _stats_v = []
                                for _var0 in variantes:
                                    for _p0 in _var0:
                                        _stats_v.append(sum(
                                            (float(_p0[k]) - _o3_v[k]) * _a_v[k]
                                            for k in range(3)))
                                if _stats_v:
                                    _var_vue = _paires_vue(
                                        vue, _o3_v, _a_v,
                                        float(_face_v["diameter_mm"]) / 2.0,
                                        min(_stats_v), max(_stats_v)) + variantes
                                    # §131 (journal-17 : thread_length a brûlé ses budgets des 2 vues sur les paires « inset » à portée fausse — créées, relues, rejetées) : ne garder que les paires dont la portée axiale EST la valeur attendue ; repli liste complète si le filtre vide tout.
                                    _L131 = cote.get("value_mm")
                                    if isinstance(_L131, (int, float)) and float(_L131) > 0:
                                        _fil131 = []
                                        for _var131 in _var_vue:
                                            if len(_var131) >= 2:
                                                _s131 = [sum((float(_p131[k]) - _o3_v[k]) * _a_v[k] for k in range(3)) for _p131 in _var131[:2]]
                                                if abs(abs(_s131[1] - _s131[0]) - float(_L131)) <= 0.06:
                                                    _fil131.append(_var131)
                                        if _fil131:
                                            _var_vue = _fil131
                    if kind == "thread_length" and _face_v is not None \
                            and isinstance(_face_v.get("diameter_mm"), (int, float)):  # §144 : paires au rayon cosmétique représenté en tête — la longueur filetée se pique sur les lignes dessinées du filetage représenté (face -> fin cosmétique), pas sur les génératrices au nominal (V143 : jamais atteintes dans le budget)
                        _cote144 = dict(cote)
                        _cote144.setdefault("nominal_mm", float(_face_v["diameter_mm"]))
                        _cos144 = _points_longueur_thread139(
                            _face_v, variantes, float(cote.get("value_mm") or 0.0),
                            bbox_min, bbox_max, vue, _cote144,
                            float(_face_v["diameter_mm"]) / 2.0)
                        _vus144 = set()
                        _tete144 = []
                        for _p144 in _cos144:
                            _k144 = tuple(tuple(round(float(x), 3) for x in _pt144) for _pt144 in _p144)
                            if _k144 not in _vus144:
                                _vus144.add(_k144)
                                _tete144.append(_p144)
                        if _tete144:
                            _reste144 = []
                            for _v144 in _var_vue:
                                _k144 = tuple(tuple(round(float(x), 3) for x in _pt144) for _pt144 in _v144)
                                if _k144 not in _vus144:
                                    _reste144.append(_v144)
                            _var_vue = _tete144 + _reste144
                    # §81 terrain test3 : le chanfrein plat était posé
                    # en linéaire nu (« 10 » sans angle ni C) — notation
                    # fabricant « C10 × 45° » sur la cote.
                    _pre_txt81 = _suf_txt81 = None
                    if kind == "chamfer_flat":
                        _pre_txt81 = "C"
                        _ang81 = cote.get("angle_deg")
                        _suf_txt81 = (f" × {_fmt_val(_ang81)}°"
                                      if isinstance(_ang81, (int, float)) else None)
                    ok_v, _det_v = pose(
                        cote, vue, _var_vue[0], variantes=_var_vue,
                        vertex_dabord=True,
                        methode_forcee=_methode_depuis_mesure(vue, mdir),
                        texte_prefix=_pre_txt81, texte_suffix=_suf_txt81,
                        journaliser=False,  # §129 : [essai §126] par vue + échec final ci-dessous
                        deadline=min(_dl_holder84[0] or float("inf"), time.monotonic() + 8.0))  # §129 : plafond par vue (journal-16 : coupe affamée « budget §85 » après 9,6 s en face)
                    if ok_v:
                        break
                if not ok_v and kind != "thread_length":
                    echec(cote, "refusée dans toutes les vues candidates (§129)")
                if not ok_v and kind == "thread_length":
                    # §112 (terrain test2) : SW refuse la linéaire entre
                    # les deux points d'une même génératrice (toutes
                    # variantes) — l'info reste visible en note.
                    _note112 = str(cote.get("label") or "").strip()
                    _fait112 = False
                    for _vue_n112 in cands:
                        _pt_n112 = (_var_vue[0][0] if _var_vue and _var_vue[0] else None)
                        if _pt_n112 is not None and _note112 \
                                and _note_txt122(model, _vue_n112, _pt_n112, _note112, centre_vue=True):  # §114 : centre_vue sans déplacement
                            journal.append(f"[note longueur filetage §112] « {_note112} » dans « {_vue_n112.get('nom')} » (cote linéaire refusée par SolidWorks)")
                            _fait112 = True
                            break
                    if not _fait112:
                        journal.append(f"  (longueur de filetage « {_note112} » non posée : à écrire à la main)")

            elif kind == "profile_note":
                # §72 : bulle du profilé standard — note portant la
                # désignation (propriété « Description » du modèle quand
                # le plan l'a résolue, sinon le nom du profilé). Lignée
                # terrain test1 : l'analyseur retrouve le jeton dans les
                # textes de notes (PROFILE_NAME_MISSING satisfait).
                # §75 : ancrage DANS la feuille — terrain test1, la note
                # partait sous le cadre (bbox_max projeté hors vue).
                # Candidats = coins/centre de la bbox ; garde : projection
                # dans le contour de la vue ET à >=18 mm du bord de la
                # zone des vues (la note est décalée de 15 mm par
                # _note_texte). Repli historique si rien ne passe.
                _des72 = str(cote.get("profile_note_text")
                             or cote.get("profile_designation")
                             or cote.get("label") or "").strip()
                _bornes75 = None
                for _v75 in vues:
                    _o75 = _v75.get("outline_mm") if isinstance(_v75, dict) else None
                    if _o75 and len(_o75) >= 4:
                        _b75 = [float(_o75[0]), float(_o75[1]), float(_o75[2]), float(_o75[3])]
                        _bornes75 = _b75 if _bornes75 is None else [
                            min(_bornes75[0], _b75[0]), min(_bornes75[1], _b75[1]),
                            max(_bornes75[2], _b75[2]), max(_bornes75[3], _b75[3])]

                def _point_ok75(_vue75, _pt75):
                    _f75 = vers_feuille(_vue75, _pt75)
                    if _f75 is None:
                        return False
                    _x75, _y75 = float(_f75[0]) * 1000.0, float(_f75[1]) * 1000.0
                    _o75 = _vue75.get("outline_mm") if isinstance(_vue75, dict) else None
                    if _o75 and len(_o75) >= 4:
                        if not (float(_o75[0]) - 2.0 <= _x75 <= float(_o75[2]) + 2.0
                                and float(_o75[1]) - 2.0 <= _y75 <= float(_o75[3]) + 2.0):
                            return False
                    if _bornes75 is not None:
                        if not (_bornes75[0] + 18.0 <= _x75 <= _bornes75[2] - 18.0
                                and _bornes75[1] + 18.0 <= _y75 <= _bornes75[3] - 18.0):
                            return False
                    return True

                _cands75 = []
                for _sx75 in (0, 1):
                    for _sy75 in (0, 1):
                        for _sz75 in (0, 1):
                            _cands75.append(tuple(
                                bbox_max[_k75] if (_sx75, _sy75, _sz75)[_k75] else bbox_min[_k75]
                                for _k75 in range(3)))
                _cands75.append(tuple(centre_bbox))
                # §81 : purge des doublons préexistants puis note
                # STRICTE ancrée dans une vue (relecture + suppression
                # en échec) — fini les « posées » flottantes §79.
                _nettoie_notes_doublons(model, _des72, journal)
                _fait72 = False
                for _vue72 in vues:
                    for _pt72 in _cands75:
                        if not _point_ok75(_vue72, _pt72):
                            continue
                        if _note_txt122(model, _vue72, _pt72, _des72):
                            journal.append(
                                f"[posée] Bulle profilé « {_des72} » dans « {_vue72['nom']} » (note Description)")
                            _fait72 = True
                            break
                    if _fait72:
                        break
                if not _fait72:
                    for _pt72 in (tuple(bbox_max), tuple(centre_bbox)):
                        for _vue72 in vues:
                            if _note_txt122(model, _vue72, _pt72, _des72):
                                journal.append(
                                    f"[posée] Bulle profilé « {_des72} » dans « {_vue72['nom']} » (note Description)")
                                _fait72 = True
                                break
                        if _fait72:
                            break
                if not _fait72:
                    # §87 terrain test1 : le strict (position relue dans
                    # le contour) échoue partout alors que la note est
                    # créée — repli centre de vue (§79) sur la plus
                    # grande vue : une bulle visible vaut mieux que rien.
                    _vue87 = None
                    _aire87 = -1.0
                    for _v87 in vues or []:
                        _o87 = _v87.get("outline_mm") if isinstance(_v87, dict) else None
                        if _o87 and len(_o87) >= 4:
                            _a87 = abs(float(_o87[2]) - float(_o87[0])) * abs(float(_o87[3]) - float(_o87[1]))
                            if _a87 > _aire87:
                                _aire87, _vue87 = _a87, _v87
                    if _vue87 is not None and _note_txt122(
                            model, _vue87, tuple(centre_bbox), _des72,
                            centre_vue=True):
                        journal.append(
                            f"[posée] Bulle profilé « {_des72} » dans « {_vue87['nom']} » (repli centre de vue §87)")
                        _fait72 = True
                if not _fait72:
                    echec(cote, "bulle profilé impossible (note non créée)")

            elif kind == "sheet_note":
                # §79 : note tôlerie (§77 : épaisseur/rayons/angles) —
                # créée au centre de la plus grande vue (centre_vue).
                _des79 = str(cote.get("profile_note_text")
                             or cote.get("label") or "").strip()

                def _aire79(_v79):
                    _o79 = _v79.get("outline_mm") if isinstance(_v79, dict) else None
                    return (abs(float(_o79[2]) - float(_o79[0]))
                            * abs(float(_o79[3]) - float(_o79[1]))
                            if _o79 and len(_o79) >= 4 else -1.0)

                _vue79 = max(vues, key=_aire79) if vues else None
                _nettoie_notes_doublons(model, _des79, journal)  # §81
                if (_des79 and _vue79 is not None and _note_txt122(
                        model, _vue79, tuple(centre_bbox), _des79,
                        centre_vue=True)):  # §87 : §79 assumé (avant : strict, échec test5)
                    journal.append(
                        f"[posée] Note tôlerie « {_des79} » dans « {_vue79['nom']} »")
                else:
                    echec(cote, "note tôlerie impossible (note non créée)")

            else:
                echec(cote, "type de cote inconnu")
        except _ComMort:
            raise  # arret propre demande par pose() : ne pas marteler un COM mort
        except Exception as exc:  # jamais fatal : on journalise et on continue
            echec(cote, f"exception {type(exc).__name__} : {exc}")

    if spike_autodim:  # §92 : les segments posés par la boucle rendent encombrements/cumulées natifs redondants → seconde passe
        _supprime_redondantes92(model, vues, plan, journal, "après pose")


def enregistrer(doc, chemin_plan: Path, journal: list[str]):
    """Enregistre le plan cote sur lui-meme (demande utilisateur).

    SaveAs3 sur le chemin courant du document, en silencieux (le plan
    est ouvert depuis ce chemin : l'ecraser revient a un Ctrl+S) ;
    repli SaveAs. Retourne le chemin enregistre ou None.
    """
    dest = chemin_plan
    try:
        res = doc.SaveAs3(str(dest), 0, 1)
        if res is not None and not res:
            raise RuntimeError("SaveAs3 a retourné False")
    except Exception:
        try:
            doc.SaveAs(str(dest))
        except Exception as exc:
            journal.append(f"[échec] enregistrement du plan coté ({dest.name}) : {exc}")
            return None
    journal.append(f"[enregistré] {dest}")
    return dest


def _ouvre_plan(sw, chemin_plan: Path):
    """Ouvre le plan ferme en mode editable (Silent) si Alice doit le poser.

    Pattern SolidworksMCP.open_model adapte : liaison tardive, sorties
    byref (repli simple), pause document, verification du chemin relu.
    Retourne (doc, detail_erreur). Cycle complet demande par
    l'utilisateur : Alice ouvre en ecriture, pose, enregistre, puis
    referme le plan qu'elle a ouvert (voir _ferme_plan).
    """
    _flag_members(sw, "OpenDoc6", "GetOpenDocumentByName")

    def _ouvre(byref):
        if byref:
            return sw.OpenDoc6(str(chemin_plan), 3, 1, "",
                               _byref_int(), _byref_int())
        return sw.OpenDoc6(str(chemin_plan), 3, 1, "", 0, 0)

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
            return None, " ; ".join(tentatives) or "document nul retourne"
        doc = trouve
    doc = _late(doc)
    _flag_members(doc, "GetTitle", "GetPathName", "GetType")
    _pause(1.0)
    p, _ = _com_get(doc, "GetPathName")
    if p and _norm_chemin(str(p)) != _norm_chemin(str(chemin_plan)):
        return None, f"chemin relu different : {p}"
    return doc, ""


def _ferme_plan(sw, titre) -> bool:
    """Referme le plan ouvert par Alice (apres enregistrement reussi).

    CloseDoc par le titre, pause document apres fermeture. Retourne
    True si l'appel n'a pas leve. Jamais appele sur un plan que
    l'utilisateur avait ouvert lui-meme.
    """
    if not titre:
        return False
    try:
        _flag_members(sw, "CloseDoc")
        sw.CloseDoc(str(titre))
        _pause(1.0)
        return True
    except Exception:
        return False


def _print_sur(*args, **kwargs) -> None:
    """Impression console qui ne leve JAMAIS (§73, crash terrain).

    OSError [Errno 22] sur pipe stdout cassée (le lecteur Alice
    s'était arrêté sur timeout §69 pendant que la pose tournait) :
    l'exception remontait append -> pose() -> echec() et tuait la
    pose en pleine cotation. Ici : encodage cp1252 en replie, et si
    le tuyau est mort, on avale — la pose continue et SAUVE le plan ;
    seul le flux journal vers Alice est perdu.
    """
    try:
        texte = " ".join(str(a) for a in args)
    except Exception:
        return
    for cand in (texte, texte.encode("cp1252", "replace").decode("cp1252")):
        try:
            print(cand, flush=True)
            return
        except Exception:
            continue


def _affiche_journal(journal) -> None:
    """Imprime le journal sans jamais planter (encodage console, pipe)."""
    try:
        if getattr(journal, "_imprime_en_direct", False):
            return  # déjà imprimé au fil de l'eau (main, §63)
        _print_sur("\n".join(str(j) for j in journal))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# §93 EXPÉRIMENTAL (décision utilisateur : « il pilote librement avec
# Cotation 3, juste pour voir et essayer ») — Qwen 2.5 via Ollama local
# PILOTE LIBREMENT les outils natifs SolidWorks par tool calling
# (/api/chat). Aucune valeur n'est inventée par le LLM : les outils
# n'opèrent que sur les objets réels du plan (énumération des cotes,
# AutoDimension, suppression par nom d'annotation, pipeline
# déterministe complet §92). Journal [llm §93] intégral, tours bornés,
# repli propre si Ollama est injoignable. Variables : ALICE_LLM_URL
# (défaut http://localhost:11434/api/chat), ALICE_LLM_MODELE (défaut
# qwen2.5:7b).
# ---------------------------------------------------------------------------

_SYSTEME_LLM93 = (
    "Tu es Alice en mode EXPÉRIMENTAL Cotation 3. Tu pilotes LIBREMENT "
    "les outils natifs SolidWorks pour coter le plan ouvert : objectif, "
    "un plan complet et sans redondances entre vues. Tu DOIS agir par "
    "les outils, jamais par un simple texte. Commence par lister_cotes. "
    "Tu peux lancer autodimension (AutoDimension natif), supprimer_cote "
    "par nom exact d'annotation, ou cotation_complete (pipeline "
    "déterministe complet). Tu ne connais une cote que si lister_cotes "
    "te l'a montrée. Après autodimension, compare les VALEURS entre les "
    "vues : la même valeur cotée dans deux vues est un doublon — "
    "supprime une copie avec supprimer_cote (garde la première vue). "
    "Après chaque suppression, reliste pour vérifier. Si tu hésites "
    "sur la propreté du résultat, lance cotation_complete. Termine "
    "UNIQUEMENT via l'outil terminer, après vérification, avec un "
    "résumé court en français."
)


def _plan_rainure99(plan):
    """§105 : mini-plan rainure borné (largeur planner + longueur
    entre centres des mêmes cylindres) — rien d'autre. None si le
    plan n'a pas de rainure."""
    _dims = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _slot_ent = set()
    for _c in _dims:
        if str(_c.get("kind") or "") == "slot_width":
            _slot_ent |= set(_c.get("entities") or [])
    if not _slot_ent:
        return None
    _sel = [c for c in _dims
            if str(c.get("kind") or "") == "slot_width"
            or (str(c.get("kind") or "") == "spacing"
                and set(c.get("entities") or []) & _slot_ent)]
    if not _sel:
        return None
    return {"frame": (plan or {}).get("frame") or {}, "dimensions": _sel}


def _centres_rainure99(plan, faces):
    """§107 : centres initiaux (axe -> (centre, face)) pour les
    spacings du mini-plan rainure, lus depuis les positions du
    planner sur les cylindres de la rainure — positions NON posées
    (amorçage de la chaîne des centres de la pose, cf. spacing §58).
    """
    _dims = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _slot_ent = set()
    for _c in _dims:
        if str(_c.get("kind") or "") == "slot_width":
            _slot_ent |= set(_c.get("entities") or [])
    _seed = {}
    if not _slot_ent:
        return _seed
    for _c in _dims:
        if str(_c.get("kind") or "") != "position":
            continue
        for _eid in _c.get("entities") or []:
            if _eid not in _slot_ent:
                continue
            _f = (faces or {}).get(_eid)
            if _f is not None and _f.get("origin_mm"):
                try:
                    _seed[str(_c.get("axis") or "")] = (
                        tuple(float(x) for x in _f["origin_mm"]), _f)
                except Exception:
                    pass
                break
    return _seed


def _plan_filetages111(plan, faces, bbox_min, bbox_max):
    """§111 : mini-plan filetages borné pour le natif-seul — les cotes
    `thread` du planner (appel M4/M6, branche existante de
    `poser_cotes` : face puis coupe + longueur taraudée) et, pour un
    filetage extérieur non traversant, une `thread_length` RECALÉE
    depuis la face d'entrée réelle du cylindre fileté (bbox + origine
    de face) : les `points_mm` du planner §57 tombent sur le tronçon
    intérieur homonyme (terrain test2 : [-15..-12] au lieu de
    [0..-3] sur le Ø6 extérieur). None si aucun filetage au plan."""
    _dims111 = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _threads111 = [c for c in _dims111 if str(c.get("kind") or "") == "thread"]
    if not _threads111:
        return None
    _sel111 = [dict(c) for c in _threads111]
    _frame111 = (plan or {}).get("frame") or {}
    _axes111 = _frame111.get("model_axes_for_local") or {"X": 0, "Y": 1, "Z": 2}
    for _c111 in _threads111:
        if _c111.get("interne") or _c111.get("traversant"):
            continue  # interne : la branche thread pose sa longueur ; traversant : rien
        _nom111, _prof111 = _c111.get("nominal_mm"), _c111.get("depth_mm")
        if not isinstance(_nom111, (int, float)) or not isinstance(_prof111, (int, float)) \
                or float(_prof111) <= 0.05:
            continue
        _face111 = None
        _cands111 = [(fid111, (faces or {}).get(fid111))
                     for fid111 in (_c111.get("entities") or [])]
        _cands111 += [(fid111, _f111) for fid111, _f111 in (faces or {}).items()
                      if all(fid111 != _e111 for _e111 in (_c111.get("entities") or []))]
        for _fid111, _f111 in _cands111:
            if _f111 is not None and isinstance(_f111.get("diameter_mm"), (int, float)) \
                    and abs(float(_f111["diameter_mm"]) - float(_nom111)) <= 0.05:
                _face111 = (_fid111, _f111)
                break
        if _face111 is None:
            continue
        _fid111, _f111 = _face111
        _idx111 = _axes111.get(str(_c111.get("axis") or "X"))
        _org111, _ax111 = _f111.get("origin_mm"), _unitaire(_f111.get("axis"))
        if not isinstance(_idx111, int) or not _org111 or _ax111 is None \
                or bbox_min is None or bbox_max is None:
            continue
        _bmin111, _bmax111 = float(bbox_min[_idx111]), float(bbox_max[_idx111])
        _entree111 = _bmax111 if abs(float(_org111[_idx111]) - _bmax111) <= abs(float(_org111[_idx111]) - _bmin111) else _bmin111
        _sens111 = -1.0 if _entree111 >= _bmax111 else 1.0
        _centre111 = [float(x) for x in _org111]
        _centre111[_idx111] = _entree111
        _r111 = float(_nom111) / 2.0
        _vars111 = []
        for _k111 in range(3):
            if _k111 == _idx111:
                continue
            for _sg111 in (1.0, -1.0):
                _p111 = list(_centre111)
                _p111[_k111] += _sg111 * _r111
                _q111 = list(_p111)
                _q111[_idx111] += _sens111 * float(_prof111)
                _vars111.append([_p111, _q111])
                if float(_prof111) > 0.35:
                    _p111h = list(_p111)
                    _q111h = list(_q111)
                    _p111h[_idx111] += _sens111 * 0.15
                    _q111h[_idx111] -= _sens111 * 0.15
                    _vars111.append([_p111h, _q111h])
        if not _vars111:
            continue
        _sel111.append({
            "kind": "thread_length", "axis": str(_c111.get("axis") or "X"),
            "interne": bool(_c111.get("interne")),  # §113 : doctrine de vue (intérieur -> coupe)
            "value_mm": round(float(_prof111), 4),
            "label": f"Longueur filetage {_c111.get('designation') or ''} {_fmt_val(_prof111)}",
            "entities": [_fid111], "points_mm": _vars111[0],
            "points_variantes_mm": _vars111, "measure_dir_mm": list(_ax111)})
    if not _sel111:
        return None
    return {"type_piece": (plan or {}).get("type_piece"), "frame": _frame111,
            "dimensions": _sel111}


def _plan_gorges112(plan, faces):
    """§112 : mini-plan gorge — Ø de gorge du planner (cylindre réel)
    dont la valeur égale un Ø d'embouchure de chanfrein (même valeur,
    deux géométries : terrain test2 Ø4,4 = gorge ET embouchure du
    chanfrein d'entrée du M6). Le Ø natif sur le cercle de chanfrein
    est supprimé en natif-seul (§92 borné) ; la gorge est reposée par
    la branche diamètre. None si aucun candidat cylindrique."""
    _dims112 = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _mouths112 = [float(c["value_mm"]) for c in _dims112
                  if str(c.get("kind") or "") == "chamfer"
                  and isinstance(c.get("value_mm"), (int, float))]
    if not _mouths112 or not faces:
        return None
    _sel112 = []
    for _c112 in _dims112:
        if str(_c112.get("kind") or "") not in ("diameter", "diameter_profil"):
            continue
        _v112 = _c112.get("value_mm")
        if not isinstance(_v112, (int, float)):
            continue
        if not any(abs(float(_v112) - _m) <= 0.05 for _m in _mouths112):
            continue
        _okc112 = False
        for _fid112 in (_c112.get("entities") or []):
            _f112 = faces.get(_fid112)
            if _f112 is not None and isinstance(_f112.get("diameter_mm"), (int, float)) \
                    and abs(float(_f112["diameter_mm"]) - float(_v112)) <= 0.05 \
                    and not _f112.get("half_angle_rad"):
                _okc112 = True
                break
        if _okc112:
            _sel112.append(dict(_c112))
    if not _sel112:
        return None
    return {"type_piece": (plan or {}).get("type_piece"),
            "frame": (plan or {}).get("frame") or {},
            "dimensions": _sel112}


def _plan_exterieurs113(plan):
    """§113 : mini-plan EXTÉRIEURS du planner pour le natif-seul —
    les cotes extérieures (Ø, tronçons extérieurs, rayon, chanfrein)
    dont le pendant natif a été supprimé en coupe (doctrine) ou qui
    manquent, reposées par `poser_cotes` sur les vues NON coupées
    d'abord. Les encombrements (`overall`) sont exclus : ils sont
    l'affaire des parenthèses §113, pas d'une repose normale."""
    _dims113 = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _sel113 = []
    for _c113 in _dims113:
        _k113 = str(_c113.get("kind") or "")
        if _k113 in ("diameter", "diameter_profil", "radius", "chamfer"):
            if not _c113.get("section_only"):
                _sel113.append(dict(_c113))
        elif _k113 == "turned_segment" and not _c113.get("section_only"):
            _sel113.append(dict(_c113))
    if not _sel113:
        return None
    return {"type_piece": (plan or {}).get("type_piece"),
            "frame": (plan or {}).get("frame") or {},
            "dimensions": _sel113}


def _plan_overalls113(plan, vues):
    """§113 (demande utilisateur) : dimensions maximales extérieures
    (encombrements du planner) qui ne sont cotées NULLE PART sur le
    plan après les passes précédentes -> ajoutées ENTRE PARENTHESES
    (référence, jamais pilotantes) : « (20) », « (Ø15) ». Le texte
    reste décomposé autour de la valeur dynamique (§83)."""
    _dims113 = [c for c in (plan or {}).get("dimensions") or [] if isinstance(c, dict)]
    _ovs113 = [c for c in _dims113 if str(c.get("kind") or "") == "overall"
               and isinstance(c.get("value_mm"), (int, float))]
    if not _ovs113:
        return None
    try:
        _exist113 = _dims_existantes85(vues)
    except Exception:
        _exist113 = []
    _sel113 = []
    for _c113 in _ovs113:
        _v113 = float(_c113["value_mm"])
        _rad113 = "Ø" in str(_c113.get("texte_all") or "")
        _cls113 = "diam" if _rad113 else "lin"
        if any(_e113[0] == _cls113 and isinstance(_e113[1], (int, float))
               and abs(float(_e113[1]) - _v113) <= 0.05 for _e113 in _exist113):
            continue  # déjà coté quelque part : pas de parenthèse
        _cop113 = dict(_c113)
        _cop113["texte_all"] = f"(Ø{_fmt_val(_v113)})" if _rad113 else f"({_fmt_val(_v113)})"
        _sel113.append(_cop113)
    if not _sel113:
        return None
    return {"type_piece": (plan or {}).get("type_piece"),
            "frame": (plan or {}).get("frame") or {},
            "dimensions": _sel113}


def _natif_seul99(model, vues, plan, journal, faces=None, bbox_min=None,
                  bbox_max=None, sauvegarde=None) -> int:
    """§117 DÉPRÉCIÉE — plus aucune interface ne l'appelle (main route
    Cotation 1 vers la pose planner seule) : conservée pour référence
    et pour les tests des mini-plans §§105-113 ; ne pas rebrancher
    sans décision explicite (c'est ce pipeline qui a produit le
    désordre test2 §§109-115).
    §99 EXPÉRIMENTAL (bouton Cotation 1, décision utilisateur) :
    Alice appelle la fonction native qui met les cotes (AutoDimension
    sur toutes les vues), puis supprime UNIQUEMENT les cotes
    redondantes et les surcotations (règles §92, toutes vues). Elle
    n'en place AUCUNE autre : ni import Model Items, ni pose des
    manques du planner. L'analyse après pose montre ce que le natif
    seul ne couvre pas (notes, espacements tournés, bulle...).
    §105 (demande utilisateur explicite, terrain test1) : exception
    rainure bornée — les rayons natifs de bout de rainure (2×R4)
    supprimés par la règle slot §105 sont REMPLACÉS par la cote de
    largeur du planner (8) et sa longueur entre centres via le
    mini-plan rainure (pose §81, valeur relue ou cote retirée).
    §111 (demande utilisateur explicite, terrain test2) : exception
    filetages bornée — le foret avant taraudage (Ø3,3 du M4) et le
    nominal extérieur (Ø6 du M6) natifs sont supprimés (§92 étendu)
    et REMPLACÉS par les appels du planner (M4x0,7 + profondeur,
    M6x1) via le mini-plan filetages, sans import Model Items.
    §112 (terrain test2) : le Ø natif sur le cercle de chanfrein
    d'entrée (valeur = Ø d'embouchure du planner, inutile) est
    supprimé et la gorge de même valeur, si le planner la porte sur
    un cylindre réel, est reposée (mini-plan gorge).
    §113 (demande utilisateur) : doctrine coupe/extérieur — les
    cotes extérieures natives situées en coupe sont supprimées
    (couvertes par le planner) et reposées hors coupe via le
    mini-plan extérieurs ; les encombrements maximaux toujours non
    cotés sont ajoutés entre parenthèses. L'intérieur ne se cote
    qu'en coupe (le M4 en note de coupe, §113).
    """
    _spike_autodim88(model, vues, journal)
    _n = _supprime_redondantes92(model, vues, plan, journal, "natif seul")
    _mini99 = _plan_rainure99(plan)
    if _mini99 and faces is not None and bbox_min is not None and bbox_max is not None:
        journal.append("[rainure §105] remplacement des rayons de bout de rainure par la largeur du planner (et sa longueur entre centres)")
        poser_cotes(model, vues, _mini99, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=False,
                    importer_model_items=False,  # §106 : AUCUN import Model Items en natif-seul
                    centres_init=_centres_rainure99(plan, faces))  # §107 : spacing depuis le centre d'origine
    _mini111 = _plan_filetages111(plan, faces, bbox_min, bbox_max) \
        if faces is not None and bbox_min is not None and bbox_max is not None else None
    if _mini111:
        journal.append("[filetages §111] remplacement du foret/nominal natifs par les appels de filetage du planner (M4/M6, profondeurs)")
        poser_cotes(model, vues, _mini111, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=False,
                    importer_model_items=False)  # §106 : aucun import en natif-seul
    _gorge112 = _plan_gorges112(plan, faces)
    if _gorge112:
        journal.append("[gorge §112] Ø de gorge reposé (le Ø natif de même valeur était sur le cercle de chanfrein d'entrée, défini par le chanfrein lui-même)")
        poser_cotes(model, vues, _gorge112, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=False,
                    importer_model_items=False)  # §106 : aucun import en natif-seul
    _mini_ext113 = _plan_exterieurs113(plan)
    if _mini_ext113 and faces is not None and bbox_min is not None and bbox_max is not None:
        journal.append("[extérieurs §113] cotes extérieures du planner reposées hors coupe (doctrine : intérieur en coupe, extérieur hors coupe quand une vue non coupée existe)")
        poser_cotes(model, vues, _mini_ext113, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=False,
                    importer_model_items=False)  # §106 : aucun import en natif-seul
    _mini_ov113 = _plan_overalls113(plan, vues)
    if _mini_ov113 and faces is not None and bbox_min is not None and bbox_max is not None:
        journal.append("[encombrements §113] dimensions maximales extérieures non cotées ajoutées entre parenthèses (référence)")
        poser_cotes(model, vues, _mini_ov113, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=False,
                    importer_model_items=False)  # §106 : aucun import en natif-seul
    return _n



def _consignes_llm93(chemin=None) -> str:
    """§96 : consignes du pilote lues dans consignes_cotation3.txt (à
    côté de cotation_pose.py) — le fichier fait foi et peut être ajusté
    sans toucher au code. Le LLM ne lit pas de fichier lui-même : Alice
    charge le texte et l'envoie comme prompt système au démarrage.
    Repli sur le prompt embarqué (§95) si le fichier est absent ou
    illisible (exe figé sans le fichier joint)."""
    if chemin is None:
        chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "consignes_cotation3.txt")
    try:
        with open(chemin, encoding="utf-8") as _f:
            _txt = _f.read().strip()
        if _txt:
            return _txt[:8000]
    except Exception:
        pass
    return _SYSTEME_LLM93


def _outils_llm93():
    """Schémas d'outils Ollama (tool calling qwen2.5) du pilotage §93."""
    return [
        {"type": "function", "function": {
            "name": "lister_cotes",
            "description": "Liste les annotations/cotes présentes sur le plan "
                           "(nom, classe, valeur mm, vue). À appeler en premier.",
            "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {
            "name": "autodimension",
            "description": "Lance AutoDimension natif SolidWorks sur toutes les vues.",
            "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {
            "name": "supprimer_cote",
            "description": "Supprime la cote dont le nom d'annotation exact "
                           "est donné (vu dans lister_cotes).",
            "parameters": {"type": "object", "properties": {
                "nom": {"type": "string", "description": "Nom exact de l'annotation"}},
                "required": ["nom"]}}},
        {"type": "function", "function": {
            "name": "cotation_complete",
            "description": "Lance le pipeline déterministe complet (natif + "
                           "suppression du trop + pose des manques, §92).",
            "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {
            "name": "terminer",
            "description": "Termine le pilotage et donne un résumé pour l'utilisateur.",
            "parameters": {"type": "object", "properties": {
                "resume": {"type": "string", "description": "Résumé court du travail fait"}},
                "required": ["resume"]}}},
    ]


def _appel_ollama93(payload: dict) -> dict:
    """POST Ollama /api/chat (stdlib uniquement) ; retourne le body JSON.
    Lève en cas d'échec réseau/HTTP (l'appelant journalise et abandonne)."""
    import urllib.request as _urllib93
    _url = os.environ.get("ALICE_LLM_URL", "http://localhost:11434/api/chat")
    _req = _urllib93.Request(
        _url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with _urllib93.urlopen(_req, timeout=180) as _resp:
        return json.loads(_resp.read().decode("utf-8"))


def _lister_cotes93(vues) -> str:
    """Annotations du plan : « nom | classe valeur mm | vue » — même
    énumération que nettoyage_cotes (§70, GetAnnotations/GetName) +
    valeur lue sur l'objet spécifique de l'annotation."""
    _lignes = []
    for _v in vues or []:
        if not isinstance(_v, dict) or _v.get("objet") is None:
            continue
        _nom_vue = str(_v.get("nom") or "?")
        try:
            _brut, _e = _com_get(_v.get("objet"), "GetAnnotations")
        except Exception:
            continue
        for _an in _items(_brut):
            _nm, _e2 = _com_get(_an, "GetName")
            _val = "?"
            try:
                _spec, _es = _com_get(_an, "GetSpecificAnnotation")
                _tv = _type_valeur_dim85(_cast(_spec, "IDisplayDimension") or _spec)
                if _tv is not None:
                    _val = f"{_tv[0]} {_tv[1]:g} mm"
            except Exception:
                pass
            _lignes.append(f"{_nm} | {_val} | {_nom_vue}")
    return "\n".join(_lignes) if _lignes else "(aucune annotation sur le plan)"


def _execute_outil93(nom, args, model, vues, plan, faces, bbox_min, bbox_max,
                     journal, sauvegarde):
    """Exécute UN outil demandé par le LLM ; retourne (texte, terminé?)."""
    args = args or {}
    if nom == "lister_cotes":
        return _lister_cotes93(vues), False
    if nom == "autodimension":
        _spike_autodim88(model, vues, journal)
        return ("AutoDimension lancé sur toutes les vues. Relance "
                "lister_cotes pour voir les cotes créées."), False
    if nom == "supprimer_cote":
        _nom = str(args.get("nom") or "").strip()
        if not _nom:
            return "nom manquant : utilise un nom exact de lister_cotes", False
        nettoyage_cotes(model, [_nom], journal)
        return (f"Suppression de « {_nom} » demandée — détail au journal "
                "[nettoyage]. Relance lister_cotes pour vérifier."), False
    if nom == "cotation_complete":
        if not plan:
            return "plan de cotation indisponible pour ce plan", False
        poser_cotes(model, vues, plan, faces, bbox_min, bbox_max, journal,
                    sauvegarde=sauvegarde, spike_autodim=_spike_defaut92())
        return ("Pipeline déterministe complet exécuté (§117 base saine : "
                "planner seul — AutoDimension seulement si ALICE_SPIKE_AUTODIM=1)."), False
    if nom == "terminer":
        return str(args.get("resume") or ""), True
    return f"outil inconnu : {nom}", False


def _pilote_llm93(model, vues, plan, journal, faces=None, bbox_min=None,
                  bbox_max=None, sauvegarde=None, appel=None,
                  tours_max: int = 12) -> int:
    """§93 : boucle de pilotage libre du LLM (tool calling Ollama).
    Chaque décision et résultat est journalisé [llm §93] ; sauvegarde
    intermédiaire après chaque outil ; arrêt propre sur injoignabilité
    d'Ollama, réponse sans outil, ``terminer`` ou plafond de tours."""
    _appel = appel or _appel_ollama93
    _modele = os.environ.get("ALICE_LLM_MODELE", "qwen2.5:7b")
    _messages = [
        {"role": "system", "content": _consignes_llm93()},
        {"role": "user", "content": "Cote ce plan de façon complète et "
                                    "propre. Commence par lister_cotes."},
    ]
    journal.append(f"[llm §93] pilotage libre démarré (modèle {_modele}, "
                   f"max {tours_max} tours) — expérimental, outils natifs")
    _tours = 0
    _nudges = 0  # §95 : relances bornées si le modèle répond en texte au lieu d'appeler un outil
    while _tours < tours_max:
        _tours += 1
        _payload = {"model": _modele, "messages": _messages,
                    "tools": _outils_llm93(), "stream": False,
                    # §98 : pas de thinking sur les tours d'outils (plus rapide,
                    # appels plus propres ; ignoré par un Ollama ancien)
                    "think": False,
                    "options": {"temperature": 0.2}}
        try:
            _rep = _appel(_payload)
        except Exception as _ex:
            journal.append(f"[llm §93] Ollama injoignable "
                           f"({type(_ex).__name__}: {_ex}) — pilotage "
                           "abandonné, relance en Cotation 2")
            return 0
        _msg = ((_rep or {}).get("message") or {})
        _appels = _msg.get("tool_calls") or []
        if not _appels:
            journal.append(f"[llm §93] réponse sans outil (tour {_tours}) : "
                           f"{str(_msg.get('content') or '')[:200]}")
            if _nudges < 2 and _tours < tours_max:  # §95 : forçage applicatif borné
                _nudges += 1
                _messages.append({"role": "assistant",
                                  "content": _msg.get("content") or ""})
                _messages.append({"role": "user", "content":
                    "Tu dois agir par les outils, pas par un texte : "
                    "vérifie les doublons entre vues, nettoie si besoin, "
                    "puis appelle terminer."})
                journal.append(f"[llm §93] relance {_nudges}/2 : outil exigé")
                continue
            break
        _messages.append({"role": "assistant",
                          "content": _msg.get("content") or "",
                          "tool_calls": _appels})
        _termine = False
        _res = ""
        for _ac in _appels:
            _fn = ((_ac or {}).get("function") or {})
            _nom = str(_fn.get("name") or "")
            _args = _fn.get("arguments") or {}
            journal.append(f"[llm §93] tour {_tours} : {_nom}("
                           f"{json.dumps(_args, ensure_ascii=False)[:160]})")
            try:
                _res, _termine = _execute_outil93(
                    _nom, _args, model, vues, plan, faces, bbox_min,
                    bbox_max, journal, sauvegarde)
            except Exception as _exo:
                _res, _termine = f"erreur outil {type(_exo).__name__}: {_exo}", False
            journal.append(f"[llm §93] -> {str(_res)[:200]}")
            _messages.append({"role": "tool", "content": str(_res)})
            if sauvegarde is not None:
                try:
                    sauvegarde()
                except Exception:
                    pass
            if _termine:
                break
        if _termine:
            journal.append(f"[llm §93] terminé par le modèle : {str(_res)[:300]}")
            break
    else:
        journal.append(f"[llm §93] plafond de {tours_max} tours atteint — "
                       "arrêt du pilotage")
    return _tours


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:  # console Windows cp1252 : ne jamais planter sur l'impression
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    class _Journal(list):
        """Journal imprimé au fil de l'eau (flush) : un timeout du
        subprocess (§63 terrain test4) ne perd plus la pose déjà
        faite — la sortie partielle est récupérable par Alice."""

        def append(self, item):
            super().append(item)
            try:
                _affiche_journal([item])
            except Exception:
                pass  # §73 : le journal en memoire reste ; la pose continue
            try:
                sys.stdout.flush()
            except Exception:
                pass

    journal = _Journal()
    journal._imprime_en_direct = True  # type: ignore[attr-defined]
    # §70 : passe de nettoyage — "--nettoyage <rapport.json>" retire les
    # doublons designes par l'analyseur (a_supprimer) au lieu de poser.
    _cibles_nettoyage = None
    if "--nettoyage" in argv:
        _i70 = argv.index("--nettoyage")
        if _i70 + 1 >= len(argv):
            _print_sur("Usage : cotation_pose.py <extraction> <plan> <plan.sldrw> "
                  "--nettoyage <rapport_analyse.json>", flush=True)
            return 2
        _chemin_rapport70 = argv[_i70 + 1]
        argv = argv[:_i70] + argv[_i70 + 2:]
        try:
            _rapport70 = json.loads(Path(_chemin_rapport70).read_text(encoding="utf-8"))
        except Exception as exc:
            _print_sur(f"Rapport d'analyse illisible : {exc}", flush=True)
            return 1
        _cibles_nettoyage = []
        for _f70 in _rapport70.get("findings") or []:
            for _n70 in _f70.get("a_supprimer") or []:
                if _n70 and str(_n70) not in _cibles_nettoyage:
                    _cibles_nettoyage.append(str(_n70))
        if not _cibles_nettoyage:
            _print_sur("[nettoyage] aucun doublon à supprimer dans le rapport.", flush=True)
            return 0
    # §93 EXPÉRIMENTAL : "--llm-libre" (bouton Cotation 3) — Qwen (Ollama
    # local) pilote librement les outils natifs via tool calling.
    _mode_llm93 = "--llm-libre" in argv
    if _mode_llm93:
        argv = [a for a in argv if a != "--llm-libre"]
    # §117 BASE SAINE : "--planner-seul" (bouton Cotation 1) — pose
    # déterministe du planner SEULE, aucun AutoDimension automatique.
    # "--natif-seul" (§99) reste accepté comme alias déprécié, routé
    # vers la même branche saine (jamais vers l'ancien natif-seul).
    _mode_planner117 = "--planner-seul" in argv or "--natif-seul" in argv
    if _mode_planner117:
        argv = [a for a in argv if a not in ("--planner-seul", "--natif-seul")]
    # §116 : "--repartir-propre" — efface cotes + notes des vues avant
    # cotation (bases saines ; case GUI « Repartir propre »).
    _mode_propre116 = "--repartir-propre" in argv
    if _mode_propre116:
        argv = [a for a in argv if a != "--repartir-propre"]
    if len(argv) < 3:
        _print_sur("Usage : cotation_pose.py <extraction.json> <plan_cotation.json> <plan.sldrw>", flush=True)
        return 2
    try:
        extraction = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        plan = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        chemin_plan = Path(argv[2])
    except Exception as exc:
        _print_sur(f"Entrées illisibles : {exc}", flush=True)
        return 1

    # §67 : ligne flushée AVANT la connexion COM — si SolidWorks est
    # figé (dialogue resté ouvert), le streamé s'arrête juste après.
    _print_sur(f"[pose] démarrage (Alice {_ALICE_POSE_VERSION}) — connexion à SolidWorks…", flush=True)
    journal.append(f"[version Alice {_ALICE_POSE_VERSION}] si ce journal montre [spike autodim §88], l'exe est ancien : reconstruire Alice.exe (git pull puis PyInstaller) avant de juger le résultat")
    sw, err = _connecter()
    if sw is None:
        _print_sur(err, flush=True)
        return 1
    doc = _document_ouvert(sw, chemin_plan)
    plan_ouvert_par_alice = False
    if doc is None:
        # Alice ouvre elle-meme le plan en mode editable : plus besoin
        # de l'ouvrir a la main avant de cliquer « Coter le plan ».
        _print_sur(f"Plan pas encore ouvert : Alice l'ouvre elle-même ({chemin_plan.name})...", flush=True)
        doc, err_open = _ouvre_plan(sw, chemin_plan)
        if doc is None:
            _print_sur(f"Ouverture du plan par Alice impossible ({err_open}). "
                  "Dernier recours : ouvre-le manuellement dans SolidWorks.", flush=True)
            visibles = [f"{t or '?'} ({c or 'sans chemin'})"
                        for _d, t, c in _documents_ouverts(sw)]
            if visibles:
                _print_sur("Documents ouverts vus par la pose : " + " ; ".join(visibles), flush=True)
            return 1
        plan_ouvert_par_alice = True

    titre, _ = _com_get(doc, "GetTitle")
    journal.append(f"Document : {titre or chemin_plan.name}")
    doc = _cast(doc, "IModelDoc2")  # lectures de vues + enregistrement (classes makepy)
    # Activer le document : indispensable pour la selection par coordonnees.
    # Methode SolidworksMCP : application en liaison tardive (sw vient de
    # _connecter, deja enveloppe), ActivateDoc3 byref, verifie par chemin.
    act_ok, act_detail = _active_le_plan(sw, sw, titre, chemin_plan)
    journal.append("Activation du plan : " + act_detail[:600])
    journal.append("Document actif après activation : " + ("oui" if act_ok else "NON"))
    # swInputDimValOnCreate (10) : sans cela, la creation d'une cote peut
    # ouvrir la boite "entrer la valeur" et bloquer le script (SolidworksMCP
    # coupe ce toggle pendant l'automatisation, le restaure en fin).
    pref_avant = None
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
    # Aucun ForceRebuild avant la selection (pattern SolidworksMCP : les
    # vues d'un plan deja ouvert sont tessellees ; le rebuild se fait
    # apres la pose, une seule fois, par EditRebuild3).

    vues, erreurs_vues = _vues_plan(doc)
    vues_ok = [v for v in vues
               if v["mtv"] is not None and (v.get("mtv_directe") or v["vue_xform"] is not None)]
    if erreurs_vues:
        journal.append("Accès vues délicat : " + " ; ".join(erreurs_vues[:4]))
    journal.append("Vues détectées : " + (", ".join(
        f"{v['nom']} (dir. vue OK)" if v["dir"] else f"{v['nom']} (matrice absente)"
        for v in vues) or "aucune"))
    for v in vues:
        if v.get("pos_mm") and v.get("vue_xform"):
            journal.append(
                f"Repère « {v['nom']} » : Position=({v['pos_mm'][0]:.1f}, {v['pos_mm'][1]:.1f}) mm ; "
                f"origine GetXform=({v['vue_xform'][0] * 1000:.1f}, {v['vue_xform'][1] * 1000:.1f}) mm ; "
                f"échelle={v.get('echelle')}")
    if not vues_ok and _cibles_nettoyage is None:
        journal.append("[arrêt] aucune vue avec matrice exploitable : pose impossible.")
        try:
            sw.SetUserPreferenceToggle(10, True if pref_avant is None else pref_avant)
        except Exception:
            pass
        _affiche_journal(journal)
        return 1

    faces = _faces_par_id(extraction)
    bbox_min, bbox_max = _bbox(extraction)
    mg = extraction.get("model_geometry_evidence") or {}
    kinds = sorted({str(c.get("kind") or "?") for c in (plan.get("dimensions") or [])})
    journal.append(
        "Extraction modèle : "
        + ", ".join(f"{k}={len(mg.get(k) or [])}" for k in
                    ("cylindrical_faces", "conical_faces", "toroidal_faces", "planar_faces"))
        + " ; types de cotes du plan : "
        + (", ".join(kinds) if kinds else "aucune"))
    # §69 : calibrage du repere de projection de chaque vue sur son
    # contour GetOutline (journalise : mode retenu + ecart de centre).
    for _ligne_cal69 in calibre_vues(vues_ok, bbox_min, bbox_max):
        journal.append(_ligne_cal69)

    def _checkpoint():
        # Sauvegarde intermediaire silencieuse apres chaque cote posee :
        # si SolidWorks meurt ensuite (terrain §55), le fichier conserve
        # tout ce qui a ete pose jusque-la.
        try:
            return enregistrer(doc, chemin_plan, []) is not None
        except Exception:
            return False

    try:
        if _mode_propre116:  # §116 : feuille vierge avant toute cotation (modes 1/2/3)
            _nettoie_tout116(doc, vues_ok, journal)
        if _cibles_nettoyage is not None:
            # §70 : nettoyage des doublons seulement (pas de pose).
            journal.append(
                "[nettoyage] suppression des doublons désignés par l'analyse : "
                + ", ".join(_cibles_nettoyage))
            nettoyage_cotes(doc, _cibles_nettoyage, journal)
        elif _mode_planner117:  # §117 base saine : Cotation 1 = planner déterministe seul (filet §71, sans nettoyage RD)
            journal.append("[base saine §117] Cotation 1 : pose déterministe du planner seule — aucun AutoDimension automatique ; chaque cote est choisie sur les entités de la vue et vérifiée (valeur relue, retirée si fausse)")
            poser_cotes(doc, vues_ok, plan, faces, bbox_min, bbox_max, journal,
                        sauvegarde=_checkpoint, spike_autodim=False)
        elif _mode_llm93:  # §93 expérimental : Qwen pilote librement les outils natifs
            _pilote_llm93(doc, vues_ok, plan, journal, faces=faces,
                          bbox_min=bbox_min, bbox_max=bbox_max,
                          sauvegarde=_checkpoint)
        else:
            poser_cotes(doc, vues_ok, plan, faces, bbox_min, bbox_max, journal,
                        sauvegarde=_checkpoint,
                        spike_autodim=_spike_defaut92())  # §117 : planner seul par défaut ; AutoDimension seulement en opt-in ALICE_SPIKE_AUTODIM=1
    except _ComMort as exc:
        journal.append(
            f"[arrêt pose] SolidWorks ne répond plus ({exc}) : les cotes restant "
            "à poser sont abandonnées ; tente un enregistrement final, sinon "
            "Ctrl+S manuel si le plan répond encore.")
    try:  # rebuild unique apres la pose (SolidworksMCP.insert_model_dimensions)
        doc.EditRebuild3()
        _pause(0.25)
    except Exception:
        pass
    enregistre = enregistrer(doc, chemin_plan, journal)
    try:
        sw.SetUserPreferenceToggle(10, True if pref_avant is None else pref_avant)
    except Exception:
        pass
    if plan_ouvert_par_alice:
        # Cycle demande : ouvrir en ecriture -> poser -> enregistrer ->
        # FERMER. Fermeture seulement si l'enregistrement a reussi ;
        # en echec, le plan reste ouvert pour recuperation manuelle.
        if enregistre is not None and _ferme_plan(sw, titre):
            journal.append("[fermé par Alice] plan fermé après enregistrement.")
        elif enregistre is not None:
            journal.append("[ouvert par Alice] fermeture du plan impossible : "
                           "il est peut-être encore ouvert, ferme-le à la main.")
        else:
            journal.append("[ouvert par Alice] enregistrement échoué : plan "
                           "laissé ouvert pour récupération manuelle.")
    _affiche_journal(journal)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
