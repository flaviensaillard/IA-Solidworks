# -*- coding: utf-8 -*-
"""§115 : retour terrain test2 post-§114 — l'utilisateur remarque
que les cotes extérieures Ø/longueurs présentes sur la vue non
coupée sont supprimées puis reposées (partiellement) en coupe.
Faits établis au journal-7 : en vue non coupée, seules 3 cotes
sont supprimées (Ø4,4 chanfrein §112, Ø6 nominal §111, Ø13 dérivé
§110 — remplacements voulus) ; les vrais défauts étaient ailleurs :
- chanfrein reposé en double (« 0,8 × 45° » natif gardé +
  « 5,09 × 45° » créé sur mauvaise arête + repli « Ø4,4 × 45° ») :
  le registre §89 ne consomme jamais un chanfrein (valeur-angle
  incomparable) et `_pose_chamfer_natif` acceptait une jambe fausse ;
- tronçons extérieurs Ø10/Ø15 L5 « déjà présents » via les lin 5
  de coupe (valeur ambiguë ext/int) : jamais reposés hors coupe.
Correctifs : chanfrein consommé par classe au registre, jambe du
chanfrein natif vérifiée dans son texte, signature radiale des
linéaires (générateur attaché) pour la doctrine, préférence de
vue du registre §89."""
import sys, os, types, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) registre §89 : chanfrein par classe + préférence de vue ----------
_reg115 = [["chamfer", 2356.194, "Vue en coupe A-A"],
           ["diam", 10.0, "Vue de mise en plan2"]]
_cons115 = cp._consomme_existant89(_reg115, {"kind": "chamfer", "value_mm": 4.4})
assert _cons115 is not None and _cons115[0] == "chamfer", _reg115
assert cp._consomme_existant89(_reg115, {"kind": "chamfer", "value_mm": 4.4}) is None

_COUPES115 = {"Vue en coupe A-A"}
_reg115b = [["lin", 5.0, "Vue en coupe A-A"], ["lin", 5.0, "Vue de mise en plan2"]]
_ext115 = {"kind": "turned_segment", "value_mm": 5.0}
_pris115 = cp._consomme_existant89(_reg115b, _ext115, vues_coupe=_COUPES115)
assert _pris115 is not None and _pris115[2] == "Vue de mise en plan2", _reg115b  # hors coupe d'abord
assert cp._consomme_existant89(_reg115b, _ext115, vues_coupe=_COUPES115) is None  # reste la coupe : non consommée
_int115 = {"kind": "turned_segment", "value_mm": 5.0, "section_only": True}
_pris115b = cp._consomme_existant89(_reg115b, _int115, vues_coupe=_COUPES115)
assert _pris115b is not None and _pris115b[2] == "Vue en coupe A-A", _reg115b
print("registre §89 chanfrein + vue §115 OK")

# ---------- b) signature radiale : axe/centre + doctrine ----------
_PLAN115 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "label": "Tronçon Ø15 L5",
         "points_mm": [[0.0, 7.5, 0.0], [-5.0, -7.5, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "section_only": True, "label": "Tronçon intérieur Ø6 L5",
         "points_mm": [[-15.0, 3.0, 0.0], [-20.0, -3.0, 0.0]]},
    ],
}
_idx115, _centre115 = cp._axe_tourne_et_centre(_PLAN115)
assert _idx115 == 0 and _centre115 == (0.0, 0.0, 0.0), (_idx115, _centre115)
_ex115 = [
    ["lin", 5.0, "Vue en coupe A-A", "X", 7.5],   # 0 générateur Ø15 extérieur -> supprimé (doctrine)
    ["lin", 5.0, "Vue en coupe A-A", "X", 3.0],   # 1 générateur Ø6 ambigu (ext+int r3) -> gardé
]
_cib115 = cp._cibles_suppression92(_PLAN115, _ex115, natif_seul=True,
                                   coupe_noms=_COUPES115, hors_coupe=True)
assert _cib115 == [0], _cib115
_ex115b = [
    ["lin", 5.0, "Vue en coupe A-A", "X", None],  # signature illisible -> garde anti-sous-cotation
    ["lin", 5.0, "Vue en coupe A-A", "X", 3.0],
]
assert cp._cibles_suppression92(_PLAN115, _ex115b, natif_seul=True,
                                coupe_noms=_COUPES115, hors_coupe=True) == []
print("signature radiale doctrine §115 OK")

# ---------- c) chanfrein natif : jambe du texte vérifiée ----------
class _FakeDimCh115:
    def __init__(self, txt):
        self.txt = txt; self.supprime = False
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=2.356194)
    def GetText(self, idx):
        return self.txt if idx == 0 else ""
    def GetAnnotation(self):
        return types.SimpleNamespace(Select2=lambda *a: True)

class _FakeExt115:
    def __init__(self, dim): self.dim = dim
    def AddSpecificDimension(self, *a): return self.dim
    def DeleteSelection2(self, opt): return True

class _FakeModel115:
    def __init__(self, dim):
        self.Extension = _FakeExt115(dim)
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: 2)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass

_VUE115 = {"nom": "Vue en coupe A-A",
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2269, 0.2394, 0.0, 5.0],
           "mtv_directe": True, "dir": (0.0, 0.0, -1.0),
           "outline_mm": (0.0, 0.0, 400.0, 400.0), "vue_xform": [0, 0, 5]}
_FACE115 = {"axis": [1, 0, 0], "origin_mm": [0, 0, 0],
            "reference_radius_mm": 3.0, "half_angle_rad": math.pi / 4,
            "face_box_size_mm": [0.8, 6.0, 6.0]}
_COTE115 = {"value_mm": 4.4, "angle_deg": 45.0}
_orig115 = (cp._selectionne, cp._active_vue)
cp._selectionne = lambda *a, **k: (True, "")
cp._active_vue = lambda *a, **k: True
try:
    _dim_fausse115 = _FakeDimCh115("5.09 × 45°")
    _ok115, _det115 = cp._pose_chamfer_natif(
        _FakeModel115(_dim_fausse115), _VUE115, _FACE115, _COTE115,
        [-20, -7.5, -7.5], [0, 7.5, 7.5])
    assert _ok115 is False, (_ok115, _det115)  # jambe 5,09 != cône 0,8 : refusé
    _dim_bonne115 = _FakeDimCh115("0.8 × 45°")
    _ok115b, _det115b = cp._pose_chamfer_natif(
        _FakeModel115(_dim_bonne115), _VUE115, _FACE115, _COTE115,
        [-20, -7.5, -7.5], [0, 7.5, 7.5])
    assert _ok115b is True, (_ok115b, _det115b)
finally:
    cp._selectionne, cp._active_vue = _orig115
print("jambe chanfrein natif §115 OK")
print("OK")
