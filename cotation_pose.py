"""Alice — pose des cotes du plan de cotation dans SolidWorks (phase 2).

Se connecte a l'instance SolidWorks DEJA OUVERTE (GetActiveObject),
retrouve le plan demande parmi les documents ouverts, pose chaque cote
du plan produit par ``cotation_plan.py`` dans la vue adaptee (directions
de vue lues en session via IView.ModelToViewTransform — meme convention
que le probe), puis enregistre le plan cote sur lui-meme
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
import sys
from pathlib import Path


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


def projette_xy(array_data, p_mm):
    """Point modele (mm) -> coordonnees vue (metres, xy).

    Meme convention que le probe : ArrayData = rotation 3x3 row-major,
    translation, echelle ; p_vue = scale * R @ p + T (p en metres).
    """
    if array_data is None or len(array_data) < 13:
        return None
    try:
        R = [float(x) for x in array_data[:9]]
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


def vers_feuille(vue, p_mm):
    """Point modele (mm) -> coordonnees feuille (metres) pour SelectByID2.

    Matrice GetViewXform : elle projette le modele DIRECTEMENT sur la
    feuille (translation = centre de la vue sur la feuille, echelle de
    la vue incluse) — prouve au terrain (§35) : ajouter l'origine
    GetXform la comptait deux fois et les points tombaient hors feuille.
    Repli propriete ModelToViewTransform (modele->vue, sans placement) :
    feuille = origine(GetXform) + point_vue * echelle(GetXform).
    """
    pv = projette_xy(vue.get("mtv"), p_mm)
    if pv is None:
        return None
    if vue.get("mtv_directe"):
        return pv
    array_vue = vue.get("vue_xform")
    if array_vue is None or len(array_vue) < 3:
        return None
    try:
        ox, oy = float(array_vue[0]), float(array_vue[1])
        ech = float(array_vue[2])
    except Exception:
        return None
    return (ox + pv[0] * ech, oy + pv[1] * ech)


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
    for v in vues:
        if v.get("dir") is None:
            continue
        d = abs(_dot(u, v["dir"]))
        score = d if mode == "face" else 1.0 - d
        if score > meilleur_score:
            meilleure, meilleur_score = v, score
    if meilleure is None or meilleur_score < 0.99:
        return None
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
        return (v() if callable(v) else v), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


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
        return win32com.client.GetActiveObject("SldWorks.Application"), None
    except Exception as exc:
        return None, (f"SolidWorks injoignable ({type(exc).__name__} : {exc}). "
                      "Ouvre SolidWorks et le plan, puis reessaie.")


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


def _variante_byref_int():
    """VARIANT byref pour parametre [out] entier (ex. erreurs ActivateDoc3)."""
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    except Exception:
        return None


def _active_le_plan(sw_cast, sw, titre, chemin_plan: Path):
    """Active le document plan ; retourne (ok, detail des essais).

    ActivateDoc3 peut refuser silencieusement (retval False) selon le
    format du nom, ou lever com_error selon la forme d'appel. On essaie
    titre complet (« nom - Feuille1 »), stem seul, chemin complet et nom
    de fichier, chacun via ActivateDoc3 (3 args, variante byref),
    ActivateDoc2 puis dispatch dynamique — en verifiant le document
    reellement actif apres chaque essai, exceptions journalisees.
    Sans document actif, la selection par coordonnees echoue.
    """
    candidats = []
    for cand in (str(titre or ""),
                 str(titre or "").rsplit(" - ", 1)[0],
                 str(chemin_plan),
                 chemin_plan.name):
        if cand and cand not in candidats:
            candidats.append(cand)
    def formes(nom):
        def act3():
            return sw_cast.ActivateDoc3(nom, False, 0)

        def act3_byref():
            return sw_cast.ActivateDoc3(nom, False, 0, _variante_byref_int())

        def act2():
            return sw_cast.ActivateDoc2(nom)

        def act3_dyn():
            return sw.ActivateDoc3(nom, False, 0, None)

        return (("Act3", act3), ("Act3-byref", act3_byref),
                ("Act2", act2), ("Act3-dyn", act3_dyn))

    essais = []
    for nom in candidats:
        for label, fn in formes(nom):
            try:
                res = fn()
            except Exception as exc:
                essais.append(f"{nom!r} {label}: {type(exc).__name__} {str(exc)[:70]}")
                continue
            ret = res[0] if isinstance(res, (tuple, list)) and res else res
            ok = _doc_actif_est_le_plan(sw_cast, chemin_plan)
            essais.append(f"{nom!r} {label} -> {ret!r:.40} actif={'plan' if ok else 'non'}")
            if ok:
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
    """Vues du plan et leurs matrices (modèle→vue, vue→feuille).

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


