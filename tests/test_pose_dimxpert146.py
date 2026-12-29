# -*- coding: utf-8 -*-
"""§146 : moteur « façon DimXpert » — séquence COM rejouée sur fakes durs :
récolte GetVisibleEntities2 (params modèle m->mm), schéma par fonction,
sélection IView.SelectEntity des entités modèle, création par type
(AddDiameterDimension2), texte vérifié. Aucun picking par coordonnées
hors la longueur cosmétique (non testée ici : pas d'équivalent fake
SelectByID2 fiable)."""
import sys
import types

sys.path.insert(0, ".")
import pose_dimxpert as dx


class FakeDimDX:
    Type2 = 1

    def __init__(self, v_m):
        self._v = v_m
        self.textes = {}

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, i):
        return self.textes.get(i, "")

    def SetText(self, i, t):
        self.textes[i] = t


class FakeVertDX:
    def __init__(self, pt_m):
        self._pt = pt_m

    def GetPoint(self):
        return list(self._pt)


class FakeEntDX:
    def __init__(self, curve=None, ends_m=None):
        self._curve = curve
        self._ends = ends_m

    def GetCurve(self):
        return self._curve

    def GetStartVertex(self):
        return FakeVertDX(self._ends[0]) if self._ends else None

    def GetEndVertex(self):
        return FakeVertDX(self._ends[1]) if self._ends else None


class _SMDX:
    def __init__(self, parent):
        self.parent = parent

    def GetSelectedObjectCount2(self, m=-1):
        return self.parent.nb

    def CreateSelectData(self):
        return types.SimpleNamespace(View=None)


class FakeViewDX:
    def __init__(self, nom, par_type):
        self.nom = nom
        self.par_type = par_type
        self.sel = []
        self.model = None

    def GetName2(self):
        return self.nom

    def GetVisibleComponents(self):
        return [object()]

    def GetVisibleEntities2(self, comp, typ):
        return list(self.par_type.get(typ, []))

    def SelectEntity(self, ent, append):
        self.sel.append((ent, append))
        if self.model is not None:
            self.model.nb += 1
        return True


class FakeModelDX:
    def __init__(self):
        self.nb = 0
        self.created = []
        self.val_m = 0.0
        self.dims = []
        self.SelectionManager = _SMDX(self)
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: False)

    def ClearSelection2(self, a=True):
        self.nb = 0

    def ActivateView(self, nom):
        pass

    def _mk(self, nom):
        self.created.append(nom)
        d = FakeDimDX(self.val_m)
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


def _vue_dx(model, nom, par_type, dir_modele=(0.0, 1.0, 0.0)):
    vo = FakeViewDX(nom, par_type)
    vo.model = model
    return {"nom": nom, "objet": vo,
            "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.1, 0.1, 0.0, 1.0],
            "mtv_directe": True, "dir": dir_modele,
            "outline_mm": (0.0, 0.0, 400.0, 300.0), "pos_mm": (200.0, 150.0),
            "_rang_dx": 0}


def _ligne(point_mm, dir_m, silh=True):
    ent = FakeEntDX(types.SimpleNamespace(
        IsLine=True, IsCircle=False,
        LineParams=[point_mm[0] / 1000.0, point_mm[1] / 1000.0, point_mm[2] / 1000.0,
                    dir_m[0], dir_m[1], dir_m[2]]))
    return {"ent": ent, "point": tuple(point_mm), "dir": tuple(dir_m),
            "ends": None, "silh": silh}


# A) Récolte : params de courbe en mètres -> entités modèle en mm.
m = FakeModelDX()
ent_cercle = FakeEntDX(types.SimpleNamespace(
    IsCircle=True, IsLine=False,
    CircleParams=[-0.008, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003]))
vue = _vue_dx(m, "Vue de mise en plan2", {1: [ent_cercle], 2: [], 4: []})
g = dx._recolte_vue(m, vue)
assert len(g["cercles"]) == 1 and abs(g["cercles"][0]["rayon"] - 3.0) < 0.01, g
assert abs(g["cercles"][0]["centre"][0] + 8.0) < 0.01, g["cercles"][0]
print("A OK récolte modèle : ", g["cercles"][0]["centre"], "r=", g["cercles"][0]["rayon"])

