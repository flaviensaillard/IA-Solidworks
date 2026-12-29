# -*- coding: utf-8 -*-
"""§154 : cotation DimXpert officielle de zéro (dimxpert.py) — fakes COM :
schéma appliqué une seule fois via AutoDimensionScheme, import des
annotations vue par vue avec gain mesuré, garde zéro ancien moteur."""
import ast
import sys
import types

sys.path.insert(0, ".")
import dimxpert as dx

_src = open("dimxpert.py", encoding="utf-8").read()
for _interdit in ("cotation_extraction", "cotation_plan", "schema_dimxpert",
                  "arbre_modele", "solidworks_model_geometry", "cotation_pose",
                  "pose_dimxpert", "pose_zero152", "amont_zero153", "export_png"):
    assert _interdit not in _src, f"réutilisation interdite : {_interdit}"
_mods = set()
for _n in ast.walk(ast.parse(_src)):
    if isinstance(_n, ast.Import):
        _mods.update(a.name.split(".")[0] for a in _n.names)
    elif isinstance(_n, ast.ImportFrom) and _n.module:
        _mods.add(_n.module.split(".")[0])
assert _mods <= {"sys", "time", "pathlib", "ctypes", "win32com", "pythoncom", "__future__"}, _mods
print("Z0 OK zéro import ancien moteur :", sorted(_mods))


class _JournalCap:
    def __init__(self):
        self.lignes = []

    def append(self, t):
        self.lignes.append(t)


class _FeatDX:
    def __init__(self, nom, typ, n_ann):
        self.Name = nom
        self.Type = typ
        self._n = n_ann

    def GetAppliedAnnotationCount(self):
        return self._n


class _PartDX:
    def __init__(self, nb_avant, feats_apres):
        self._nb = nb_avant
        self._feats = feats_apres
        self.scheme_calls = 0
        self.option_vue = object()

    def GetFeatureCount(self):
        return self._nb

    def GetAutoDimSchemeOption(self):
        return self.option_vue

    def AutoDimensionScheme(self, option):
        self.scheme_calls += 1
        assert option is self.option_vue
        self._nb = len(self._feats)
        return True

    def GetFeatures(self):
        return list(self._feats)


class _SchemaDX:
    def __init__(self, partie):
        self.DimXpertPart = partie


class _ExtDX:
    def __init__(self, partie):
        self._partie = partie
        self.appels = []

    def DimXpertManager(self, nom, creer):
        self.appels.append((nom, creer))
        return _SchemaDX(self._partie)


def _doc_modele(partie):
    return types.SimpleNamespace(Extension=_ExtDX(partie))


# A) Aucun schéma : AutoDimensionScheme lancé une fois, option par défaut.
_j = _JournalCap()
_partie = _PartDX(0, [_FeatDX("Cylinder1", 1, 2), _FeatDX("Fillet1", 2, 1)])
ok, nb = dx.appliquer_schema_dans_modele(_doc_modele(_partie), _j)
assert ok and nb == 2 and _partie.scheme_calls == 1, (_j.lignes, _partie.scheme_calls)
assert any("AutoDimensionScheme" in l for l in _j.lignes), _j.lignes
assert any("Cylinder1" in l for l in _j.lignes), _j.lignes
print("A OK schéma créé une fois via AutoDimensionScheme(option défaut)")

# B) Schéma existant : jamais rejoué.
_j = _JournalCap()
_partie = _PartDX(3, [_FeatDX("Hole1", 5, 4)])
ok, nb = dx.appliquer_schema_dans_modele(_doc_modele(_partie), _j)
assert ok and nb == 3 and _partie.scheme_calls == 0, _partie.scheme_calls
print("B OK schéma existant non rejoué (zéro doublon)")

# C) API DimXpert absente : arrêt propre, rien posé.
_j = _JournalCap()
_doc_sans = types.SimpleNamespace(Extension=types.SimpleNamespace())
ok, nb = dx.appliquer_schema_dans_modele(_doc_sans, _j)
assert not ok and nb == 0 and any("injoignables" in l for l in _j.lignes), _j.lignes
print("C OK API absente : arrêt journalisé, zéro cote devinée")


class _Vue:
    def __init__(self, nom, nb_cotes):
        self.nom = nom
        self.dims = [object() for _ in range(nb_cotes)]
        self.ImportAnnotations = False

    def GetDisplayDimensions(self):
        return list(self.dims)


class _Plan:
    def __init__(self, vues):
        self._vues = {id(v): v for v in vues}
        self.rebuilds = 0

    def ForceRebuild3(self, a):
        self.rebuilds += 1

    def InsertModelAnnotations3(self, vue_obj):
        v = self._vues[id(vue_obj)]
        v.dims.extend([object(), object(), object()])
        return object()


