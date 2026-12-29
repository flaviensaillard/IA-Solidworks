# -*- coding: utf-8 -*-
"""§85 B+C : import Model Items (socle + pool anti-doublon) et sélection
par entité de vue (handles), repli coordonnées conservé.

Simulé : InsertModelAnnotations3 factice (args vérifiés : source 0,
types §122 = marquées pour le plan|HW loc|HW profils (non marquées exclues), toutes vues,
doublons éliminés), GetDisplayDimensions factice pour la dédup contre
l'existant ; GetVisibleEntities2/SelectEntity factices pour les
matchers cercle/tessellation/sommet ; _pose_dimension avec entité OK
(les coordonnées ne doivent PAS être appelées) et en repli.
"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._clear = lambda m: None
cp._hors_contour = lambda vue, pts: False
cp._nb_selectionnes = lambda m: 0

# ---------- a) classes de pool ----------
assert cp._classe_cote85({"kind": "diameter", "value_mm": 10}) == "diam"
assert cp._classe_cote85({"kind": "overall", "texte_all": "Ø15", "value_mm": 15}) == "diam"
assert cp._classe_cote85({"kind": "overall", "value_mm": 100}) == "lin"
assert cp._classe_cote85({"kind": "radius", "value_mm": 3}) == "radius"
assert cp._classe_cote85({"kind": "position", "value_mm": 25}) == "lin"
assert cp._classe_cote85({"kind": "thread", "value_mm": 8}) is None
assert cp._classe_cote85({"kind": "chamfer", "value_mm": 1}) is None
print("classes §85C OK")

# ---------- b) pool : consommation multiset ±0,05 ----------
_pool = [["lin", 10.0, "V1"], ["lin", 10.0, "V2"], ["diam", 10.0, "V1"]]
assert cp._pool_consomme85(_pool, "lin", 10.0)[2] == "V1"
assert cp._pool_consomme85(_pool, "lin", 10.04)[2] == "V2"   # tolérance
assert cp._pool_consomme85(_pool, "lin", 10.0) is None       # diam ≠ lin
assert cp._pool_consomme85(_pool, "diam", 10.0) is not None
assert _pool == []
print("pool §85C : multiset + tolérance OK")

# ---------- c) lecture type/valeur d'une DisplayDimension ----------
class _Disp85:
    def __init__(self, t2, val_m):
        self.Type2 = t2
        self._v = val_m
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

assert cp._type_valeur_dim85(_Disp85(6, 0.01)) == ("diam", 10.0)
assert cp._type_valeur_dim85(_Disp85(12, 0.05)) == ("lin", 50.0)
assert cp._type_valeur_dim85(_Disp85(3, 0.5)) is None  # angulaire : jamais consommée
print("Type2/valeur §85C OK")

# ---------- d) import Model Items + dédup contre l'existant ----------
class _Ann85:
    def __init__(self, disp):
        self._d = disp
    def GetSpecificAnnotation(self):
        return self._d

class _View85:
    def __init__(self, dims):
        self._dims = dims
    def GetDisplayDimensionCount(self):
        return len(self._dims)
    def GetDisplayDimensions(self):
        return list(self._dims)

class _Model85:
    def __init__(self, annots):
        self._annots = annots
        self.appel = None
    def InsertModelAnnotations3(self, *a):
        self.appel = a
        return list(self._annots)

_suppr85 = []
_orig_suppr85 = cp._supprime_annotation
cp._supprime_annotation = lambda m, an, *a: (_suppr85.append(an), True)[1]  # §121
try:
    _vue85 = {"nom": "V1", "objet": _View85([_Disp85(6, 0.01)])}  # Ø10 déjà sur le plan
    _m85 = _Model85([_Ann85(_Disp85(6, 0.01)),   # doublon de l'existant -> écarté
                     _Ann85(_Disp85(2, 0.05)),    # lin 50 -> pool
                     _Ann85(_Disp85(5, 0.003))])  # R3 -> pool
    _j85 = []
    _pool85 = cp._importe_model_items85(_m85, [_vue85], _j85)
finally:
    cp._supprime_annotation = _orig_suppr85
assert _m85.appel == (0, 32768 | 131072 | 65536, True, True, False, False), _m85.appel  # §122
assert len(_suppr85) == 1, _suppr85
assert sorted((c, v) for c, v, _n in _pool85) == [("lin", 50.0), ("radius", 3.0)], _pool85
assert any("2 cote(s) importée(s)" in j for j in _j85), _j85
_j85b = []
assert cp._importe_model_items85(object(), [], _j85b) == []
assert any("impossible" in j for j in _j85b), _j85b
print("import §85C : args, dédup existant, échec propre OK")

# ---------- e) sélection par entité : cercle / tessellation / sommet ----------
class _Curve85:
    def __init__(self, circle=None, tess=None):
        self._c = circle
        self._t = tess or []
    def IsCircle(self):
        return self._c is not None
    def IsLine(self):
        return False
    def CircleParams(self):
        return list(self._c)
    def GetTessPts(self):
        return list(self._t)

class _Edge85:
    def __init__(self, curve):
        self._cu = curve
    def GetCurve(self):
        return self._cu

class _Vert85:
    def __init__(self, pt):
        self._p = pt
    def GetPoint(self):
        return list(self._p)

class _ViewObj85:
    def __init__(self, edges, verts):
        self._e = edges
        self._v = verts
        self.sels = []
    def GetVisibleComponents(self):
        return ["comp"]
    def GetVisibleEntities2(self, comp, typ):
        return list(self._e) if typ == 1 else (list(self._v) if typ == 2 else [])
    def SelectEntity(self, ent, append):
        self.sels.append((ent, append))
        return True

_model85 = types.SimpleNamespace(ForceRebuild3=lambda f: None)
cp._REBUILD85[0] = False

_edge_c = _Edge85(_Curve85(circle=[0, 0, 0, 0, 0, 1, 0.005],
                           tess=[0.004, 0, 0, 0.006, 0, 0]))
_vue_c = {"nom": "V", "objet": _ViewObj85([_edge_c], [])}
_ok, _det = cp._selectionne_entite85(_model85, _vue_c, (5.0, 0.0, 0.0), (0.005, 0.0))
assert _ok and _det == "cercle §85" and _vue_c["objet"].sels == [(_edge_c, False)], (_ok, _det)

_vue_t = {"nom": "V", "objet": _ViewObj85([_edge_c], [])}
_ok, _det = cp._selectionne_entite85(_model85, _vue_t, (6.0, 0.0, 0.0), (0.006, 0.0))
assert _ok and _det in ("tess §85", "segment feuille §85"), (_ok, _det)  # §128 : matcher segments feuille prioritaire sur les points de tessellation

_vert = _Vert85([0.01, 0.0, 0.0])
_vue_v = {"nom": "V", "objet": _ViewObj85([], [_vert])}
_ok, _det = cp._selectionne_entite85(_model85, _vue_v, (10.0, 0.0, 0.0), (0.01, 0.0),
                                     vertex_dabord=True)
assert _ok and _det == "sommet §85", (_ok, _det)

_vue_m = {"nom": "V", "objet": _ViewObj85([_edge_c], [])}
_ok, _det = cp._selectionne_entite85(_model85, _vue_m, (50.0, 0.0, 0.0), (0.05, 0.0))
assert not _ok and "seuil" in _det, (_ok, _det)
print("entités §85B : cercle, tessellation, sommet, seuil OK")

# ---------- f) _pose_dimension : entité d'abord, coordonnées en repli ----------
class _FD85:
    def GetText(self, i):
        return ""

_orig_ent85 = cp._selectionne_entite85
_orig_sel85 = cp._selectionne
_orig_cree85 = cp._cree_dimension
cp._cree_dimension = lambda m, k, pts, cx, cy, methode_forcee=None: (True, "", 100.0, _FD85())
cp._place_texte = lambda vue, pts, rang: (0.15, 0.05)
cp._nb_selectionnes = lambda m: 2
try:
    cp._selectionne_entite85 = lambda *a, **k: (True, "cercle §85")
    cp._selectionne = lambda *a, **k: (_ for _ in ()).throw(AssertionError("coordonnées appelées malgré l'entité"))
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0)
    assert _st == "ok" and "entité de vue (§85B)" in _det, (_st, _det)
    cp._selectionne_entite85 = lambda *a, **k: (False, "entité §85: aucun candidat")
    cp._selectionne = lambda *a, **k: (True, "")
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0)
    assert _st == "ok" and "entité de vue (§85B)" not in _det, (_st, _det)
finally:
    cp._selectionne_entite85 = _orig_ent85
    cp._selectionne = _orig_sel85
    cp._cree_dimension = _orig_cree85
print("pose §85B : entité prioritaire, repli coordonnées intact OK")

print("test_pose85 OK")