def _selectionne(model, x_m, y_m, append: bool):
    """SelectByID2 d'une arete ; retourne (ok, detail d'echec)."""
    ext, err_ext = _com_get(model, "Extension")
    if ext is None:
        return False, f"Extension illisible ({err_ext})"
    try:
        res = ext.SelectByID2("", "EDGE", float(x_m), float(y_m), 0.0,
                              bool(append), 0, _callout_vide(), 0)
        return bool(res), ("" if res else "SelectByID2 a retourne False")
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _clear(model) -> None:
    try:
        model.ClearSelection2(True)
    except Exception:
        pass


def _nb_selectionnes(model):
    """Nombre d'entites selectionnees (diagnostic ; None si illisible).

    Essaie l'objet brut puis son cast makepy ISelectionMgr (le terrain
    §35 rendait None sur l'objet cast IModelDoc2 seul).
    """
    sm, _err = _com_get(model, "SelectionManager")
    if sm is None:
        return None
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


def _pose_dimension(model, vue, points_mm, rang: int):
    """Projette les points modele en feuille, les selectionne, insere la cote.

    Retourne (statut, pts_feuille_m, nb_selectionnes, detail) : statut dans
    "ok" | "selection" | "insertion" | "projection" — le journal
    distingue ainsi une selection impossible d'un refus d'insertion.
    """
    pts = []
    for p in points_mm:
        f = vers_feuille(vue, p)
        if f is None:
            return "projection", pts, None, ""
        pts.append(f)
    _clear(model)
    for j, (x, y) in enumerate(pts):
        ok_sel, detail_sel = _selectionne(model, x, y, append=(j > 0))
        if not ok_sel:
            _clear(model)
            return "selection", pts, _nb_selectionnes(model), detail_sel
    nb = _nb_selectionnes(model)
    if nb is not None and nb < len(pts):
        _clear(model)
        return "selection", pts, nb, ""
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    dec = 0.008 + 0.004 * rang  # decalage du texte, en metres sur la feuille
    if len(pts) >= 2:
        dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
        norme = math.hypot(dx, dy)
        if norme > 1e-12:
            cx, cy = mx - (dy / norme) * dec, my + (dx / norme) * dec
        else:
            cx, cy = mx, my + dec
    else:
        cx, cy = mx - dec * 0.7, my + dec * 0.7
    try:
        res = model.InsertDimension2(float(cx), float(cy), 0.0)
    except Exception:
        res = False
    _clear(model)
    return ("ok" if res else "insertion"), pts, nb, ""


def _note_texte(model, vue, point_mm, texte: str) -> bool:
    """Note de plan ancree pres d'un point (repli pour les filetages)."""
    f = vers_feuille(vue, point_mm)
    if f is None:
        return False
    try:
        note = model.InsertNote(float(f[0]), float(f[1]), 0.0)
    except Exception:
        return False
    if note is None:
        return False
    try:
        note.Text = texte
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------
# Pose des cotes du plan
# ----------------------------------------------------------------------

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


