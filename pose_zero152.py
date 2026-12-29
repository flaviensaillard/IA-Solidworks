# -*- coding: utf-8 -*-
"""Moteur de pose « DimXpert » réécrit ENTIEREMENT à zéro (§152).

Demande utilisateur : repartir de 0 en suivant exactement la procédure
DimXpert, sans réutiliser l'ancien moteur de pose. Ce fichier n'importe
RIEN des anciens moteurs (§§146-151 importaient la plomberie COM, la
calibration et les helpers de texte/suppression de l'ancien code —
c'était le défaut reproché). Tout est réécrit ici : connexion,
ouverture, vues, projection modèle->feuille, récolte, sélection,
création, texte, suppression vérifiée.

Procédure reproduite (aide Dassault « DimXpert » en dessin) :
  1. Smart Dimension + onglet DimXpert ;
  2. sélection d'une entité (arête / sommet / centre) dans une vue ;
  3. clic sur la fonction manufacturée représentée par cette arête ;
  4. DimXpert applique TOUTES les cotes de cette fonction DANS CETTE VUE.
Ici : pour chaque fonction du schéma (analyse amont = planner, inchangé,
ce n'est pas le moteur de pose), on récolte les entités modèle visibles
des vues, on sélectionne l'entité de la fonction (IView.SelectEntity,
voie documentée), on crée la cote du type de la fonction, on vérifie la
valeur relue (+-0,05 mm) et le texte par relecture ; échec -> suppression
vérifiée par re-scan et candidat suivant ; jamais de cote inventée,
jamais de note de repli : cote réelle vérifiée ou [non posée] journalisée.

Choix techniques propres à cette réécriture :
- projection : IView.ModelToViewTransform (officiel) + GetXform, puis
  AUTO-VÉRIFICATION par le contour de la vue (GetOutline) : la variante
  de mapping retenue est celle dont la boîte projetée du modèle épouse
  le contour au mm près ; sinon la vue est écartée et journalisée
  (aucune pose aveugle). Aucun calibrage hérité.
- filetages : cote LINÉAIRE radiale entre génératrices (voie §138
  validée terrain sur l'ancien moteur — le littéral SetText(0) est muet
  sur une cote diamètre), texte littéral direct d'abord (§138), force
  DisplayAsLinear en retry seulement, toujours vérifié par relecture.
- chanfrein : vraie cote de chanfrein native (AddSpecificDimension = 10)
  sur entités SÉLECTIONNÉES (génératrice + arête d'entrée, comme l'outil
  interactif), vérifiée valeur+texte, suppression REVÉRIFIÉE par re-scan
  (un orphelin non supprimable arrête la fonction, journalisé) ; replis
  jambe axiale entre cercles puis embouchure en littéral jambe×angle.
- profondeur des taraudages internes non cotée (demande utilisateur) ;
  désignation nue seule.
"""
import json
import math
import re
import sys
import time
from pathlib import Path

try:
    import win32com.client as _w32
    import pythoncom as _pycom
except Exception:  # hors Windows / tests : les fakes prennent le relais
    _w32 = None
    _pycom = None

TOL_ENT = 0.06    # appariement entité <-> valeur du schéma (mm)
TOL_LEC = 0.05    # relecture de la cote créée (mm)


# --------------------------------------------------------------------------
# Liaison COM minimale (réécrite : dynamique tardive + CastTo typé)
# --------------------------------------------------------------------------

def dyn(obj):
    if obj is None or _w32 is None:
        return obj
    try:
        return _w32.dynamic.Dispatch(obj)
    except Exception:
        return obj


def cast(obj, iface):
    if obj is None or _w32 is None:
        return None
    try:
        return _w32.CastTo(obj, iface)
    except Exception:
        return None


def get1(obj, name):
    """Propriété ou méthode sans argument, en liaison tardive. None si illisible."""
    o = dyn(obj)
    if o is None:
        return None
    try:
        v = getattr(o, name)
    except Exception:
        return None
    if callable(v):
        try:
            return v()
        except Exception:
            return None
    return v


