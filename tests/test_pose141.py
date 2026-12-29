# -*- coding: utf-8 -*-
"""§141 : moteur « entités d'abord » — appariement par la VALEUR mesurée sur
les entités réelles de la vue (cercles, paires de génératrices, paires
axiales), sélection par l'objet via SelectData.View. Rejoue les échecs
terrain V139 : point à station intermédiaire hors plan du cercle (Ø10
face), points décalés de 0,8 mm des génératrices (M6 profil, « plus
proche à 4,0 mm »), profondeur axiale jamais sélectionnable (M4 « 8 »)."""
import sys
import time
import types

sys.path.insert(0, ".")
import cotation_pose as cp


class FakeDim141:
    def __init__(self, v_m):
        self._v = v_m
        self.textes = {}

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, i):
        return self.textes.get(i, "")

    def SetText(self, i, t):
        self.textes[i] = t


class FakeEnt141:
    def __init__(self, model):
        self.model = model
        self.sel4 = []

    def Select4(self, append, data):
        self.sel4.append((append, data))
        self.model.nb += 1
        return True


class FakeVert141(FakeEnt141):
    def __init__(self, model, pt_m):
        super().__init__(model)
        self._pt = pt_m

    def GetPoint(self):
        return list(self._pt)


class _SM141:
    def __init__(self, parent):
        self.parent = parent

    def GetSelectedObjectCount2(self, m=-1):
        return self.parent.nb

    def CreateSelectData(self):
        return types.SimpleNamespace()


class FakeView141:
    def __init__(self):
        self.sel_entity = []

    def SelectEntity(self, ent, append):
        self.sel_entity.append((ent, append))
        return False


class FakeModel141:
    def __init__(self):
        self.nb = 0
        self.created = []
        self.val_m = 0.0
        self.dims = []
        self.SelectionManager = _SM141(self)
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: False)

    def ClearSelection2(self, a=True):
        self.nb = 0

    def ActivateView(self, nom):
        pass

    def DeleteSelection2(self, opt):
        return True

    def _mk(self, nom):
        self.created.append(nom)
        d = FakeDim141(self.val_m)
        self.dims.append(d)
        return d

    def AddDiameterDimension2(self, x, y, z):
        return self._mk("AddDiameterDimension2")

    def AddRadialDimension2(self, x, y, z):
        return self._mk("AddRadialDimension2")

    def AddHorizontalDimension2(self, x, y, z):
        return self._mk("AddHorizontalDimension2")

    def AddVerticalDimension2(self, x, y, z):
        return self._mk("AddVerticalDimension2")

    def AddDimension2(self, x, y, z):
        return self._mk("AddDimension2")


def vue141(edges, verts, silh, params):
    v = {"nom": "V141", "objet": FakeView141(),
         "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], "mtv_directe": True,
         "mode_projection": "actuel", "outline_mm": (-30.0, -30.0, 30.0, 30.0)}
    v["_ent85"] = {"edges": edges, "verts": verts, "silh": silh,
                   "tess": {}, "params": params}
    return v


def _dl():
    return time.monotonic() + 30.0


# A) Ø10 en face : point visé à station intermédiaire (hors plan du cercle
#    de 3 mm — _cercle_touche85 exigeait ±0,15 mm) -> cercle trouvé par Ø.
m = FakeModel141()
m.val_m = 0.010
e_cercle = FakeEnt141(m)
params = {id(e_cercle): ("circle", [-0.009, 0.0, 0.0, 1.0, 0.0, 0.0, 0.005])}
vue = vue141([e_cercle], [], [], params)
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(-12.0, 0.0, 5.0)], 0, kind="diameter_profil", attendu_mm=10.0,
    texte_prefix="Ø", methode_forcee="AddDiameterDimension2", deadline=_dl())
