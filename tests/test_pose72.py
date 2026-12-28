# §72 (lot terrain méthode 1, demandes utilisateur) :
# 1) profilés standards : pas de cotes de section/du profilé, bulle Description ;
# 2) valeurs : 3 décimales max, zéros retirés (10,00->10, 235,6986->235.699) ;
# 3) tôlerie test5 : plis en R (pas Ø), pas de cotes « poche », Ø10 retrouvé ;
# 4) rayons : plus de Ø parasite sur un rayon posé ;
# 5) vitesse : pause vue seulement si changement, abandon anti-grind.
import copy
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_plan as cplan
import cotation_pose as cp

cp._pause = lambda s=0.25: None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if not os.path.isdir(os.path.join(ROOT, "Rapport-Alice-3")):
    # Données terrain retirées du dépôt par l'utilisateur : suite sautée
    # proprement plutôt qu'en erreur (revérifiée dès leur retour).
    print("test_pose72 sauté : données terrain Rapport-Alice-3/ absentes du dépôt")
    raise SystemExit(0)


def charge_src(stem):
    for suf in ("_cotation_src.json", ".json"):
        p = os.path.join(ROOT, "Rapport-Alice-3", stem + suf)
        if os.path.exists(p):
            return json.load(open(p, encoding="utf-8"))
    raise FileNotFoundError(stem)


# ---------- 2) format des valeurs ----------
for v, attendu in ((10.0, "10"), (123.360, "123.36"), (187.698, "187.698"),
                   (235.6986, "235.699"), (8.0, "8"), (19.46, "19.46"),
                   (0.0, "0"), (160.25, "160.25")):
    assert cplan._fmt_cote(v) == attendu, (v, cplan._fmt_cote(v))
    assert cp._fmt_val(v) == attendu, (v, cp._fmt_val(v))
print("format 3 décimales tronquées OK")

# ---------- 1) profilé standard test1 (UPE 140) ----------
plan1 = cplan.build_cotation_plan(charge_src("pièce test 1"))
overs1 = [d for d in plan1["dimensions"] if d["kind"] == "overall"]
assert [d["axis"] for d in overs1] == ["X"], overs1  # longueur seule
assert abs(float(overs1[0]["value_mm"]) - 210.0) < 0.01
diams1 = [d.get("designation") for d in plan1["dimensions"]
          if d["kind"] in ("diameter", "diameter_profil")]
assert "Ø24" not in diams1 and "Ø30" in diams1, diams1  # profilé non coté, usinage conservé
notes1 = [d for d in plan1["dimensions"] if d["kind"] == "profile_note"]
assert len(notes1) == 1 and notes1[0]["profile_designation"] == "UPE 140", notes1
assert "UPE 140" in notes1[0]["profile_note_text"]
print("profilé test1 : section retirée, bulle «", notes1[0]["profile_note_text"], "» OK")

# Bulle posée par cotation_pose (note Description dans une vue)
VUE = {"nom": "Vue test", "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
       "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
       "outline_mm": (0.0, 0.0, 500.0, 500.0), "vue_xform": [0, 0, 1]}


class FakeNoteModel:
    def __init__(self):
        self.notes = []
        self.nb = 0
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: self.nb)

    def ClearSelection2(self, a):
        self.nb = 0

    def InsertNote(self, texte):
        self.notes.append(texte)
        ann = types.SimpleNamespace(SetPosition=lambda *a: None)
        return types.SimpleNamespace(GetAnnotation=lambda: ann)


m_note = FakeNoteModel()
j_note = []
cp.poser_cotes(m_note, [VUE],
               {"frame": {}, "dimensions": [notes1[0]], "source_drawing": None},
               {}, [0.0, 0.0, 0.0], [210.0, 65.0, 140.0], j_note)
assert m_note.notes == ["UPE 140"], m_note.notes
assert any(j.startswith("[posée] Bulle profilé") for j in j_note), j_note
print("bulle profilé posée OK :", j_note)

# ---------- 3) tôlerie test5 ----------
plan5 = cplan.build_cotation_plan(charge_src("pièce test 5"))
kinds5 = [d["kind"] for d in plan5["dimensions"]]
assert not any(k.startswith("pocket_") for k in kinds5), kinds5
assert "slot_width" not in kinds5, "rainure fantôme Ø10 (trou plein apparié)"
diams5 = sorted({round(float(d["value_mm"]), 3) for d in plan5["dimensions"]
                 if d["kind"] in ("diameter", "diameter_profil")})
assert diams5 == [10.0], diams5  # plus de Ø12/Ø6 sur les plis, Ø10 retrouvé
rayons5 = sorted({round(float(d["value_mm"]), 3) for d in plan5["dimensions"]
                  if d["kind"] == "radius"})
assert 3.0 in rayons5 and 1.0 in rayons5, rayons5  # R intérieur des plis + congé R1
print("tôlerie test5 : Ø10 OK, R3 plis OK, zéro poche OK")

# Garde-fou : la vraie rainure test3 reste détectée (19 cotes, slot présent)
plan3 = cplan.build_cotation_plan(charge_src("pièce test 3"))
assert len(plan3["dimensions"]) == 19, len(plan3["dimensions"])
assert any(d["kind"] == "slot_width" for d in plan3["dimensions"])
print("test3 inchangé (19 cotes, rainure OK)")

