# -*- coding: utf-8 -*-
"""§77 (lot Cotation-2, demandes utilisateur) :
1) tôlerie utilisable en fabrication : note d'épaisseur + rayons/angles
   de pli, longueurs de bride jusqu'à la tangente du pli, positions
   d'axes de plis supprimées (plan), positions de trous sur brides
   générées (groupes d'axe X/Y enfin cotés) ;
2) usinage traversant : aucune mention « à travers tout » — ni dans
   les labels du plan, ni dans les textes d'appel natifs nettoyés ;
3) bulle profilé : la note est créée dans la vue ACTIVÉE et sa
   position est RELUE (terrain test1 : bulle « posée » mais invisible
   sur le PNG — SetPosition sans effet dans la mauvaise vue) ;
4) analyseur : plus de HOLE_POSITION_MISSING/DIM_VALUE_MISMATCH pour
   les groupes de plis du test5 terrain.
Données : Cotation-2/ du dépôt (skip propre des parties plan si les
*_cotation_src.json — retirés du dépôt par l'utilisateur — absents).
"""
import json
import os
import sys

_RAC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _RAC)
if not os.path.isdir(os.path.join(_RAC, "Cotation-2")):
    print("test_pose77 sauté : données terrain Cotation-2/ absentes du dépôt")
    sys.exit(0)
_SRC_OK = all(os.path.isfile(os.path.join(
    _RAC, "Cotation-2", f"pièce test {i}_cotation_src.json"))
    for i in (2, 5))

import cotation_plan as cplan
import cotation_pose as cp


def charge_src(stem):
    with open(os.path.join(_RAC, "Cotation-2", stem + "_cotation_src.json"),
              encoding="utf-8") as f:
        return json.load(f)


if _SRC_OK:
    # ---------- 1) plan tôlerie test5 ----------
    src5 = charge_src("pièce test 5")
    plan5 = cplan.build_cotation_plan(src5)
    dims5 = plan5["dimensions"]

    notes_t = [d for d in dims5 if d["kind"] == "sheet_note"]
    assert len(notes_t) == 1, notes_t
    assert notes_t[0]["label"].startswith("Tôlerie ép. 3"), notes_t[0]["label"]
    assert "R3" in notes_t[0]["label"] and "90°" in notes_t[0]["label"], notes_t[0]["label"]

    brides5 = sorted(round(float(d["value_mm"]), 2) for d in dims5
                     if d["kind"] == "sheet_flange")
    assert brides5 == [13.74, 42.91, 63.42, 77.18], brides5  # tangente -> bord libre

    # aucune position/espacement sur des faces de pli uniquement
    faces5 = {}
    mg5 = src5["model_geometry_evidence"]
    for cle in ("cylindrical_faces", "planar_faces", "conical_faces", "toroidal_faces"):
        for f in mg5.get(cle) or []:
            faces5[f.get("face_id")] = f


    def _est_pli(f):
        t = str((f or {}).get("source_feature_type") or "")
        n = str((f or {}).get("source_feature_name") or "").lower()
        return t in ("SketchBend", "OneBend", "BreakCorner") or "pli" in n


    for d in dims5:
        if d["kind"] in ("position", "spacing"):
            ids = d.get("entities") or []
            assert not (ids and all(_est_pli(faces5.get(i)) for i in ids)), d

    # les trous Ø10 sur brides ont leurs positions (groupes d'axe X, §77)
    pos5 = [d for d in dims5 if d["kind"] in ("position", "spacing")]
    assert pos5, "positions des Ø10 absentes du plan test5"
    diams5 = sorted({round(float(d["value_mm"]), 3) for d in dims5
                     if d["kind"] in ("diameter", "diameter_profil")})
    assert diams5 == [10.0], diams5
    print("tôlerie §77 : note ép/R/angles, brides", brides5, ", positions Ø10 OK")


    # ---------- 2) traversant : aucun label, filetage borgne inchangé ----------
    for d in dims5:
        assert "travers" not in str(d.get("label") or "").lower(), d
    src2 = charge_src("pièce test 2")
    plan2 = cplan.build_cotation_plan(src2)
    thr2 = [d for d in plan2["dimensions"] if d["kind"] == "thread"]
    assert thr2 and all(d.get("depth_mm") for d in thr2), thr2  # M6/M4 borgnes conservés
    assert any(d["kind"] == "thread_length" for d in plan2["dimensions"]), \
        "longueur M6 borgne retirée à tort"
    print("traversant §77 : labels propres, threads borgnes inchangés OK")
else:
    print("test_pose77 : parties plan sautées (sources absentes du dépôt)")


