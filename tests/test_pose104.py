# -*- coding: utf-8 -*-
"""§104 : retour terrain test1 après §103 — restent le 140 de la
coupe (hauteur de section, même valeur que la position X140
légitime), les 75/105 (bords du Ø30 depuis le datum haut, centre
couvert par le 90 natif) et la surcotation 210 = 180+30.
Correctifs : axe local lu sur les cotes natives (type feuille ×
matrice de vue), profilé supprimé PAR AXE, bords centre±rayon des
Ø du planner si centre couvert, encombrement supprimable par
paire de datums opposés (axe lu requis)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) axe local depuis type feuille + matrice ----------
_inv104 = {0: "X", 1: "Z", 2: "Y"}  # modèle -> local (test1)
# lignes : feuille X = modèle Y(1), feuille Y = modèle Z(2), vue = X(0)
_vue104 = {"mtv": [0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 1], "mode_projection": "actuel"}
assert cp._axe_local_cote92(12, _vue104, _inv104) == "Y"   # verticale -> modèle Z -> local Y
assert cp._axe_local_cote92(11, _vue104, _inv104) == "Z"   # horizontale -> modèle Y -> local Z
assert cp._axe_local_cote92(2, _vue104, _inv104) is None   # type aligné : illisible
assert cp._axe_local_cote92(12, {}, _inv104) is None
_vue104t = {"mtv": _vue104["mtv"], "mode_projection": "transpose"}
assert cp._axe_local_cote92(11, _vue104t, _inv104) == "Y"  # colonnes : X feuille = modèle Z
assert cp._axe_local_cote92(12, _vue104t, _inv104) == "X"  # colonne 1 = modèle X
print("axe local §104 OK")

# ---------- b) chaînes : positions + bords Ø30 ----------
_PLAN104 = {
    "frame": {"sizes_local_mm": {"X": 210.0, "Y": 140.0, "Z": 65.0},
              "model_axes_for_local": {"X": 0, "Y": 2, "Z": 1}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 210.0},
        {"kind": "diameter", "axis": "Z", "value_mm": 30.0, "entities": ["cyl_0003"]},
        {"kind": "position", "axis": "X", "value_mm": 30.0, "entities": ["cyl_0003"]},
        {"kind": "position", "axis": "Y", "value_mm": 50.0, "entities": ["cyl_0003"]},
        {"kind": "position", "axis": "X", "value_mm": 140.0, "entities": ["cyl_0004"]},
        {"kind": "position", "axis": "Z", "value_mm": 35.0, "entities": ["cyl_0004"]},
        {"kind": "spacing", "axis": "Z", "value_mm": 20.0},
    ],
    "profile_section_dims": [
        {"kind": "overall", "axis": "Y", "value_mm": 140.0},
        {"kind": "position", "axis": "Y", "value_mm": 21.0},
    ],
}
_ch104, _pr104, _pf104, _ra104 = cp._chaines_plan92(_PLAN104)
assert _ch104["X"]["positions"] == [30.0, 140.0], _ch104
_bords_y = sorted(b for (a, b, c, O) in _pf104["bords"] if a == "Y")
assert _bords_y == [35.0, 65.0, 75.0, 105.0], _bords_y
print("chaînes/bords §104 OK")

# ---------- c) suppression axis-aware sur le scénario terrain ----------
# idx: 0 lin30 X(seg) 1 lin180 X(paire) 2 lin210 X(overall paire)
#      3 lin140 X(seg) 4 lin140 Y(profilé) 5 lin90 Y(centre) 6 lin75 Y(bord)
#      7 lin105 Y(bord) 8 lin21 Y(profilé) 9 lin35 Z(seg)
_ex104 = [["lin", 30.0, "vue1", "X"], ["lin", 180.0, "vue1", "X"],
          ["lin", 210.0, "vue4", "X"], ["lin", 140.0, "vue4", "X"],
          ["lin", 140.0, "coupe", "Y"], ["lin", 90.0, "vue1", "Y"],
          ["lin", 75.0, "coupe", "Y"], ["lin", 105.0, "coupe", "Y"],
          ["lin", 21.0, "coupe", "Y"], ["lin", 35.0, "vue4", "Z"]]
_c = cp._cibles_suppression92(_PLAN104, _ex104)
assert _c == [1, 4, 6, 7, 8], _c  # §107 : 180 (datum opposé) part, 210 gardé
# sans le 90 (centre non couvert) : 75/105 restent ; le reste suit
_ex104b = [_e for _i, _e in enumerate(_ex104) if _i != 5]
_c2 = cp._cibles_suppression92(_PLAN104, _ex104b)
assert _c2 == [1, 4, 7], _c2  # indices décalés : 180, 140coupe, 21
# sans le 180 : rien ne change pour le 210 (gardé dans tous les cas §107)
_ex104c = [_e for _i, _e in enumerate(_ex104) if _i != 1]
_c3 = cp._cibles_suppression92(_PLAN104, _ex104c)
assert _c3 == [3, 5, 6, 7], _c3  # 210 (idx1) gardé ; 140coupe/75/105/21 ciblés
print("suppression §104 OK")

print("test_pose104 OK")
