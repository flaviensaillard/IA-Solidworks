"""Deterministic, provenance-carrying standards resolution.

The only rule set implemented here is ISO 2768-1:1989, dimensional class m,
for eligible linear and angular dimensions. Values are normalized from the two
user-selected secondary sources cited below; they were cross-checked against
each other, not verified against an official copy of the ISO text. No normative
paragraphs or full table reproductions are stored here.
"""

from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Any

from .iso2768_2 import class_k_source_provenance

ISO_2768_1_1989 = "ISO 2768-1:1989"
ISO_2768_2_1989 = "ISO 2768-2:1989"
ISO_2768_PROFILE_ID = "ISO 2768-mK:1989"
DEFAULT_UNVERSIONED_EDITION = "1989"
PROJECT_DEFAULT_STANDARD_NOTE = "ISO 2768 mK"
PROJECT_DEFAULT_STANDARD_NOTE_PROVENANCE = (
    "Valeur par défaut du projet confirmée par l'utilisateur : tous les dessins de ce projet "
    "comportent ISO 2768 mK. Cette valeur n'est pas extraite du rapport natif courant."
)
PROJECT_DEFAULT_STANDARD_NOTE_WARNING = (
    "La désignation ISO 2768 mK provient de la valeur par défaut du projet; "
    "elle n'a pas été extraite du rapport natif courant."
)

SOURCE_URLS = [
    "https://www.h7g6.fr/data/article/35/les-tolerances-generales",
    "https://fr.eurotools.eu/dictionnaire-des-termes/les-bases-de-la-norme-de-tolerance-generale-iso-2768-mk/",
]
SOURCE_PROVENANCE = {
    "source_type": "secondary_sources_selected_by_user",
    "verification_status": "tables_cross_checked_between_secondary_sources_not_verified_against_official_iso_text",
    "urls": SOURCE_URLS,
}

_ISO_2768_MARKER = re.compile(r"(?<![A-Z0-9])ISO\s*2768", re.IGNORECASE)
_GENERAL_TOLERANCE_CONTEXT = re.compile(
    r"\b(?:GENERAL\s+TOLERANCE(?:S)?|TOL[ÉE]RANCE(?:S)?\s+G[ÉE]N[ÉE]RALE(?:S)?)\b",
    re.IGNORECASE,
)
_PROFILE_PAIR_AFTER_MARKER = re.compile(
    r"\s*(?:[-‐‑‒–—]\s*)?([A-Z])\s*([A-Z])(?![A-Z0-9])",
    re.IGNORECASE,
)
_YEAR_AFTER_PROFILE = re.compile(r"\s*(?:(?:[:/]\s*)|(?:[-‐‑‒–—]\s*)|\s+)(\d{4})(?!\d)")
_MALFORMED_EDITION_AFTER_PROFILE = re.compile(r"\s*[:/]\s*(?!\d{4}(?!\d))")

# Table 1, linear dimensions, class m. Interval endpoints intentionally mirror
# the source rows: the upper endpoint belongs to each row; the next row is open
# at that shared endpoint. Do not merge the equal-tolerance 0.5–3 and >3–6 rows:
# separate IDs make the selected interval auditable.
_LINEAR_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-0.5-3",
        "lower": 0.5,
        "lower_inclusive": True,
        "upper": 3.0,
        "magnitude": 0.1,
        "range": "0.5 ≤ l ≤ 3 mm",
        "notation": "±0.1 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-3-6",
        "lower": 3.0,
        "lower_inclusive": False,
        "upper": 6.0,
        "magnitude": 0.1,
        "range": "3 < l ≤ 6 mm",
        "notation": "±0.1 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-6-30",
        "lower": 6.0,
        "lower_inclusive": False,
        "upper": 30.0,
        "magnitude": 0.2,
        "range": "6 < l ≤ 30 mm",
        "notation": "±0.2 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-30-120",
        "lower": 30.0,
        "lower_inclusive": False,
        "upper": 120.0,
        "magnitude": 0.3,
        "range": "30 < l ≤ 120 mm",
        "notation": "±0.3 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-120-400",
        "lower": 120.0,
        "lower_inclusive": False,
        "upper": 400.0,
        "magnitude": 0.5,
        "range": "120 < l ≤ 400 mm",
        "notation": "±0.5 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-400-1000",
        "lower": 400.0,
        "lower_inclusive": False,
        "upper": 1000.0,
        "magnitude": 0.8,
        "range": "400 < l ≤ 1000 mm",
        "notation": "±0.8 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-1000-2000",
        "lower": 1000.0,
        "lower_inclusive": False,
        "upper": 2000.0,
        "magnitude": 1.2,
        "range": "1000 < l ≤ 2000 mm",
        "notation": "±1.2 mm",
    },
    {
        "id": "ISO2768-1-1989-T1-M-LINEAR-2000-4000",
        "lower": 2000.0,
        "lower_inclusive": False,
        "upper": 4000.0,
        "magnitude": 2.0,
        "range": "2000 < l ≤ 4000 mm",
        "notation": "±2.0 mm",
    },
)

