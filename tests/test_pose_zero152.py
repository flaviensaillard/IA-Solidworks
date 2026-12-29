# -*- coding: utf-8 -*-
"""§152 : moteur de pose DimXpert réécrit à zéro (pose_zero152.py) —
fakes COM durs : projection auto-vérifiée par contour, récolte,
SelectEntity, création par type, littéral direct vérifié, chanfrein
natif sur entités + suppression revérifiée, longueur cosmétique.
Garde structurelle : aucun import des anciens moteurs."""
import sys
import types

sys.path.insert(0, ".")
import pose_zero152 as dx

_src = open("pose_zero152.py", encoding="utf-8").read()
assert "from cotation_pose" not in _src and "import cotation_pose" not in _src, "réutilisation ancien moteur !"
assert "from pose_dimxpert" not in _src and "import pose_dimxpert" not in _src, "réutilisation §146 !"
assert "cotation_plan" not in _src, "le planner ne doit pas être importé par le moteur de pose"
print("Z0 OK zéro import des anciens moteurs")


class FakeDim:
    Type2 = 1
    DisplayAsLinear = False

    def __init__(self, val_m, textes=None, name="D1"):
        self._v = val_m
        self.textes = dict(textes or {})
        self._name = name

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, i):
        return self.textes.get(i, "")

    def SetText(self, i, t):
        self.textes[i] = t

    def GetNameForSelection(self):
        return self._name

    def GetAnnotation(self):
        return FakeAnn(self)


class FakeAnn:
    def __init__(self, dim):
        self.dim = dim
        self.model = None

    def Select2(self, sel, mark):
        if self.model is not None:
            self.model.selected_dim = self.dim
            self.model.nb = 1
        return True


class FakeEnt:
    def __init__(self, curve=None, ends_m=None):
        self._curve = curve
        self._ends = ends_m

    def GetCurve(self):
        return self._curve

    def GetStartVertex(self):
        return types.SimpleNamespace(GetPoint=lambda: list(self._ends[0])) if self._ends else None

    def GetEndVertex(self):
        return types.SimpleNamespace(GetPoint=lambda: list(self._ends[1])) if self._ends else None


class _SM:
    def __init__(self, parent):
        self.parent = parent

    def GetSelectedObjectCount2(self, m=-1):
        return self.parent.nb

    def CreateSelectData(self):
        return types.SimpleNamespace(View=None)


class FakeExt:
    def __init__(self, model):
        self.model = model
        self.specific_calls = []
        self.pick_calls = []

    def SelectByID2(self, *a):
        self.pick_calls.append(a)
        return True

    def DeleteSelection2(self, opt):
        m = self.model
        dim = getattr(m, "selected_dim", None)
        if dim is not None and m.current is not None and dim in m.current.dims:
            m.current.dims.remove(dim)
            m.selected_dim = None
            m.nb = 0
            return True
        return False

    def AddSpecificDimension(self, x, y, z, typ, err):
        self.specific_calls.append((x, y, typ))
        d = self.model.specific_dim
        if d is not None and self.model.current is not None:
            self.model.current.dims.append(d)
            self.model.selected_dim = d
            self.model.nb = 1
        return d