# H) §150 : silhouette sans courbe ni extrémités = comptée au diag, jamais perdue en silence (run V149 : 12 brutes, 11 récoltées)
ent_silh_h = FakeEntDX(None)
vue_h = _vue_dx(m, "Vue test H", {4: [ent_silh_h]})
g_h = dx._recolte_vue(m, vue_h)
assert g_h.get("_silh_sans") == 1 and len(g_h["lignes"]) == 0, g_h
print("H OK silhouette perdue comptée (§150) : ", g_h["_brut"])

# B) Diamètre en profil : paire de silhouettes sélectionnées par
#    SelectEntity puis AddDiameterDimension2 (séquence DimXpert).
m = FakeModelDX()
m.val_m = 0.006
L1 = _ligne((-4.0, 0.0, -3.0), (1.0, 0.0, 0.0))
L2 = _ligne((-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))
vue = _vue_dx(m, "Vue de mise en plan2", {})
geoms = {id(vue): {"cercles": [], "lignes": [L1, L2], "sommets": []}}
spec = {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X", "label": "Ø6", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0], "diameter_mm": 6.0}
journal = []
ok, vue_ok = dx._pose_spec_dx(m, spec, face, [vue], geoms, journal)
assert ok and vue_ok is vue, journal
assert m.created == ["AddDiameterDimension2"], m.created
assert vue["objet"].sel == [(L1["ent"], False), (L2["ent"], True)], vue["objet"].sel
assert m.dims[-1].textes.get(1) == "Ø", m.dims[-1].textes
assert any("[posée] Ø6" in j for j in journal), journal
print("B OK paire silhouettes -> SelectEntity x2 -> AddDiameter : ", journal[-1][:90])

# C) Taraudage interne : cote sur les génératrices du foret (Ø3,3),
#    texte littéral de la désignation (hole callout DimXpert).
m = FakeModelDX()
m.val_m = 0.0033
L3 = _ligne((-16.0, -1.65, 0.0), (1.0, 0.0, 0.0))
L4 = _ligne((-16.0, 1.65, 0.0), (1.0, 0.0, 0.0))
vue = _vue_dx(m, "Vue en coupe A-A", {})
geoms = {id(vue): {"cercles": [], "lignes": [L3, L4], "sommets": []}}
spec = {"kind": "thread", "value_mm": 3.3, "nominal_mm": 4.0, "drill_diameter_mm": 3.3,
        "designation": "M4x0.7", "label": "M4x0.7", "interne": True, "axis": "X", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0], "diameter_mm": 3.3}
journal = []
ok, vue_ok = dx._pose_spec_dx(m, spec, face, [vue], geoms, journal)
assert ok, journal
assert m.created[0] in ("AddVerticalDimension2", "AddHorizontalDimension2"), m.created  # §150 : linéaire radial d'abord (littéral muet sur diamètre, run V149)
assert m.dims[-1].textes.get(0) == "M4x0.7", m.dims[-1].textes
assert any("littéral direct vérifié" in j for j in journal), journal  # §151 : séquence §138 (direct d'abord)
print("C OK taraudage : foret coté, littéral vérifié : ", journal[-1][:90])

