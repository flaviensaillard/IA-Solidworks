# -*- coding: utf-8 -*-
"""§121 : run journal-11 (§120 confirmé) enfin lisible — 13 cotes
posées par le planner, analyseur : 1 erreur (trait d'axe, chantier
séparé) + 2 doublons. Restent sur la capture :
- 3 notes orphelines en bas à gauche de la feuille (M4 + longueur
  M6 ×2) alors que le journal dit « non ajoutée / non posée » :
  la suppression de la note refusée échouait encore (sélection
  sans vue active, nom jamais flagué) et SetPosition était
  tenté pendant l'édition de texte d'InsertNote.
- Ø4,4 doublé RD3/RD9 : empreintes d'arêtes IDENTIQUES
  (extraction-19 : génératrices internes station -10..-8) — le
  repli chanfrein et le Ø de gorge se sont accrochés aux mêmes
  arêtes. Les Ø de profil/repli déjà posés rejoignent le
  registre de session §89 : la seconde ne sera pas reposée.
- RD5/RD7 (tronçons 5 mm) : même empreinte — ambiguïté de
  sélection entre segments de même longueur, non traitable par
  valeur seule (journalisé dans le rapport, chantier matching).
"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
_rac121 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------- a) suppression de note : vue réactivée + nom flagué ----------
class _Ext121:
    def __init__(self): self.appels = []
    def DeleteSelection2(self, opt): self.appels.append("delete"); return True
    def SelectByID2(self, *a): self.appels.append(("selectbyid", a)); return True


class _Model121:
    def __init__(self):
        self.Extension = _Ext121()
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: 0)
    def ClearSelection2(self, a): pass


class _Ann121:
    def Select2(self, *a): return False
    def GetNameForSelection(self): return "Objet de détail777"


_actives121 = []
_orig_act121 = cp._active_vue
cp._active_vue = lambda m, nom, force=False: (_actives121.append(nom), True)[1]
try:
    _m121 = _Model121()
    assert cp._supprime_annotation(_m121, _Ann121(), "Vue en coupe A-A") is True
    assert _actives121 == ["Vue en coupe A-A"], _actives121
    assert any(a[0] == "selectbyid" and a[1][1] == "NOTE" for a in _m121.Extension.appels if isinstance(a, tuple))
finally:
    cp._active_vue = _orig_act121
_src121 = open(os.path.join(_rac121, "cotation_pose.py"), encoding="utf-8").read()
_i121 = _src121.find("if centre_vue:")
_seg121 = _src121[_i121:_i121 + 3000]
assert "_clear(model)" in _seg121.split("_cands120")[0], "clear avant placement §121"
print("suppression note §121 OK")

# ---------- b) registre de session : Ø de profil non reposé ----------
_appels121 = []
_orig_pd121 = cp._pose_dimension
cp._pose_dimension = lambda *a, **k: (_appels121.append(1), ("ok", [], 2, "simulé"))[1]
_FACE121 = {"axis": [1, 0, 0], "origin_mm": [-10, 0, 0],
            "source_feature_type": "", "source_feature_name": ""}
_VUE121 = {"nom": "Vue en coupe A-A", "dir": (0.0, 0.0, -1.0),
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.27, 0.18, 0.0, 5.0],
           "mtv_directe": True, "outline_mm": (225.0, 127.0, 313.0, 239.0),
           "vue_xform": [0, 0, 5], "objet": None}
_COTE121 = {"kind": "diameter_profil", "value_mm": 4.4, "label": "Ø4.4",
            "entities": ["cyl_0002"], "section_only": True,
            "points_mm": [[-10.0, -2.2, 0.0], [-10.0, 2.2, 0.0]],
            "points_variantes_mm": [[[-10.0, -2.2, 0.0], [-10.0, 2.2, 0.0]]]}
_PLAN121 = {"dimensions": [dict(_COTE121), dict(_COTE121, label="Ø4.4 bis")]}
_j121 = []
try:
    cp.poser_cotes(object(), [_VUE121], _PLAN121, {"cyl_0002": _FACE121},
                   [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], _j121)
finally:
    cp._pose_dimension = _orig_pd121
print(_j121)
assert len(_appels121) == 1, _appels121  # la seconde Ø4.4 de profil est consommée (§121)
assert any("[déjà présente] Ø4.4 bis" in _l for _l in _j121), _j121
print("registre de session Ø profil §121 OK")
print("OK")