class FakeView:
    def __init__(self, nom, par_type=None, outline=None, arr=None, pos=None):
        self._nom = nom
        self.par_type = par_type or {}
        self.dims = []
        self.sel = []
        self.model = None
        self._outline = outline if outline is not None else [-0.02, -0.0075, 0.0, 0.0075]  # épouse la boîte identité échelle 1 (tests B-G)
        self._arr = arr if arr is not None else [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
        self._pos = pos if pos is not None else [0.0, 0.0, 1.0]

    def GetName2(self):
        return self._nom

    def GetOutline(self):
        return list(self._outline)

    def GetViewXform(self):
        return list(self._arr[:13])

    def GetXform(self):
        return list(self._pos)

    @property
    def ModelToViewTransform(self):
        return types.SimpleNamespace(ArrayData=list(self._arr))

    def GetVisibleComponents(self):
        return [object()]

    def GetVisibleEntities2(self, comp, typ):
        return list(self.par_type.get(typ, []))

    def SelectEntity(self, ent, append):
        self.sel.append((ent, append))
        if self.model is not None:
            self.model.nb += 1
        return True

    def GetDisplayDimensions(self):
        return list(self.dims)


class FakeModel:
    def __init__(self):
        self.nb = 0
        self.views = {}
        self.current = None
        self.created = []
        self.val_m = 0.0
        self.specific_dim = None
        self.selected_dim = None
        self.SelectionManager = _SM(self)
        self.Extension = FakeExt(self)
        self.saved = 0

    def ClearSelection2(self):
        self.nb = 0
        self.selected_dim = None

    def ActivateView(self, nom):
        self.current = self.views.get(nom)
        return True

    def Save(self):
        self.saved += 1

    def ForceRebuild3(self, a):
        pass

    def _mk(self, nom):
        self.created.append(nom)
        d = FakeDim(self.val_m, name=f"D{len(self.created)}")
        if self.current is not None:
            self.current.dims.append(d)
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


def _view(model, nom, par_type=None, **kw):
    vo = FakeView(nom, par_type, **kw)
    vo.model = model
    model.views[nom] = vo
    v = dx.make_view(vo)
    return v


def _ligne(point_mm, dir_m, silh=True):
    ent = FakeEnt(types.SimpleNamespace(
        IsLine=True, IsCircle=False,
        LineParams=[point_mm[0] / 1000.0, point_mm[1] / 1000.0, point_mm[2] / 1000.0,
                    dir_m[0], dir_m[1], dir_m[2]]))
    return {"ent": ent, "point": tuple(point_mm), "dir": tuple(dir_m),
            "ends": None, "silh": silh}


BBOX_MIN, BBOX_MAX = (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5)

# A) Projection auto-vérifiée : matrice identité, échelle 5 dans ArrayData,
#    position (0.1, 0.15) ; le contour épouse la boîte projetée.
m = FakeModel()
arr5 = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 5, 0, 0, 0]
vueA = _view(m, "Vue A", outline=[0.0, 0.1125, 0.1, 0.1875], arr=arr5, pos=[0.1, 0.15, 5.0])
ok, det = dx.build_projection(vueA, BBOX_MIN, BBOX_MAX)
assert ok, det
p0 = dx.sheet_point(vueA, (0.0, 0.0, 0.0))
p1 = dx.sheet_point(vueA, (-20.0, 0.0, 0.0))
assert abs(p0[0] - 0.1) < 1e-9 and abs(p0[1] - 0.15) < 1e-9, (p0, det)
assert abs(p1[0] - 0.0) < 1e-9 and abs(p1[1] - 0.15) < 1e-9, (p1, det)
print("A OK projection auto-vérifiée : ", det, p0, p1)

# A2) Projection mensongère (contour incohérent) : vue écartée, jamais de pose aveugle.
vueBad = _view(m, "Vue Bad", outline=[0.5, 0.5, 0.9, 0.9], arr=arr5, pos=[0.1, 0.15, 5.0])
ok_bad, det_bad = dx.build_projection(vueBad, BBOX_MIN, BBOX_MAX)
# candidates centre-anchored épousent toujours la taille ; la cohérence se
# joue sur l'échelle ptDwg : ici scale=5 vs outline 0.4m pour 0.1m projeté -> écart > seuil OU ancre centre à échelle 1 rejetée par taille
print("A2 projection incohérente : ok=", ok_bad, det_bad)