# ---------- 4) rayon : préfixe Ø forcé en R (relecture) ----------
class FakeDimR:
    def __init__(self, v_m, prefixe):
        self._v = v_m
        self.prefixe = prefixe
        self.settext = []

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, idx):
        return self.prefixe if idx == 1 else ""

    def SetText(self, idx, txt):
        self.settext.append((idx, txt))
        if idx == 1:
            self.prefixe = txt


class FakeExtR:
    def __init__(self, m):
        self.m = m

    def SelectByID2(self, *a):
        self.m.nb += 1
        return True

    def DeleteSelection2(self, opt):
        return True


class FakeRadiusModel:
    def __init__(self, prefixe):
        self.nb = 0
        self.dim = FakeDimR(0.005, prefixe)
        self.Extension = FakeExtR(self)
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: self.nb)

    def ClearSelection2(self, a):
        self.nb = 0

    def ActivateView(self, nom):
        pass

    def AddRadialDimension2(self, x, y, z):
        return self.dim

    def AddDimension2(self, x, y, z):
        return self.dim


m_r = FakeRadiusModel("Ø")
st, _p, _n, det = cp._pose_dimension(m_r, VUE, [(0, 0, 0)], 0,
                                     kind="radius", attendu_mm=5.0)
print("rayon Ø parasite :", st, "|", det, "| préfixe relu :", m_r.dim.prefixe)
assert st == "ok" and m_r.dim.prefixe == "R" and "préfixe R forcé" in det


# ---------- 5) vitesse : cache de vue + abandon anti-grind ----------
class FakeViewModel:
    def __init__(self):
        self.activations = 0

    def ActivateView(self, nom):
        self.activations += 1


cp._VUE_ACTIVE69[0] = None
mv = FakeViewModel()
assert cp._active_vue(mv, "Vue A") is True and mv.activations == 1
assert cp._active_vue(mv, "Vue A") is False and mv.activations == 1  # cache : pas de pause
assert cp._active_vue(mv, "Vue A", force=True) is True and mv.activations == 2
assert cp._active_vue(mv, "Vue B") is True and mv.activations == 3
print("_active_vue : True seulement si la vue change OK")


class FakeFailExt:
    def __init__(self, m):
        self.m = m

    def SelectByID2(self, *a):
        self.m.appels_sel += 1
        return False

    def DeleteSelection2(self, opt):
        return True


class FakeFailModel:
    def __init__(self):
        self.appels_sel = 0
        self.clears = 0
        self.Extension = FakeFailExt(self)
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: 0)

    def ClearSelection2(self, a):
        self.clears += 1

    def ActivateView(self, nom):
        pass


cp._VUE_ACTIVE69[0] = None
mf = FakeFailModel()
variantes = [[(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)]] * 18
st, _p, _n, det = cp._pose_dimension(mf, VUE, variantes[0], 0, kind="overall",
                                     attendu_mm=10.0, variantes=variantes)
print("anti-grind :", st, "| appels sélection :", mf.appels_sel, "|", det[:90])
assert st == "selection" and "abandon après 8 variantes" in det
assert mf.appels_sel <= 36, mf.appels_sel  # 8 variantes max (4 appels/variante), pas 18

# ---------- analyseur : profondeur littérale entière « 8 » acceptée ----------
import analyze_drawing as az


def _msgs_profondeur(dd):
    return [str(f.get("message") or "")
            for f in az.analyze_drawing(dd).get("findings") or []
            if "profondeur" in str(f.get("message") or "").lower()]


_p2 = charge_src("pièce test 2")
assert any("M4" in m for m in _msgs_profondeur(copy.deepcopy(_p2))), "base sans l'alerte M4 ?"
_d_ent = copy.deepcopy(_p2)
_d_ent["dimensions"] = (_d_ent.get("dimensions") or []) + [{
    "dimension_type_code": 5, "system_value": 0.0033,
    "display_text_parts": {"prefix": "M4x0.7 <HOLE-DEPTH> 8", "suffix": None,
                           "callout_above": None, "callout_below": None}}]
assert not [m for m in _msgs_profondeur(_d_ent) if "M4" in m], _msgs_profondeur(_d_ent)
print("analyseur : littéral « <HOLE-DEPTH> 8 » (entier) accepté OK")

# Bulle profilé : une note « UPE 140 » (text_reads forme LISTE du probe
# réel) satisfait PROFILE_NAME_MISSING après re-extraction (§72).
_p1 = charge_src("pièce test 1")
def _regles_prof(dd):
    return [f.get("rule") for f in az.analyze_drawing(dd).get("findings") or []
            if "PROFILE" in str(f.get("rule") or "")]


assert "PROFILE_NAME_MISSING" in _regles_prof(copy.deepcopy(_p1))
_q1 = copy.deepcopy(_p1)
_ve1 = _q1.get("annotation_view_evidence") or []
if not _ve1:
    _ve1 = [{"annotations": []}]
    _q1["annotation_view_evidence"] = _ve1
_ve1[0].setdefault("annotations", []).append({
    "annotation_name": "Note bulle profilé", "annotation_type_code": 6,
    "text_reads": [{"source": "IAnnotation.GetSpecificAnnotation.GetText",
                    "read_status": "returned", "text": "UPE 140"}]})
assert "PROFILE_NAME_MISSING" not in _regles_prof(_q1), _regles_prof(_q1)
print("analyseur : note bulle « UPE 140 » (text_reads liste) satisfait PROFILE_NAME_MISSING OK")

print("OK")
