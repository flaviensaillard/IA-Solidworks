# -*- coding: utf-8 -*-
"""§79 (retour terrain lot Cotation-2 régénéré, demandes utilisateur) :
- type de pièce détecté dans le plan (tôlerie/profilé/tournage/
  prismatique) + règles branchées : positions des trous Ø24 du
  profilé retirées (test1 « le profilé est toujours coté »),
  encombrements radiaux cotés « Ø15 » en tournage (test2) ;
- double Ø (« ØØ4,4 » PNG test2) : texte_all « Ø<valeur> » pur retiré ;
- nettoyage « traversant » sur TOUTES les parties (0..7) des appels
  natifs (« R5 A TRAVERS TOUT » test5 survivait) ;
- sheet_flange/sheet_note enfin POSEES (le dispatch les ignorait :
  « type de cote inconnu » terrain test5) ;
- bulle en mode centre_vue (vue zoomée, note créée au centre) ;
- vraie cote de chanfrein native AddSpecificDimension(10) tentée
  en tête de la branche chamfer, repli Ø d'embouchure sinon.
Les parties plan exigent les *_cotation_src.json (retirés du dépôt
par l'utilisateur) : skip propre si absents, comme test70/72.
"""
import json
import os
import sys

_RAC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _RAC)
_SRC_OK = all(os.path.isfile(os.path.join(
    _RAC, "Cotation-2", f"pièce test {i}_cotation_src.json"))
    for i in (1, 2, 3, 5))

import cotation_plan as cplan
import cotation_pose as cp


def charge_src(stem):
    with open(os.path.join(_RAC, "Cotation-2", stem + "_cotation_src.json"),
              encoding="utf-8") as f:
        return json.load(f)


if _SRC_OK:
    # ---------- 1) types de pièce + règles branchées ----------
    p1 = cplan.build_cotation_plan(charge_src("pièce test 1"))
    assert p1["type_piece"] == "soudé", p1.get("type_piece")  # §80 : vocabulaire atelier
    ids_pos1 = {i for d in p1["dimensions"]
                if d["kind"] in ("position", "spacing")
                for i in (d.get("entities") or [])}
    assert "cyl_0001" not in ids_pos1 and "cyl_0002" not in ids_pos1, ids_pos1
    assert "cyl_0004" in ids_pos1, "positions de rainure (usinage) perdues"
    assert any(d["kind"] == "profile_note" for d in p1["dimensions"])
    txt1 = cplan.render_plan_text(p1)
    assert "Type de pièce : soudé" in txt1, txt1[:300]  # §80

    p2 = cplan.build_cotation_plan(charge_src("pièce test 2"))
    assert p2["type_piece"] == "tournage", p2.get("type_piece")
    ov2 = {o["axis"]: o for o in p2["dimensions"] if o["kind"] == "overall"}
    # §81 : UN seul overall radial en tournage (Y et Z = même Ø15,
    # anti-redondance terrain test2) — le Ø est porté par celui gardé.
    assert set(ov2) == {"X", "Y"}, ov2
    assert ov2["Y"].get("texte_all") == "Ø15", ov2
    assert ov2["X"].get("texte_all") is None, "l'axial ne porte jamais le Ø"
    _ch2 = [d for d in p2["dimensions"] if d["kind"] == "chamfer"]
    assert _ch2 and _ch2[0]["label"] == "0.8 × 45°" and _ch2[0]["mouth_diameter_mm"] == 4.4, _ch2  # §149 : jambe×angle (Ø embouchure 4,4 en champ, Ø7.6 faux avant §81)

    p3 = cplan.build_cotation_plan(charge_src("pièce test 3"))
    assert p3["type_piece"] == "fraisage", p3.get("type_piece")  # §80 (ex-prismatique)
    assert len(p3["dimensions"]) == 19, len(p3["dimensions"])  # référence intacte

    p5 = cplan.build_cotation_plan(charge_src("pièce test 5"))
    assert p5["type_piece"] == "tôlerie", p5.get("type_piece")
    assert any(d["kind"] == "sheet_note" for d in p5["dimensions"])
    print("types de pièce §79 : profilé/tournage/prismatique/tôlerie OK")
else:
    print("test_pose79 : parties plan sautées (sources absentes du dépôt)")


# ---------- 2) double Ø : texte_all « Ø<valeur> » pur retiré ----------
assert cp._texte_all_nettoye("Ø4,4", 4.4) is None
assert cp._texte_all_nettoye("Ø10", 10.0) is None
assert cp._texte_all_nettoye("Ø15", 15.0) is None
assert cp._texte_all_nettoye("M4x0.7 prof. 8", 3.3) == "M4x0.7 prof. 8"
assert cp._texte_all_nettoye("Ø7,6 × 45°", 7.6) == "Ø7,6 × 45°"
assert cp._texte_all_nettoye("Ø4,4", 9.9) == "Ø4,4"  # valeur différente : gardé
assert cp._texte_all_nettoye(None, 5.0) is None
print("double Ø §79 : texte_all redondant retiré OK")


# ---------- 3) nettoyage traversant parties 0..7 ----------
class _FauxDim79:
    def __init__(self, parties):
        self.p = dict(parties)

    def GetText(self, i):
        return self.p.get(i, "")

    def SetText(self, i, t):
        self.p[i] = t


fd = _FauxDim79({0: "Ø6 A TRAVERS TOUT", 7: "THRU ALL", 5: "à travers tout"})
assert cp._nettoie_appel(fd) is True
assert fd.p[0] == "Ø6" and fd.p[7] == "" and fd.p[5] == "", fd.p
fd = _FauxDim79({1: "M6x1.0 - 6H"})
assert cp._nettoie_appel(fd) is True and fd.p[1] == "M6x1.0", fd.p
print("nettoyage §79 : parties 0..7 OK")