# Table 2, angular dimensions, class m. Each threshold is selected from the
# length of the shorter side, never from the nominal angle itself. Angular
# deviations are stored in arcminutes here and converted to degrees only in
# the normalized DrawingDigest value.
_ANGULAR_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "ISO2768-1-1989-T2-M-ANGLE-SIDE-0-10",
        "upper": 10.0,
        "arcminutes": None,
        "magnitude_degrees": 1.0,
        "range": "shorter side ≤ 10 mm",
        "notation": "±1°",
    },
    {
        "id": "ISO2768-1-1989-T2-M-ANGLE-SIDE-10-50",
        "upper": 50.0,
        "arcminutes": 30,
        "magnitude_degrees": 0.5,
        "range": "10 < shorter side ≤ 50 mm",
        "notation": "±30′",
    },
    {
        "id": "ISO2768-1-1989-T2-M-ANGLE-SIDE-50-120",
        "upper": 120.0,
        "arcminutes": 20,
        "magnitude_degrees": 1.0 / 3.0,
        "range": "50 < shorter side ≤ 120 mm",
        "notation": "±20′",
    },
    {
        "id": "ISO2768-1-1989-T2-M-ANGLE-SIDE-120-400",
        "upper": 400.0,
        "arcminutes": 10,
        "magnitude_degrees": 1.0 / 6.0,
        "range": "120 < shorter side ≤ 400 mm",
        "notation": "±10′",
    },
    {
        "id": "ISO2768-1-1989-T2-M-ANGLE-SIDE-OVER-400",
        "upper": None,
        "arcminutes": 5,
        "magnitude_degrees": 1.0 / 12.0,
        "range": "shorter side > 400 mm",
        "notation": "±5′",
    },
)

_LINEAR_KINDS = {"linear", "diameter", "depth"}
_SUPPORTED_KINDS = _LINEAR_KINDS | {"angle"}
_INDIVIDUAL_TOLERANCE_TYPES = {2, 3, 4, 5, 6, 7, 8, 9}


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _extract_declarations(text: str, *, source: str, note_id: str | None = None) -> list[dict[str, Any]]:
    """Extract ISO 2768 profile-like declarations without treating loose text as a match."""
    declarations: list[dict[str, Any]] = []
    for marker in _ISO_2768_MARKER.finditer(text):
        pair = _PROFILE_PAIR_AFTER_MARKER.match(text, marker.end())
        base: dict[str, Any] = {
            "source": source,
            "note_id": note_id,
            "status": "unparsed",
        }
        if pair is None:
            base["text"] = text[marker.start() : marker.end()]
            base["reason"] = (
                "Une mention ISO 2768 est présente, mais sa classe n'est pas lisible "
                "dans la notation prise en charge."
            )
            declarations.append(base)
            continue

        suffix = text[pair.end() :]
        year_match = _YEAR_AFTER_PROFILE.match(suffix)
        if year_match is not None:
            explicit_year: int | None = int(year_match.group(1))
            declaration_end = pair.end() + year_match.end()
        elif _MALFORMED_EDITION_AFTER_PROFILE.match(suffix) is not None:
            base["text"] = text[marker.start() : pair.end()]
            base["reason"] = "Le suffixe d'édition de la mention ISO 2768 est incomplet ou illisible."
            declarations.append(base)
            continue
        else:
            explicit_year = None
            declaration_end = pair.end()

        dimension_class = pair.group(1).lower()
        geometric_class = pair.group(2).upper()
        base.update(
            {
                "status": "parsed",
                "dimension_class": dimension_class,
                "geometric_class": geometric_class,
                "explicit_edition": None if explicit_year is None else str(explicit_year),
                "text": text[marker.start() : declaration_end].strip(),
            }
        )
        declarations.append(base)
    return declarations


