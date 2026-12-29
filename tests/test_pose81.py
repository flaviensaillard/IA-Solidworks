# -*- coding: utf-8 -*-
"""§81 (audit fabricant du lot Cotation-2 `b78dead`) :
- test1 : bulle profilé — notes orphelines des runs précédents
  supprimées avant pose (dédoublonnage), note d'essai supprimée en
  échec (strict + contour relu), Ø30 tenté aussi en profil ;
- test2 : Ø relu et corrigé après pose (« ØØ4,4 »/« ØØ10 » retirés,
  « Ø15 » tournage imposé au lieu d'être retiré puis traqué),
  chanfrein externe Ø7.6 -> Ø4.4, un seul overall radial Ø15 ;
- test3 : chanfrein plat posé « C10 × 45° » (plus de linéaire nu) ;
- test4 : quarantaine com_error (retry serveur puis arrêt propre au
  lieu de la cascade), chanfreins Ø26/Ø98, rainures/espacements ×N ;
- analyseur : double Ø détecté, notes dupliquées détectées,
  équivalence radiale des encombrements, embouchure de chanfrein
  externe/interne acceptée avec son angle.
Parties plan/analyseur : skip propre si Cotation-2/ absent (comme
test70/72/77/79).
"""
import copy
import json
import os
import sys
import types

_RAC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _RAC)

import cotation_plan as cplan
import cotation_pose as cp

cp._pause = lambda *a, **k: None

_COT2 = os.path.join(_RAC, "Cotation-2")
_SRC_OK = all(os.path.isfile(os.path.join(_COT2, f"pièce test {i}_cotation_src.json"))
              for i in (1, 2, 3, 4, 5))
_EXT_OK = all(os.path.isfile(os.path.join(_COT2, f"pièce test {i}.json"))
              for i in (1, 2, 3, 4))


def charge_src(stem):
    with open(os.path.join(_COT2, stem + "_cotation_src.json"),
              encoding="utf-8") as f:
        return json.load(f)


# ---------- 1) plan §81 ----------
if _SRC_OK:
    p2 = cplan.build_cotation_plan(charge_src("pièce test 2"))
    ov2 = [d for d in p2["dimensions"] if d["kind"] == "overall"]
    rad2 = [d for d in ov2 if d.get("texte_all")]
    assert len(ov2) == 2 and len(rad2) == 1 and rad2[0]["texte_all"] == "Ø15", ov2
    ch2 = [d for d in p2["dimensions"] if d["kind"] == "chamfer"]
    assert ch2 and ch2[0]["label"] == "0.8 × 45°" and ch2[0]["value_mm"] == 4.4 and ch2[0]["mouth_diameter_mm"] == 4.4 and ch2[0]["leg_mm"] == 0.8, ch2  # §149
    assert any("retiré (§81)" in n for n in p2["notes"]), p2["notes"]

    p4 = cplan.build_cotation_plan(charge_src("pièce test 4"))
    ov4 = [d for d in p4["dimensions"] if d["kind"] == "overall"]
    assert len(ov4) == 2, ov4  # un radial 100 + l'axial 50 (Y retiré §81)
    ch4 = sorted(d["label"] for d in p4["dimensions"] if d["kind"] == "chamfer")
    assert ch4 == ["1 × 45°", "2 × 45°"], ch4  # §149 : jambe×angle (réf. test4), plus Ø<embouchure>
    slots4 = [d for d in p4["dimensions"] if d["kind"] == "slot_width"]
    assert len(slots4) == 1 and slots4[0]["label"].endswith("(×8)"), slots4
    spac4 = [d for d in p4["dimensions"] if d["kind"] == "spacing"]
    assert spac4 and all("(×" in d["label"] for d in spac4), spac4
    assert len(p4["dimensions"]) == 22, len(p4["dimensions"])

    p3 = cplan.build_cotation_plan(charge_src("pièce test 3"))
    assert len(p3["dimensions"]) == 19, len(p3["dimensions"])  # inchangé
    cf3 = [d for d in p3["dimensions"] if d["kind"] == "chamfer_flat"]
    assert cf3 and cf3[0].get("angle_deg") == 45.0, cf3

    p1 = cplan.build_cotation_plan(charge_src("pièce test 1"))
    assert len(p1["dimensions"]) == 9, len(p1["dimensions"])
    print("plan §81+§149 : jambe×angle 0.8/1/2, overall radial unique, rainures ×8 OK")