# D) Longueur axiale : paire de stations (centres de cercles de profil).
m = FakeModelDX()
m.val_m = 0.002
e1, e2 = FakeEntDX(), FakeEntDX()
vue = _vue_dx(m, "Vue de mise en plan2", {})
geoms = {id(vue): {"cercles": [
    {"ent": e1, "centre": (-8.0, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 3.0, "silh": False},
    {"ent": e2, "centre": (-10.0, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 5.0, "silh": False}],
    "lignes": [], "sommets": []}}
spec = {"kind": "turned_segment", "value_mm": 2.0, "axis": "X",
        "label": "Tronçon Ø6 L2", "entities": []}
journal = []
ok, vue_ok = dx._pose_spec_dx(m, spec, face, [vue], geoms, journal)
assert ok, journal
assert m.created[0] == "AddHorizontalDimension2", m.created
print("D OK segment axial par stations : ", journal[-1][:90])

# E) §149 chanfrein : jambe axiale par les cercles d'embouchure/base
#    en vue de profil — valeur relue = jambe (0,8), texte sans Ø,
#    suffixe angle. (Fini « Ø4.4 × 45° » : le 4,4 est le Ø du col.)
m = FakeModelDX()
m.val_m = 0.0008
e_mouth, e_base = FakeEntDX(), FakeEntDX()
vue = _vue_dx(m, "Vue en coupe A-A", {})
geoms = {id(vue): {"cercles": [
    {"ent": e_mouth, "centre": (0.0, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 2.2, "silh": False},
    {"ent": e_base, "centre": (-0.8, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 3.0, "silh": False}],
    "lignes": [], "sommets": []}}
spec = {"kind": "chamfer", "value_mm": 4.4, "mouth_diameter_mm": 4.4, "leg_mm": 0.8,
        "axial_mm": 0.8, "angle_deg": 45.0,
        "label": "0.8 × 45°", "axis": "X", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0], "diameter_mm": 4.4}
journal = []
ok, vue_ok = dx._pose_spec_dx(m, spec, face, [vue], geoms, journal)
assert ok and vue_ok is vue, journal
assert m.created[0] in ("AddHorizontalDimension2", "AddVerticalDimension2"), m.created
assert "Ø" not in m.dims[-1].textes.get(1, ""), m.dims[-1].textes
assert "45°" in m.dims[-1].textes.get(2, ""), m.dims[-1].textes
assert any("[posée] 0.8 × 45°" in j for j in journal), journal
assert vue["objet"].sel == [(e_mouth, False), (e_base, True)], vue["objet"].sel
print("E OK chanfrein jambe par cercles de profil : ", journal[-1][:90])

# G) §149 repli embouchure (§148) : extrémités des génératrices au Ø,
#    mais texte LITTÉRAL jambe × angle vérifié relu — jamais « Ø4.4 × 45° ».
m = FakeModelDX()
m.val_m = 0.0044
ent_ca, ent_cb = FakeEntDX(), FakeEntDX()
LCA = {"ent": ent_ca, "point": (-20.0, 2.2, 0.0), "dir": (0.77, -0.64, 0.0),
       "ends": ((-20.0, 2.2, 0.0), (-19.2, 1.65, 0.0)), "silh": False}
LCB = {"ent": ent_cb, "point": (-20.0, -2.2, 0.0), "dir": (0.77, 0.64, 0.0),
       "ends": ((-20.0, -2.2, 0.0), (-19.2, -1.65, 0.0)), "silh": False}
vue = _vue_dx(m, "Vue en coupe A-A", {})
geoms = {id(vue): {"cercles": [], "lignes": [LCA, LCB], "sommets": []}}
journal = []
ok, vue_ok = dx._pose_spec_dx(m, dict(spec), face, [vue], geoms, journal)
assert ok and vue_ok is vue, journal
assert m.dims[-1].textes.get(0) == "0,8 × 45°", m.dims[-1].textes  # littéral jambe, virgule FR
assert any("[posée] 0.8 × 45°" in j for j in journal), journal
assert any("littéral jambe" in j for j in journal), journal
print("G OK repli embouchure en littéral jambe×angle : ", journal[-1][:90])

# F) §148 longueur filetée cosmétique : picking d'arête échantillonné
#    le long du trait (face libre -> fond), création + relecture.
class FakeModelCosmDX(FakeModelDX):
    def __init__(self):
        super().__init__()
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: True)


m = FakeModelCosmDX()
m.val_m = 0.003
vue = _vue_dx(m, "Vue de mise en plan2", {})
geoms = {id(vue): {"cercles": [], "lignes": [], "sommets": []}}
spec = {"kind": "thread_length", "value_mm": 3.0, "nominal_mm": 6.0, "pitch_mm": 1.0,
        "cosmetic_diameter_mm": None, "label": "Longueur filetage M6x1.0 3",
        "axis": "X", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0],
        "diameter_mm": 6.0, "face_box_size_mm": [7.2, 6.0, 6.0]}
journal = []
ok, vue_ok = dx._pose_thread_length_dx(
    m, spec, face, [vue], geoms, (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5), journal)
assert ok, journal
assert "arête cosmétique" in journal[-1], journal
print("F OK thread_length cosmétique : ", journal[-1][:110])

print("OK dimxpert146")

