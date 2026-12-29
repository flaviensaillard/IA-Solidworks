# -*- coding: utf-8 -*-
"""§138 (pivot pose débloqué par l'utilisateur) :
- taraudage interne ancré sur le FORET (drill_diameter_mm de l'arbre
  §136) : points au rayon du foret (planner) + recalibration pose +
  inscription littérale de la désignation, attendu = foret ;
- DisplayAsLinear en cast direct (§138) + repli texte littéral ;
- matcher §85B : extrémités silhouette d'abord (espace modèle prouvé
  §133), tessellation de courbe en repli seulement.
Faux COM partout (aucun SolidWorks dans l'environnement de test)."""
import glob, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_plan as cplan
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
assert "litteral=_lit138" in _src and "_recalibre_paires138" in _src
assert "texte littéral §138 (DisplayAsLinear illisible)" in _src
assert "_ends138" in _src and "extrémités D'ABORDER" not in _src  # §138 tess réordonné

# --- A) recalibration de paires au rayon foret ---
_paires = [[(-2.0, 0.0, 5.0), (2.0, 0.0, 5.0)], [(-2.0, 0.0, 9.0), (2.0, 0.0, 9.0)]]
_out = cp._recalibre_paires138(_paires, 1.65)
assert abs(math.dist(_out[0][0], _out[0][1]) / 2.0 - 1.65) < 1e-9, _out
assert _out[0][0][2] == 5.0 and _out[1][0][2] == 9.0  # stations intactes
assert cp._recalibre_paires138([[(-1.65, 0, 0), (1.65, 0, 0)]], 1.65)[0][0][0] == -1.65  # déjà au foret
assert cp._recalibre_paires138([], 1.65) == []
print("A recalibration paires OK")

# --- B) DisplayAsLinear cast direct + échec propre ---
class _DispOK:
    DisplayAsLinear = False
class _FDim138:
    __slots__ = ("_d",)  # aucun DisplayAsLinear sur la cote elle-même (comme en COM réel)
    def __init__(self): self._d = _DispOK()
    def GetDisplayDimension(self): return self._d
_fd = _FDim138()
_det = cp._force_lineaire138(_fd)
assert "relu §138" in _det and _fd._d.DisplayAsLinear is True, _det

class _DispKO:
    @property
    def DisplayAsLinear(self): raise AttributeError("absent")
    @DisplayAsLinear.setter
    def DisplayAsLinear(self, v): raise AttributeError("absent")
class _FDimKO:
    __slots__ = ()
    def GetDisplayDimension(self): return _DispKO()
_det2 = cp._force_lineaire138(_FDimKO())
assert "NON retiré" in _det2, _det2  # revendication conditionnelle : rien de faux
print("B DisplayAsLinear direct OK")

# --- C) texte littéral ---
_recs = []
class _FCree138:
    def SetText(self, idx, txt): _recs.append((idx, txt))
assert cp._set_text_litteral138(_FCree138(), "M4x0.7") is True
assert _recs == [(0, "M4x0.7")], _recs
assert cp._set_text_litteral138(None, "M4x0.7") is False
print("C texte littéral OK")

# --- D) planner : points du M4 au rayon du foret (JSON réel si présent) ---
_hits = glob.glob('/tmp/arena-coding-uploads/*28.json')
if _hits:
    _data = json.load(open(_hits[0], encoding='utf-8'))
    _plan = cplan.build_cotation_plan(_data)
    _m4 = [d for d in _plan["dimensions"] if d["kind"] == "thread" and d.get("designation") == "M4x0.7"][0]
    _p = _m4.get("points_mm") or []
    assert len(_p) >= 2 and abs(math.dist(_p[0], _p[1]) / 2.0 - 1.65) < 0.02, _p
    print("D points M4 au rayon du foret (JSON réel) OK")
else:
    print("D sauté (JSON réel absent)")

# --- E) tess : extrémités d'abord, tessellation ignorée si extrémités là ---
_cp_ends_saved = cp._extremites_silh85
_cp_vf_saved = cp.vers_feuille
try:
    cp._extremites_silh85 = lambda ent, cache: ((0.0, 0.0, 0.0), (0.01, 0.0, 0.0))
    cp.vers_feuille = lambda vue, p: (p[0] / 1000.0, p[1] / 1000.0, 0.0)
    class _CourbeFausse:
        def GetTessPts(self, *a): return [500.0, 500.0, 0.0, 510.0, 500.0, 0.0]  # autre espace (piège)
    class _EntFausse:
        def GetCurve(self): return _CourbeFausse()
    _cache = {"tess": {}}
    _pts = cp._tess_feuille85({}, _EntFausse(), _cache)
    assert _pts == [(0.0, 0.0, 0.0), (0.01, 0.0, 0.0)], _pts
    print("E extrémités d'abord OK")
finally:
    cp._extremites_silh85 = _cp_ends_saved
    cp.vers_feuille = _cp_vf_saved

print("§138 pivot pose : foret M4 + DisplayAsLinear direct/littéral + tess réordonné OK")
print("OK")
