# -*- coding: utf-8 -*-
"""Garde-fou d'affichage (alice_guard) : le texte du modèle n'est affiché
que s'il ne cite que des éléments présents dans le rapport déterministe.
Python pur, sans écran. Cas demandés :

- texte citant uniquement des éléments du rapport -> accepté
- texte citant une cote absente du plan -> rejeté, liste déterministe affichée
- texte citant un datum inexistant -> rejeté
- « 3,5 mm » alors que le rapport contient 3.5 -> accepté
- « tout va bien » alors que le rapport contient des erreurs -> rejeté
- Ollama injoignable -> liste déterministe affichée, pas de plantage
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alice_guard as ag

# Python pur : le garde-fou ne doit importer ni tkinter ni customtkinter.
_src = open(
    os.path.join(os.path.dirname(__file__), "..", "alice_guard.py"),
    encoding="utf-8").read()
assert not re.search(r"(?m)^\s*(?:import|from)\s+\S*tkinter", _src)
print("G0 OK garde-fou : Python pur (aucun import GUI)")

RAPPORT = {"findings": [
    {"severity": "error", "rule": "THREAD_LENGTH_MISSING",
     "message": "La longueur du filetage M6x1.0 n'est pas cotée sur le plan."},
    {"severity": "error", "rule": "MACHINING_DEPTH_MISSING",
     "message": "Pour le taraudage M4x0.7 il manque la profondeur Z."},
    {"severity": "error", "rule": "GTOL_MISSING_DATUM_DECLARATION",
     "message": "Le datum A est utilisé sans déclaration."},
    {"severity": "error", "rule": "DOUBLE_DIAMETER_SYMBOL",
     "message": "Cote en double Ø sur 3.5 mm dans « Vue en coupe A-A »."},
    {"severity": "warning", "rule": "CHAMFER_DIMENSION_MISSING",
     "message": "Il manque la cote du chanfrein C0.8 sur le plan."},
]}

# 1) Texte citant uniquement des éléments du rapport -> accepté.
#    (Une phrase par finding : chaque élément couvert porte sa polarité.)
_TEXTE_FIDELE = (
    "Le filetage M6x1.0 n'a pas de longueur cotée. "
    "Le taraudage M4x0.7 manque de profondeur. "
    "Le datum A n'est pas déclaré. "
    "La cote de 3.5 mm dans « Vue en coupe A-A » a un double symbole. "
    "Le chanfrein C0.8 est absent.")
_ok, _pb, _sus = ag.validate_llm_reply(_TEXTE_FIDELE, RAPPORT)
assert _ok and not _pb and not _sus, (_pb, _sus)
print("G1 OK texte fidèle au rapport : accepté")

# 2) Cote absente du plan -> rejeté, liste déterministe affichée à la place.
_ok, _pb, _sus = ag.validate_llm_reply(
    "La cote de 12,5 mm est fausse, zamboulinet.", RAPPORT)
assert not _ok and any("12,5" in s for s in _sus), (_pb, _sus)
_aff = ag.rediger_avis(
    RAPPORT, lambda lignes: "La cote de 12,5 mm est fausse, zamboulinet.")
assert _aff.startswith("La relecture automatique a été écartée"), _aff
assert "THREAD_LENGTH_MISSING" in _aff and "zamboulinet" not in _aff
assert "12,5" in _aff  # l'élément suspect est nommé dans l'en-tête de rejet
print("G2 OK cote absente : rejeté, liste déterministe affichée")

# 3) Datum inexistant -> rejeté.
_ok, _pb, _sus = ag.validate_llm_reply(
    "Il faut ajouter le datum C sur le plan.", RAPPORT)
assert not _ok and any("datum C" in s for s in _sus), (_pb, _sus)
print("G3 OK datum inexistant : rejeté")

# 4) Virgule décimale : « 3,5 mm » pour 3.5 au rapport -> accepté.
#    (Texte complet couvrant tous les findings : l'intention du cas —
#    la virgule ne doit pas être rejetée — est inchangée ; un texte ne
#    citant que cette cote serait désormais rejeté pour omission, cf. H3.)
_ok, _pb, _sus = ag.validate_llm_reply(
    _TEXTE_FIDELE.replace("3.5 mm", "3,5 mm"), RAPPORT)
assert _ok, (_pb, _sus)
# Zéros finaux + espace insécable fine : « 3.50<insécable>mm » -> accepté.
_ok, _pb, _sus = ag.validate_llm_reply(
    _TEXTE_FIDELE.replace("3.5 mm", "3.50 mm"), RAPPORT)
assert _ok, (_pb, _sus)
print("G4 OK normalisation : virgule décimale, zéros finaux, espaces insécables")

# N1) Normalisation unitaire directe (indépendante de la couverture) :
#     « 3,5 » et « 3.50 » produisent la même valeur que « 3.5 ».
assert ag._norm_nombre("3,5") == ag._norm_nombre("3.5") == "3.5"
assert ag._norm_nombre("3.50") == ag._norm_nombre("3.5")
assert ag._norm_nombre("10.00") == ag._norm_nombre("10,0") == "10"
assert ag._norm_nombre("0,8") == ag._norm_nombre("0.80") == "0.8"
assert ag._norm_filetage("M6 × 1,0") == ag._norm_filetage("M6x1.0") == "m6x1"
assert ag._norm_filetage("M4X0,70") == ag._norm_filetage("m4x0.7")
print("N1 OK normalisation unitaire : 3,5 == 3.50 == 3.5")

# 5) « Tout va bien » alors que le rapport contient des erreurs -> rejeté.
_ok, _pb, _sus = ag.validate_llm_reply(
    "Tout va bien, aucune erreur détectée sur ce plan, impeccable.",
    RAPPORT)
assert not _ok and _pb, (_pb, _sus)
_aff = ag.rediger_avis(
    RAPPORT, lambda lignes: "Tout va bien, aucune erreur détectée.")
assert _aff.startswith("La relecture automatique a été écartée"), _aff
print("G5 OK tout-va-bien sur rapport en erreur : rejeté")

# 6) Ollama injoignable -> liste déterministe, pas de plantage.
def _ollama_ko(lignes):
    raise RuntimeError("Impossible de joindre Ollama")

_aff = ag.rediger_avis(RAPPORT, _ollama_ko)
assert _aff.startswith("Relecture IA indisponible"), _aff
assert "Erreur — THREAD_LENGTH_MISSING" in _aff, _aff
print("G6 OK Ollama injoignable : liste déterministe, aucune exception")

# 7) Mode « sans IA » : liste déterministe seule, triée par sévérité.
_lignes = ag.lignes_deterministes(RAPPORT)
assert ag.rediger_avis(RAPPORT, None) == "\n".join(_lignes)
assert _lignes[-1].startswith("Avertissement"), _lignes
assert sum(l.startswith("Erreur") for l in _lignes) == 4, _lignes
print("G7 OK sans IA : liste déterministe triée par sévérité")

# 8) Filetage inventé et règle inventée -> rejetés.
_ok, _pb, _sus = ag.validate_llm_reply(
    "Le filetage M8x1.25 est absent du plan.", RAPPORT)
assert not _ok and any("M8" in s for s in _sus), (_pb, _sus)
_ok, _pb, _sus = ag.validate_llm_reply(
    "La règle INVENTED_RULE_XYZ signale un problème.", RAPPORT)
assert not _ok and "INVENTED_RULE_XYZ" in _sus, (_pb, _sus)
print("G8 OK filetage et code de règle inventés : rejetés")

# 9) La liste déterministe elle-même passe la validation (auto-cohérence).
_ok, _pb, _sus = ag.validate_llm_reply("\n".join(_lignes), RAPPORT)
assert _ok, (_pb, _sus)
print("G9 OK liste déterministe : auto-validée")

# 10) Aucune erreur/avertissement au rapport : message déterministe,
#     le modèle n'est même pas appelé.
_aff = ag.rediger_avis({"findings": [
    {"severity": "info", "rule": "COAXIAL_GROUPING_APPLIED",
     "message": "5 faces cylindriques regroupées."}]}, _ollama_ko)
assert _aff == ag.MESSAGE_AUCUNE_ERREUR, _aff
print("G10 OK rapport sans erreur : message déterministe, modèle non appelé")

# ---------------------------------------------------------------------------
# H) Reproductions de l'utilisateur : omission et contradiction, pas seulement
#    invention. La couverture et la polarité doivent les rejeter.
# ---------------------------------------------------------------------------

# H1) Polarité : « Le chanfrein C0.8 est bien coté » alors que le finding
#     dit qu'il manque -> rejeté.
_ok, _pb, _sus = ag.validate_llm_reply(
    _TEXTE_FIDELE.replace("Le chanfrein C0.8 est absent.",
                          "Le chanfrein C0.8 est bien coté."), RAPPORT)
assert not _ok and any("CHAMFER_DIMENSION_MISSING" in p for p in _pb), (_pb, _sus)
print("H1 OK polarité inversée (manque nié près de l'élément) : rejeté")

# H2) Affirmation fausse sur élément réel : « La cote de 3.5 mm est fausse
#     dans la vue de dessus » alors que le finding parle d'un double Ø ->
#     rejeté (polarité inversée dans l'autre sens).
_ok, _pb, _sus = ag.validate_llm_reply(
    _TEXTE_FIDELE.replace(
        "La cote de 3.5 mm dans « Vue en coupe A-A » a un double symbole.",
        "La cote de 3.5 mm est fausse dans la vue de dessus."), RAPPORT)
assert not _ok and any("DOUBLE_DIAMETER_SYMBOL" in p for p in _pb), (_pb, _sus)
print("H2 OK affirmation fausse sur valeur réelle : rejeté")

# H3) Omission : une seule erreur citée sur cinq, avec conclusion
#     « sinon je ne détecte pas d'autres erreurs » -> rejeté, findings
#     non couverts listés.
_ok, _pb, _sus = ag.validate_llm_reply(
    "Le filetage M6x1.0 n'a pas de longueur cotée. "
    "Sinon, je ne détecte pas d'autres erreurs.", RAPPORT)
assert not _ok, (_pb, _sus)
_joined = " ".join(_pb)
assert "finding non couvert" in _joined and "CHAMFER_DIMENSION_MISSING" in _joined \
    and "MACHINING_DEPTH_MISSING" in _joined, _pb
_aff = ag.rediger_avis(
    RAPPORT,
    lambda lignes: "Le filetage M6x1.0 n'a pas de longueur cotée. "
                   "Sinon, je ne détecte pas d'autres erreurs.")
assert _aff.startswith("La relecture automatique a été écartée"), _aff
print("H3 OK omission (1 erreur sur 5 citée) : rejeté, non-couverts listés")

# H4) « Sans » devant problème/erreur ne compte pas comme marqueur de
#     manque : « est bien coté sans problème » sur un finding de manque
#     -> rejeté. (« sans déclaration » reste un marqueur : cf. G9.)
_ok, _pb, _sus = ag.validate_llm_reply(
    _TEXTE_FIDELE.replace("Le chanfrein C0.8 est absent.",
                          "Le chanfrein C0.8 est bien coté sans problème."),
    RAPPORT)
assert not _ok and any("CHAMFER_DIMENSION_MISSING" in p for p in _pb), (_pb, _sus)
print("H4 OK « coté sans problème » sur finding de manque : rejeté")

# H5) Intégration sur le vrai rapport de la pièce test 2 (entrée golden
#     rejouée par analyze_drawing) : la liste déterministe est acceptée,
#     une seule ligne citée est rejetée pour omission.
import json as _json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import analyze_drawing as _ad

_racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_donnees = _json.loads(open(os.path.join(
    _racine, "tests", "golden", "piece-test-2_entree.json"),
    encoding="utf-8").read())
_rapport_reel = _ad.analyze_drawing(_donnees)
_lignes_reelles = ag.lignes_deterministes(_rapport_reel)
_ok, _pb, _sus = ag.validate_llm_reply("\n".join(_lignes_reelles), _rapport_reel)
assert _ok, (_pb, _sus)
_ok, _pb, _sus = ag.validate_llm_reply(_lignes_reelles[0], _rapport_reel)
assert not _ok and any("finding non couvert" in p for p in _pb), (_pb, _sus)
print("H5 OK rapport réel pièce test 2 : lignes acceptées, omission rejetée")

# §314 (terrain run-312) : angles jamais lus comme des mm (« cote
# 2356.19 mm » = 135°), localisation à 1 datum acceptée (cadres des
# plans manuels), Ø de zone jamais crié sur preuve vide, Ø/positions
# portés par un tableau = cotés (gabarits 3511/3521).
assert _ad._dim_value_mm({"system_value": 2.356194490192345,
                          "dimension_type_code": 3}) is None
assert _ad._dim_value_mm({"system_value": 2.356194490192345,
                          "dimension_type_code": 10}) is None
assert _ad._dim_value_mm({"system_value": 0.7853981633974483,
                          "model_dimension_type_code": 1}) is None
assert abs(_ad._dim_value_mm({"system_value": 0.06,
                              "dimension_type_code": 2}) - 60.0) < 1e-9
assert abs(_ad._dim_value_mm({"system_value": 0.06}) - 60.0) < 1e-9


def _gtol314(_sym, _datums, _raw):
    _parts = {"frame_symbol_1": _sym, "tol_1": "0.05", "raw_text": _raw}
    for _i, _d in enumerate(_datums, 1):
        _parts[f"datum_{_i}"] = _d
    return {"view": "V", "target_desc": "Ø10.00 mm",
            "target_surface_type": "cylindrical", "parts": _parts}


_, _f314 = _ad._analyze_gtols_and_datums({
    "gdt_evidence": {"datums": [{"label": "A"}], "gtols": [
        _gtol314("POSI", ["A"], "")]}})
assert not any(f["rule"] == "GTOL_POSITION_INCOMPLETE_DATUMS"
               for f in _f314), _f314
assert not any(f["rule"] == "GTOL_MISSING_DIAMETER_ZONE"
               for f in _f314), _f314
_, _f314 = _ad._analyze_gtols_and_datums({
    "gdt_evidence": {"datums": [], "gtols": [
        _gtol314("POSI", [], "")]}})
assert any(f["rule"] == "GTOL_POSITION_INCOMPLETE_DATUMS"
           for f in _f314), _f314
_, _f314 = _ad._analyze_gtols_and_datums({
    "gdt_evidence": {"datums": [{"label": "A"}], "gtols": [
        _gtol314("POSI", ["A"], "0.05")]}})
assert any(f["rule"] == "GTOL_MISSING_DIAMETER_ZONE"
           for f in _f314), _f314

_donnees314 = {
    "dimensions": [], "notes": [],
    "model_geometry_evidence": {
        "cylindrical_faces": [
            {"diameter_mm": 17.0, "source_feature_name": "Perçage17",
             "source_feature_type": "HoleWzd", "origin_mm": [10.0, 20.0, 0.0],
             "axis": [0.0, 0.0, 1.0]}],
        "planar_faces": [], "toroidal_faces": [], "conical_faces": [],
        "model_cosmetic_threads": [],
    },
    "gdt_evidence": {"datums": [], "gtols": [], "drawing_tables": [
        {"view": "V1", "text": "REPERE POSITION X POSITION Y TAILLE "
                               "A1 98,26 34,08 Ø17 A TRAVERS TOUT"}],
        "sheet_format_notes": []},
}
_rep314 = _ad.analyze_drawing(_donnees314)
assert not any(f.get("rule") == "CYLINDER_DIAMETER_MISSING"
               for f in _rep314["findings"]), _rep314["findings"]
_donnees314["gdt_evidence"]["drawing_tables"] = []
_rep314 = _ad.analyze_drawing(_donnees314)
assert any(f.get("rule") == "CYLINDER_DIAMETER_MISSING"
           for f in _rep314["findings"]), _rep314["findings"]
print("H6 OK §314 : angles ≠ mm, POSI 1 datum, Ø zone sur preuve vide "
      "tu, Ø en tableau = coté")

# §315 (terrain run-312) : motif circulaire de centre décalé (4111 :
# pitch Ø59,1/120°), profondeur de filetage en texte de callout
# (3533 « M6-6H ↧12 »), notation chanfrein en note (4161 « C0.5 »).
import math as _math315

_ctr315 = (10.0, 5.0)
_faces315 = []
for _a315 in (0.4, 0.4 + 2 * _math315.pi / 3, 0.4 + 4 * _math315.pi / 3):
    _faces315.append({
        "diameter_mm": 4.2, "source_feature_name": "PerçageM4",
        "source_feature_type": "HoleWzd",
        "origin_mm": [_ctr315[0] + 29.55 * _math315.cos(_a315),
                      _ctr315[1] + 29.55 * _math315.sin(_a315), 0.0],
        "axis": [0.0, 0.0, 1.0]})
_donnees315 = {
    "dimensions": [{"system_value": 0.0591, "diametric": True,
                    "dimension_type_code": 6,
                    "display_text_parts": {"prefix": "Ø"}}],
    "notes": [],
    "model_geometry_evidence": {
        "cylindrical_faces": _faces315,
        "planar_faces": [], "toroidal_faces": [], "conical_faces": [],
        "model_cosmetic_threads": [],
        "bounding_box": {"min_mm": [-40.0, -46.0, 0.0],
                         "max_mm": [40.0, 46.0, 14.0]},
    },
    "gdt_evidence": {"datums": [], "gtols": [], "drawing_tables": [],
                     "sheet_format_notes": []},
}
_rep315 = _ad.analyze_drawing(_donnees315)
assert not any(f.get("rule") == "HOLE_POSITION_MISSING"
               for f in _rep315["findings"]), _rep315["findings"]
_donnees315["dimensions"] = []
_rep315 = _ad.analyze_drawing(_donnees315)
assert any(f.get("rule") == "HOLE_POSITION_MISSING"
           for f in _rep315["findings"]), _rep315["findings"]

assert _ad._note_thread_profs118(
    ["2 x Ø 5 ↧ 17 M6-6H ↧ 12"]).get("M6") == [12.0]

_donnees315b = {
    "dimensions": [], "notes": [{"text": "0,5 × 45° (tous les chanfreins)"}],
    "model_geometry_evidence": {
        "cylindrical_faces": [], "planar_faces": [], "toroidal_faces": [],
        "conical_faces": [{
            "source_feature_type": "Chamfer",
            "source_feature_name": "Chanfrein1",
            "axis": [0.0, 0.0, 1.0], "half_angle_rad": 0.7853981633974483,
            "reference_radius_mm": 10.0,
            "face_box_size_mm": [8.0, 8.0, 0.5]}],
        "model_cosmetic_threads": [],
    },
    "gdt_evidence": {"datums": [], "gtols": [], "drawing_tables": [],
                     "sheet_format_notes": []},
}
_rep315b = _ad.analyze_drawing(_donnees315b)
assert not any(f.get("rule") == "CHAMFER_DIMENSION_MISSING"
               for f in _rep315b["findings"]), _rep315b["findings"]
_donnees315b["notes"] = []
_rep315b = _ad.analyze_drawing(_donnees315b)
assert any(f.get("rule") == "CHAMFER_DIMENSION_MISSING"
           for f in _rep315b["findings"]), _rep315b["findings"]

_probe315 = open("solidworks_probe.py", encoding="utf-8").read()
assert '"text": 0' in _probe315, "§315 : partie texte 0 non lue par le probe"
print("H7 OK §315 : centre de motif, ↧ en texte de cote, chanfrein en "
      "note, partie texte 0 lue")

# §316 (crash terrain réel, traceback utilisateur) : la garde §314
# rend None pour une cote chanfrein/angulaire — le consommateur Q5
# des profondeurs filetées faisait None - float. La cote type10 est
# EN TÊTE de liste : l'ancien code plantait sur la 1re itération.
_donnees316 = {
    "dimensions": [
        {"system_value": 0.7853981633974483, "dimension_type_code": 10,
         "display_text_parts": {}},
        {"system_value": 0.008, "dimension_type_code": 2,
         "display_text_parts": {}},
    ],
    "notes": [],
    "model_geometry_evidence": {
        "cylindrical_faces": [{
            "diameter_mm": 3.3,
            "source_feature_name": "Trou taraudé M4",
            "source_feature_type": "CosmeticThread",
            "axis": [0.0, 0.0, 1.0], "origin_mm": [10.0, 10.0, 0.0],
            "face_box_size_mm": [3.3, 3.3, 12.0]}],
        "planar_faces": [], "toroidal_faces": [], "conical_faces": [],
        "model_cosmetic_threads": [
            {"designation_raw": "M4x0.7", "blind_depth_mm": 8.0}],
        "bounding_box": {"min_mm": [0.0, 0.0, 0.0],
                         "max_mm": [20.0, 20.0, 20.0],
                         "size_xyz_mm": [20.0, 20.0, 20.0]},
    },
    "gdt_evidence": {"datums": [], "gtols": [], "drawing_tables": [],
                     "sheet_format_notes": []},
}
_rep316 = _ad.analyze_drawing(_donnees316)  # ne doit pas lever
assert any(f.get("rule") == "MACHINING_DEPTH_MISSING"
           for f in _rep316["findings"]), _rep316["findings"]
print("H8 OK §316 : cote chanfrein dans le pool Q5 — aucun crash, "
      "profondeur toujours signalée")

print("OK alice_guard")