assert st == "ok" and "moteur entités §141" in det, (st, det)
assert m.created == ["AddDiameterDimension2"], m.created
assert e_cercle.sel4 and e_cercle.sel4[0][1] is not None, e_cercle.sel4
assert getattr(e_cercle.sel4[0][1], "View", None) is vue["objet"], e_cercle.sel4
print("A OK Ø10 cercle par valeur, SelectData.View : ", det)

# B) M6 en profil : points du plan décalés de 0,8 mm des génératrices
#    (journal-23 : « plus proche à 4,0 mm ») -> paire de génératrices à 6,00.
m = FakeModel141()
m.val_m = 0.006
l1, l2 = FakeEnt141(m), FakeEnt141(m)
params = {id(l1): ("line", [0.0, 0.0, 0.003, 1.0, 0.0, 0.0]),
          id(l2): ("line", [0.0, 0.0, -0.003, 1.0, 0.0, 0.0])}
vue = vue141([], [], [l1, l2], params)
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(-9.0, 0.0, 3.8), (-9.0, 0.0, -3.8)], 0, kind="thread",
    attendu_mm=6.0, texte_all="M6x1.0", litteral=True,
    methode_forcee="AddVerticalDimension2", deadline=_dl())
assert st == "ok" and "littéral §138" in det and "moteur entités §141" in det, (st, det)
assert m.created == ["AddVerticalDimension2"], m.created
assert l1.sel4 and l2.sel4, (l1.sel4, l2.sel4)
assert m.dims[0].textes.get(0) == "M6x1.0", m.dims[0].textes
print("B OK M6 génératrices par valeur + littéral : ", det)

# C) Profondeur axiale « 8 » : sommets réels à 0 et -8 (leurre à -10,5 =
#    fond de foret) ; points du plan décalés de 0,7 mm -> paire à 8,00.
m = FakeModel141()
m.val_m = 0.008
v0 = FakeVert141(m, (0.0, 0.0, 0.00165))
v1 = FakeVert141(m, (-0.008, 0.0, 0.00165))
vX = FakeVert141(m, (-0.0105, 0.0, 0.00165))
vue = vue141([], [v0, v1, vX], [], {})
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(0.7, 0.0, 1.65), (-7.3, 0.0, 1.65)], 0, kind="thread_length",
    attendu_mm=8.0, deadline=_dl())
assert st == "ok" and "moteur entités §141" in det, (st, det)
assert v0.sel4 and v1.sel4 and not vX.sel4, (v0.sel4, v1.sel4, vX.sel4)
print("C OK profondeur 8 entre sommets réels : ", det, m.created)

# D) Aucune entité à la valeur demandée -> essai None (repli historique).
m = FakeModel141()
e = FakeEnt141(m)
params = {id(e): ("circle", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.005])}
vue = vue141([e], [], [], params)
res = cp._essai_entites141(m, vue, [(0.0, 0.0, 5.0)], 0, "diameter_profil", 7.77,
                           None, None, None, None, False, _dl())
assert res is None, res
print("D OK aucun candidat -> repli moteur historique")

# E) §142 longueur de filetage « 3 » : cercles vus de chant aux stations
#    x=0 et x=-3 (fin de filetage cosmétique), indices du plan volontairement
#    faux ([-10,55;-8,45] façon terrain) -> tier 2 (plafond 30 mm) pose.
m = FakeModel141()
m.val_m = 0.003
c0, c3 = FakeEnt141(m), FakeEnt141(m)
params = {id(c0): ("circle", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.003]),
          id(c3): ("circle", [-0.003, 0.0, 0.0, 1.0, 0.0, 0.0, 0.003])}
vue = vue141([c0, c3], [], [], params)
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(-10.55, 3.0, 0.0), (-8.45, 3.0, 0.0)], 0, kind="thread_length",
    attendu_mm=3.0, methode_forcee="AddVerticalDimension2", deadline=_dl())
assert st == "ok" and "moteur entités §141" in det, (st, det)
assert c0.sel4 and c3.sel4, (c0.sel4, c3.sel4)
print("E OK §142 thread_length 3 par cercles-stations (tier 2) : ", det)