def _profile_resolution(digest: dict[str, Any]) -> dict[str, Any]:
    drawing = digest.get("drawing") if isinstance(digest.get("drawing"), dict) else {}
    declarations: list[dict[str, Any]] = []

    standard_note = drawing.get("standard_note")
    standard_note_source = drawing.get("standard_note_source")
    if (
        standard_note_source != "detected_notes"
        and isinstance(standard_note, str)
        and standard_note.strip()
    ):
        declaration_source = (
            "project_default" if standard_note_source == "project_default" else "drawing.standard_note"
        )
        declarations.extend(_extract_declarations(standard_note, source=declaration_source))

    notes = digest.get("notes")
    unreadable_note_ids: list[str] = []
    if isinstance(notes, list):
        for note in notes:
            if not isinstance(note, dict):
                continue
            text = note.get("text")
            note_id = note.get("note_id") if isinstance(note.get("note_id"), str) else None
            if text is None:
                if note_id is not None:
                    unreadable_note_ids.append(note_id)
                continue
            if not isinstance(text, str) or not text.strip():
                continue
            matches = _extract_declarations(text, source="notes", note_id=note_id)
            if matches:
                view_kind = note.get("view_kind")
                has_general_context = (
                    view_kind in {"title_block", "sheet"}
                    or _GENERAL_TOLERANCE_CONTEXT.search(text) is not None
                    or (view_kind is None and digest.get("origin") != "solidworks_extractor")
                )
                for match in matches:
                    if not has_general_context:
                        match["status"] = "untrusted"
                        match["reason"] = (
                            "La note mentionne ISO 2768, mais sa localisation ou son texte "
                            "ne confirme pas qu'il s'agit d'une désignation générale du dessin."
                        )
                    elif note.get("status") not in {None, "returned"}:
                        match["status"] = "untrusted"
                        match["reason"] = (
                            "La note contenant la désignation ISO 2768 n'a pas un statut "
                            "d'extraction confirmé."
                        )
            declarations.extend(matches)

    source_report = digest.get("source_report")
    note_scan_status = source_report.get("note_scan_status") if isinstance(source_report, dict) else None
    note_scan_incomplete = (
        note_scan_status in {"partial", "not_requested"}
        or (isinstance(source_report, dict) and source_report.get("notes_requested") is False)
        or (isinstance(source_report, dict) and source_report.get("notes_field_present") is False)
        or (
            isinstance(source_report, dict)
            and note_scan_status is None
            and source_report.get("notes_requested") is not True
        )
    )
    note_declarations = [item for item in declarations if item.get("source") == "notes"]
    note_ids = sorted({item["note_id"] for item in note_declarations if isinstance(item.get("note_id"), str)})

    metadata: dict[str, Any] = {
        "status": "not_found",
        "profile_id": None,
        "standard": None,
        "edition": None,
        "dimension_class": None,
        "geometric_class": None,
        "source_note_ids": note_ids,
        "declarations": declarations,
        "data_provenance": deepcopy(SOURCE_PROVENANCE),
    }

    if not declarations:
        if note_scan_incomplete or not isinstance(notes, list):
            metadata["status"] = "unresolved"
            metadata["reason"] = (
                "Le parcours des notes n'est pas confirmé comme complet; l'absence "
                "d'une note ISO 2768 ne peut pas être établie."
            )
            return metadata
        if unreadable_note_ids:
            metadata["status"] = "unresolved"
            metadata["reason"] = (
                "Au moins une note n'a pas de texte lisible ("
                + ", ".join(sorted(set(unreadable_note_ids)))
                + "); l'absence d'une désignation ISO 2768 ne peut pas être établie."
            )
            return metadata
        metadata["reason"] = (
            "Aucune désignation ISO 2768 exploitable n'a été détectée dans "
            "drawing.standard_note ou les notes extraites."
        )
        return metadata

    if any(item.get("status") != "parsed" for item in declarations):
        metadata["status"] = "unresolved"
        detail = next(
            (item.get("reason") for item in declarations if item.get("status") != "parsed" and item.get("reason")),
            "Une mention ISO 2768 n'a pas pu être interprétée sans ambiguïté.",
        )
        metadata["reason"] = (
            "Au moins une mention ISO 2768 est incomplète ou issue d'une note dont "
            f"l'extraction n'est pas confirmée ({detail}). Aucun profil n'est appliqué."
        )
        return metadata

    if note_declarations and note_scan_incomplete:
        metadata["status"] = "unresolved"
        metadata["reason"] = (
            "Le parcours des notes est partiel ou non demandé; la désignation générale "
            "ne peut pas être confirmée sans ambiguïté."
        )
        return metadata
    if note_declarations and unreadable_note_ids:
        metadata["status"] = "unresolved"
        metadata["reason"] = (
            "Au moins une note n'a pas de texte lisible ("
            + ", ".join(sorted(set(unreadable_note_ids)))
            + "); une désignation contradictoire ne peut pas être exclue."
        )
        return metadata

    normalized: set[tuple[str, str, str]] = set()
    for declaration in declarations:
        edition = declaration.get("explicit_edition") or DEFAULT_UNVERSIONED_EDITION
        normalized.add(
            (
                str(declaration.get("dimension_class")),
                str(declaration.get("geometric_class")),
                str(edition),
            )
        )
    if len(normalized) != 1:
        metadata["status"] = "unresolved"
        metadata["reason"] = (
            "Plusieurs désignations ISO 2768 incompatibles ont été détectées. "
            "Aucun profil n'est appliqué."
        )
        return metadata

    dimension_class, geometric_class, edition = next(iter(normalized))
    if dimension_class != "m" or geometric_class != "K" or edition != "1989":
        metadata.update(
            {
                "status": "unresolved",
                "dimension_class": dimension_class,
                "geometric_class": geometric_class,
                "edition": edition,
                "reason": (
                    "Le profil détecté n'est pas ISO 2768-mK:1989 classe dimensionnelle "
                    "m pris en charge par ce résolveur."
                ),
            }
        )
        return metadata

    metadata.update(
        {
            "status": "resolved",
            "profile_id": ISO_2768_PROFILE_ID,
            "standard": ISO_2768_1_1989,
            "edition": "1989",
            "dimension_class": "m",
            "geometric_class": "K",
            "edition_resolution": (
                "explicit_in_note"
                if any(item.get("explicit_edition") == "1989" for item in declarations)
                else "unversioned_shorthand_resolved_to_project_target_1989"
            ),
            "scope": ["linear", "diameter", "depth", "angle"],
            "out_of_scope": ["radii", "chamfers", "geometrical_class_K_in_part_1_dimension_solver"],
            "geometric_class_resolution": {
                "standard": ISO_2768_2_1989,
                "class": "K",
                "status": "resolved_from_user_confirmed_csv",
                "thresholds_status": "table_rules_resolved_and_conditional_rules_explicit",
                "applicability_status": "general_rule_only_for_features_without_individual_geometric_tolerance",
                "source_provenance": class_k_source_provenance(),
                "compliance_status": "indeterminate_without_linked_feature_geometry",
                "evaluation_limitations": [
                    "Les dimensions de référence doivent être reliées à une caractéristique physique identifiée.",
                    "Les tolérances géométriques individuelles prévalent; les cadres GTol ne sont pas remplacés par la classe K.",
                    "Une conformité géométrique réelle nécessite les mesures du modèle, non présentes dans le rapport d'annotations.",
                ],
                "reason": (
                    "Les règles tabulaires K du CSV fourni et confirmé par l'utilisateur sont résolues, avec "
                    "leurs dimensions de référence et leur priorité d'applicabilité. L'évaluation de conformité "
                    "du modèle reste indéterminée sans lien de caractéristique et mesures géométriques."
                ),
            },
            "reason": (
                "Profil reconnu pour la classe dimensionnelle m de la partie 1 et tables d'applicabilité "
                "de classe K résolues à partir du CSV fourni; la conformité géométrique réelle reste à établir."
            ),
        }
    )
    return metadata