# D) Import vue par vue : propriétés armées, méthode utilisée, gain mesuré.
_va, _vb = _Vue("Vue de mise en plan2", 1), _Vue("Vue en coupe A-A", 0)
_plan = _Plan([_va, _vb])
_j = _JournalCap()
gain = dx.importer_annotations_dimxpert(
    _plan, [{"obj": _va, "nom": _va.nom}, {"obj": _vb, "nom": _vb.nom}], _j)
assert gain == 6, (_j.lignes, gain)
assert _va.ImportAnnotations is True and _vb.ImportAnnotations is True
assert _plan.rebuilds == 2, _plan.rebuilds
assert any("+3" in l for l in _j.lignes), _j.lignes
print("D OK import annotations : +3/+3 mesuré, voies journalisées")

# E) Save3 avec byref factice : enregistrement confirmé.
class _DocSave:
    def Save3(self, opt, e1, e2):
        return True


_j = _JournalCap()
assert dx._enregistrer(_DocSave(), "x.SLDDRW", _j) is True
assert any("Save3" in l for l in _j.lignes), _j.lignes
print("E OK enregistrement du plan via Save3")

# F) UI §154 : plus de Cotation 1/2/3 ni d'export ; DimXpert + Analyser + MAJ + IA conservés.
_gui = open("alice_app.py", encoding="utf-8").read()
for _mort in ("Cotation 1", "Cotation 2", "Cotation 3", "PNG des plans",
              "Exporter le rapport", "alice-cotation", "Repartir propre",
              "cotation_pose", "cotation_plan", "pose_zero152", "amont_zero153",
              "pose_dimxpert", "cotation_extraction", "export_png"):
    assert _mort not in _gui, f"reste de l'ancien monde dans l'UI : {_mort}"
assert "import time\n" in _gui, "worker DimXpert : time.time() sans import (crash terrain §154)"
for _vivant in ("Cotation DimXpert", "--alice-dimxpert", "Mettre à jour Alice",
                "Modèle IA (Ollama local)", "def _run_pipeline", "Vérification MAJ"):
    assert _vivant in _gui, f"élément conservé manquant dans l'UI : {_vivant}"
print("F OK UI : Cotation 1/2/3 détruites ; DimXpert, Analyser, MAJ, choix IA présents")

# G) §156 : document déjà ouvert retrouvé par titre malgré un chemin différent.
class _DocFake:
    def __init__(self, titre, chemin):
        self._titre, self._chemin = titre, chemin

    def GetTitle(self):
        return self._titre

    def GetPathName(self):
        return self._chemin


_doc_ouvert = _DocFake("pièce test 2.SLDDRW", "D:\\ailleurs\\pièce test 2.SLDDRW")
_sw_fake = types.SimpleNamespace(
    GetDocuments=lambda: [_doc_ouvert],
    GetOpenDocumentByName=lambda p: None,
    ActiveDoc=None,
)
_trouve = dx._trouver_doc(_sw_fake, "C:\\plans\\pièce test 2.SLDDRW")
assert _trouve is _doc_ouvert, _trouve
print("G OK doc ouvert retrouvé par titre (chemin différent)")

# H) §156 : OpenDoc6 reçoit des byref et rend le document ; échec journalisé sinon.
class _SWOpen:
    def __init__(self, ok=True):
        self.ok = ok
        self.appels = []

    def OpenDoc6(self, chemin, typ, opt, cfg, e1, e2):
        self.appels.append((chemin, typ, e1, e2))
        if not self.ok:
            raise RuntimeError("refus simulé")
        return _DocFake("x.SLDDRW", chemin)


_sw2 = _SWOpen(True)
_doc2 = dx._ouvrir_doc(_sw2, "C:\\plans\\x.SLDDRW", 2)
assert _doc2 is not None and _sw2.appels and _sw2.appels[0][1] == 2, _sw2.appels
_j = _JournalCap()
assert dx._ouvrir_doc(_SWOpen(False), "C:\\plans\\x.SLDDRW", 2, _j) is None
assert any("OpenDoc6 refusé" in l and "refus simulé" in l for l in _j.lignes), _j.lignes
print("H OK OpenDoc6 byref + échec détaillé au journal")
assert "from win32com.client import VARIANT" in _src, "byref : patron win32com.client.VARIANT requis (§157 terrain CArgObject)"
assert "_app_typee" in _src and "ISldWorks" in _src and "EnsureModule" in _src, "ouverture : enveloppe typée ISldWorks requise (§158 terrain V157)"
assert _src.index("def _app_typee") < _src.index("def _vues_du_plan"), "ordre des voies d'ouverture"
assert "_ouvrir_doc(sw, chemin_plan, 3" in _src, "plan ouvert en swDocDRAWING=3, jamais en 2 (§159 terrain V158)"

