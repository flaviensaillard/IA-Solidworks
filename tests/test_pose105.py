# -*- coding: utf-8 -*-
"""§105 : retour terrain test1 après §104 —
(a) Type2 muet sur SW2026 (« axes locaux lus : 0/25 ») : l'axe d'une
cote native se déduit des points de ses entités attachées
(annotation GetAttachedEntities3, extrémités d'arêtes/sommets).
(b) Rainure : les 2×R4 natifs sont remplacés par la largeur 8 du
planner (demande utilisateur) — suppression des rayons de bout en
§92 (tous modes) + mini-plan rainure borné reposé en natif-seul,
longueur entre centres (20) incluse (le natif ne la créait pas)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) axe depuis les points des entités ----------
_inv105 = {0: "X", 1: "Z", 2: "Y"}  # modèle -> local (test1)
# 140 de coupe : datum haut (z=70) -> sommet bas (z=-70) : axe modèle Z -> local Y
assert cp._axe_depuis_points92([[0, 65, 70], [0, 0, -70]], 140.0, _inv105) == "Y"
# 210 de dessous : bord x=-105 -> bord x=105 : axe modèle X -> local X
assert cp._axe_depuis_points92([[-105, 0, -70], [105, 65, -70]], 210.0, _inv105) == "X"
# 30 bord->trou : représentants alignés sur X (le réel dépend des extrémités lues)
assert cp._axe_depuis_points92([[-105, 11, -55], [-75, 11, -55]], 30.0, _inv105) == "X"
# valeurs incohérentes / points insuffisants -> None (repli valeur seule)
assert cp._axe_depuis_points92([[0, 0, 0], [3, 4, 0]], 140.0, _inv105) is None
assert cp._axe_depuis_points92([[0, 0, 0]], 10.0, _inv105) is None
assert cp._axe_depuis_points92([], 10.0, _inv105) is None
print("axe depuis points §105 OK")

# ---------- b) lecture des points d'entités (fakes COM) ----------
class _Sommet105:
    def __init__(self, pt_m):
        self._pt = pt_m

    def GetPoint(self):
        return self._pt


class _Arete105:
    def __init__(self, a_m, b_m):
        self._a, self._b = _Sommet105(a_m), _Sommet105(b_m)

    def GetStartVertex(self):
        return self._a

    def GetEndVertex(self):
        return self._b


_pt = cp._point_entite92(_Sommet105((0.001, 0.002, 0.003)))
assert _pt is not None and all(abs(_pt[k] - v) < 1e-6 for k, v in enumerate([1.0, 2.0, 3.0])), _pt
_pt = cp._point_entite92(_Arete105((-0.105, 0.0, 0.07), (0.105, 0.0, 0.07)))
assert _pt is not None and abs(_pt[0]) < 1e-6 and abs(_pt[2] - 70.0) < 1e-6, _pt
assert cp._point_entite92(object()) is None
print("points d'entités §105 OK")

# ---------- c) rayons de bout de rainure supprimés (largeur planner) ----------
_PLAN105 = {"dimensions": [
    {"kind": "overall", "axis": "X", "value_mm": 210.0},
    {"kind": "slot_width", "axis": "X", "value_mm": 8.0, "entities": ["cyl_0004", "cyl_0005"]},
], "profile_section_dims": [{"kind": "radius", "axis": "X", "value_mm": 12.0}]}
_ex105 = [["radius", 4.0, "vue4"], ["radius", 4.0, "vue4"],
          ["radius", 12.0, "coupe"], ["radius", 6.0, "vue4"]]
_c = cp._cibles_suppression92(_PLAN105, _ex105)
assert _c == [0, 1, 2], _c  # R4 x2 (rainure) + R12 (profilé) ; R6 gardé
# garde : un rayon R4 que le planner pose lui-même reste
_PLAN105b = {"dimensions": [{"kind": "radius", "axis": "X", "value_mm": 4.0}],
             "profile_section_dims": []}
assert cp._cibles_suppression92(_PLAN105b, [["radius", 4.0, "v"]]) == []
print("rayons rainure §105 OK")

# ---------- d) mini-plan rainure + branchement natif-seul ----------
_PLAN105c = {"frame": {"sizes_local_mm": {"X": 210.0}},
             "dimensions": [
                 {"kind": "overall", "axis": "X", "value_mm": 210.0},
                 {"kind": "slot_width", "axis": "X", "value_mm": 8.0,
                  "entities": ["cyl_0004", "cyl_0005"]},
                 {"kind": "spacing", "axis": "Z", "value_mm": 20.0, "entities": ["cyl_0005"]},
                 {"kind": "spacing", "axis": "X", "value_mm": 99.0, "entities": ["cyl_9999"]},
                 {"kind": "position", "axis": "X", "value_mm": 140.0, "entities": ["cyl_0004"]},
             ]}
_mini105 = cp._plan_rainure99(_PLAN105c)
assert [d["kind"] for d in _mini105["dimensions"]] == ["slot_width", "spacing"], _mini105
assert _mini105["dimensions"][1]["value_mm"] == 20.0
assert cp._plan_rainure99({"dimensions": [{"kind": "overall", "axis": "X", "value_mm": 1.0}]}) is None
# §107 : amorçage centres depuis la position Z35 (cyl_0004), non posée
_faces105 = {"cyl_0004": {"origin_mm": [35, 35, -31.88], "axis": [0, 0, 1]},
             "cyl_0005": {"origin_mm": [35, 55, -31.88], "axis": [0, 0, 1]}}
_PLAN105d = {"dimensions": [
    {"kind": "position", "axis": "Z", "value_mm": 35.0, "entities": ["cyl_0004"]},
    {"kind": "slot_width", "axis": "X", "value_mm": 8.0, "entities": ["cyl_0004", "cyl_0005"]},
    {"kind": "spacing", "axis": "Z", "value_mm": 20.0, "entities": ["cyl_0005"]},
]}
_seed105 = cp._centres_rainure99(_PLAN105d, _faces105)
assert _seed105["Z"][0] == (35.0, 35.0, -31.88) and _seed105["Z"][1] is _faces105["cyl_0004"], _seed105

_posecall105 = []
_orig105 = (cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes)
cp._spike_autodim88 = lambda m, v, j: j.append("spike")
cp._supprime_redondantes92 = lambda m, v, p, j, phase: (j.append("suppr"), 3)[1]
cp.poser_cotes = lambda *a, **k: _posecall105.append((a, k))
try:
    _j105 = []
    _n105 = cp._natif_seul99(object(), [], _PLAN105c, _j105, faces={}, bbox_min=[0, 0, 0],
                             bbox_max=[1, 1, 1], sauvegarde=lambda: True)
    assert _n105 == 3 and _j105 == ["spike", "suppr",
                                    "[rainure §105] remplacement des rayons de bout de rainure par la largeur du planner (et sa longueur entre centres)",
                                    "[encombrements §113] dimensions maximales extérieures non cotées ajoutées entre parenthèses (référence)"], _j105  # §113 : + parenthèses (vues fictives vides -> rien n'est coté)
    assert len(_posecall105) == 2  # §113 : rainure puis encombrements parenthèses
    _a105, _k105 = _posecall105[0]
    assert _k105.get("spike_autodim") is False and _k105.get("importer_model_items") is False  # §106
    assert _k105.get("centres_init") == {}  # §107 : faces vides au test wrapper -> seed vide
    assert [d["kind"] for d in _a105[2]["dimensions"]] == ["slot_width", "spacing"]
finally:
    cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes = _orig105
print("mini-plan rainure §105 OK")

print("test_pose105 OK")