# ---------- 4) dispatch : sheet_flange générique + branche sheet_note ----------
_src_pose = open(os.path.join(_RAC, "cotation_pose.py"), encoding="utf-8").read()
assert '"sheet_flange"' in _src_pose, "sheet_flange absent du dispatch"
assert 'elif kind == "sheet_note":' in _src_pose, "branche sheet_note absente"
# §81 : la bulle n'est plus créée en centre_vue flottant (§79) mais en
# mode strict ancré + dédoublonnage des notes préexistantes.
assert "_nettoie_notes_doublons(model, _des72, journal)" in _src_pose, "dédoublonnage notes §81 absent"
assert "_verifie_diam_unique" in _src_pose, "vérification Ø §81 absente"
assert "[pose] type de pièce" in _src_pose, "journal type de pièce absent (§80)"
print("dispatch §79 : sheet_flange/sheet_note OK")


# ---------- 5) bulle centre_vue : zoom puis création (SetPosition en échec toléré) ----------
class _Ann79:
    def SetPosition(self, *a):
        raise RuntimeError("SetPosition simulé en échec (terrain test1)")

    def GetPosition(self):
        return (0.0, 0.0, 0.0)


class _Note79:
    def GetAnnotation(self):
        return _Ann79()


class _Model79:
    def __init__(self):
        self.ordre = []
        self.nb = 0

    def ActivateView(self, nom):
        self.ordre.append("vue")

    def ViewZoomTo2(self, *a):
        self.ordre.append("zoom")

    def ClearSelection2(self, a):
        pass

    def InsertNote(self, texte):
        self.ordre.append("note")
        return _Note79()


_orig_pause, _orig_vf = cp._pause, cp.vers_feuille
cp._pause = lambda *a, **k: None
cp.vers_feuille = lambda vue, pt: (0.2, 0.2)
try:
    _VUE79 = {"nom": "Vue profil", "outline_mm": (100.0, 100.0, 300.0, 250.0)}
    _m = _Model79()
    # §118 : SetPosition en échec + position relue (0,0) HORS contour
    # (100..300) -> note refusée plutôt qu'orpheline (terrain
    # journal-8 : notes empilées hors vues en centre_vue §114).
    assert cp._note_texte(_m, _VUE79, (0.0, 0.0, 0.0), "UPE 140",
                          centre_vue=True) is False
    assert _m.ordre.index("zoom") < _m.ordre.index("note"), _m.ordre
    _m2 = _Model79()
    assert cp._note_texte(_m2, _VUE79, (0.0, 0.0, 0.0), "UPE 140") is False
    print("bulle centre_vue §118 : zoom avant création, placement vérifié OK")
finally:
    cp._pause, cp.vers_feuille = _orig_pause, _orig_vf


# ---------- 6) chanfrein natif : AddSpecificDimension(10) ----------
class _FakeDim79:
    def __init__(self, val_m):
        self._v = val_m

    def GetDimension2(self, i):
        import types
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, idx):  # §120 : jambe lue obligatoire
        return "0.8 × 45°" if idx == 0 else ""


class _FakeExt79:
    def __init__(self, retour):
        self.appels = []
        self.retour = retour

    def AddSpecificDimension(self, x, y, z, typ, err):
        self.appels.append((x, y, z, typ))
        return self.retour


class _ModelChamf79:
    def __init__(self, ext):
        self.Extension = ext

    def ClearSelection2(self, a):
        pass


_fausses = []  # (nom, valeur d'origine) pour restauration
for _nom, _val in (("_selectionne", lambda *a, **k: (True, "")),
                   ("_active_vue", lambda *a, **k: False),
                   ("_nb_selectionnes", lambda *a, **k: 2),
                   ("_clear", lambda *a, **k: None),
                   ("_pause", lambda *a, **k: None),
                   ("vers_feuille", lambda vue, pt: (0.2, 0.2))):
    _fausses.append((_nom, getattr(cp, _nom)))
    setattr(cp, _nom, _val)
try:
    _face_ch = {"face_id": "con_0001", "axis": [1.0, 0.0, 0.0],
                "origin_mm": [-0.8, 0.0, 0.0], "reference_radius_mm": 3.0,
                "half_angle_rad": 0.78539816,
                "face_box_size_mm": [0.8, 6.0, 6.0]}
    _vue_ch = {"nom": "Coupe A-A", "dir": (0.0, 0.0, 1.0)}
    _ext_ok = _FakeExt79(_FakeDim79(0.0008))  # jambe 0,8 mm relue
    _ok, _det = cp._pose_chamfer_natif(_ModelChamf79(_ext_ok), _vue_ch,
                                       _face_ch, {}, [-10.0] * 3, [10.0] * 3)
    assert _ok is True and "native" in _det, (_ok, _det)
    assert _ext_ok.appels and _ext_ok.appels[0][3] == 10, _ext_ok.appels

    _ext_ko = _FakeExt79(None)  # SW refuse -> False propre (repli Ø embouchure)
    _ok2, _ = cp._pose_chamfer_natif(_ModelChamf79(_ext_ko), _vue_ch,
                                     _face_ch, {}, [-10.0] * 3, [10.0] * 3)
    assert _ok2 is False and len(_ext_ko.appels) == 2, (_ok2, _ext_ko.appels)
    print("chanfrein natif §79 : AddSpecificDimension(10) + repli propre OK")
finally:
    for _nom, _val in _fausses:
        setattr(cp, _nom, _val)

print("test_pose79 OK")