def vals(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [float(x) for x in v if isinstance(x, (int, float))]
    try:
        return [float(x) for x in v if isinstance(x, (int, float))]
    except Exception:
        return []


def items(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return list(v)
    try:
        return list(v)
    except Exception:
        return []


def byref_int0():
    if _pycom is None:
        return 0
    return _pycom.VARIANT(_pycom.VT_BYREF | _pycom.VT_I4, 0)


def callout_null():
    if _pycom is None:
        return None
    try:
        return _pycom.VARIANT(_pycom.VT_DISPATCH, None)
    except Exception:
        return None


def pause(s):
    try:
        time.sleep(s)
    except Exception:
        pass


# --------------------------------------------------------------------------
# Petite géométrie (mm, espace modèle)
# --------------------------------------------------------------------------

def vsub(a, b):
    return (float(a[0] - b[0]), float(a[1] - b[1]), float(a[2] - b[2]))


def vadd(a, b):
    return (float(a[0] + b[0]), float(a[1] + b[1]), float(a[2] + b[2]))


def vmul(a, s):
    return (float(a[0] * s), float(a[1] * s), float(a[2] * s))


def vdot(a, b):
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def vunit(a):
    if a is None:
        return None
    n = math.sqrt(vdot(a, a))
    if n < 1e-12:
        return None
    return (a[0] / n, a[1] / n, a[2] / n)


def mm3(seq):
    v = vals(seq)
    if len(v) < 3:
        return None
    return (v[0] * 1000.0, v[1] * 1000.0, v[2] * 1000.0)


def dist_pt_axis(p, o, a):
    r = vsub(p, o)
    s = vdot(r, a)
    perp = vsub(r, vmul(a, s))
    return math.sqrt(max(0.0, vdot(perp, perp)))


def foot_on_axis(p, o, a):
    return vadd(o, vmul(a, vdot(vsub(p, o), a)))


def station(p, o, a):
    return vdot(vsub(p, o), a)


# --------------------------------------------------------------------------
# Journal (imprimé au fil de l'eau)
# --------------------------------------------------------------------------

class Journal(list):
    def append(self, ligne):
        super().append(ligne)
        try:
            print(ligne, flush=True)
        except Exception:
            pass
        try:
            sys.stdout.flush()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Connexion / ouverture (rien d'hérité)
# --------------------------------------------------------------------------

def connect_sw():
    if _w32 is None:
        return None
    try:
        return _w32.GetActiveObject("SldWorks.Application")
    except Exception:
        pass
    try:
        return _w32.Dispatch("SldWorks.Application")
    except Exception:
        return None


def find_open_doc(sw, plan_path):
    docs = items(get1(sw, "GetDocuments"))
    cible = str(plan_path)
    titre_cible = Path(plan_path).stem.lower()
    for d in docs:
        if d is None:
            continue
        pth = get1(d, "GetPathName")
        if pth and str(pth).lower() == cible.lower():
            return d
    for d in docs:
        if d is None:
            continue
        t = get1(d, "GetTitle") or ""
        if str(t).lower().startswith(titre_cible):
            return d
    return None


def open_doc(sw, plan_path):
    s = dyn(sw)
    for meth in ("OpenDoc6", "OpenDoc"):
        try:
            if meth == "OpenDoc6":
                doc = s.OpenDoc6(str(plan_path), 3, 0, "", byref_int0(), byref_int0())
            else:
                doc = s.OpenDoc(str(plan_path), 3, 0, "", byref_int0(), byref_int0())
            if doc is not None:
                return doc
        except Exception:
            continue
    return None


def activate_doc(sw, doc, plan_path):
    titre = get1(doc, "GetTitle") or Path(plan_path).name
    try:
        dyn(sw).ActivateDoc3(str(titre), True, 0)
        return ("oui", str(titre))
    except Exception as e:
        return (f"NON ({type(e).__name__})", str(titre))


def save_doc(model):
    try:
        dyn(model).Save()
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------
# Vues + projection modèle->feuille auto-vérifiée
# --------------------------------------------------------------------------

def make_view(obj):
    nom = get1(obj, "GetName2") or get1(obj, "Name") or "?"
    outline = vals(get1(obj, "GetOutline"))  # mètres feuille [xmin,ymin,xmax,ymax]
    arr = vals(get1(get1(obj, "ModelToViewTransform"), "ArrayData"))
    xf13 = vals(get1(obj, "GetViewXform"))
    pos = vals(get1(obj, "GetXform"))
    rot = arr[:9] if len(arr) >= 9 else xf13[:9]
    trans = arr[9:12] if len(arr) >= 12 else xf13[9:12]
    scale = 0.0
    if len(arr) > 12 and arr[12] > 0:
        scale = float(arr[12])
    elif len(xf13) > 12 and xf13[12] > 0:
        scale = float(xf13[12])
    elif len(pos) > 2 and pos[2] > 0:
        scale = float(pos[2])
    return {
        "nom": str(nom), "obj": obj, "outline": outline,
        "rot": rot, "trans": trans, "scale": scale,
        "pos": pos[:2] if len(pos) >= 2 else None,
        "dir": None, "proj": None, "rang": 0,
        "coupe": ("coupe" in str(nom).lower() or "section" in str(nom).lower()),
    }


def list_views(doc):
    """GetFirstView/GetNextView : la première est la feuille, on la saute."""
    d = dyn(doc)
    out = []
    try:
        v = d.GetFirstView()
    except Exception:
        return out
    premiere = True
    garde = 0
    while v is not None and garde < 50:
        garde += 1
        try:
            nxt = dyn(v).GetNextView()
        except Exception:
            nxt = None
        if not premiere:
            out.append(make_view(v))
        premiere = False
        v = nxt
    return out


def _uv(proj, p_mm):
    x, y, z = float(p_mm[0]) / 1000.0, float(p_mm[1]) / 1000.0, float(p_mm[2]) / 1000.0
    r, t = proj["rot"], proj["trans"]
    if proj["colmajor"]:
        return (r[0] * x + r[3] * y + r[6] * z + t[0],
                r[1] * x + r[4] * y + r[7] * z + t[1])
    return (r[0] * x + r[1] * y + r[2] * z + t[0],
            r[3] * x + r[4] * y + r[5] * z + t[1])


def sheet_point(vue, p_mm):
    """Point modèle (mm) -> feuille (m), via la projection auto-vérifiée."""
    pr = vue.get("proj")
    if pr is None:
        return None
    u, v = _uv(pr, p_mm)
    if pr["anchor"] == "centre":
        du, dv = u - pr["cuv"][0], v - pr["cuv"][1]
        bx, by = pr["cxy"]
    else:
        du, dv = u, v
        bx, by = pr["pos"]
    s = pr["s"]
    if pr["swap"]:
        return (bx + s * dv, by + s * du)
    return (bx + s * du, by + s * dv)


def _aabb_errors(vue, pr, coins_mm):
    pts = []
    old = vue.get("proj")
    vue["proj"] = pr
    try:
        for c in coins_mm:
            pts.append(sheet_point(vue, c))
    finally:
        vue["proj"] = old
    if not pts or any(p is None for p in pts) or len(vue.get("outline") or []) < 4:
        return None
    ou = vue["outline"]
    calc = (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))
    return sum(abs(calc[i] - float(ou[i])) for i in range(4))


def build_projection(vue, bbox_min, bbox_max):
    """Choisit la variante de mapping dont la boîte projetée épouse le
    contour de la vue (GetOutline). Retourne (ok, détail journal)."""
    if len(vue.get("outline") or []) < 4:
        return (False, "contour de vue illisible (GetOutline)")
    if len(vue.get("rot") or []) < 9:
        return (False, "matrice de vue illisible (ModelToViewTransform/GetViewXform)")
    trans = list(vue.get("trans") or [])
    while len(trans) < 3:
        trans.append(0.0)
    vue["trans"] = trans[:3]
    coins = [(x, y, z) for x in (bbox_min[0], bbox_max[0])
             for y in (bbox_min[1], bbox_max[1]) for z in (bbox_min[2], bbox_max[2])]
    centre_modele = tuple((float(bbox_min[i]) + float(bbox_max[i])) / 2.0 for i in range(3))
    ou = vue["outline"]
    cxy = ((float(ou[0]) + float(ou[2])) / 2.0, (float(ou[1]) + float(ou[3])) / 2.0)
    pos = vue.get("pos") or cxy
    sca = float(vue.get("scale") or 0.0)
    candidates = []
    for colmajor in (False, True):
        base = dict(vue)
        base["rot"] = vue["rot"]
        base["trans"] = vue["trans"]
        base["colmajor"] = colmajor
        cuid = _uv(base, centre_modele)
        for anchor, s in (("pos", sca if sca > 0 else 1.0), ("pos", 1.0),
                          ("centre", sca if sca > 0 else 1.0), ("centre", 1.0)):
            for swap in (False, True):
                pr = {"rot": vue["rot"], "trans": vue["trans"], "colmajor": colmajor,
                      "anchor": anchor, "s": float(s), "swap": swap,
                      "pos": (float(pos[0]), float(pos[1])), "cuv": cuid, "cxy": cxy}
                err = _aabb_errors(vue, pr, coins)
                if err is not None:
                    candidates.append((err, pr))
    if not candidates:
        return (False, "aucune projection candidate")
    candidates.sort(key=lambda e: e[0])
    err, pr = candidates[0]
    if err > 0.01:
        return (False, f"projection non vérifiable : écart contour {err * 1000:.1f} mm > 10 mm")
    vue["proj"] = pr
    r = pr["rot"]
    vue["dir"] = (r[2], r[5], r[8]) if pr["colmajor"] else (r[6], r[7], r[8])
    vue["dir"] = vunit(vue["dir"]) or (0.0, 0.0, 1.0)
    return (True, f"projection {pr['anchor']}{'_swap' if pr['swap'] else ''} "
                  f"échelle={pr['s']:g} écart contour={err * 1000:.2f} mm")


def sheet_axis_dir(vue, axe):
    """Direction de l'axe modèle projetée en feuille (unitaire, métrique)."""
    c = (0.0, 0.0, 0.0)
    p = sheet_point(vue, c)
    q = sheet_point(vue, vmul(axe, 10.0))
    if p is None or q is None:
        return None
    return vunit((q[0] - p[0], q[1] - p[1], 0.0))


# --------------------------------------------------------------------------
# Récolte des entités modèle visibles d'une vue
# --------------------------------------------------------------------------

def _edge_ends(ent):
    pts = []
    for nom in ("GetStartVertex", "GetEndVertex"):
        try:
            vtx = dyn(ent).__getattribute__(nom)()
        except Exception:
            return None
        p = mm3(vals(get1(vtx, "GetPoint")))
        if p is None:
            return None
        pts.append(p)
    return tuple(pts) if len(pts) == 2 else None


def _silh_curve_ends(ent):
    sil = cast(ent, "ISilhouetteEdge")
    if sil is None:
        return (None, None)
    cr = get1(sil, "GetCurve")
    ends = None
    p1 = mm3(vals(get1(sil, "GetStartPoint")))
    p2 = mm3(vals(get1(sil, "GetEndPoint")))
    if p1 is not None and p2 is not None:
        ends = (p1, p2)
    return (cr, ends)


def harvest(vue):
    cercles, lignes, sommets = [], [], []
    brut = {1: 0, 2: 0, 4: 0}
    silh_sans = 0
    refs = []   # enveloppes gardées en vie (anti-collision id())
    seen = set()
    obj = vue.get("obj")
    if obj is None:
        return {"cercles": cercles, "lignes": lignes, "sommets": sommets,
                "_brut": brut, "_silh_sans": 0, "_refs": refs}
    vo = dyn(obj)
    comps = items(get1(obj, "GetVisibleComponents")) or [None]
    for comp in comps:
        for typ in (1, 2, 4):
            try:
                ents = items(vo.GetVisibleEntities2(comp, typ))
            except Exception:
                ents = []
            brut[typ] += len([e for e in ents if e is not None])
            for ent in ents:
                if ent is None or id(ent) in seen:
                    continue
                seen.add(id(ent))
                refs.append(ent)
                silh = (typ == 4)
                if typ == 2:
                    p = mm3(vals(get1(ent, "GetPoint")))
                    if p is not None:
                        sommets.append({"ent": ent, "point": p})
                    continue
                cr = get1(ent, "GetCurve")
                ends = None
                if silh and cr is None:
                    cr, ends = _silh_curve_ends(ent)
                if cr is not None:
                    try:
                        if get1(cr, "IsCircle"):
                            par = vals(get1(cr, "CircleParams"))
                            if len(par) >= 7 and par[6] > 0:
                                cercles.append({
                                    "ent": ent, "centre": mm3(par[:3]),
                                    "axe": vunit(par[3:6]), "rayon": float(par[6]) * 1000.0,
                                    "silh": silh})
                        elif get1(cr, "IsLine"):
                            par = vals(get1(cr, "LineParams"))
                            if len(par) >= 6:
                                d = vunit(par[3:6])
                                if d is not None:
                                    lignes.append({
                                        "ent": ent, "point": mm3(par[:3]), "dir": d,
                                        "ends": ends if silh else _edge_ends(ent),
                                        "silh": silh})
                                elif silh:
                                    silh_sans += 1
                        elif silh:
                            silh_sans += 1
                    except Exception:
                        if silh:
                            silh_sans += 1
                    continue
                if ends:
                    d = vunit(vsub(ends[1], ends[0]))
                    if d is not None:
                        lignes.append({"ent": ent, "point": ends[0], "dir": d,
                                       "ends": ends, "silh": True})
                    else:
                        silh_sans += 1
                elif silh:
                    silh_sans += 1
    return {"cercles": cercles, "lignes": lignes, "sommets": sommets,
            "_brut": brut, "_silh_sans": silh_sans, "_refs": refs}


# --------------------------------------------------------------------------
# Sélection / création / texte / suppression (tout réécrit)
# --------------------------------------------------------------------------

def sel_count(model):
    sm = get1(model, "SelectionManager")
    n = None
    try:
        n = dyn(sm).GetSelectedObjectCount2(-1)
    except Exception:
        pass
    return n


def clear_sel(model):
    try:
        dyn(model).ClearSelection2()
    except Exception:
        pass


def activate_view(model, vue):
    try:
        dyn(model).ActivateView(str(vue.get("nom") or ""))
    except Exception:
        pass
    pause(0.2)


def _select_data(model, vue):
    sm = get1(model, "SelectionManager")
    if sm is None:
        return None
    try:
        sd = dyn(sm).CreateSelectData()
        dyn(sd).View = vue.get("obj")
        return sd
    except Exception:
        return None


def select_entity(model, vue, ent, append, is_silh):
    vo = dyn(vue.get("obj"))
    try:
        if vo is not None and bool(vo.SelectEntity(ent, append)):
            return "SelectEntity"
    except Exception:
        pass
    if is_silh:
        sil = cast(ent, "ISilhouetteEdge")
        if sil is not None:
            sd = _select_data(model, vue)
            for nom, args in (("Select2", (append, sd)), ("Select3", (append, sd)),
                              ("Select", (append,))):
                try:
                    if bool(getattr(dyn(sil), nom)(*args)):
                        return f"Silhouette.{nom}"
                except Exception:
                    continue
    sd = _select_data(model, vue)
    if sd is not None:
        try:
            if bool(dyn(ent).Select4(append, sd)):
                return "Select4+View"
        except Exception:
            pass
    try:
        if bool(dyn(ent).Select4(append, None)):
            return "Select4"
    except Exception:
        pass
    return None


def dims_of_view(vue):
    return [d for d in items(get1(vue.get("obj"), "GetDisplayDimensions")) if d is not None]


def _dim_name(disp):
    try:
        n = dyn(disp).GetNameForSelection()
        if n:
            return str(n)
    except Exception:
        pass
    return None


def _dim_present(vue, name):
    if not name:
        return None
    for d in dims_of_view(vue):
        if _dim_name(d) == name:
            return True
    return False


def delete_dim(model, vue, disp):
    """Suppression vérifiée par re-scan (nom capturé avant, revérifié après)."""
    if disp is None:
        return False
    ext = dyn(get1(model, "Extension"))
    if ext is None:
        return False
    name = _dim_name(disp)
    avant = len(dims_of_view(vue))
    voies = []
    # voie 1 : cote encore sélectionnée juste après création
    try:
        if (sel_count(model) or 0) >= 1 and bool(ext.DeleteSelection2(0)):
            voies.append("sélection directe")
    except Exception:
        pass
    # voie 2 : annotation Select2 puis suppression
    if _dim_present(vue, name) is not False or name is None:
        try:
            ann = get1(disp, "GetAnnotation")
            clear_sel(model)
            if ann is not None and bool(dyn(ann).Select2(False, 0)) and (sel_count(model) or 0) >= 1:
                if bool(ext.DeleteSelection2(0)):
                    voies.append("annotation")
        except Exception:
            pass
    # voie 3 : sélection par nom puis suppression
    if name and _dim_present(vue, name):
        try:
            clear_sel(model)
            if bool(ext.SelectByID2(name, "DIMENSION", 0.0, 0.0, 0.0, False, 0, callout_null(), 0)):
                if bool(ext.DeleteSelection2(0)):
                    voies.append("par nom")
        except Exception:
            pass
    clear_sel(model)
    if name:
        return _dim_present(vue, name) is False
    return len(dims_of_view(vue)) < avant


def text_of(disp, i):
    try:
        return dyn(disp).GetText(i) or ""
    except Exception:
        return ""


def set_text(disp, i, t):
    try:
        dyn(disp).SetText(i, str(t))
        return True
    except Exception:
        return False


def disp_of(res):
    return cast(res, "IDisplayDimension") or dyn(res)


def force_linear(res):
    """DisplayAsLinear=True via cast typé, relu. (Réécrit)"""
    disp = cast(res, "IDisplayDimension")
    if disp is None:
        return False
    try:
        d = dyn(disp)
        d.DisplayAsLinear = True
        return bool(getattr(d, "DisplayAsLinear", False))
    except Exception:
        return False


def set_literal_verified(res, texte):
    """Littéral direct d'abord (séquence validée terrain §138), retry
    après DisplayAsLinear seulement si muet. Vérifié par relecture."""
    tx = str(texte).replace(" ", "")
    disp = disp_of(res)
    try:
        dyn(res).SetText(0, str(texte))
    except Exception:
        try:
            dyn(disp).SetText(0, str(texte))
        except Exception:
            pass
    if tx and tx in text_of(disp, 0).replace(" ", ""):
        return (True, "littéral direct vérifié")
    force_linear(res)
    try:
        dyn(res).SetText(0, str(texte))
    except Exception:
        try:
            dyn(disp).SetText(0, str(texte))
        except Exception:
            pass
    if tx and tx in text_of(disp, 0).replace(" ", ""):
        return (True, "littéral vérifié après DisplayAsLinear")
    return (False, f"texte littéral NON vérifié ({text_of(disp, 0)!r})")


def read_value(res):
    try:
        dim = dyn(res).GetDimension2(0)
        v = get1(dim, "SystemValue")
        if isinstance(v, (int, float)):
            return float(v) * 1000.0
    except Exception:
        pass
    return None


def _text_position(vue, pts_f, rang):
    if not pts_f:
        return (0.0, 0.0)
    mx = sum(p[0] for p in pts_f) / len(pts_f)
    my = sum(p[1] for p in pts_f) / len(pts_f)
    ou = vue.get("outline") or []
    cx = cy = None
    if len(ou) >= 4:
        cx, cy = (float(ou[0]) + float(ou[2])) / 2.0, (float(ou[1]) + float(ou[3])) / 2.0
    pas = 0.012 + 0.006 * int(rang or 0)
    if len(pts_f) == 1:
        return (mx + pas, my + pas)
    dx, dy = pts_f[-1][0] - pts_f[0][0], pts_f[-1][1] - pts_f[0][1]
    if abs(dx) >= abs(dy):
        side = 1.0 if (cy is None or my >= cy) else -1.0
        return (mx, my + side * pas)
    side = 1.0 if (cx is None or mx >= cx) else -1.0
    return (mx + side * pas, my)


def _tools_for(vue, axe, mode):
    """Méthodes de création dans l'ordre DimXpert du type de fonction."""
    adir = sheet_axis_dir(vue, axe) if axe is not None else None
    axial_vertical = True
    if adir is not None:
        axial_vertical = abs(adir[1]) >= abs(adir[0])
    hv_axial = ["AddVerticalDimension2", "AddHorizontalDimension2"] if axial_vertical \
        else ["AddHorizontalDimension2", "AddVerticalDimension2"]
    hv_radial = list(reversed(hv_axial))
    if mode == "diametre":
        return ["AddDiameterDimension2", "AddDimension2"]
    if mode == "rayon":
        return ["AddRadialDimension2", "AddDimension2"]
    if mode == "lineaire_radial":
        return hv_radial + ["AddDimension2"]
    if mode == "lineaire_axial":
        return hv_axial + ["AddDimension2"]
    if mode == "chanfrein_jambe":
        return hv_axial + hv_radial + ["AddDimension2"]
    return hv_axial + ["AddDimension2"]


def create_dim(model, vue, ents, reps_mm, mode, axe, is_silh_flags):
    """Sélection des entités modèle dans la vue puis création par type.
    Retourne (ok, détail, valeur relue mm, objet)."""
    clear_sel(model)
    activate_view(model, vue)
    voies = []
    for j, ent in enumerate(ents):
        voie = select_entity(model, vue, ent, j > 0, bool(is_silh_flags[j]) if j < len(is_silh_flags) else False)
        if voie is None:
            return (False, f"sélection entité {j} refusée (SelectEntity+replis)", None, None)
        voies.append(voie)
    nb = sel_count(model)
    if nb is not None and nb < len(set(id(e) for e in ents)):
        return (False, f"nb sélection {nb} < {len(ents)}", None, None)
    pts_f = []
    for p in reps_mm:
        pf = sheet_point(vue, p)
        if pf is None:
            return (False, "projection repère refusée", None, None)
        pts_f.append((float(pf[0]), float(pf[1])))
    cx, cy = _text_position(vue, pts_f, vue.get("rang") or 0)
    dernier = "création refusée (retour vide)"
    mo = dyn(model)
    for nom_m in _tools_for(vue, axe, mode):
        fn = getattr(mo, nom_m, None)
        if not callable(fn):
            continue
        try:
            res = fn(float(cx), float(cy), 0.0)
        except Exception:
            continue
        if res is None or res is False:
            continue
        if get1(res, "Type2") == 3:
            delete_dim(model, vue, disp_of(res))
            dernier = f"{nom_m} : angulaire écartée"
            continue
        return (True, f"{nom_m} ; {'+'.join(sorted(set(voies)))}", read_value(res), res)
    return (False, dernier, None, None)


# --------------------------------------------------------------------------
# Schéma amont (JSON planner) lu tel quel ; extraction lue par balayage
# --------------------------------------------------------------------------

def collect_faces(extraction):
    faces = {}

    def walk(o):
        if isinstance(o, dict):
            fid = o.get("face_id")
            if fid and ("diameter_mm" in o or "radius_mm" in o or "face_box_size_mm" in o):
                faces[str(fid)] = o
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(extraction)
    return faces


def find_bbox(extraction):
    found = {}

    def walk(o):
        if isinstance(o, dict):
            if "bbox_min_mm" in o and "bbox_max_mm" in o and "min" not in found:
                found["min"] = o["bbox_min_mm"]
                found["max"] = o["bbox_max_mm"]
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(extraction)
    mn, mx = found.get("min"), found.get("max")
    if mn and mx:
        return (tuple(float(x) for x in mn[:3]), tuple(float(x) for x in mx[:3]))
    return None, None


def face_of(spec, faces, diam_attendu=None):
    cands = []
    for fid in spec.get("entities") or []:
        f = faces.get(str(fid))
        if f is not None:
            cands.append(f)
    if not cands:
        return None
    cible = diam_attendu if diam_attendu is not None else (spec.get("nominal_mm") or spec.get("value_mm"))
    if cible:
        def keyf(f):
            d = f.get("diameter_mm")
            if not isinstance(d, (int, float)) and isinstance(f.get("radius_mm"), (int, float)):
                d = float(f["radius_mm"]) * 2.0
            return abs(float(d or 0) - float(cible))
        return min(cands, key=keyf)
    return cands[0]


def axis_of(spec, face):
    if face is not None:
        a = vunit(face.get("axis") or [])
        if a is not None:
            return a
    idx = {"X": 0, "Y": 1, "Z": 2}.get(str(spec.get("axis") or "X").upper(), 0)
    v = [0.0, 0.0, 0.0]
    v[idx] = 1.0
    return tuple(v)


def origin_of(face):
    if face is not None and face.get("origin_mm"):
        try:
            return tuple(float(x) for x in face["origin_mm"][:3])
        except Exception:
            pass
    return (0.0, 0.0, 0.0)


def feature_groups(plan):
    """Fonctions dans l'ordre du schéma ; thread_length accolée à son filetage."""
    specs = list(plan.get("dimensions") or [])
    groups = []
    by_thread = {}
    for sp in specs:
        kind = str(sp.get("kind") or "")
        if kind == "thread_length":
            nom = sp.get("nominal_mm")
            cible = None
            for gname, gspecs in groups:
                if gspecs and str(gspecs[0].get("kind")) == "thread" and abs(float(gspecs[0].get("nominal_mm") or -1) - float(nom or -2)) < 0.01:
                    cible = gspecs
                    break
            if cible is not None:
                cible.append(sp)
                continue
        groups.append((kind, [sp]))
        if kind == "thread":
            by_thread[float(sp.get("nominal_mm") or 0)] = groups[-1][1]
    return groups


def label_of(spec):
    lab = str(spec.get("label") or "").strip()
    if lab:
        return lab
    if spec.get("designation"):
        return str(spec["designation"])
    return f"{spec.get('kind')} {spec.get('value_mm')}"


def fmt_fr(v):
    return ("%g" % float(v)).replace(".", ",")


def view_order(vues, interne, axe=None, faceon=False):
    def key(v):
        pref_classe = 0 if bool(v.get("coupe")) == bool(interne) else 1
        pref_face = 0
        if faceon and axe is not None and v.get("dir") is not None:
            pref_face = 0 if abs(vdot(v["dir"], axe)) > 0.9 else 1
        return (pref_classe, pref_face)
    return sorted(vues, key=key)


# --------------------------------------------------------------------------
# Candidats entités par type de fonction (géométrie modèle uniquement)
# --------------------------------------------------------------------------

def _lignes_axiales(g, axe):
    return [L for L in g["lignes"] if L.get("dir") is not None and abs(vdot(L["dir"], axe)) > 0.998]


def _cands_diametre(spec, face, vues, geoms, valeur, mode):
    axe = axis_of(spec, face)
    orig = origin_of(face)
    diam = float(valeur)
    interne = bool(spec.get("interne"))
    for vue in view_order(vues, interne, axe, faceon=True):
        g = geoms.get(id(vue))
        if not g:
            continue
        la = _lignes_axiales(g, axe)
        vdir = vue.get("dir")
        # (1) paire de génératrices parallèles à distance Ø
        for i in range(len(la)):
            for j in range(i + 1, len(la)):
                if abs(dist_pt_axis(la[j]["point"], la[i]["point"], axe) - diam) <= TOL_ENT:
                    yield {"tag": "paire", "vue": vue,
                           "ents": [la[i]["ent"], la[j]["ent"]],
                           "silh": [bool(la[i].get("silh")), bool(la[j].get("silh"))],
                           "reps": [foot_on_axis(la[i]["point"], orig, axe),
                                    foot_on_axis(la[j]["point"], orig, axe)],
                           "mode": mode}
        # (2) cercle vrai (plan normal à la direction de vue), et cercle de profil
        if vdir is not None:
            for C in g["cercles"]:
                if C.get("axe") is None:
                    continue
                if abs(vdot(C["axe"], vdir)) > 0.99 and abs(2.0 * C["rayon"] - diam) <= TOL_ENT:
                    yield {"tag": "cercle", "vue": vue, "ents": [C["ent"]],
                           "silh": [bool(C.get("silh"))], "reps": [C["centre"]], "mode": mode}
        # (3) silhouette seule au rayon Ø/2
        for L in la:
            if abs(dist_pt_axis(L["point"], orig, axe) - diam / 2.0) <= TOL_ENT:
                yield {"tag": "silh1", "vue": vue, "ents": [L["ent"]],
                       "silh": [bool(L.get("silh"))],
                       "reps": [foot_on_axis(L["point"], orig, axe)], "mode": mode}
        # (4) cercle de profil (vue de chant)
        for C in g["cercles"]:
            if abs(2.0 * C["rayon"] - diam) <= TOL_ENT and (vdir is None or abs(vdot(C["axe"], vdir)) <= 0.99):
                yield {"tag": "profil", "vue": vue, "ents": [C["ent"]],
                       "silh": [bool(C.get("silh"))], "reps": [C["centre"]], "mode": mode}



def _cands_rayon(vues, geoms, valeur, interne=False):
    for vue in view_order(vues, interne):
        g = geoms.get(id(vue))
        if not g:
            continue
        arcs = [C for C in g["cercles"] if abs(C["rayon"] - float(valeur)) <= TOL_ENT]
        arcs.sort(key=lambda C: (0 if C.get("silh") else 1))
        for C in arcs:
            yield {"tag": "rayon", "vue": vue, "ents": [C["ent"]],
                   "silh": [bool(C.get("silh"))], "reps": [C["centre"]], "mode": "rayon"}


def _items_station(g, axe):
    items = []
    for S in g["sommets"]:
        items.append((vdot(S["point"], axe), S["ent"], S["point"], False))
    for C in g["cercles"]:
        items.append((vdot(C["centre"], axe), C["ent"], C["centre"], bool(C.get("silh"))))
    for L in g["lignes"]:
        if L.get("ends"):
            for e in L["ends"]:
                items.append((vdot(e, axe), L["ent"], e, bool(L.get("silh"))))
        elif L.get("dir") is not None and abs(vdot(L["dir"], axe)) < 0.3:
            items.append((vdot(L["point"], axe), L["ent"], L["point"], bool(L.get("silh"))))
    return items


def _cands_axial(spec, face, vues, geoms, valeur):
    axe = axis_of(spec, face)
    hint = None
    pts = spec.get("points_mm") or []
    if len(pts) >= 2 and pts[0] is not None and pts[1] is not None:
        mid = tuple((float(pts[0][k]) + float(pts[1][k])) / 2.0 for k in range(3))
        hint = vdot(mid, axe)
    for vue in view_order(vues, bool(spec.get("interne")), axe):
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
    """(rmin, rmax, jambe_axiale, jambe_radiale) de la bande conique."""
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
    """Replis entités du chanfrein : (1) jambe axiale entre cercles
    d'embouchure/base en profil ; (2) embouchure par extrémités de
    génératrices (texte littéral jambe côté pose)."""
    axe = axis_of(spec, face)
    orig = origin_of(face)
    mouth = float(spec.get("mouth_diameter_mm") or spec.get("value_mm") or 0)
    rmin, rmax, leg_ax = _cone_band(spec, face, axe)
    if leg_ax and rmin is not None and rmax is not None and rmax - rmin > 0.05:
        for vue in view_order(vues, bool(spec.get("interne")), axe):
            g = geoms.get(id(vue))
            if not g:
                continue
            vdir = vue.get("dir")
            if vdir is not None and abs(vdot(vdir, axe)) > 0.3:
                continue
            cerc = [C for C in g["cercles"]
                    if C.get("axe") is not None and abs(vdot(C["axe"], axe)) > 0.99
                    and dist_pt_axis(C["centre"], orig, axe) <= 0.1]
            for i in range(len(cerc)):
                for j in range(i + 1, len(cerc)):
                    rayons = sorted((float(cerc[i]["rayon"]), float(cerc[j]["rayon"])))
                    if abs(rayons[0] - rmin) > TOL_ENT or abs(rayons[1] - rmax) > TOL_ENT:
                        continue
                    if abs(abs(station(cerc[j]["centre"], orig, axe) - station(cerc[i]["centre"], orig, axe)) - float(leg_ax)) > TOL_ENT:
                        continue
                    yield {"tag": "chanfrein-jambe", "vue": vue,
                           "ents": [cerc[i]["ent"], cerc[j]["ent"]],
                           "silh": [bool(cerc[i].get("silh")), bool(cerc[j].get("silh"))],
                           "reps": [cerc[i]["centre"], cerc[j]["centre"]],
                           "mode": "chanfrein_jambe", "attendu": float(leg_ax)}
    for vue in view_order(vues, bool(spec.get("interne")), axe):
        g = geoms.get(id(vue))
        if not g:
            continue
        items_pts = [(S["point"], S["ent"]) for S in g["sommets"]]
        for L in g["lignes"]:
            if L.get("ends"):
                for e in L["ends"]:
                    items_pts.append((e, L["ent"]))
        for i in range(len(items_pts)):
            for j in range(i + 1, len(items_pts)):
                if items_pts[i][1] is items_pts[j][1]:
                    continue
                pi, pj = items_pts[i][0], items_pts[j][0]
                if abs(station(pi, orig, axe) - station(pj, orig, axe)) > 0.06:
                    continue
                if abs(dist_pt_axis(pi, orig, axe) - mouth / 2.0) > TOL_ENT:
                    continue
                if abs(dist_pt_axis(pj, orig, axe) - mouth / 2.0) > TOL_ENT:
                    continue
                rel = vsub(pj, pi)
                perp = vsub(rel, vmul(axe, vdot(rel, axe)))
                if abs(math.sqrt(max(0.0, vdot(perp, perp))) - mouth) > TOL_ENT:
                    continue
                yield {"tag": "chanfrein-emb", "vue": vue,
                       "ents": [items_pts[i][1], items_pts[j][1]], "silh": [False, False],
                       "reps": [pi, pj], "mode": "diametre", "attendu": mouth}


# --------------------------------------------------------------------------
# Texte par type de cote (relecture systématique)
# --------------------------------------------------------------------------

def apply_text(res, spec, cand):
    disp = disp_of(res)
    kind = str(spec.get("kind") or "")
    tag = cand.get("tag") or ""
    if kind == "thread":
        des = str(spec.get("designation") or "").strip()
        if not des:
            return (False, "désignation absente")
        ok, det = set_literal_verified(res, des)
        if ok:
            t1 = text_of(disp, 1)
            if "Ø" in t1 or "<MOD" in t1:
                set_text(disp, 1, "")
        return (ok, det)
    if tag == "chanfrein-emb":
        leg = spec.get("leg_mm") or spec.get("axial_mm")
        ang = spec.get("angle_deg")
        if isinstance(leg, (int, float)) and isinstance(ang, (int, float)):
            ok, det = set_literal_verified(res, f"{fmt_fr(leg)} × {fmt_fr(ang)}°")
            return (ok, f"littéral jambe×angle ({det})" if ok else det)
        return (False, "jambe/angle absents pour le littéral")
    if cand.get("mode") == "diametre" or tag in ("cercle", "profil", "paire", "silh1") and kind != "chamfer":
        if kind == "chamfer":
            pass
        else:
            t1 = text_of(disp, 1)
            if "Ø" in t1 or "<MOD-DIAM>" in t1:
                return (True, "Ø présent")
            set_text(disp, 1, "Ø")
            t1b = text_of(disp, 1)
            ok = "Ø" in t1b or "<MOD-DIAM>" in t1b
            return (ok, "Ø forcé et relu" if ok else "Ø NON obtenu")
    if tag == "chanfrein-jambe" or kind == "chamfer":
        t1 = text_of(disp, 1)
        if "Ø" in t1 or "<MOD-DIAM>" in t1:
            set_text(disp, 1, "")
        ang = spec.get("angle_deg")
        if isinstance(ang, (int, float)):
            t2 = text_of(disp, 2)
            if "°" not in t2:
                set_text(disp, 2, t2 + f" × {fmt_fr(ang)}°")
        ok = ("°" in text_of(disp, 2) or "×" in text_of(disp, 2)) and "Ø" not in text_of(disp, 1)
        return (ok, "jambe sans Ø, angle lu" if ok else "angle/Ø parasite NON conforme")
    if cand.get("mode") == "rayon":
        t1 = text_of(disp, 1)
        if "Ø" in t1:
            set_text(disp, 1, "R")
        ok = "Ø" not in text_of(disp, 1)
        return (ok, "R sans Ø" if ok else "Ø parasite non retiré")
    # linéaire : aucun Ø parasite
    t1 = text_of(disp, 1)
    if "Ø" in t1 or "<MOD-DIAM>" in t1:
        set_text(disp, 1, "")
    ok = "Ø" not in text_of(disp, 1) and "<MOD-DIAM>" not in text_of(disp, 1)
    return (ok, "numéro nu" if ok else "Ø parasite non retiré")


# --------------------------------------------------------------------------
# Cote de chanfrein native sur entités sélectionnées (AddSpecificDimension)
# --------------------------------------------------------------------------

class PoseStop(Exception):
    pass


def _numbers_in_text(disp):
    nums = []
    for i in (0, 1, 2):
        for m in re.findall(r"[0-9]+(?:[.,][0-9]+)?", text_of(disp, i)):
            try:
                nums.append(float(m.replace(",", ".")))
            except Exception:
                pass
    return nums


def try_native_chamfer(model, spec, face, vues, geoms, bbox_min, bbox_max, journal, label):
    """Vraie cote chanfrein DimXpert : sélection entités (génératrice du
    cône + arête d'entrée adjacente) puis AddSpecificDimension(10).
    Vérifiée valeur ET texte ; suppression revérifiée par re-scan —
    orphelin impossible à supprimer => PoseStop (journalisé)."""
    if face is None or bbox_min is None or bbox_max is None:
        return (False, None, [])
    axe = axis_of(spec, face)
    orig = origin_of(face)
    rmin, rmax, leg_ax = _cone_band(spec, face, axe)
    if rmin is None or not leg_ax:
        return (False, None, [])
    ang = spec.get("angle_deg")
    if not isinstance(ang, (int, float)) and isinstance(face.get("half_angle_rad"), (int, float)):
        ang = math.degrees(float(face["half_angle_rad"]))
    leg_rad = float(leg_ax) * (math.tan(math.radians(float(ang))) if isinstance(ang, (int, float)) else 1.0)
    mouth_r = float(spec.get("mouth_diameter_mm") or spec.get("value_mm") or 0) / 2.0
    externe = abs(mouth_r - rmin) <= abs(mouth_r - rmax)
    r_lead = rmax if externe else rmin
    refus = []
    save_doc(model)  # sauvegarde AVANT l'outil natif (leçon §139)
    for vue in view_order(vues, bool(spec.get("interne")), axe):
        g = geoms.get(id(vue))
        if not g:
            continue
        vdir = vue.get("dir")
        if vdir is not None and abs(vdot(vdir, axe)) > 0.3:
            continue  # profil uniquement (la génératrice y est une arête)
        for L in g["lignes"]:
            if not L.get("ends"):
                continue
            p1, p2 = L["ends"]
            rr = sorted((dist_pt_axis(p1, orig, axe), dist_pt_axis(p2, orig, axe)))
            if abs(rr[0] - rmin) > TOL_ENT or abs(rr[1] - rmax) > TOL_ENT:
                continue
            if abs(abs(station(p2, orig, axe) - station(p1, orig, axe)) - float(leg_ax)) > TOL_ENT:
                continue
            if L.get("dir") is not None and abs(vdot(L["dir"], axe)) > 0.99:
                continue
            mid = tuple((p1[k] + p2[k]) / 2.0 for k in range(3))
            radial = vunit(vsub(mid, foot_on_axis(mid, orig, axe)))
            if radial is None:
                continue
            # arête d'entrée : génératrice axiale adjacente, même côté
            lead = None
            for L2 in _lignes_axiales(g, axe):
                if abs(dist_pt_axis(L2["point"], orig, axe) - r_lead) > TOL_ENT:
                    continue
                lead_radial = vunit(vsub(L2["point"], foot_on_axis(L2["point"], orig, axe)))
                if lead_radial is not None and vdot(lead_radial, radial) > 0.9:
                    lead = L2
                    break
            if lead is None:
                continue
            clear_sel(model)
            activate_view(model, vue)
            v1 = select_entity(model, vue, L["ent"], False, bool(L.get("silh")))
            v2 = select_entity(model, vue, lead["ent"], True, bool(lead.get("silh"))) if v1 else None
            if not v1 or not v2:
                refus.append(f"{vue.get('nom')}[natif]: sélection chanfrein refusée")
                continue
            pf = sheet_point(vue, mid)
            prf = sheet_point(vue, vadd(mid, vmul(radial, 1.0)))
            if pf is None or prf is None:
                continue
            dx, dy = prf[0] - pf[0], prf[1] - pf[1]
            ln = math.hypot(dx, dy) or 1.0
            tx, ty = pf[0] + 0.012 * dx / ln, pf[1] + 0.012 * dy / ln + 0.004
            ext = dyn(get1(model, "Extension"))
            res = None
            try:
                res = ext.AddSpecificDimension(float(tx), float(ty), 0.0, 10, byref_int0())
            except Exception:
                res = None
            if res is None:
                refus.append(f"{vue.get('nom')}[natif]: AddSpecificDimension retour vide")
                continue
            disp = disp_of(res)
            val = read_value(res)
            nums = _numbers_in_text(disp)
            jambe_ok = any(abs(n - float(leg_ax)) <= 0.06 or abs(n - leg_rad) <= 0.06 for n in nums)
            angle_ok = (not isinstance(ang, (int, float))) or any(abs(n - float(ang)) <= 1.0 for n in nums)
            valeur_ok = val is not None and (abs(val - float(leg_ax)) <= 0.06 or abs(val - leg_rad) <= 0.06
                                             or abs(val - math.radians(180.0 - float(ang)) * 1000.0) <= 0.06)
            if valeur_ok and jambe_ok and angle_ok:
                vue["rang"] = int(vue.get("rang") or 0) + 1
                clear_sel(model)
                journal.append(f"[posée] {label} dans « {vue.get('nom')} » "
                               f"[cote de chanfrein native (AddSpecificDimension), "
                               f"{val:.2f} mm relue fraction, jambe+angle relus dans le texte ; "
                               f"sélection entités {v1}+{v2}]")
                return (True, vue, refus)
            # refus : suppression REVÉRIFIÉE, orphelin => arrêt de la fonction
            sup = delete_dim(model, vue, disp)
            clear_sel(model)
            refus.append(f"{vue.get('nom')}[natif]: valeur relue {val}, textes {nums} "
                         f"(jambe {leg_ax:g}/radiale {leg_rad:.3g}, angle {ang}) ; "
                         f"supprimée={sup}")
            if not sup:
                journal.append(f"[arrêt fonction] {label} : cote native refusée NON supprimable "
                               f"en « {vue.get('nom')} » (orphelin possible au plan) — "
                               f"fonction interrompue (§152, plus aucun essai aveugle)")
                raise PoseStop(label)
    return (False, None, refus)


# --------------------------------------------------------------------------
# Pose d'une cote du schéma
# --------------------------------------------------------------------------

def pose_spec(model, spec, face, vues, geoms, bbox_min, bbox_max, journal):
    kind = str(spec.get("kind") or "")
    label = label_of(spec)
    valeur = spec.get("value_mm")
    refus = []
    if kind == "chamfer":
        try:
            ok_nat, vue_nat, refus_nat = try_native_chamfer(
                model, spec, face, vues, geoms, bbox_min, bbox_max, journal, label)
        except PoseStop:
            return (False, None)
        refus.extend(refus_nat)
        if ok_nat:
            if refus:
                journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:3])})")
            return (True, vue_nat)
        cands = _cands_chanfrein_fallback(spec, face, vues, geoms)
        attendu_defaut = float(spec.get("mouth_diameter_mm") or valeur or 0)
    elif kind == "thread":
        if spec.get("interne") and isinstance(spec.get("drill_diameter_mm"), (int, float)):
            valeur = float(spec["drill_diameter_mm"])
        elif spec.get("nominal_mm"):
            valeur = float(spec["nominal_mm"])
        cands = _cands_diametre(spec, face, vues, geoms, valeur, "lineaire_radial")
        attendu_defaut = float(valeur)
    elif kind == "diameter_profil" or (kind == "overall" and "Ø" in str(spec.get("label") or spec.get("texte_all") or "")):
        cands = _cands_diametre(spec, face, vues, geoms, valeur, "diametre")
        attendu_defaut = float(valeur)
    elif kind == "radius":
        cands = _cands_rayon(vues, geoms, valeur, bool(spec.get("interne")))
        attendu_defaut = float(valeur)
    elif kind in ("turned_segment", "overall"):
        cands = _cands_axial(spec, face, vues, geoms, valeur)
        attendu_defaut = float(valeur)
    else:
        journal.append(f"[non posée] {label} : type « {kind} » non géré par ce moteur")
        return (False, None)

    axe = axis_of(spec, face)
    essais = 0
    for cand in cands:
        if essais >= 8:
            break
        essais += 1
        vue = cand["vue"]
        attendu = float(cand.get("attendu", attendu_defaut))
        ok, det, val, res = create_dim(model, vue, cand["ents"], cand["reps"],
                                       cand["mode"], axe, cand["silh"])
        if not ok:
            refus.append(f"{vue.get('nom')}[{cand['tag']}]: {det}")
            continue
        if val is None or abs(val - attendu) > TOL_LEC + 1e-9:
            sup = delete_dim(model, vue, disp_of(res))
            clear_sel(model)
            refus.append(f"{vue.get('nom')}[{cand['tag']} via {det}]: valeur relue {val} != {attendu} ; supprimée={sup}")
            if not sup:
                journal.append(f"[arrêt] {label} : cote fausse NON supprimable en « {vue.get('nom')} » — suppression revérifiée échouée, arrêt (§152)")
                return (False, None)
            continue
        ok_t, det_t = apply_text(res, spec, cand)
        if not ok_t:
            sup = delete_dim(model, vue, disp_of(res))
            clear_sel(model)
            refus.append(f"{vue.get('nom')}[{cand['tag']} via {det}]: {det_t} ; supprimée={sup}")
            if not sup:
                journal.append(f"[arrêt] {label} : cote au texte refusé NON supprimable en « {vue.get('nom')} » — arrêt (§152)")
                return (False, None)
            continue
        vue["rang"] = int(vue.get("rang") or 0) + 1
        clear_sel(model)
        journal.append(f"[posée] {label} dans « {vue.get('nom')} » "
                       f"[{det}, {val:.2f} mm relue ; {det_t} ; entités modèle]")
        if refus:
            journal.append(f"  (essais refusés pour {label} : {'; '.join(refus[:6])})")
        return (True, vue)
    journal.append(f"[non posée] {label} : aucun candidat entité modèle conforme "
                   f"({'; '.join(refus[:8]) if refus else 'aucune entité mesurée à la valeur'})")
    return (False, None)


