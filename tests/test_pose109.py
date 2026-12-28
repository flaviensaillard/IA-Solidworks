# -*- coding: utf-8 -*-
"""§109 : retour terrain test2 Cotation 1 (« la cotation ne va pas
du tout »). L'extraction pièce test 2-9 montre la cause :
- les Ø natifs portent le préfixe « <MOD-DIAM> » mais Diametric=False
  et Type2/GetType=2 → lus « lin » ; le Ø10 de face a été supprimé
  comme somme de tronçons (5+5) ;
- le Ø15 existe en face ET en coupe (doublon inter-vues non vu,
  0 cote lue en « diam » au journal) ;
- la coupe AutoDimension crée des cotes RADIALES linéaires depuis la
  silhouette (2,5 / 4,5 / 5,3 / 9,7 / 10,5 / 12,5 / 14) alors que la
  pièce tournée se cote en Ø — jamais supprimées au run fautif
  (1 seule suppression sur 26 natives).

Correctifs verrouillés ici :
- lecture Ø : préfixe textuel relu (partie 1) prioritaire, Diametric
  en signal suffisant mais pas nécessaire ;
- doublon de Ø entre vues supprimé (copies autorisées = Ø planner) ;
- radiale linéaire de tournage supprimée quand sa valeur vaut
  (O±D)/2 ou D/2 (O = encombrement radial, D = Ø planner/natif) ET
  que son axe local radial est lu — axe inconnu ou axial : gardée.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) lecture Ø depuis le texte relu ----------
class _Disp109:
    def __init__(self, t2, val_m, dia="absent", pfx=None):
        self.Type2 = t2
        self._v = val_m
        self._pfx = pfx
        if dia != "absent":
            self.Diametric = dia

    def GetDimension2(self, i):
        import types
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, i):
        return self._pfx if i == 1 else ""


# Terrain test2 : Type2=2 (« lin »), Diametric=False, préfixe <MOD-DIAM>
assert cp._type_valeur_dim85(_Disp109(2, 0.010, dia=False, pfx="<MOD-DIAM>")) == ("diam", 10.0)
assert cp._type_valeur_dim85(_Disp109(2, 0.015, dia=False, pfx="<MOD-DIAM>")) == ("diam", 15.0)
assert cp._type_valeur_dim85(_Disp109(2, 0.0044, dia=False, pfx="Ø")) == ("diam", 4.4)
# Diametric seul reste suffisant (terrain test1)
assert cp._type_valeur_dim85(_Disp109(2, 0.030, dia=True)) == ("diam", 30.0)
# Rayon : préfixe « 2 X R » sans Ø -> radius, jamais diam
assert cp._type_valeur_dim85(_Disp109(5, 0.001, dia=False, pfx="2 X R")) == ("radius", 1.0)
# Linéaire sans marqueur -> lin (inchangé)
assert cp._type_valeur_dim85(_Disp109(2, 0.005, dia=False, pfx="")) == ("lin", 5.0)
assert cp._type_valeur_dim85(_Disp109(12, 0.05)) == ("lin", 50.0)  # pas de GetText utile
print("lecture Ø par texte §109 OK")

# ---------- b) suppression tournage façon test2 ----------
_PLAN109 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 4.4},
        {"kind": "radius", "axis": "X", "value_mm": 1.0},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-20.0, 5.0, 0.0], [-15.0, 5.0, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-15.0, 7.5, 0.0], [-10.0, 7.5, 0.0]]},
    ],
}
# Chaînes : frontières axiales des tronçons -> positions 5 et 10 (règle 5')
_ch109, _pr109, _pf109, _ra109 = cp._chaines_plan92(_PLAN109)
assert sorted(_ch109["X"]["positions"]) == [5.0, 10.0], _ch109
assert _ch109["X"]["overall"] == 20.0 and _ch109["X"]["segments"] == [5.0, 5.0]

_ex109 = [
    ["diam", 4.4, "face"],          # 0 Ø4.4 face : gardé
    ["diam", 6.0, "face"],          # 1 Ø6 face : gardé
    ["diam", 10.0, "face"],         # 2 Ø10 face : gardé (supprimé au run fautif)
    ["diam", 13.0, "face"],         # 3 Ø13 face : dérivé Ø15-2xR1 (§110) -> supprimé
    ["diam", 15.0, "face"],         # 4 Ø15 face : gardé (1re copie planner)
    ["lin", 2.5, "coupe", "Y"],     # 5 radiale (15-10)/2 : supprimée
    ["lin", 4.5, "coupe", "Y"],     # 6 radiale (15-6)/2 : supprimée
    ["lin", 5.3, "coupe", "Y"],     # 7 radiale (15-4.4)/2 : supprimée
    ["lin", 9.7, "coupe", "Y"],     # 8 radiale (15+4.4)/2 : supprimée
    ["lin", 10.5, "coupe", "Y"],    # 9 radiale (15+6)/2 : supprimée
    ["lin", 12.5, "coupe", "Y"],    # 10 radiale (15+10)/2 : supprimée
    ["lin", 14.0, "coupe", "Y"],    # 11 radiale (15+13)/2 : supprimée
    ["lin", 1.0, "coupe", "Y"],     # 12 radiale (15-13)/2 (congé) : supprimée
    ["lin", 1.0, "coupe", None],    # 13 axe inconnu, hors garde axiale (§110) : supprimé
    ["lin", 5.0, "coupe", "X"],     # 14 axiale tronçon : gardée
    ["lin", 5.0, "coupe", "X"],     # 15 axiale tronçon : gardée
    ["lin", 15.0, "coupe", "X"],    # 16 axiale (overall absent) : gardée
    ["radius", 1.0, "coupe"],       # 17 R1 planner : gardé
    ["diam", 3.3, "coupe"],         # 18 Ø3.3 coupe : gardé
    ["diam", 15.0, "coupe"],        # 19 Ø15 coupe : DOUBLON supprimé
]
_c109 = cp._cibles_suppression92(_PLAN109, _ex109)
assert _c109 == [3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 19], _c109

# Axe illisible (§110) : radiale hors garde axiale -> supprimée ;
# valeur axiale gardée (15 = diff de stations) -> jamais touchée
_ex109b = [["lin", 12.5, "coupe", None], ["diam", 15.0, "face"]]
assert cp._cibles_suppression92(_PLAN109, _ex109b) == [0]
assert cp._cibles_suppression92(_PLAN109, [["lin", 15.0, "coupe", None]]) == []

# Doublon Ø : si le planner en attend 2 (2 dimensions Ø15 distinctes),
# les 2 copies restent.
_PLAN109d = dict(_PLAN109)
_PLAN109d["dimensions"] = list(_PLAN109["dimensions"]) + [
    {"kind": "diameter_profil", "axis": "X", "value_mm": 15.0}]
assert cp._cibles_suppression92(
    _PLAN109d, [["diam", 15.0, "face"], ["diam", 15.0, "coupe"]]) == []

# Hors tournage : pas de règle radiale (valeurs gardées sauf règles §92)
_PLAN109e = {"dimensions": [
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 39.0},
    {"kind": "spacing", "axis": "X", "value_mm": 31.0},
    {"kind": "overall", "axis": "X", "value_mm": 100.0},
]}
assert cp._cibles_suppression92(
    _PLAN109e, [["lin", 12.5, "V", "Y"], ["lin", 30.0, "V", "X"],
                ["lin", 39.0, "V", "X"], ["lin", 31.0, "V", "X"]]) == []
print("suppression tournage §109 OK")

print("test_pose109 OK")
