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
_ok, _pb, _sus = ag.validate_llm_reply(
    "Le filetage M6x1.0 n'a pas de longueur cotée, et le taraudage "
    "M4x0.7 manque de profondeur. Le datum A n'est pas déclaré. "
    "La cote de 3.5 mm dans « Vue en coupe A-A » a un double symbole "
    "et le chanfrein C0.8 est absent.", RAPPORT)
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
_ok, _pb, _sus = ag.validate_llm_reply(
    "La cote de 3,5 mm est en double Ø.", RAPPORT)
assert _ok, (_pb, _sus)
# Zéros finaux + espace insécable fine : « 3.50<insécable>mm » -> accepté.
_ok, _pb, _sus = ag.validate_llm_reply(
    "La cote de 3.50 mm est en double Ø.", RAPPORT)
assert _ok, (_pb, _sus)
print("G4 OK normalisation : virgule décimale, zéros finaux, espaces insécables")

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

print("OK alice_guard")