# --------------------------------------------------------------------------
# Longueur filetée (trait cosmétique du dessin, picking multi-essais)
# --------------------------------------------------------------------------

def _pick(ext, x_m, y_m, append):
    pts = [(float(x_m), float(y_m))]
    for dx, dy in ((0.0008, 0.0), (-0.0008, 0.0), (0.0, 0.0008), (0.0, -0.0008)):
        pts.append((float(x_m) + dx, float(y_m) + dy))
    for kind in ("EDGE", "VERTEX"):
        for px, py in pts:
            try:
                if bool(ext.SelectByID2("", kind, px, py, 0.0, bool(append), 0, callout_null(), 0)):
                    return True
            except Exception:
                continue
    return False


def pose_thread_length(model, spec, face, vues, geoms, bbox_min, bbox_max, journal, vue_pref=None):
    label = label_of(spec)
    depth = spec.get("value_mm")
    if face is None or not isinstance(depth, (int, float)) or not depth:
        journal.append(f"[non posée] {label} : face ou profondeur absente")
        return (False, None)
    cos = spec.get("cosmetic_diameter_mm")
    if not (isinstance(cos, (int, float)) and cos > 0):
        nom, pitch = spec.get("nominal_mm"), spec.get("pitch_mm")
        if isinstance(nom, (int, float)) and isinstance(pitch, (int, float)) and pitch > 0 and nom > pitch:
            cos = float(nom) - 1.08253 * float(pitch)
    if not (isinstance(cos, (int, float)) and cos > 0):
        journal.append(f"[non posée] {label} : rayon cosmétique indéterminé")
        return (False, None)
    rayon = float(cos) / 2.0
    axe = axis_of(spec, face)
    orig = origin_of(face)
    # entrée filetée : extrémité libre de la face (origine de la face
    # projetée sur l'axe, ramenée à l'extrême de boîte le plus proche)
    s_b = [station(bbox_min, orig, axe), station(bbox_max, orig, axe)] if bbox_min and bbox_max else [0.0, 0.0]
    lo, hi = min(s_b), max(s_b)
    s0 = 0.0
    s_entree = lo if abs(s0 - lo) <= abs(s0 - hi) else hi
    sens = 1.0 if s_entree == lo else -1.0
    ext = dyn(get1(model, "Extension"))
    if ext is None:
        journal.append(f"[non posée] {label} : Extension illisible")
        return (False, None)
    vues_ord = ([vue_pref] if vue_pref is not None else []) + \
               [v for v in view_order(vues, False, axe) if v is not vue_pref]
    refus = []
    for vue in vues_ord:
        if vue.get("dir") is None or abs(vdot(axe, vue["dir"])) > 0.01:
            continue
        if vue.get("proj") is None:
            continue
        # directions radiales modèle issues des lignes de la matrice de vue
        pr = vue["proj"]
        rot = pr["rot"]
        radiales = []
        for row in ((rot[0], rot[1], rot[2]), (rot[3], rot[4], rot[5])) if not pr["colmajor"] \
                else ((rot[0], rot[3], rot[6]), (rot[1], rot[4], rot[7])):
            u = vunit(vsub(row, vmul(axe, vdot(row, axe))))
            if u is not None:
                radiales.append(u)
        for u in radiales[:1]:
            for sgn in (1.0, -1.0):
                uu = vmul(u, sgn)

                def pt_cos(frac, uu=uu):
                    s_rel = (s_entree - s0) + sens * float(depth) * float(frac)
                    return vadd(vadd(orig, vmul(axe, s_rel)), vmul(uu, rayon))

                for mode, fa, fb in (("duo", 0.0, 1.0), ("mono", 0.5, None),
                                     ("duo", 0.5, 0.97), ("mono", 0.25, None)):
                    clear_sel(model)
                    activate_view(model, vue)
                    fa_f = sheet_point(vue, pt_cos(fa))
                    if fa_f is None or not _pick(ext, fa_f[0], fa_f[1], False):
                        continue
                    pts_f = [(float(fa_f[0]), float(fa_f[1]))]
                    if mode == "duo":
                        fb_f = sheet_point(vue, pt_cos(fb))
                        if fb_f is None or not _pick(ext, fb_f[0], fb_f[1], True):
                            refus.append(f"{vue.get('nom')}[duo@{fa:.2f}]: 2e picking refusé")
                            continue
                        pts_f.append((float(fb_f[0]), float(fb_f[1])))
                    cx, cy = _text_position(vue, pts_f, vue.get("rang") or 0)
                    res = None
                    for nom_m in _tools_for(vue, axe, "lineaire_axial"):
                        try:
                            r = getattr(dyn(model), nom_m)(float(cx), float(cy), 0.0)
                        except Exception:
                            continue
                        if r is None or r is False:
                            continue
                        if get1(r, "Type2") == 3:
                            delete_dim(model, vue, disp_of(r))
                            continue
                        res = r
                        break
                    if res is None:
                        refus.append(f"{vue.get('nom')}[{mode}@{fa:.2f}]: création refusée")
                        continue
                    val = read_value(res)
                    if val is None or abs(val - float(depth)) > TOL_LEC + 1e-9:
                        sup = delete_dim(model, vue, disp_of(res))
                        clear_sel(model)
                        refus.append(f"{vue.get('nom')}[{mode}@{fa:.2f}]: valeur relue {val} != {depth} ; supprimée={sup}")
                        if not sup:
                            journal.append(f"[arrêt] {label} : cote fausse NON supprimable — arrêt (§152)")
                            return (False, None)
                        continue
                    ok_t, det_t = apply_text(res, spec, {"mode": "lineaire_axial", "tag": "cosmetique"})
                    if not ok_t:
                        sup = delete_dim(model, vue, disp_of(res))
                        clear_sel(model)
                        refus.append(f"{vue.get('nom')}[{mode}@{fa:.2f}]: {det_t} ; supprimée={sup}")
                        if not sup:
                            journal.append(f"[arrêt] {label} : cote au texte refusé NON supprimable — arrêt (§152)")
                            return (False, None)
                        continue
                    vue["rang"] = int(vue.get("rang") or 0) + 1
                    clear_sel(model)
                    journal.append(f"[posée] {label} dans « {vue.get('nom')} » "
                                   f"[arête cosmétique {mode} aux stations du modèle, "
                                   f"rayon cosmétique {rayon:.3f} mm, {val:.2f} mm relue ; {det_t}]")
                    return (True, vue)
                refus.append(f"{vue.get('nom')}: aucun picking d'arête cosmétique aux stations échantillonnées")
    journal.append(f"[non posée] {label} : extrémités cosmétiques non sélectionnables "
                   f"({'; '.join(refus[:8]) if refus else 'aucune vue de profil'})")
    return (False, None)