else:
    print("test_pose81 : parties plan sautées (sources absentes du dépôt)")


# ---------- 2) Ø relu/corrigé après pose (§81) ----------
class _FakeDim81:
    """Cote dont le texte entier se recompose (préfixe + jeton) comme SW."""

    def __init__(self, prefixe, corps):
        self.parts = {0: "", 1: prefixe, 2: ""}
        self.corps = corps  # "<MOD-DIAM>4,4" ou "15"…
        self.settext = []

    def GetText(self, i):
        if i == 0:
            return (self.parts[1] + self.corps) if self.corps else self.parts[0]
        return self.parts.get(i, "")

    def SetText(self, i, t):
        self.settext.append((i, t))
        if i == 0:
            self.parts[0] = t
            self.corps = t
            self.parts[1] = ""
        else:
            self.parts[i] = t


# « ØØ4,4 » terrain : préfixe Ø devant <MOD-DIAM> -> retiré, relu OK
# (§83 : la vérification ne lit plus que la partie 1, préfixe — le
# <MOD-DIAM> de SolidWorks y vit aussi.)
_fd = _FakeDim81("Ø<MOD-DIAM>", "4,4")
_det = cp._verifie_diam_unique(_fd, 4.4)
assert "double Ø retiré" in _det and _fd.parts[1] == "<MOD-DIAM>", (_det, _fd.parts)
assert cp._nb_diam_rendus(_fd.parts[1]) == 1

# Ø déjà unique via <MOD-DIAM> dans le préfixe : silence (§83 lit la
# partie 1 seule — le suffixe vide ne contenait qu'un jeton sans effet)
_fd = _FakeDim81("<MOD-DIAM>", "10")
assert cp._verifie_diam_unique(_fd, 10.0) == "" and _fd.settext == []

# Ø voulu mais absent (encombrement « 15 » tournage) : imposé puis relu
_fd = _FakeDim81("", "15")
_det = cp._verifie_diam_unique(_fd, 15.0, imposer=True)
assert "Ø ajouté" in _det and cp._nb_diam_rendus(_fd.parts[1]) == 1, _det

# Ø non voulu et absent : rien
_fd = _FakeDim81("", "20")
assert cp._verifie_diam_unique(_fd, 20.0) == "" and _fd.settext == []
print("Ø §81 : double ØØ retiré (relu), Ø15 imposé (relu), uniques silencieux OK")


# ---------- 3) notes : suppression en échec + dédoublonnage ----------
class _Ann81:
    def __init__(self, modele, applique=True):
        self.modele = modele
        self.pos = (0.0, 0.0, 0.0)
        self.applique = applique

    def SetPosition(self, x, y, z):
        if self.applique:
            self.pos = (x, y, z)

    def GetPosition(self):
        return self.pos

    def Select2(self, ajout, opt):
        self.modele.nb_sel = 1
        return True


class _Note81:
    def __init__(self, ann):
        self._ann = ann

    def GetAnnotation(self):
        return self._ann


class _Ext81:
    def __init__(self, modele):
        self.modele = modele

    def DeleteSelection2(self, opt):
        # COM réel : l'annotation sélectionnée disparaît des
        # énumérations (supprime() retire de _anns et compte).
        _s = getattr(self.modele, "selectionne", None)
        if _s is not None:
            _s.supprime()
        else:
            self.modele.supprimees += 1
        self.modele.nb_sel = 0
        self.modele.selectionne = None
        return True


class _Model81:
    def __init__(self, ann):
        self.Extension = _Ext81(self)
        self.nb_sel = 0
        self.supprimees = 0
        self._ann = ann
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: self.nb_sel)

    def ActivateView(self, nom):
        pass

    def ClearSelection2(self, a):
        self.nb_sel = 0

    def InsertNote(self, texte):
        return _Note81(self._ann)


_VUE81 = {"nom": "Vue profil", "outline_mm": (0.0, 0.0, 400.0, 300.0),
          "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
          "mtv_directe": True, "dir": (0.0, 0.0, 1.0), "vue_xform": [0, 0, 1]}