def poser_cotes(model, vues, plan: dict, faces: dict, bbox_min, bbox_max, journal: list[str]) -> None:
    frame = plan.get("frame") or {}
    axes_modele = frame.get("model_axes_for_local") or {"X": 0, "Y": 1, "Z": 2}
    centre_bbox = [(bbox_min[i] + bbox_max[i]) / 2.0 for i in range(3)]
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

    def face_de(cote):
        for fid in cote.get("entities") or []:
            if fid in faces:
                return faces[fid]
        return None

    def echec(cote, raison):
        journal.append(f"[non posée] {cote.get('label')} ({cote.get('kind')}) : {raison}")

    def pose(cote, vue, points, note_extra=None):
        rang = rang_suivant(vue["nom"], cote["kind"])
        statut, pts, nb, detail = _pose_dimension(model, vue, points, rang)
        if statut == "ok":
            extra = f" — {note_extra}" if note_extra else ""
            journal.append(f"[posée] {cote.get('label')} dans « {vue['nom']} »{extra}")
            return True
        if statut == "selection":
            coords = " ; ".join(f"({x * 1000:.1f}, {y * 1000:.1f})" for x, y in pts)
            nb_txt = f"{nb} entité(s) sélectionnée(s) sur {len(pts)} ; " if nb is not None else ""
            det_txt = f" ; {detail}" if detail else ""
            echec(cote, f"sélection impossible dans « {vue['nom']} » ({nb_txt}points feuille mm : {coords}{det_txt})")
        elif statut == "projection":
            echec(cote, f"projection impossible dans « {vue['nom']} »")
        else:
            echec(cote, f"InsertDimension2 refusé dans « {vue['nom']} »")
        return False

    centres_precedents: dict[str, tuple] = {}  # axe local -> dernier centre (positions)
    for cote in plan.get("dimensions") or []:
        kind = cote.get("kind")
        try:
            if kind == "overall":
                idx = int(axes_modele.get(cote["axis"], 0))
                vue = choisit_vue(vues, unite_modele(cote["axis"]), "profil")
                if vue is None:
                    echec(cote, "aucune vue de profil pour cet axe")
                    continue
                p1 = list(centre_bbox); p1[idx] = bbox_min[idx]
                p2 = list(centre_bbox); p2[idx] = bbox_max[idx]
                pose(cote, vue, [tuple(p1), tuple(p2)])

            elif kind == "diameter":
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "face")
                if vue is None:
                    echec(cote, "aucune vue de face pour cet axe")
                    continue
                pt = _point_sur_cercle(face, float(cote["value_mm"]) / 2.0)
                if pt is None:
                    echec(cote, "point de sélection indéterminé")
                    continue
                pose(cote, vue, [pt])

            elif kind == "thread":
                face = face_de(cote)
                # Cylindre du groupe le plus proche du nominal du filetage.
                nominal = cote.get("nominal_mm")
                cands = [faces[fid] for fid in (cote.get("entities") or []) if fid in faces]
                if cands and nominal:
                    face = min(cands, key=lambda f: abs(float(f.get("diameter_mm") or 0) - float(nominal)))
                if face is None:
                    echec(cote, "aucun cylindre associé")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "face")
                if vue is None:
                    echec(cote, "aucune vue de face pour cet axe")
                    continue
                rayon = face.get("radius_mm")
                if not isinstance(rayon, (int, float)) and face.get("diameter_mm"):
                    rayon = float(face["diameter_mm"]) / 2.0
                if not isinstance(rayon, (int, float)):
                    echec(cote, "rayon du cylindre indéterminé")
                    continue
                pt = _point_sur_cercle(face, float(rayon))
                if pt is None:
                    echec(cote, "point de sélection indéterminé")
                    continue
                texte = cote.get("designation") or ""
                if cote.get("depth_mm"):
                    texte += f", prof. {cote['depth_mm']:.2f}".replace(".", ",")
                if pose(cote, vue, [pt]):
                    if not _note_texte(model, vue, pt, texte):
                        journal.append(f"  (note filetage « {texte} » non ajoutée : à écrire à la main)")

            elif kind == "chamfer":
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "profil")
                if vue is None:
                    echec(cote, "aucune vue de profil pour cet axe")
                    continue
                u = vecteur_perpendiculaire(face.get("axis"))
                origine = face.get("origin_mm")
                r_ref = face.get("reference_radius_mm")
                if u is None or origine is None or not isinstance(r_ref, (int, float)):
                    echec(cote, "géométrie du cône incomplète")
                    continue
                p1 = tuple(float(origine[i]) + float(r_ref) * u[i] for i in range(3))
                p2 = tuple(float(origine[i]) - float(r_ref) * u[i] for i in range(3))
                pose(cote, vue, [p1, p2], note_extra="vérifier le diamètre d'embouchure")

            elif kind == "radius":
                face = face_de(cote)
                if face is None:
                    echec(cote, "face modèle introuvable")
                    continue
                vue = choisit_vue(vues, face.get("axis"), "profil")
                if vue is None:
                    echec(cote, "aucune vue de profil pour cet axe")
                    continue
                rayon_ext = float(face.get("major_radius_mm") or 0) + float(cote["value_mm"])
                pt = _point_sur_cercle(face, rayon_ext)
                if pt is None:
                    echec(cote, "point de sélection indéterminé")
                    continue
                pose(cote, vue, [pt])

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
                if kind == "position" or axe_local not in centres_precedents:
                    idx = int(axes_modele.get(axe_local, 0))
                    bord = list(centre); bord[idx] = bbox_min[idx]
                    source = tuple(bord)
                else:
                    source = centres_precedents[axe_local]
                centres_precedents[axe_local] = centre
                pose(cote, vue, [source, centre])

            else:
                echec(cote, "type de cote inconnu")
        except Exception as exc:  # jamais fatal : on journalise et on continue
            echec(cote, f"exception {type(exc).__name__} : {exc}")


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


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    journal: list[str] = []
    if len(argv) < 3:
        print("Usage : cotation_pose.py <extraction.json> <plan_cotation.json> <plan.sldrw>")
        return 2
    try:
        extraction = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        plan = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        chemin_plan = Path(argv[2])
    except Exception as exc:
        print(f"Entrées illisibles : {exc}")
        return 1

    sw, err = _connecter()
    if sw is None:
        print(err)
        return 1
    doc = _document_ouvert(sw, chemin_plan)
    if doc is None:
        print(f"Plan non ouvert dans SolidWorks : {chemin_plan.name}. "
              "Ouvre-le dans SolidWorks puis relance la cotation.")
        visibles = [f"{t or '?'} ({c or 'sans chemin'})"
                    for _d, t, c in _documents_ouverts(sw)]
        if visibles:
            print("Documents ouverts vus par la pose : " + " ; ".join(visibles))
        return 1

    titre, _ = _com_get(doc, "GetTitle")
    journal.append(f"Document : {titre or chemin_plan.name}")
    doc = _cast(doc, "IModelDoc2")  # ecritures en lie directe (classes makepy)
    # Activer le document : indispensable pour la selection par coordonnees.
    # Le wrapper makepy omet le parametre [out] Errors ; repli 4 arguments.
    # Le resultat est journalise (l'ancien except: pass masquait l'echec).
    sw_cast = _cast(sw, "ISldWorks")
    act_ok, act_detail = _active_le_plan(sw_cast, sw, titre, chemin_plan)
    journal.append("Activation du plan : " + act_detail[:600])
    journal.append("Document actif après activation : " + ("oui" if act_ok else "NON"))
    if _est_un_plan(doc):
        try:  # reconstruire/tesseller : les aretes ne sont selectionnables par
            doc.ForceRebuild3(True)  # coordonnees qu'apres un rebuild (Millwright)
        except Exception:
            pass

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
    if not vues_ok:
        journal.append("[arrêt] aucune vue avec matrice exploitable : pose impossible.")
        print("\n".join(journal))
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
    poser_cotes(doc, vues_ok, plan, faces, bbox_min, bbox_max, journal)
    enregistrer(doc, chemin_plan, journal)
    print("\n".join(journal))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
