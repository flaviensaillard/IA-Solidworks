"""§70 — passe de nettoyage des doublons (2e temps de la stratégie
« poser → analyser → nettoyer ») :

- l'analyseur désigne les doublons EXACTS (a_conserver/a_supprimer)
  sans changer ses règles/messages ;
- nettoyage_cotes retrouve l'annotation par son nom dans les vues
  et la supprime (Select2 + DeleteSelection2) ;
- le mode --nettoyage de la pose lit ces désignations (rapport
  sans doublon = retour immédiat, aucun appel COM).
"""
import copy, json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import analyze_drawing as az
import cotation_pose as cp
cp._pause = lambda s=0.25: None

_RAC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.isdir(os.path.join(_RAC, "Rapport-Alice-3")):
    # Données terrain retirées du dépôt par l'utilisateur : suite sautée
    # proprement plutôt qu'en erreur (revérifiée dès leur retour).
    print("test_pose70 sauté : données terrain Rapport-Alice-3/ absentes du dépôt")
    raise SystemExit(0)
_probe3 = json.load(open(os.path.join(_RAC, "Rapport-Alice-3", "pièce test 3.json"), encoding="utf-8"))

# --- 1) Analyseur : doublon exact designe (garder RD1, supprimer RD99) ---
_d2 = copy.deepcopy(_probe3)
_dup = copy.deepcopy(_probe3["dimensions"][0])
_dup["annotation_name"] = "RD99"
_dup["annotation_id"] = "Feuille1/Vue de mise en plan1/RD99"
_d2["dimensions"] = list(_probe3["dimensions"]) + [_dup]
_find = az.analyze_drawing(_d2)["findings"]
_dups = [f for f in _find if f["rule"] in ("DUPLICATE_DIM", "DUPLICATE_DIM_ACROSS_VIEWS")]
assert _dups, _find
assert any(f.get("a_supprimer") == ["RD99"] and f.get("a_conserver") == "RD1" for f in _dups), _dups
print("analyseur : doublon désigné OK ->", _dups[0]["a_conserver"], "conservée /", _dups[0]["a_supprimer"], "à supprimer")

# --- 2) Nettoyage simule : RD99 supprimee, RD42 introuvable signalee ---
class _FakeAnn:
    def __init__(self, nom, modele):
        self._nom = nom; self._m = modele
    def GetName(self): return self._nom
    def Select2(self, a, b):
        self._m.nb = 1
        return True

class _FakeExt:
    def __init__(self, m): self._m = m
    def DeleteSelection2(self, opt):
        self._m.supprimees.append(self._m.nb)
        self._m.nb = 0
        return True

class _FakeModele:
    def __init__(self):
        self.nb = 0
        self.supprimees = []
        self.Extension = _FakeExt(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: self.nb)
    def ClearSelection2(self, a): self.nb = 0

class _FakeVue:
    def __init__(self, anns): self._anns = anns
    def GetAnnotations(self): return list(self._anns)

_m70 = _FakeModele()
_vue70 = _FakeVue([_FakeAnn("RD1", _m70), _FakeAnn("RD99", _m70)])
_cp_vues_orig = cp._vues_plan
cp._vues_plan = lambda model: ([{"objet": _vue70}], [])
try:
    _journal70 = []
    cp.nettoyage_cotes(_m70, ["RD99", "RD42"], _journal70)
finally:
    cp._vues_plan = _cp_vues_orig
assert any(l.startswith("[nettoyée] RD99") for l in _journal70), _journal70
assert any(l.startswith("[nettoyage impossible] RD42") for l in _journal70), _journal70
assert _m70.supprimees == [1], _m70.supprimees
print("nettoyage simulé OK :", _journal70)

# --- 3) Mode --nettoyage sans doublon : retour 0 sans COM ---
with tempfile.TemporaryDirectory() as _tmp:
    _rapport = os.path.join(_tmp, "rapport.json")
    json.dump({"findings": []}, open(_rapport, "w", encoding="utf-8"))
    _rc = cp.main(["x.json", "plan.json", "plan.SLDDRW", "--nettoyage", _rapport])
    assert _rc == 0, _rc
print("mode --nettoyage sans doublon OK (retour immédiat)")

print("OK")