_orig_vf81 = cp.vers_feuille
cp.vers_feuille = lambda vue, pt: (0.2, 0.2)
try:
    # §83 : SetPosition sans effet mais relecture dans le contour ->
    # conservée ; hors contour -> False ET note supprimée.
    _m = _Model81(_Ann81(None, applique=False))
    _m._ann.modele = _m
    assert cp._note_texte(_m, _VUE81, (0.0, 0.0, 0.0), "UPE 140") is True
    assert _m.supprimees == 0, _m.supprimees
    _m._ann.pos = (0.9, 0.9, 0.0)
    assert cp._note_texte(_m, _VUE81, (0.0, 0.0, 0.0), "UPE 140") is False
    assert _m.supprimees == 1, _m.supprimees
    # SetPosition appliqué + relecture dans le contour -> True, rien supprimé
    _m = _Model81(_Ann81(None, applique=True))
    _m._ann.modele = _m
    assert cp._note_texte(_m, _VUE81, (0.0, 0.0, 0.0), "UPE 140") is True
    assert _m.supprimees == 0
    print("notes §81 : échec strict -> note supprimée, succès -> conservée OK")

    # Dédoublonnage : 3 notes « UPE 140 » préexistantes -> 2 supprimées
    class _Spec81:
        def __init__(self, txt):
            self._txt = txt

        def GetText(self):
            return self._txt

    class _AnnEnum81:
        def __init__(self, txt, modele, pos=(0.2, 0.2, 0.0)):
            self._spec = _Spec81(txt)
            self._modele = modele
            self._pos = pos

        def GetType(self):
            return 6

        def GetSpecificAnnotation(self):
            return self._spec

        def GetPosition(self):
            return self._pos

        def supprime(self):
            # COM réel : une note supprimée disparaît des énumérations
            self._modele._anns.remove(self)
            self._modele.supprimees += 1

        def GetNameForSelection(self):
            return None  # §83 : clé = texte + position

        def Select2(self, ajout, opt):
            self._modele.nb_sel = 1
            self._modele.selectionne = self
            return True

    _m2 = _Model81(_Ann81(None))
    _m2._anns = []
    _m2.selectionne = None
    # §83 : 3 notes DISTINCTES (positions différentes, toutes dans
    # le contour) -> 2 supprimées, 1 conservée. Le fake §81 les
    # rendait identiques (même position (0,0,0)) : impossibles à
    # distinguer d'une seule note énumérée deux fois.
    _anns81 = [_AnnEnum81("UPE 140", _m2, pos=(0.1 + 0.05 * _i, 0.2, 0.0))
               for _i in range(3)]
    _anns81.append(_AnnEnum81("Autre note", _m2))
    _m2._anns = _anns81
    _vue_obj81 = types.SimpleNamespace(GetAnnotations=lambda: list(_m2._anns))
    _orig_vp81 = cp._vues_plan
    cp._vues_plan = lambda modele: ([{"objet": _vue_obj81,
                                     "outline_mm": (0.0, 0.0, 400.0, 300.0)}], None)
    try:
        _journal81 = []
        _n = cp._nettoie_notes_doublons(_m2, "UPE 140", _journal81)
        assert _n == 2 and _m2.supprimees == 2, (_n, _m2.supprimees)
        assert any("en double ou orpheline" in j for j in _journal81), _journal81
    finally:
        cp._vues_plan = _orig_vp81
    print("notes §81 : dédoublonnage pré-pose (3 -> 1) OK")
finally:
    cp.vers_feuille = _orig_vf81


# ---------- 4) quarantaine com_error (§81 test4) ----------
class _ExtBoom81:
    def __init__(self, echecs):
        self.echecs = echecs
        self.appels = 0

    def SelectByID2(self, *a):
        self.appels += 1
        if self.echecs > 0:
            self.echecs -= 1
            raise RuntimeError(
                "com_error (-2147417851, 'Le serveur a généré une exception.', None, None)")
        return True


class _ModelBoom81:
    def __init__(self, echecs):
        self.Extension = _ExtBoom81(echecs)

    def ClearSelection2(self, a):
        pass


# un rejet serveur puis succès au retry -> sélection OK
_ok, _d = cp._selectionne(_ModelBoom81(1), 0.2, 0.2, False)
assert _ok is True
# deux rejets d'affilée -> _ComMort (arrêt propre, pas de cascade)
try:
    cp._selectionne(_ModelBoom81(5), 0.2, 0.2, False)
    raise AssertionError("_ComMort attendu après rejets serveur répétés")
except cp._ComMort:
    pass
print("com_error §81 : retry puis arrêt propre OK")