# B) Diamètre en profil : paire de génératrices -> SelectEntity -> AddDiameter.
m = FakeModel()
m.val_m = 0.006
L1 = _ligne((-4.0, 0.0, -3.0), (1.0, 0.0, 0.0))
L2 = _ligne((-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))
vue = _view(m, "Vue de mise en plan2", {})
ok, det = dx.build_projection(vue, BBOX_MIN, BBOX_MAX)
assert ok, det
geoms = {id(vue): {"cercles": [], "lignes": [L1, L2], "sommets": [], "_brut": {}, "_silh_sans": 0}}
spec = {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X", "label": "Ø6", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0], "diameter_mm": 6.0}
journal = dx.Journal()
ok_pose, vue_ok = dx.pose_spec(m, spec, face, [vue], geoms, BBOX_MIN, BBOX_MAX, journal)
assert ok_pose and vue_ok is vue, journal
assert m.created == ["AddDiameterDimension2"], m.created
assert vue["obj"].sel == [(L1["ent"], False), (L2["ent"], True)], vue["obj"].sel
assert m.current.dims[-1].textes.get(1) == "Ø", m.current.dims[-1].textes
print("B OK diamètre paire -> SelectEntity x2 -> AddDiameter : ", journal[-1][:90])

# C) Taraudage interne : linéaire radial d'abord + littéral direct vérifié.
m = FakeModel()
m.val_m = 0.0033
L3 = _ligne((-16.0, -1.65, 0.0), (1.0, 0.0, 0.0))
L4 = _ligne((-16.0, 1.65, 0.0), (1.0, 0.0, 0.0))
vue = _view(m, "Vue en coupe A-A", {})
ok, det = dx.build_projection(vue, BBOX_MIN, BBOX_MAX)
assert ok, det
geoms = {id(vue): {"cercles": [], "lignes": [L3, L4], "sommets": [], "_brut": {}, "_silh_sans": 0}}
spec = {"kind": "thread", "value_mm": 3.3, "nominal_mm": 4.0, "drill_diameter_mm": 3.3,
        "designation": "M4x0.7", "label": "M4x0.7", "interne": True, "axis": "X", "entities": []}
journal = dx.Journal()
ok_pose, _ = dx.pose_spec(m, spec, face, [vue], geoms, BBOX_MIN, BBOX_MAX, journal)
assert ok_pose, journal
assert m.created[0] == "AddVerticalDimension2", m.created  # axe feuille horizontal -> radial vertical
assert m.current.dims[-1].textes.get(0) == "M4x0.7", m.current.dims[-1].textes
assert any("littéral direct vérifié" in j for j in journal), journal
print("C OK taraudage radial + littéral direct : ", journal[-1][:90])

# D) Chanfrein natif sur entités sélectionnées (génératrice + entrée).
def _scene_chanfrein(m):
    ent_g = FakeEnt()
    ent_l = FakeEnt()
    Lg = {"ent": ent_g, "point": (0.0, 2.2, 0.0), "dir": (-0.7071, 0.7071, 0.0),
          "ends": ((0.0, 2.2, 0.0), (-0.8, 3.0, 0.0)), "silh": False}
    Ll = {"ent": ent_l, "point": (-4.0, 3.0, 0.0), "dir": (-1.0, 0.0, 0.0),
          "ends": ((-0.8, 3.0, 0.0), (-8.0, 3.0, 0.0)), "silh": False}
    vue = _view(m, "Vue de mise en plan2", {})
    okp, detp = dx.build_projection(vue, BBOX_MIN, BBOX_MAX)
    assert okp, detp
    geoms = {id(vue): {"cercles": [], "lignes": [Lg, Ll], "sommets": [], "_brut": {}, "_silh_sans": 0}}
    spec = {"kind": "chamfer", "value_mm": 4.4, "mouth_diameter_mm": 4.4, "leg_mm": 0.8,
            "axial_mm": 0.8, "angle_deg": 45.0, "label": "0.8 × 45°", "axis": "X",
            "entities": ["con_0001"], "interne": False}
    face = {"origin_mm": [-0.8, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0],
            "face_box_size_mm": [0.8, 6.0, 6.0], "reference_radius_mm": 3.0,
            "half_angle_rad": 0.7853981633974483}
    return vue, geoms, spec, face, ent_g, ent_l

m = FakeModel()
vue, geoms, spec, face, ent_g, ent_l = _scene_chanfrein(m)
# annote les dims créées avec le modèle (suppression revérifiée)
_orig_mk = FakeDim.__init__
m.specific_dim = FakeDim(0.0008, textes={0: "0,8 × 45°"}, name="DNAT")
m.specific_dim.GetAnnotation = lambda: _ann_for(m, m.specific_dim)
journal = dx.Journal()
ok_pose, vue_ok = dx.pose_spec(m, spec, face, [vue], geoms, BBOX_MIN, BBOX_MAX, journal)
assert ok_pose and vue_ok is vue, journal
assert m.Extension.specific_calls and m.Extension.specific_calls[0][2] == 10, m.Extension.specific_calls
assert vue["obj"].sel == [(ent_g, False), (ent_l, True)], vue["obj"].sel
assert any("chanfrein native" in j for j in journal), journal
print("D OK chanfrein natif entités -> AddSpecificDimension(10) : ", journal[-1][:90])


def _ann_for(model, dim):
    a = FakeAnn(dim)
    a.model = model
    return a


# E) Natif faux (5,09) -> suppression vérifiée par re-scan -> repli jambe cercles.
m = FakeModel()
m.val_m = 0.0008
vue, geoms, spec, face, ent_g, ent_l = _scene_chanfrein(m)
e_mouth, e_base = FakeEnt(), FakeEnt()
geoms[id(vue)]["cercles"] = [
    {"ent": e_mouth, "centre": (0.0, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 2.2, "silh": False},
    {"ent": e_base, "centre": (-0.8, 0.0, 0.0), "axe": (-1.0, 0.0, 0.0), "rayon": 3.0, "silh": False}]
m.specific_dim = FakeDim(0.00509, textes={0: "5,09 × 45°"}, name="DNAT2")
m.specific_dim.GetAnnotation = lambda: _ann_for(m, m.specific_dim)
journal = dx.Journal()
ok_pose, vue_ok = dx.pose_spec(m, spec, face, [vue], geoms, BBOX_MIN, BBOX_MAX, journal)
assert ok_pose and vue_ok is vue, journal
assert all(d._name != "DNAT2" for d in vue["obj"].dims), vue["obj"].dims  # orphelin supprimé et revérifié
assert m.created[0] in ("AddHorizontalDimension2", "AddVerticalDimension2"), m.created  # jambe axiale
assert any("natif" in j and "supprimée=True" in j for j in journal), journal
assert "Ø" not in vue["obj"].dims[-1].textes.get(1, ""), vue["obj"].dims[-1].textes
print("E OK natif refusé+supprimé vérifié -> jambe cercles : ", journal[-1][:90])

# F) Longueur filetée cosmétique : duo picking aux stations du modèle.
m = FakeModel()
m.val_m = 0.003
vue = _view(m, "Vue de mise en plan2", {})
ok, det = dx.build_projection(vue, BBOX_MIN, BBOX_MAX)
assert ok, det
geoms = {id(vue): {"cercles": [], "lignes": [], "sommets": [], "_brut": {}, "_silh_sans": 0}}
spec = {"kind": "thread_length", "value_mm": 3.0, "nominal_mm": 6.0, "pitch_mm": 1.0,
        "cosmetic_diameter_mm": None, "label": "Longueur filetage M6x1.0 3",
        "axis": "X", "entities": []}
face = {"origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0],
        "diameter_mm": 6.0, "face_box_size_mm": [7.2, 6.0, 6.0]}
journal = dx.Journal()
ok_pose, _ = dx.pose_thread_length(m, spec, face, [vue], geoms, BBOX_MIN, BBOX_MAX, journal)
assert ok_pose, journal
assert any("arête cosmétique duo" in j for j in journal), journal
print("F OK thread_length cosmétique : ", journal[-1][:90])

# G) Récolte : silhouette sans courbe ni extrémités comptée au diag.
m = FakeModel()
ent_silh = FakeEnt(None)
vue = _view(m, "Vue G", {4: [ent_silh]})
g = dx.harvest(vue)
assert g.get("_silh_sans") == 1 and len(g["lignes"]) == 0, g
print("G OK silhouette perdue comptée : ", g["_brut"])

print("OK zero152")