# ---------- 3) nettoyage des appels natifs « A TRAVERS TOUT » ----------
class _FauxDim:
    def __init__(self, parties):
        self.p = {i: t for i, t in parties.items()}

    def GetText(self, i):
        return self.p.get(i, "")

    def SetText(self, i, t):
        self.p[i] = t


fd = _FauxDim({1: "Ø10 A TRAVERS TOUT"})
assert cp._nettoie_appel(fd) is True
assert fd.p[1] == "Ø10", fd.p

fd = _FauxDim({1: "M6x1.0 - 6H A TRAVERS TOUT", 3: "<MOD-DIAM> ↧3,00"})
assert cp._nettoie_appel(fd) is True
assert fd.p[1] == "M6x1.0", fd.p
assert fd.p[3] == "", fd.p

fd = _FauxDim({1: "Ø10", 2: "THRU ALL"})
assert cp._nettoie_appel(fd) is True and fd.p[2] == "", fd.p
print("nettoyage appels §77 : A TRAVERS TOUT/THRU ALL retirés OK")


# ---------- 4) bulle : vue activée + position relue ----------
class _FauxAnn:
    def __init__(self, applique=True, dehors=False):
        self.pos = None
        self.applique = applique
        self.dehors = dehors

    def SetPosition(self, x, y, z):
        if self.dehors:
            self.pos = (0.9, 0.9, 0.0)  # hors contour (0,0)-(0.4,0.3) m
        elif self.applique:
            self.pos = (x, y, z)

    def GetPosition(self):
        return self.pos if self.pos else (0.0, 0.0, 0.0)


class _FauxNote:
    def __init__(self, ann):
        self._ann = ann

    def GetAnnotation(self):
        return self._ann


class _FauxModel:
    def __init__(self, ann):
        self._ann = ann
        self.vues = []
        self.notes = []
        self.ordre = []

    def ActivateView(self, nom):
        self.vues.append(nom)
        self.ordre.append("vue:" + str(nom))

    def ClearSelection2(self, a):
        pass

    def InsertNote(self, texte):
        self.notes.append(texte)
        self.ordre.append("note")
        return _FauxNote(self._ann)


_cp_pause_orig = cp._pause
_cp_vf_orig = cp.vers_feuille
cp._pause = lambda *a, **k: None
cp.vers_feuille = lambda vue, pt: (0.2, 0.2)
try:
    VUE77 = {"nom": "Vue profil", "outline_mm": (0.0, 0.0, 400.0, 300.0)}

    ann_ok = _FauxAnn(applique=True)
    m_ok = _FauxModel(ann_ok)
    assert cp._note_texte(m_ok, VUE77, (0.0, 0.0, 0.0), "UPE 140") is True
    assert m_ok.vues == ["Vue profil"], m_ok.vues          # vue activée
    assert m_ok.ordre.index("vue:Vue profil") < m_ok.ordre.index("note"), m_ok.ordre
    assert ann_ok.pos and abs(ann_ok.pos[0] - 0.2) < 0.05, ann_ok.pos

    # §83 : SetPosition sans effet mais relecture DANS le contour ->
    # acceptée (rattachée à la vue, visible) ; terrain test1 : relecture
    # HORS contour -> False (note d'essai supprimée §81).
    ann_ko = _FauxAnn(applique=False)
    m_ko = _FauxModel(ann_ko)
    assert cp._note_texte(m_ko, VUE77, (0.0, 0.0, 0.0), "UPE 140") is True
    ann_ko2 = _FauxAnn(dehors=True)
    m_ko2 = _FauxModel(ann_ko2)
    assert cp._note_texte(m_ko2, VUE77, (0.0, 0.0, 0.0), "UPE 140") is False
    print("bulle §77 : activation vue + relecture position OK")
finally:
    cp._pause = _cp_pause_orig
    cp.vers_feuille = _cp_vf_orig


# ---------- 5) analyseur test5 : plis silencieux ----------
import analyze_drawing as ad

with open(os.path.join(_RAC, "Cotation-2", "pièce test 5.json"),
          encoding="utf-8") as f:
    rapport5 = ad.analyze_drawing(json.load(f))
regles5 = [(f.get("rule"), f.get("message") or "") for f in rapport5["findings"]]
assert not any(r == "HOLE_POSITION_MISSING" and "Pli de base" in m
               for r, m in regles5), regles5
assert not any(r == "DIM_VALUE_MISMATCH" for r, m in regles5), regles5
print("analyseur §77 : positions/incohérences de plis retirées OK")

print("test_pose77 OK")