# F) §142 encombrement 20 : cercles Ø15@x=-20 et Ø6@x=0 vus de chant.
m = FakeModel141()
m.val_m = 0.020
cb, ct = FakeEnt141(m), FakeEnt141(m)
params = {id(cb): ("circle", [-0.020, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0075]),
          id(ct): ("circle", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.003])}
vue = vue141([cb, ct], [], [], params)
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(-20.0, 7.5, 0.0), (0.0, 7.5, 0.0)], 0, kind="overall",
    attendu_mm=20.0, methode_forcee="AddVerticalDimension2", deadline=_dl())
assert st == "ok" and "moteur entités §141" in det, (st, det)
assert cb.sel4 and ct.sel4, (cb.sel4, ct.sel4)
print("F OK §142 overall 20 par cercles-stations : ", det)

# G) §143 silhouette : Select4 muet (retour False, compteur inchangé),
#    Select2 du cast ISilhouetteEdge sélectionne (voie officielle [2][3]).
class FakeSilh141(FakeEnt141):
    def Select4(self, append, data):
        self.sel4.append((append, data))
        return False

    def Select2(self, append, data):
        self.sel2 = (append, data)
        self.model.nb += 1
        return True


m = FakeModel141()
_sil143 = FakeSilh141(m)
_vue143 = vue141([], [], [_sil143], {})
_ok143 = cp._select_entite_objet85(m, _vue143["objet"], _sil143, False)
assert _ok143 and getattr(_sil143, "sel2", None) is not None, (_ok143, getattr(_sil143, "sel2", None))
print("G OK silhouette sélectionnée via Select2 (§143)")

# H) §143 rayon cosmétique en tête des variantes de _points_longueur_thread139.
_appels143 = []
_orig143 = cp._points_longueur_thread


def _capture143(*a, **k):
    _appels143.append(k.get("rayon_cible"))
    return [[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]]


cp._points_longueur_thread = _capture143
try:
    cp._points_longueur_thread139({}, [], 3.0, [0, 0, 0], [1, 1, 1], {},
                                  {"cosmetic_diameter_mm": 4.891,
                                   "drill_diameter_mm": 3.3, "nominal_mm": 6.0}, 3.0)
finally:
    cp._points_longueur_thread = _orig143
assert _appels143 and abs(_appels143[0] - 4.891 / 2.0) < 1e-9, _appels143
print("H OK rayon cosmétique en tête : ", _appels143)

# I) §144 garde cosmétique : Diameter_mm d'extraction = profondeur (3,0/8,0)
#    -> écarté ; Ø cosmétique crédible (4,891 externe, 4,0 interne = nominal) gardé.
import arbre_modele as _am144
assert _am144._cosmetique_sain(3.0, 3.0, 6.0) is None
assert _am144._cosmetique_sain(8.0, 8.0, 4.0) is None
assert _am144._cosmetique_sain(4.891, 3.0, 6.0) == 4.891
assert _am144._cosmetique_sain(4.0, 8.0, 4.0) == 4.0
print("I OK garde cosmétique §144")

# J) §144 création : angulaire (Type2=3) supprimée puis méthode suivante essayée.
class FakeDimAng141(FakeDim141):
    def __init__(self, v_m):
        super().__init__(v_m)
        self.Type2 = 3


class FakeModelAng141(FakeModel141):
    def AddHorizontalDimension2(self, x, y, z):
        self.created.append("AddHorizontalDimension2")
        d = FakeDimAng141(0.01)
        self.dims.append(d)
        return d


m = FakeModelAng141()
m.val_m = 0.010
_okj, _detj, _valj, _creej = cp._cree_dimension(
    m, "overall", [(0.0, 0.0), (0.01, 0.0)], 0.02, 0.02,
    methode_forcee="AddHorizontalDimension2")