def _unresolved(reason: str) -> dict[str, Any]:
    return {"status": "unresolved", "reason": reason}


def _not_applicable(reason: str) -> dict[str, Any]:
    return {"status": "not_applicable", "reason": reason}


def _individual_tolerance_state(
    digest: dict[str, Any], dimension: dict[str, Any]
) -> tuple[str, str | None]:
    """Return none/present/basic/unknown without guessing from missing bounds."""
    if isinstance(dimension.get("individual_tolerance"), dict):
        return "present", None
    individual_limit = dimension.get("individual_limit")
    if isinstance(individual_limit, dict) and individual_limit.get("status") == "resolved":
        return "present", None

    source_evidence = dimension.get("source_evidence")
    raw_evidence = (
        source_evidence.get("dimension_tolerance_evidence")
        if isinstance(source_evidence, dict)
        else None
    )
    if digest.get("origin") == "solidworks_extractor":
        if not isinstance(source_evidence, dict) or "dimension_tolerance_evidence" not in source_evidence:
            return "unknown", "La lecture de la tolérance individuelle n'est pas présente dans la preuve source."
        if not isinstance(raw_evidence, dict):
            return "unknown", "La preuve de lecture de la tolérance individuelle est absente ou illisible."
        type_code = raw_evidence.get("type_code")
        if isinstance(type_code, bool) or not isinstance(type_code, int):
            return (
                "unknown",
                "Le type de tolérance individuelle n'est pas lisible; la tolérance générale "
                "n'est pas substituée.",
            )
        if type_code == 0 and raw_evidence.get("status") in {"returned", "partial"}:
            if raw_evidence.get("type_read_status") not in {None, "returned"}:
                return "unknown", "La lecture du type de tolérance individuelle a échoué."
            return "none", None
        if type_code == 1:
            return "basic", None
        if type_code in _INDIVIDUAL_TOLERANCE_TYPES:
            return (
                "present",
                "Une tolérance individuelle est indiquée mais ses limites n'ont pas été normalisées.",
            )
        return (
            "unknown",
            "Le type de tolérance lu n'est pas pris en charge pour décider si la tolérance générale s'applique.",
        )

    if "individual_tolerance" in dimension:
        return "none", None
    return "unknown", "L'absence de tolérance individuelle n'est pas déclarée dans le digest."