# I) §160 : traversée des vues — feuille écartée, vues modèle gardées.
class _VueFake:
    def __init__(self, nom, ref):
        self._nom, self.ReferencedDocument = nom, ref
        self._next = None

    def GetName2(self):
        return self._nom

    def GetNextView(self):
        return self._next


class _PlanFake:
    def __init__(self, premiere):
        self._premiere = premiere

    def GetFirstView(self):
        return self._premiere


_ref_modele = object()
_v_feuille = _VueFake("Feuille1", None)
_v1 = _VueFake("Vue de mise en plan2", _ref_modele)
_v2 = _VueFake("Vue en coupe A-A", _ref_modele)
_v_feuille._next, _v1._next = _v1, _v2
_vues = dx._vues_du_plan(_PlanFake(_v_feuille))
assert [v["nom"] for v in _vues] == ["Vue de mise en plan2", "Vue en coupe A-A"], _vues
assert "_cast_typed" in _src and "IDrawingDoc" in _src, "cast IDrawingDoc requis (§160 terrain V159 : 0 vue)"
print("I OK vues : feuille écartée, 2 vues modèle traversées via IDrawingDoc")

# J) §161 : repli GetViews si la chaîne GetFirstView ne donne que la feuille.
class _PlanGetViews:
    def __init__(self, feuille, vues_modeles):
        self._feuille = feuille
        self._vm = vues_modeles

    def GetFirstView(self):
        return self._feuille

    def GetViews(self):
        return [[self._feuille, self._vm[0]], [self._vm[1]]]


_f2 = _VueFake("Feuille1", None)
_m1 = _VueFake("VueA", _ref_modele)
_m2 = _VueFake("VueB", _ref_modele)
_j2 = _JournalCap()
_vues_j = dx._vues_du_plan(_PlanGetViews(_f2, [_m1, _m2]), _j2)
assert [v["nom"] for v in _vues_j] == ["VueA", "VueB"], (_vues_j, _j2.lignes)
assert any("GetViews" in l for l in _j2.lignes), _j2.lignes
print("J OK repli GetViews : vues modèle retrouvées, tentatives journalisées")

# K) §162 : « Default » refusé -> nom de la configuration active, échecs journalisés.
class _ExtConfig:
    def DimXpertManager(self, nom, creer):
        if nom == "MaConfig":
            return _SchemaDX(_PartDX(1, [_FeatDX("Cylinder1", 1, 1)]))
        return None


class _DocConfig:
    Extension = _ExtConfig()

    def GetActiveConfiguration(self):
        return types.SimpleNamespace(Name="MaConfig")


_j = _JournalCap()
_schema, _partie = dx._manager_dimxpert(_DocConfig(), _j)
assert _partie is not None and _partie.GetFeatureCount() == 1, _j.lignes
assert any("manager[" in l for l in _j.lignes), _j.lignes
assert any("obtenus" in l for l in _j.lignes), _j.lignes
print("K OK manager : repli nom de configuration, chaque tentative journalisée")

# L) §163 : sans activation le manager rend None ; après ActivateDoc3 il répond.
class _EtatActivation:
    actif = False


class _ExtGate:
    def DimXpertManager(self, nom, creer):
        if not _EtatActivation.actif:
            return None
        return _SchemaDX(_PartDX(0, [_FeatDX("Cylinder1", 1, 2)]))


class _DocGate:
    Extension = _ExtGate()

    def GetTitle(self):
        return "pièce test 2.SLDPRT"

    def GetPathName(self):
        return "C:\\plans\\pièce test 2.SLDPRT"


class _SwGate:
    def ActivateDoc3(self, chemin, silent, opt, e1, e2):
        _EtatActivation.actif = True
        return _DocGate()

    def GetActiveDoc(self):
        return _DocGate() if _EtatActivation.actif else None

    @property
    def ActiveDoc(self):
        return _DocGate() if _EtatActivation.actif else None


# _app_typee est indisponible en sandbox (pas de TLB SW) : le repli
# ActivateDoc2 est exercé via un faux sw qui l'expose.
class _SwGate2(_SwGate):
    def ActivateDoc2(self, titre):
        _EtatActivation.actif = True
        return True


_EtatActivation.actif = False
_j = _JournalCap()
_ok, _nb = dx.appliquer_schema_dans_modele(_DocGate(), _j, _SwGate2())
assert _ok and _nb == 1, _j.lignes
assert any("activation" in l for l in _j.lignes), _j.lignes
print("L OK activation du modèle avant manager (add-in attaché)")

print("OK dimxpert154")
