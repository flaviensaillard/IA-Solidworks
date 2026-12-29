# -*- coding: utf-8 -*-
"""§112 : terrain test2 post-§111 — sept défauts relevés par
l'utilisateur sur le plan Cotation 1 :
- Ø4,4 de gorge non coté, Ø4,4 de chanfrein d'entrée (inutile) restant
  (même valeur, deux géométries) ;
- chanfrein 0,8 x 45° présent en double exemplaire ;
- Ø3,3 de perçage du taraudage M4 reposé nu (le texte « M4x0.7 » ne
  se décompose pas autour de la valeur créée 3,3, §83) ;
- taraudage M4 et profondeur absents ;
- longueur de filetage M6 absente (linéaire refusée par SW) ;
- préfixe natif « 2 X R1 » en tournage (même rayon de profil)."""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

_PLAN112 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 4.4,
         "entities": ["cyl_0002"]},
        {"kind": "chamfer", "axis": "X", "value_mm": 4.4, "angle_deg": 45.0,
         "entities": ["con_0001"]},
        {"kind": "radius", "axis": "X", "value_mm": 1.0},
        {"kind": "thread", "axis": "X", "designation": "M6x1.0",
         "nominal_mm": 6.0, "depth_mm": 3.0, "interne": False},
        {"kind": "thread", "axis": "X", "designation": "M4x0.7",
         "nominal_mm": 4.0, "depth_mm": 8.0, "interne": True},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-20.0, 5.0, 0.0], [-15.0, 5.0, 0.0]]},
    ],
}
_ex112 = [
    ["diam", 4.4, "face"],        # 0 cercle de chanfrein d'entrée
    ["diam", 10.0, "face"],       # 1 gardé
    ["diam", 15.0, "face"],       # 2 gardé
    ["chamfer", 0.8, "coupe"],    # 3 gardé (un seul chanfrein planner)
    ["chamfer", 0.8, "coupe"],    # 4 doublon -> supprimé
    ["radius", 1.0, "coupe"],     # 5 gardé
    ["lin", 5.0, "coupe", "X"],   # 6 gardé
]

# ---------- a) suppression bornée natif-seul ----------
_c112 = cp._cibles_suppression92(_PLAN112, _ex112, natif_seul=True)
assert _c112 == [0, 4], _c112
# Défaut (Cotation 2) : le Ø4,4 natif survit — le planner repose la
# gorge et la passe « après pose » ne doit pas la re-supprimer.
assert cp._cibles_suppression92(_PLAN112, _ex112) == [4]
print("suppression Ø chanfrein + doublon chanfrein §112 OK")

# ---------- b) mini-plan gorge ----------
_FACES112 = {
    "cyl_0002": {"diameter_mm": 4.4, "axis": [1, 0, 0],
                 "origin_mm": [-10, 0, 0]},
    "con_0001": {"diameter_mm": 6.0, "half_angle_rad": 0.785398,
                 "axis": [1, 0, 0], "origin_mm": [0, 0, 0]},
}
_g112 = cp._plan_gorges112(_PLAN112, _FACES112)
assert _g112 is not None and len(_g112["dimensions"]) == 1, _g112
assert _g112["dimensions"][0]["entities"] == ["cyl_0002"], _g112
# Sans chanfrein au planner : rien à reposer.
_PLAN112b = dict(_PLAN112)
_PLAN112b["dimensions"] = [c for c in _PLAN112["dimensions"]
                           if c["kind"] != "chamfer"]
assert cp._plan_gorges112(_PLAN112b, _FACES112) is None
# Ø4,4 porté par le cône seul : pas une gorge.
_PLAN112c = dict(_PLAN112)
_PLAN112c["dimensions"] = [
    dict(c, entities=["con_0001"]) if c["kind"] == "diameter_profil"
    and c.get("value_mm") == 4.4 else c
    for c in _PLAN112["dimensions"]]
assert cp._plan_gorges112(_PLAN112c, _FACES112) is None
print("mini-plan gorge §112 OK")