def _select_linear_rule(value: float) -> dict[str, Any] | None:
    for rule in _LINEAR_RULES:
        lower_ok = value >= rule["lower"] if rule["lower_inclusive"] else value > rule["lower"]
        if lower_ok and value <= rule["upper"]:
            return rule
    return None


def _application_fields(individual_overrides: bool) -> dict[str, Any]:
    return {
        "applies_to_dimension": not individual_overrides,
        "application_status": "overridden_by_individual" if individual_overrides else "applies",
    }


def _provenance_fields(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "standard": ISO_2768_1_1989,
        "class": "m",
        "profile_id": ISO_2768_PROFILE_ID,
        "profile_note_ids": profile.get("source_note_ids", []),
        "profile_declarations": [
            {key: item.get(key) for key in ("source", "note_id", "text")}
            for item in profile.get("declarations", [])
        ],
        "source_provenance": deepcopy(SOURCE_PROVENANCE),
    }


def _resolve_one_dimension(
    digest: dict[str, Any], dimension: dict[str, Any], profile: dict[str, Any]
) -> dict[str, Any]:
    kind = dimension.get("measurement_kind")
    if kind not in _SUPPORTED_KINDS:
        if kind in {"radius", "chamfer"}:
            return _not_applicable(
                "Rayons et chanfreins sont explicitement exclus de cette première version."
            )
        return _not_applicable(
            "Le type de mesure est hors du périmètre linéaire/angulaire de ce résolveur."
        )

    individual_limit = dimension.get("individual_limit")
    if isinstance(individual_limit, dict) and individual_limit.get("status") == "resolved":
        return _not_applicable(
            "Une limite minimale individuelle confirmée est déjà enregistrée; la tolérance générale "
            "n'est pas substituée et aucune borne supérieure absente n'est inventée."
        )

    individual_state, individual_reason = _individual_tolerance_state(digest, dimension)
    individual_overrides = False
    if individual_state == "present":
        resolved_limit = (
            isinstance(dimension.get("individual_limit"), dict)
            and dimension["individual_limit"].get("status") == "resolved"
        )
        if dimension.get("individual_tolerance") is None and not resolved_limit:
            return _unresolved(individual_reason or "Une tolérance individuelle est présente mais non résolue.")
        # Keep the table value as a traceable baseline. For a complete two-sided
        # tolerance it supports comparison; for a one-sided confirmed limit it
        # is only a non-applicable reference and must not invent the missing side.
        individual_overrides = True
    if individual_state == "basic":
        return _not_applicable(
            "La source classe cette cote comme dimension de base; la tolérance générale "
            "de classe m n'est pas appliquée."
        )
    if individual_state == "unknown":
        return _unresolved(individual_reason or "L'état de la tolérance individuelle est inconnu.")

    role = dimension.get("role", "unknown")
    if role == "reference":
        return _not_applicable(
            "Une cote de référence n'est pas traitée comme une exigence dimensionnelle pilotante."
        )
    if role != "driving":
        return _unresolved(
            "Le rôle de la cote n'est pas confirmé comme pilotant; l'application de la "
            "tolérance générale reste indéterminée."
        )

    value = dimension.get("value")
    if not _is_finite_number(value):
        return _unresolved("La valeur nominale nécessaire à la sélection de la plage n'est pas disponible.")
    value = float(value)

    if kind in _LINEAR_KINDS:
        if dimension.get("unit") != "mm":
            return _unresolved(
                "L'unité de la cote linéaire n'est pas mm; aucune conversion implicite "
                "n'est effectuée."
            )
        if value <= 0:
            return _unresolved(
                "La valeur nominale linéaire doit être strictement positive pour "
                "sélectionner une plage."
            )
        rule = _select_linear_rule(value)
        if rule is None:
            if value < 0.5:
                return _unresolved(
                    "La dimension est inférieure à 0,5 mm; une tolérance individuelle est "
                    "requise, aucune valeur n'est extrapolée."
                )
            return _unresolved(
                "La dimension dépasse 4000 mm, hors des plages linéaires encodées; "
                "aucune extrapolation n'est effectuée."
            )
        magnitude = float(rule["magnitude"])
        return {
            "status": "resolved",
            "lower_deviation": -magnitude,
            "upper_deviation": magnitude,
            "unit": "mm",
            **_provenance_fields(profile),
            **_application_fields(individual_overrides),
            "rule_id": rule["id"],
            "rule_ref": f"ISO 2768-1:1989, tableau 1, dimensions linéaires, {rule['range']}",
            "range": rule["range"],
            "nominal_value": value,
            "nominal_unit": "mm",
            "tolerance_notation": rule["notation"],
        }

    if dimension.get("unit") != "deg":
        return _unresolved(
            "L'unité de la cote angulaire n'est pas deg; aucune conversion implicite "
            "n'est effectuée."
        )
    shorter_side = dimension.get("angular_shorter_side_length")
    if not isinstance(shorter_side, dict):
        return _unresolved(
            "La longueur du côté le plus court est manquante; la plage angulaire ne se "
            "choisit pas à partir de la seule valeur de l'angle."
        )
    side_source = shorter_side.get("source")
    if not isinstance(side_source, str) or not side_source.strip():
        return _unresolved(
            "La provenance de la longueur du côté le plus court est manquante; "
            "la cote angulaire reste non résolue."
        )
    side_value = shorter_side.get("value")
    if not _is_finite_number(side_value) or shorter_side.get("unit") != "mm":
        return _unresolved("La longueur du côté le plus court doit être une valeur finie exprimée en mm.")
    side_value = float(side_value)
    if side_value <= 0:
        return _unresolved("La longueur du côté le plus court doit être strictement positive.")
    rule = next(
        (item for item in _ANGULAR_RULES if item["upper"] is None or side_value <= item["upper"]),
        None,
    )
    if rule is None:  # Defensive: the final angular row is open-ended.
        return _unresolved("Aucune plage angulaire n'a pu être sélectionnée.")
    magnitude = round(float(rule["magnitude_degrees"]), 12)
    reference = {
        "status": "resolved",
        "lower_deviation": -magnitude,
        "upper_deviation": magnitude,
        "unit": "deg",
        **_provenance_fields(profile),
        **_application_fields(individual_overrides),
        "rule_id": rule["id"],
        "rule_ref": f"ISO 2768-1:1989, tableau 2, dimensions angulaires, {rule['range']}",
        "range": rule["range"],
        "nominal_value": value,
        "nominal_unit": "deg",
        "angular_shorter_side_length": side_value,
        "angular_shorter_side_length_unit": "mm",
        "angular_shorter_side_length_source": side_source.strip(),
        "tolerance_notation": rule["notation"],
        "angular_deviation_arcminutes": rule["arcminutes"],
    }
    source_evidence = dimension.get("source_evidence")
    if (
        isinstance(source_evidence, dict)
        and source_evidence.get("angular_shorter_side_length_input_method") == "external_sidecar"
    ):
        reference["angular_shorter_side_length_input_method"] = "external_sidecar"
    return reference


