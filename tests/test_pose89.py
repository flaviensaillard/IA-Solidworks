# -*- coding: utf-8 -*-
"""§89 : registre des cotes existantes sur le plan (consommé sans
reposage, sémantique pool §85/86) + comptage spike par création
réelle (statut doc ≠ 0 observé avec cotes créées, terrain §88)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._clear = lambda m: None
cp._hors_contour = lambda vue, pts: False
cp._nb_selectionnes = lambda m: 0

# ---------- a) consommation du registre existant ----------
_reg = [["lin", 100.0, "V1"], ["diam", 8.8, "V2"], ["lin", 30.0, "V1"]]
# overall linéaire consommé en croisé sur un diam (même caractéristique)
_e = cp._consomme_existant89(_reg, {"kind": "overall", "value_mm": 8.8})
assert _e is not None and _e[0] == "diam" and _e[2] == "V2", _e
# position stricte : pas de croisement
assert cp._consomme_existant89(_reg, {"kind": "position", "value_mm": 8.8}) is None
assert cp._consomme_existant89(_reg, {"kind": "position", "value_mm": 30.0}) is not None
# tolérance ±0,05
assert cp._consomme_existant89(_reg, {"kind": "overall", "value_mm": 100.04}) is not None
assert _reg == []  # tout consommé, rien en double
# kinds non consommables et registre vide
assert cp._consomme_existant89(_reg, {"kind": "overall", "value_mm": 100.0}) is None
_reg2 = [["lin", 5.0, "V1"]]
assert cp._consomme_existant89(_reg2, {"kind": "thread", "value_mm": 5.0}) is None
assert cp._consomme_existant89(_reg2, {"kind": "chamfer", "value_mm": 5.0}) is None
assert cp._consomme_existant89([], {"kind": "overall", "value_mm": 5.0}) is None
assert _reg2 == [["lin", 5.0, "V1"]]  # inchangé quand rien ne correspond
print("registre existant §89 OK")

# ---------- b) spike : succès compté par création réelle (statut=1 terrain) ----------
class _Ext89:
    def SelectByID2(self, *a):
        return True


class _Modele89:
    def __init__(self, ret):
        self.Extension = _Ext89()
        self._ret = ret
        self.autodim_calls = []

    def AutoDimension(self, *a):
        self.autodim_calls.append(a)
        return self._ret


_comptages89 = iter([0, 15])
_orig = (cp._dims_existantes85, cp._cast)
cp._dims_existantes85 = lambda vues: [None] * next(_comptages89)
cp._cast = lambda m, t: None
try:
    _j89 = []
    _ok = cp._spike_autodim88(_Modele89(1), [{"nom": "V1"}], _j89)  # statut doc=1 MAIS 15 cotes créées
    assert _ok == 1 and any("statut=1" in l and "0 -> 15" in l for l in _j89), (_ok, _j89)
    _comptages89 = iter([3, 3])
    _j89b = []
    assert cp._spike_autodim88(_Modele89(1), [{"nom": "V1"}], _j89b) == 0  # rien créé, statut≠0 : échec
finally:
    cp._dims_existantes85, cp._cast = _orig
print("comptage spike §89 OK")

print("test_pose89 OK")
