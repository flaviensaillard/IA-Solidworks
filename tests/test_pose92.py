# -*- coding: utf-8 -*-
"""§92 : pipeline natif par défaut + suppression des redondances/
surcotations toutes vues (chaînes du planner), jamais une cote qui
porte la couverture. Logique pure _cibles_suppression92 + wrapper COM
simulé + défaut env du spike."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

def _lin(*vals):
    return [["lin", float(v), "V1"] for v in vals]

def _plan(dimensions):
    return {"dimensions": dimensions}

# Chaîne X : segments 30 + 39 + 31 = overall 100 ; Z : 20 + 30 = overall 50.
_PLAN_X = _plan([
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 39.0},
    {"kind": "spacing", "axis": "X", "value_mm": 31.0},
    {"kind": "overall", "axis": "X", "value_mm": 100.0},
])

# 1) segments complets + overall présent -> overall supprimé (et lui seul)
_c = cp._cibles_suppression92(_PLAN_X, _lin(30, 39, 31, 100))
assert _c == [3], _c

# 2) cumulées baseline sans segments : 39/31 manquants -> RIEN supprimé
#    (69 = 30+39 mais 39 absent ; 100 = overall d'un axe incomplet)
assert cp._cibles_suppression92(_PLAN_X, _lin(30, 69, 100)) == []

# 3) cumulée 69 supprimée quand 30 et 39 sont présents (plan sans shoulder)
_c = cp._cibles_suppression92(_PLAN_X, _lin(30, 39, 31, 69))
assert _c == [3], _c

# 3b) cumulée + overall, chaîne complète -> les deux supprimés
_c = cp._cibles_suppression92(_PLAN_X, _lin(30, 39, 31, 69, 100))
assert sorted(_c) == [3, 4], _c

# 4) doublon inter-vues d'un segment : une seule copie supprimée
_ex = [["lin", 30.0, "V1"], ["lin", 30.0, "V2"], ["lin", 39.0, "V1"], ["lin", 31.0, "V1"]]
_c = cp._cibles_suppression92(_PLAN_X, _ex)
assert _c == [1], _c  # la seconde copie (V2) est l'excédentaire

# 5) overall PROTEGEur : segments incomplets -> overall conservé même
#    s'il est la seule cote de l'axe en plus d'un segment
assert cp._cibles_suppression92(_PLAN_X, _lin(30, 100)) == []

# 6) valeur inconnue (ni segment, ni somme, ni overall) -> conservée
assert cp._cibles_suppression92(_PLAN_X, _lin(30, 39, 31, 17)) == []

# 7) tolérances : segment ±0,05 (30.04 se rattache, 30.06 non)
_c = cp._cibles_suppression92(_PLAN_X, [["lin", 30.04, "V1"], ["lin", 39.0, "V1"], ["lin", 31.0, "V1"], ["lin", 100.0, "V1"]])
assert _c == [3], _c
_c = cp._cibles_suppression92(_PLAN_X, [["lin", 30.06, "V1"], ["lin", 39.0, "V1"], ["lin", 31.0, "V1"], ["lin", 100.0, "V1"]])
assert _c == [], _c  # 30 non rattaché (30.06 ≈ segment ? non : > 0,05) -> chaîne incomplète

# 8) non-linéaires jamais touchés (un Ø100 reste même si overall X couvert)
_ex = _lin(30, 39, 31) + [["diam", 100.0, "V1"]]
assert cp._cibles_suppression92(_PLAN_X, _ex) == []

# 9) axe avec overall SANS segment : jamais supprimé (couverture vacante interdite)
_PLAN_Z = _plan([{"kind": "overall", "axis": "Z", "value_mm": 50.0}])
assert cp._cibles_suppression92(_PLAN_Z, _lin(50)) == []

# 10) valeur protégée (shoulder_pos autonome) : jamais supprimée, même
#     si elle égale une somme de tronçons couverts
_PLAN_SH = _plan([
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 39.0},
    {"kind": "spacing", "axis": "X", "value_mm": 31.0},
    {"kind": "overall", "axis": "X", "value_mm": 100.0},
    {"kind": "shoulder_pos", "axis": "X", "value_mm": 69.0},
])
_c = cp._cibles_suppression92(_PLAN_SH, _lin(30, 39, 31, 69, 100))
assert _c == [4], _c  # seul l'overall part ; le shoulder 69 est protégé

# 11) chaîne tournée : tronçons 50+40+7+53, cumulée 150 (le planner a
#     retiré son overall : la cumulée native est le redondant)
_PLAN_T = _plan([
    {"kind": "turned_segment", "axis": "X", "value_mm": 50.0},
    {"kind": "turned_segment", "axis": "X", "value_mm": 40.0},
    {"kind": "turned_segment", "axis": "X", "value_mm": 7.0},
    {"kind": "turned_segment", "axis": "X", "value_mm": 53.0},
])
_c = cp._cibles_suppression92(_PLAN_T, _lin(50, 40, 7, 53, 150))
assert _c == [4], _c
# tronçon manquant -> la cumulée porte la couverture, conservée
assert cp._cibles_suppression92(_PLAN_T, _lin(50, 40, 7, 150)) == []

# 12) plan sans CHAÎNE (aucun segment) -> aucune suppression
assert cp._cibles_suppression92(_plan([{"kind": "diameter", "axis": "Z", "value_mm": 8.8}]), _lin(10, 20)) == []
assert cp._cibles_suppression92(_PLAN_X, []) == []
print("cibles_suppression92 OK")

# ---------- wrapper COM simulé ----------
class _Disp92:
    def __init__(self, tag):
        self.tag = tag

_objs92 = [["lin", 30.0, "V1", _Disp92("a")], ["lin", 39.0, "V1", _Disp92("b")],
           ["lin", 31.0, "V1", _Disp92("c")], ["lin", 100.0, "V1", _Disp92("d")]]
_supprimees92 = []
_orig92 = (cp._dims_objets92, cp._supprime_dimension)
cp._dims_objets92 = lambda vues, plan=None: list(_objs92)
cp._supprime_dimension = lambda m, d: (_supprimees92.append(d.tag), True)[1]
try:
    _j92 = []
    _n92 = cp._supprime_redondantes92(object(), [], _PLAN_X, _j92, "avant pose")
    assert _n92 == 1 and _supprimees92 == ["d"], (_n92, _supprimees92)
    assert any("[suppression §92/avant pose]" in l and "100" in l for l in _j92), _j92
    assert any("1 cote(s) redondante(s) supprimée(s)" in l for l in _j92), _j92
    # suppression refusée par COM : journalisée, pas d'exception, compteur à 0
    _supprimees92.clear()
    cp._supprime_dimension = lambda m, d: False
    _j92b = []
    _n92b = cp._supprime_redondantes92(object(), [], _PLAN_X, _j92b, "après pose")
    assert _n92b == 0 and any("impossible" in l for l in _j92b), (_n92b, _j92b)
finally:
    cp._dims_objets92, cp._supprime_dimension = _orig92
print("wrapper suppression §92 OK")

# ---------- défaut env du spike (§117 BASE SAINE : reversal §92) ----------
# Décision utilisateur terrain test2 post-§116 : même en repartant
# propre, les cotes AutoDimension insérées sont « n'importe quoi » —
# la base saine est la pose planner déterministe seule ; le natif
# n'est plus qu'un opt-in explicite == "1".
_ancien = os.environ.pop("ALICE_SPIKE_AUTODIM", None)
try:
    assert cp._spike_defaut92() is False          # non défini -> INACTIF (§117)
    os.environ["ALICE_SPIKE_AUTODIM"] = "1"
    assert cp._spike_defaut92() is True           # opt-in explicite seul
    os.environ["ALICE_SPIKE_AUTODIM"] = "0"
    assert cp._spike_defaut92() is False
    os.environ["ALICE_SPIKE_AUTODIM"] = "oui"
    assert cp._spike_defaut92() is False          # tout sauf "1" exact -> inactif
finally:
    if _ancien is None:
        os.environ.pop("ALICE_SPIKE_AUTODIM", None)
    else:
        os.environ["ALICE_SPIKE_AUTODIM"] = _ancien
print("défaut spike §117 (base saine, opt-in seul) OK")

# ---------- §100 : cotes de section de profilé ----------
_PLAN_P100 = {"dimensions": [
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 39.0},
    {"kind": "spacing", "axis": "X", "value_mm": 31.0},
    {"kind": "overall", "axis": "X", "value_mm": 100.0},
    {"kind": "radius", "axis": "Z", "value_mm": 5.0},
], "profile_section_dims": [
    {"kind": "overall", "axis": "Y", "value_mm": 140.0},
    {"kind": "overall", "axis": "Z", "value_mm": 60.0},
    {"kind": "radius", "axis": "Z", "value_mm": 12.0},
]}
_ex100 = _lin(30, 39, 31, 140, 60) + [["radius", 12.0, "V1"], ["radius", 5.0, "V1"]]
_c = cp._cibles_suppression92(_PLAN_P100, _ex100)
assert _c == [3, 4, 5], _c  # section 140/60 + rayon profilé 12 ; rayon planner (5) gardé
# collision : valeur de section = valeur d'un segment/encombrement -> gardée
_PLAN_COL100 = {"dimensions": [
    {"kind": "position", "axis": "X", "value_mm": 140.0},
    {"kind": "overall", "axis": "X", "value_mm": 140.0},
], "profile_section_dims": [{"kind": "overall", "axis": "Y", "value_mm": 140.0}]}
assert cp._cibles_suppression92(_PLAN_COL100, _lin(140)) == []
# collision rayon : même rayon au planner et en section -> gardé
_PLAN_R100 = {"dimensions": [
    {"kind": "radius", "axis": "Z", "value_mm": 12.0},
], "profile_section_dims": [{"kind": "radius", "axis": "Z", "value_mm": 12.0}]}
assert cp._cibles_suppression92(_PLAN_R100, [["radius", 12.0, "V1"]]) == []
print("profilé §100 OK")

# ---------- §101 : régressions terrain test1 (210 et 140 supprimés à tort) ----------
# Encombrement gardé si les segments ne somment PAS à l'encombrement
# (positions cumulées du planner ≠ tronçons consécutifs).
_PLAN_210 = _plan([
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "position", "axis": "X", "value_mm": 140.0},
    {"kind": "overall", "axis": "X", "value_mm": 210.0},
])
assert cp._cibles_suppression92(_PLAN_210, _lin(30, 140, 210)) == []
# Vrai tronçons consécutifs qui somment : encombrement toujours supprimé.
_PLAN_SEG101 = _plan([
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 110.0},
    {"kind": "overall", "axis": "X", "value_mm": 140.0},
])
assert cp._cibles_suppression92(_PLAN_SEG101, _lin(30, 110, 140)) == [2]
# Collision segment/profilé : la copie excédentaire est GARDÉE (ambiguë).
_PLAN_COL101 = _plan([
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "position", "axis": "X", "value_mm": 140.0},
    {"kind": "overall", "axis": "X", "value_mm": 170.0},
])
_PLAN_COL101["profile_section_dims"] = [{"kind": "overall", "axis": "Y", "value_mm": 140.0}]
assert cp._cibles_suppression92(_PLAN_COL101, _lin(30, 140, 140)) == [], \
    cp._cibles_suppression92(_PLAN_COL101, _lin(30, 140, 140))
print("régressions §101 OK")

print("test_pose92 OK")