def resolve_general_tolerances(
    digest: dict[str, Any],
    *,
    use_project_default: bool = True,
) -> dict[str, Any]:
    """Return a copy of a digest with supported ISO 2768-1 references resolved.

    If a native SolidWorks report has no usable ISO declaration, the project-wide
    ISO 2768 mK default is recorded as provided configuration, never as extracted
    note text. Synthetic inputs are not given this default. Explicitly resolved
    references already present in the input are preserved. A valid individual
    tolerance keeps the general value as a comparison baseline marked
    ``applies_to_dimension: false``. Unknown roles, out-of-range values, and
    angular dimensions without the shorter side remain unresolved rather than
    inferred.
    """
    if not isinstance(digest, dict):
        raise TypeError("digest doit être un objet")
    result = deepcopy(digest)
    drawing = result.get("drawing")
    if not isinstance(drawing, dict):
        return result

    previous_profile = drawing.get("general_tolerance_profile")
    previous_reason = previous_profile.get("reason") if isinstance(previous_profile, dict) else None
    profile = _profile_resolution(result)
    notes = result.get("notes")
    has_explicit_general_tolerance_note = isinstance(notes, list) and any(
        isinstance(note, dict)
        and isinstance(note.get("text"), str)
        and _GENERAL_TOLERANCE_CONTEXT.search(note["text"]) is not None
        for note in notes
    )
    project_default_applied = False
    if (
        use_project_default
        and result.get("origin") == "solidworks_extractor"
        and drawing.get("standard_note") is None
        and drawing.get("standard_note_source") is None
        and not profile.get("declarations")
        and not has_explicit_general_tolerance_note
    ):
        drawing["standard_note"] = PROJECT_DEFAULT_STANDARD_NOTE
        drawing["standard_note_source"] = "project_default"
        drawing["standard_note_provenance"] = PROJECT_DEFAULT_STANDARD_NOTE_PROVENANCE
        profile = _profile_resolution(result)
        project_default_applied = True

    if profile.get("status") == "resolved" and drawing.get("standard_note") is None:
        # The original note remains available verbatim in notes[].text. This
        # field is the normalized designation used by the resolver.
        drawing["standard_note"] = ISO_2768_PROFILE_ID
        drawing["standard_note_source"] = "detected_notes"

    warnings = result.get("extraction_warnings")
    if isinstance(warnings, list):
        if profile.get("status") == "resolved" and isinstance(previous_reason, str):
            warnings[:] = [warning for warning in warnings if warning != previous_reason]
        if project_default_applied and PROJECT_DEFAULT_STANDARD_NOTE_WARNING not in warnings:
            warnings.append(PROJECT_DEFAULT_STANDARD_NOTE_WARNING)

    drawing["general_tolerance_profile"] = profile

    dimensions = result.get("dimensions")
    if not isinstance(dimensions, list):
        return result
    for dimension in dimensions:
        if not isinstance(dimension, dict):
            continue
        existing = dimension.get("general_tolerance_reference")
        if isinstance(existing, dict) and existing.get("status") in {"resolved", "not_applicable"}:
            continue
        if profile.get("status") != "resolved":
            if (
                isinstance(dimension.get("individual_limit"), dict)
                and dimension["individual_limit"].get("status") == "resolved"
            ):
                dimension["general_tolerance_reference"] = _not_applicable(
                    "Une limite minimale individuelle confirmée est déjà enregistrée; la tolérance générale "
                    "n'est pas substituée et aucune borne supérieure absente n'est inventée."
                )
                continue
            reason = profile.get("reason") or "Le profil de tolérance générale n'a pas été résolu."
            dimension["general_tolerance_reference"] = _unresolved(
                f"Tolérance générale non résolue: {reason}"
            )
            continue
        dimension["general_tolerance_reference"] = _resolve_one_dimension(result, dimension, profile)
    return result


__all__ = [
    "ISO_2768_1_1989",
    "ISO_2768_2_1989",
    "ISO_2768_PROFILE_ID",
    "PROJECT_DEFAULT_STANDARD_NOTE",
    "PROJECT_DEFAULT_STANDARD_NOTE_PROVENANCE",
    "resolve_general_tolerances",
]