# ---------- 5) analyseur (§81) ----------
if _EXT_OK:
    import analyze_drawing as az

    def _charge(i):
        with open(os.path.join(_COT2, f"pièce test {i}.json"),
                  encoding="utf-8") as f:
            return json.load(f)

    f2 = az.analyze_drawing(_charge(2))["findings"]
    dd2 = [f for f in f2 if f["rule"] == "DOUBLE_DIAMETER_SYMBOL"]
    assert len(dd2) == 2, dd2  # ØØ4,4 et ØØ10 terrain test2

    f1 = az.analyze_drawing(_charge(1))["findings"]
    nd1 = [f for f in f1 if f["rule"] == "DUPLICATE_NOTE_TEXT"]
    assert nd1, f1  # « UPE 140 » répétée (test1)

    # §83 : fixture régénérée par le run Cotation-2 (d01d0ca) — le Ø100
    # n'est plus coté du tout (ni en X ni en Y), donc plus d'équivalence
    # radiale démontrable : les DEUX findings subsistent (correct).
    # L'équivalence §81 elle-même est vérifiée sur copie mutée où le Ø
    # est coté une fois (sens Y), comme sur le run §81.
    f4 = az.analyze_drawing(_charge(4))["findings"]
    assert sum(1 for f in f4 if f["rule"] == "BBOX_DIM_MISSING"
               and "100.00" in f["message"]) == 2, f4
    d4_mut = _charge(4)
    _base4 = next(d for d in d4_mut["dimensions"]
                  if d.get("dimension_type_code") == 2)
    _dim100 = copy.deepcopy(_base4)
    _dim100["annotation_name"] = "RD_100_83"
    _dim100["system_value"] = 0.100
    _dim100["diametric"] = True
    _dim100["display_text_parts"] = {"prefix": "<MOD-DIAM>", "suffix": "",
                                     "callout_above": None, "callout_below": None}
    d4_mut["dimensions"] = list(d4_mut["dimensions"]) + [_dim100]
    f4m = az.analyze_drawing(d4_mut)["findings"]
    assert not any(f["rule"] == "BBOX_DIM_MISSING" and "100.00" in f["message"]
                   for f in f4m), f4m  # équivalence radiale §81
    # (BBOX_COVERED_BY_RADIAL_EQUIVALENCE ne se déclenche que si la
    # cote Ø est épinglée sur l'axe radial Y via la géométrie de la
    # vue — non reproductible par copie de cote ; l'absence des deux
    # BBOX_DIM_MISSING ci-dessus prouve l'effet sur cette fixture.)

    # Chanfrein plat test3 : sans les deux cotes « 10 », la jambe manque ;
    # avec la jambe seule (état terrain), pas de faux positif (le relevé
    # ne lit pas le suffixe « ×45° » — limite documentée §81).
    d3 = _charge(3)
    f3 = az.analyze_drawing(copy.deepcopy(d3))["findings"]
    assert not any(f["rule"] == "FLAT_CHAMFER_MISSING" for f in f3), f3
    d3_sans = copy.deepcopy(d3)
    d3_sans["dimensions"] = [
        d for d in d3_sans["dimensions"]
        if not (az._dim_value_mm(d) is not None
                and abs(float(az._dim_value_mm(d)) - 10.0) <= 0.05
                and not d.get("diametric"))]
    f3s = az.analyze_drawing(d3_sans)["findings"]
    assert any(f["rule"] == "FLAT_CHAMFER_MISSING" for f in f3s), f3s

    # Embouchure externe Ø4.4 × 45° acceptée pour le chanfrein C0.8 (§81)
    d2b = _charge(2)
    _base = next(d for d in d2b["dimensions"]
                 if d.get("dimension_type_code") == 2)
    _dim_ch = copy.deepcopy(_base)
    _dim_ch["annotation_name"] = "RD_CH81"
    _dim_ch["system_value"] = 0.0044
    _dim_ch["display_text_parts"] = {"prefix": "Ø", "suffix": " × 45°",
                                     "callout_above": None, "callout_below": None}
    d2b["dimensions"] = list(d2b["dimensions"]) + [_dim_ch]
    f2b = az.analyze_drawing(d2b)["findings"]
    assert not any(f["rule"] == "CHAMFER_DIMENSION_MISSING" for f in f2b), f2b
    print("analyseur §81 : ØØ, notes doublées, équivalence radiale, "
          "chanfrein Ø4.4×45° accepté OK")
else:
    print("test_pose81 : parties analyseur sautées (extractions absentes)")

print("test_pose81 OK")