# ---------- c) branchement natif-seul : filetages puis gorge ----------
_orig112 = (cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes)
_capt112 = []
try:
    cp._spike_autodim88 = lambda m, v, j: 0
    cp._supprime_redondantes92 = lambda m, v, p, j, phase: 0
    cp.poser_cotes = lambda m, v, p, f, b0, b1, j, **k: _capt112.append(p)
    _j112 = []
    cp._natif_seul99(object(), [], _PLAN112, _j112, faces=_FACES112,
                     bbox_min=[-20.0, -7.5, -7.5], bbox_max=[0.0, 7.5, 7.5])
finally:
    cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes = _orig112
_kinds112 = [[c["kind"] for c in p["dimensions"]] for p in _capt112]
assert any("thread" in _k for _k in _kinds112), _kinds112
assert any("diameter_profil" in _k for _k in _kinds112), _kinds112
assert any("[gorge §112]" in _l for _l in _j112), _j112
print("branchement gorge natif-seul §112 OK")

# ---------- d) Ø de perçage nu : holder de la cote créée ----------
VUE112 = {"nom": "Vue test",
            "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
            "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
            "outline_mm": (0.0, 0.0, 500.0, 500.0), "vue_xform": [0, 0, 1]}

class _FakeDim112:
    def __init__(self, v_m):
        self._v = v_m; self.textes = {}
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)
    def GetText(self, idx):
        return "<MOD-DIAM>" if idx == 1 else None
    def SetText(self, idx, txt):
        self.textes[idx] = txt

class _FakeExt112:
    def __init__(self, m): self.m = m
    def SelectByID2(self, *a):
        self.m.nb += 1
        return True
    def DeleteSelection2(self, opt): return True

class _FakeModel112:
    def __init__(self):
        self.nb = 0; self.dim = _FakeDim112(0.0033)
        self.Extension = _FakeExt112(self)
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: self.nb)
    def ClearSelection2(self, a): self.nb = 0
    def ActivateView(self, nom): pass
    def AddDiameterDimension2(self, x, y, z): return self.dim
    def AddDimension2(self, x, y, z): return self.dim

_m112 = _FakeModel112()
cp._DERNIERE_DIM_CREE[0] = None
_st112, _p112, _n112, _det112 = cp._pose_dimension(
    _m112, VUE112, [(0, 0, 0)], 0, kind="thread", attendu_mm=3.3,
    texte_all="M4x0.7 <HOLE-DEPTH> 8")
print("pose Ø3,3 nu:", _st112, "|", _det112)
assert _st112 == "ok", (_st112, _det112)
# Le texte « M4x0.7 » ne se décompose pas autour de 3,3 (§83) : la
# cote créée est muette — la branche thread la supprime (§112) et
# pose l'appel complet en note.
assert "texte de cote posé" not in _det112, _det112
assert cp._DERNIERE_DIM_CREE[0] is _m112.dim
print("holder cote créée §112 OK")

# ---------- e) préfixe « 2 X R » retiré en tournage ----------
class _FakeDimR112:
    Type2 = 5
    Diametric = False
    def __init__(self):
        self.pfx = "2 X R"; self.settext = []
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=0.001)
    def GetText(self, idx):
        return self.pfx if idx == 1 else None
    def SetText(self, idx, txt):
        self.settext.append((idx, txt))
        if idx == 1:
            self.pfx = txt

class _FakeVue112:
    def __init__(self, d): self.d = d
    def GetDisplayDimensions(self): return [self.d]

_dimr112 = _FakeDimR112()
_vues112 = [{"nom": "Vue en coupe A-A", "objet": _FakeVue112(_dimr112)}]
_jr112 = []
cp._supprime_redondantes92(object(), _vues112, _PLAN112, _jr112, "natif seul")
print("nettoyage 2 X R:", _dimr112.settext, "|", _jr112[-2:])
assert _dimr112.settext == [(1, "R")] and _dimr112.pfx == "R", _dimr112.settext
assert any("[rayon §112]" in _l for _l in _jr112), _jr112
print("préfixe 2 X R retiré §112 OK")
print("OK")
