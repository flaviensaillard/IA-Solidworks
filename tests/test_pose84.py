# -*- coding: utf-8 -*-
"""§84 : budget temps par cote, sélection 2 phases, anti-broyage par
signature, pause inter-points supprimée (terrain : 35 min / 2 plans).

Simulé : _selectionne compte ses SelectByID2 (phase exacte = 2 appels,
phase décalages = 10) ; _pose_dimension avec point 2 jamais
sélectionnable doit abandonner la phase exacte après 3 échecs
identiques puis ne retenter que 3 variantes en décalages — jamais
les 18 variantes. Échéance dépassée = statut "budget" sans appel COM.
"""
import sys, os, time, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._hors_contour = lambda vue, pts: False
cp._clear = lambda m: None

# ---------- a) _selectionne : exacte = 2 appels, décalages = 10 ----------
class _Ext84:
    def __init__(self):
        self.n = 0
    def SelectByID2(self, *a):
        self.n += 1
        return False

_m = types.SimpleNamespace(Extension=_Ext84())
cp._selectionne(_m, 0.1, 0.1, False, avec_decalages=False)
assert _m.Extension.n == 2, _m.Extension.n  # EDGE+VERTEX au point exact seul
_ext2 = _Ext84()
cp._selectionne(types.SimpleNamespace(Extension=_ext2), 0.1, 0.1, False)
assert _ext2.n == 10, _ext2.n  # défaut historique : 2 kinds × 5 décalages
print("sélection §84 : phase exacte 2 appels, décalages 10 appels OK")

# ---------- b) broyage : point 2 jamais sélectionnable ----------
_appels = []
def _sel_grind(model, x, y, append=False, vertex_dabord=False, avec_decalages=True):
    _appels.append((append, avec_decalages))
    return (True, "") if not append else (False, "EDGE: False")
_orig_sel = cp._selectionne
cp._selectionne = _sel_grind
cp._nb_selectionnes = lambda m: 1
try:
    _vars = [[(float(i), 0.0, 0.0), (100.0, 0.0, 0.0)] for i in range(10)]
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0, variantes=_vars)
finally:
    cp._selectionne = _orig_sel
_exactes = [a for a in _appels if not a[0] and not a[1]]
_decal = [a for a in _appels if not a[0] and a[1]]
assert len(_exactes) == 3, _appels  # 3 échecs identiques -> phase exacte abandonnée
assert len(_decal) == 3, _appels    # repli décalages sur les 3 premières variantes seulement
assert _st == "selection" and "phase exacte abandonnée" in _det, (_st, _det)
print(f"broyage §84 : 3 variantes exactes + 3 décalages (au lieu de 10, puis 18) OK — « {_det[:80]} »")

# ---------- c) échéance déjà dépassée : "budget", zéro COM ----------
_appels.clear()
cp._selectionne = _sel_grind
try:
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0,
        deadline=time.monotonic() - 1.0)
finally:
    cp._selectionne = _orig_sel
assert _st == "budget" and _appels == [], (_st, _appels)
print("budget §84 : échéance dépassée -> retour immédiat, aucun appel COM OK")

# ---------- d) échéance atteinte en cours de boucle ----------
def _sel_lent(model, x, y, append=False, vertex_dabord=False, avec_decalages=True):
    time.sleep(0.04)
    return (True, "") if not append else (False, "EDGE: False")
cp._selectionne = _sel_lent
try:
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0, variantes=_vars,
        deadline=time.monotonic() + 0.05)
finally:
    cp._selectionne = _orig_sel
assert _st == "budget", (_st, _det)
print("budget §84 : dépassement en cours de variantes -> arrêt propre OK")

# ---------- e) chemin de succès intact ----------
class _FD84:
    def GetText(self, i):
        return ""
cp._cree_dimension = lambda m, k, pts, cx, cy, methode_forcee=None: (True, "", 100.0, _FD84())
cp._place_texte = lambda vue, pts, rang: (0.15, 0.05)
cp._selectionne = lambda m, x, y, append=False, vertex_dabord=False, avec_decalages=True: (True, "")
cp._nb_selectionnes = lambda m: 2
try:
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), {"nom": "V"}, [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)], 0,
        kind="overall", attendu_mm=100.0)
finally:
    cp._selectionne = _orig_sel
assert _st == "ok", (_st, _det)
print("succès §84 : pose nominale inchangée OK")

print("test_pose84 OK")