# --------------------------------------------------------------------------
# Repartir propre (suppression vérifiée, re-scan)
# --------------------------------------------------------------------------

def repartir_propre(model, vues, journal):
    nd = nn = ne = 0
    for vue in vues:
        activate_view(model, vue)
        nd_v = 0
        for disp in list(dims_of_view(vue)):
            if delete_dim(model, vue, disp_of(disp)):
                nd_v += 1
            else:
                ne += 1
        nn_v = 0
        notes = items(get1(vue.get("obj"), "GetNotes"))
        ext = dyn(get1(model, "Extension"))
        for an in notes:
            try:
                clear_sel(model)
                ok = bool(dyn(an).Select2(False, 0)) and (sel_count(model) or 0) >= 1
                if ok and ext is not None and bool(ext.DeleteSelection2(0)):
                    nn_v += 1
                else:
                    ne += 1
            except Exception:
                ne += 1
        nd += nd_v
        nn += nn_v
        if nd_v or nn_v:
            journal.append(f"[repartir propre] « {vue.get('nom')} » : {nd_v} cote(s) + {nn_v} note(s) supprimée(s)")
    journal.append(f"[repartir propre] feuille vérifiée au re-scan : {nd} cote(s) et {nn} note(s) supprimée(s)"
                   + (f" ; {ne} échec(s) À RETIRER À LA MAIN" if ne else ""))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode_propre = "--repartir-propre" in argv
    argv = [a for a in argv if a not in ("--repartir-propre", "--planner-seul", "--natif-seul")]
    if len(argv) < 3:
        print("Usage : pose_zero152.py <extraction.json> <plan_cotation.json> <plan.sldrw> [--repartir-propre]", flush=True)
        return 2
    try:
        extraction = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        plan = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        chemin_plan = Path(argv[2])
    except Exception as exc:
        print(f"Entrées illisibles : {exc}", flush=True)
        return 1

    journal = Journal()
    print("[pose dimxpert ZERO §152] démarrage — moteur réécrit à zéro, "
          "procédure DimXpert, aucun ancien moteur importé", flush=True)
    journal.append("[version moteur zero §152] si ce journal ne montre pas [dimxpert zero], "
                   "l'exe lancé n'est pas celui-ci")

    sw = connect_sw()
    if sw is None:
        print("[erreur] SolidWorks introuvable (ni instance active, ni lancement)", flush=True)
        return 1
    doc = find_open_doc(sw, chemin_plan)
    ouvert_par_nous = False
    if doc is None:
        print(f"Plan pas encore ouvert : ouverture ({chemin_plan.name})...", flush=True)
        doc = open_doc(sw, chemin_plan)
        if doc is None:
            journal.append("[erreur] ouverture du plan impossible")
            return 1
        ouvert_par_nous = True
    titre = get1(doc, "GetTitle") or chemin_plan.name
    journal.append(f"Document : {titre}")
    model = doc
    act, _t = activate_doc(sw, doc, chemin_plan)
    journal.append(f"Activation du plan : {act}")

    pref_avant = None
    try:
        g = dyn(sw).GetUserPreferenceToggle(10)
        if isinstance(g, bool):
            pref_avant = g
        dyn(sw).SetUserPreferenceToggle(10, False)
    except Exception:
        pass

    def restaure_pref():
        try:
            dyn(sw).SetUserPreferenceToggle(10, True if pref_avant is None else pref_avant)
        except Exception:
            pass

    vues = list_views(doc)
    journal.append(f"[dimxpert zero] {len(vues)} vue(s) : " + ", ".join(str(v.get("nom")) for v in vues))
    journal.append("[dimxpert zero] profondeurs axiales des taraudages internes non dimensionnées "
                   "(demande utilisateur — désignation nue seule)")

    if mode_propre:
        repartir_propre(model, vues, journal)
        save_doc(model)

    faces = collect_faces(extraction)
    bbox_min, bbox_max = find_bbox(extraction)
    if bbox_min is None:
        journal.append("[arrêt] boîte modèle introuvable dans l'extraction : pose impossible")
        restaure_pref()
        return 1
    vues_ok = []
    for v in vues:
        ok, det = build_projection(v, bbox_min, bbox_max)
        journal.append(f"[projection] « {v.get('nom')} » : {det}")
        if ok:
            vues_ok.append(v)
    if not vues_ok:
        journal.append("[arrêt] aucune vue projetable (projection non vérifiée) : pose impossible")
        restaure_pref()
        return 1
    vues = vues_ok
    try:
        dyn(model).ForceRebuild3(False)
    except Exception:
        pass
    geoms = {}
    for v in vues:
        g = harvest(v)
        geoms[id(v)] = g
        journal.append(f"[diag entités zero] « {v.get('nom')} » : {len(g['cercles'])} cercles, "
                       f"{len(g['lignes'])} lignes ({sum(1 for L in g['lignes'] if L.get('silh'))} silhouettes), "
                       f"{len(g['sommets'])} sommets (bruts SW : arêtes={g['_brut'].get(1)}, "
                       f"sommets={g['_brut'].get(2)}, silhouettes={g['_brut'].get(4)}"
                       + (f" ; {g['_silh_sans']} silhouette(s) sans courbe ni extrémités" if g.get("_silh_sans") else "")
                       + ")")

    groupes = feature_groups(plan)
    journal.append(f"[dimxpert zero] schéma : {len(groupes)} fonction(s), "
                   f"{sum(len(s) for _k, s in groupes)} cote(s)")
    dernier_save = time.monotonic()
    for _cle, specs in groupes:
        vue_fonction = None
        for spec in specs:
            kind = str(spec.get("kind") or "")
            face = face_of(spec, faces)
            try:
                if kind == "thread_length":
                    ok, vue_ok = pose_thread_length(model, spec, face, vues, geoms,
                                                    bbox_min, bbox_max, journal, vue_pref=vue_fonction)
                else:
                    ok, vue_ok = pose_spec(model, spec, face, vues, geoms,
                                           bbox_min, bbox_max, journal)
            except PoseStop:
                ok, vue_ok = (False, None)
            if ok and vue_ok is not None:
                if kind == "thread":
                    vue_fonction = vue_ok
                if time.monotonic() - dernier_save >= 6.0:
                    save_doc(model)
                    dernier_save = time.monotonic()
    journal.append("[dimxpert zero] pose terminée")
    save_doc(model)
    restaure_pref()
    if ouvert_par_nous:
        try:
            dyn(sw).CloseDoc(str(titre))
            journal.append("[fermé par Alice] plan fermé après enregistrement.")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
