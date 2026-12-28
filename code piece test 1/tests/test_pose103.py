# -*- coding: utf-8 -*-
"""§103 : retour terrain « aucun changement » après §102 sur test1
(UPE 140). Les cotes 17/21/119/70/12 ne sont PAS des origines de
faces planes : 17 et 21/119 = centre des congés R12 du profilé,
12 = écart tangente/plan (61-49), 70 = milieu de la hauteur.
Le helper collecte donc centres+tangentes des cylindres du profilé,
le milieu de boîte, positions ET écarts. + Diametric lève
l'ambiguïté Ø/R (même code type) pour que les R12 soient classés
« radius » et supprimables, + journal de diagnostic."""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_plan as cplan
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) géométrie test1 : toutes les valeurs de la liste ----------
# modèle : X longueur [-105,105], Y largeur [0,65], Z hauteur [-70,70]
# local : X->X (profilé), Y->Z, Z->Y
_lo = {0: "X", 1: "Z", 2: "Y"}
_planes103 = [
    {"normal": [0, 0, 1], "origin_mm": [0, 30, 70], "is_from_profile_feature": True},
    {"normal": [0, 0, -1], "origin_mm": [0, 30, -70], "is_from_profile_feature": True},
    {"normal": [0, 0, 1], "origin_mm": [0, 30, 61], "is_from_profile_feature": True},
    {"normal": [0, 0, -1], "origin_mm": [0, 30, -61], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 0, 0], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 65, 0], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 5, 0], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 33, 0], "is_from_profile_feature": False},
]
_cyl103 = [
    {"axis": [1, 0, 0], "radius_mm": 12.0, "origin_mm": [105, 17, 49],
     "is_from_profile_feature": True},
    {"axis": [-1, 0, 0], "radius_mm": 12.0, "origin_mm": [105, 17, -49],
     "is_from_profile_feature": True},
]
_vals = cplan._valeurs_section102(_planes103, _cyl103, _lo,
                                  [-105, 0, -70], [105, 65, 70], "X")
_lin = {round(v["value_mm"], 3) for v in _vals if v["kind"] in ("position", "spacing")}
for _v in (17.0, 21.0, 119.0, 70.0, 12.0, 140.0, 9.0, 131.0, 5.0, 60.0, 65.0):
    assert _v in _lin, (_v, sorted(_lin))
assert any(v["kind"] == "radius" and v["value_mm"] == 12.0 for v in _vals), _vals
assert all(not (v["axis"] == "Z" and v["value_mm"] == 33.0)
           for v in _vals), _vals  # face non profilé (y=33) exclue de son axe
print("helper §103 (valeurs test1) OK")

# ---------- b) suppression : la liste terrain part, 210 et les 140 restent ----------
_PLAN103 = {"dimensions": [
    {"kind": "overall", "axis": "X", "value_mm": 210.0},
    {"kind": "position", "axis": "X", "value_mm": 140.0},  # segment gardé (collision §101)
], "profile_section_dims": _vals}
_ex103 = [["lin", 17.0, "coupe"], ["lin", 119.0, "coupe"], ["lin", 21.0, "coupe"],
          ["lin", 140.0, "coupe"], ["radius", 12.0, "coupe"], ["lin", 70.0, "vue"],
          ["lin", 12.0, "vue"], ["lin", 210.0, "dessous"], ["lin", 140.0, "dessous"]]
_c = cp._cibles_suppression92(_PLAN103, _ex103)
assert _c == [0, 1, 2, 4, 5, 6], _c  # 140 coupe gardé (ambigu §101), 210 et 140 dessous gardés
print("suppression §103 OK")

# ---------- c) Diametric : Ø et R même code type ----------
class _Disp103:
    def __init__(self, t2, val_m, dia="absent"):
        self.Type2 = t2
        self._v = val_m
        if dia != "absent":
            self.Diametric = dia

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)


assert cp._type_valeur_dim85(_Disp103(5, 0.012, dia=False)) == ("radius", 12.0)
assert cp._type_valeur_dim85(_Disp103(5, 0.03, dia=True)) == ("diam", 30.0)
assert cp._type_valeur_dim85(_Disp103(5, 0.012, dia=0)) == ("radius", 12.0)
assert cp._type_valeur_dim85(_Disp103(6, 0.01)) == ("diam", 10.0)  # repli code inchangé
assert cp._type_valeur_dim85(_Disp103(4, 0.008, dia=True)) == ("diam", 8.0)
assert cp._type_valeur_dim85(_Disp103(12, 0.05)) == ("lin", 50.0)
print("Diametric §103 OK")

print("test_pose103 OK")