assert _okj and abs(_valj - 10.0) < 0.01, (_okj, _detj, _valj)
assert m.created == ["AddHorizontalDimension2", "AddVerticalDimension2"], m.created
print("J OK cascade après angulaire : ", _detj)

# K) §144 entité unique (cercle) : le H/V forcé du plan est remplacé par
#    AddDiameterDimension2 (angulaire sur cercle de profil au V143).
m = FakeModel141()
m.val_m = 0.010
e_cercle2 = FakeEnt141(m)
params = {id(e_cercle2): ("circle", [-0.009, 0.0, 0.0, 1.0, 0.0, 0.0, 0.005])}
vue = vue141([e_cercle2], [], [], params)
st, pts, nb, det = cp._pose_dimension(
    m, vue, [(-12.0, 0.0, 5.0)], 0, kind="thread", attendu_mm=10.0,
    methode_forcee="AddHorizontalDimension2", deadline=_dl())
assert st == "ok" and m.created == ["AddDiameterDimension2"], (st, det, m.created)
print("K OK cercle unique -> diamètre forcé : ", det)

# L) §145 cascade len==1 : AddDiameter... -> None (cercle de profil, V144 M6
#    face) puis AddHorizontal... réussit (largeur projetée de l'arête).
class FakeModelRetVide145(FakeModel141):
    def AddDiameterDimension2(self, x, y, z):
        self.created.append("AddDiameterDimension2")
        return None


m = FakeModelRetVide145()
m.val_m = 0.006
_okl, _detl, _vall, _creel = cp._cree_dimension(
    m, "thread", [(0.0, 0.0)], 0.02, 0.02, methode_forcee=None)
assert _okl and abs(_vall - 6.0) < 0.01, (_okl, _detl, _vall)
assert m.created == ["AddDiameterDimension2", "AddHorizontalDimension2"], m.created
print("L OK cascade cercle de profil vers H : ", _detl)

# M) §145 ancres thread_length : face boss M6 (origine 0, axe -X, boîte 7,2) —
#    la 1re paire part de la face libre x=0 vers x=-3 au rayon cosmétique
#    (avant §145 : entrée fantôme -8,45, sens inversé -> -11, hors pièce).
_faceM = {"axis": [-1.0, 0.0, 0.0], "origin_mm": [0.0, 0.0, 0.0],
          "face_box_size_mm": [7.2, 6.0, 6.0], "diameter_mm": 6.0}
_pairesM = cp._points_longueur_thread139(
    _faceM, [[(-10.55, 3.0, 0.0), (-8.45, 3.0, 0.0)]], 3.0,
    (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5), None,
    {"pitch_mm": 1.0, "nominal_mm": 6.0, "cosmetic_diameter_mm": None}, 3.0)
assert _pairesM, "aucune paire générée"
_p1M, _p2M = _pairesM[0]
_r_cosM = (6.0 - 1.08253 * 1.0) / 2.0
assert abs(_p1M[0] - 0.0) < 0.01 and abs(_p2M[0] + 3.0) < 0.01, (_p1M, _p2M)
assert abs(abs(_p1M[1]) - _r_cosM) < 0.01 and abs(_p1M[2]) < 0.01, _p1M
print("M OK thread_length ancrée face libre : ", _p1M, "->", _p2M)

# N) §145 suppression vérifiée : présence par nom de sélection.
class _ExtN145:
    def __init__(self, present):
        self.present = present
        self.calls = 0

    def SelectByID2(self, *a):
        self.calls += 1
        return self.present


_mN145 = FakeModel141()
assert cp._dim_presente145(_mN145, _ExtN145(True), "D1") is True
assert cp._dim_presente145(_mN145, _ExtN145(False), "D1") is False
_eN145 = _ExtN145(True)
assert cp._dim_presente145(_mN145, _eN145, None) is False and _eN145.calls == 0
print("N OK présence vérifiée par nom")

print("OK §141")




