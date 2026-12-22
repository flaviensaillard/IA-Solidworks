"""ISO 2768-2 class K table and applicability review.

This module resolves the user-supplied, user-confirmed table rules and links
recognizable SolidWorks GTol symbols to those rules. It does not infer a
physical feature or claim geometric conformity when the report has no model
measurement and no exact GTol-to-feature link.
"""

from __future__ import annotations

from collections import Counter
import xml.etree.ElementTree as ET
from typing import Any

from .iso2768_2 import (
    ISO_2768_2_1989,
    class_k_rules,
    class_k_source_provenance,
    rule_for_characteristic,
)

ISO_2768_2_CATALOG_URL = "https://www.iso.org/standard/7749.html"
ISO_22081_2021_CATALOG_URL = "https://www.iso.org/standard/72514.html"
_MAX_GTOL_XML_CHARS = 100_000

# These links use the returned GTol XML token. Tokens with no matching rule in
# the supplied class K table remain explicit rather than being forced onto a
# nearby characteristic. IGTOL-CIRC is retained as a lexical circularity /
# roundness candidate, not an assertion about the physical feature.
_GTOL_SYMBOL_CLASSIFICATION: dict[str, dict[str, Any]] = {
    "IGTOL-POSI": {
        "characteristic": "position",
        "mapping_status": "recognized_symbol_no_class_k_rule_in_supplied_table",
        "mapping_basis": "raw_gtol_xml_symbol_token",
        "class_k_characteristic": None,
    },
    "IGTOL-SYMMETRY": {
        "characteristic": "symmetry",
        "mapping_status": "linked_to_class_k_rule",
        "mapping_basis": "raw_gtol_xml_symbol_token",
        "class_k_characteristic": "symmetry",
    },
    "IGTOL-ANGULAR": {
        "characteristic": "angularity",
        "mapping_status": "recognized_symbol_no_class_k_rule_in_supplied_table",
        "mapping_basis": "raw_gtol_xml_symbol_token",
        "class_k_characteristic": None,
    },
    "IGTOL-CIRC": {
        "characteristic": "circularity_roundness_candidate",
        "mapping_status": "lexical_candidate_for_roundness_rule",
        "mapping_basis": "raw_gtol_xml_symbol_token_lexical_mapping",
        "class_k_characteristic": "roundness",
    },
    "IGTOL-PERP": {
        "characteristic": "perpendicularity",
        "mapping_status": "linked_to_class_k_rule",
        "mapping_basis": "raw_gtol_xml_symbol_token",
        "class_k_characteristic": "perpendicularity",
    },
    "IGTOL-PARA": {
        "characteristic": "parallelism",
        "mapping_status": "linked_to_class_k_rule",
        "mapping_basis": "raw_gtol_xml_symbol_token",
        "class_k_characteristic": "parallelism",
    },
}


def _local_tag(tag: Any) -> str | None:
    if not isinstance(tag, str):
        return None
    return tag.rsplit("}", 1)[-1]


def _direct_child(parent: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in list(parent) if _local_tag(child.tag) == name), None)


def _xml_value_summary(xml_text: Any) -> dict[str, Any]:
    """Extract selected XML strings while deliberately keeping values raw."""
    if not isinstance(xml_text, str):
        return {"xml_parse_status": "not_available"}
    if len(xml_text) > _MAX_GTOL_XML_CHARS:
        return {"xml_parse_status": "size_limit_exceeded"}
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, ValueError, RecursionError, OverflowError):
        return {"xml_parse_status": "malformed"}
    if _local_tag(root.tag) != "GtolFrame":
        return {"xml_parse_status": "unexpected_root"}

    symbol_element = _direct_child(root, "ToleranceSymbol")
    range_info = _direct_child(root, "ToleranceRangeInfo")
    value_element = _direct_child(range_info, "PrimaryToleranceValue") if range_info is not None else None
    range_symbol_element = _direct_child(range_info, "PrimaryRangeSymbol") if range_info is not None else None
    symbol = symbol_element.text if symbol_element is not None else None
    datum_letters = [element.text for element in root.iter() if _local_tag(element.tag) == "DatumLetter"]
    result: dict[str, Any] = {
        "xml_parse_status": "parsed",
        "symbol": symbol,
        "symbol_status": (
            "missing_element"
            if symbol_element is None
            else "empty"
            if symbol is None or not symbol.strip()
            else "returned"
        ),
        "primary_tolerance_value_raw": value_element.text if value_element is not None else None,
        "primary_tolerance_value_status": "returned" if value_element is not None else "missing_element",
        "primary_range_symbol_raw": range_symbol_element.text if range_symbol_element is not None else None,
        "datum_letters_raw": datum_letters,
        "datum_letters_status": (
            "not_present"
            if not datum_letters
            else "returned"
            if any(isinstance(letter, str) and letter.strip() for letter in datum_letters)
            else "empty"
        ),
    }
    return result


def _profile_class_status(digest: dict[str, Any]) -> tuple[str | None, str]:
    drawing = digest.get("drawing")
    profile = drawing.get("general_tolerance_profile") if isinstance(drawing, dict) else None
    if not isinstance(profile, dict):
        return None, "not_established"
    geometric_class = profile.get("geometric_class")
    if geometric_class != "K":
        return geometric_class if isinstance(geometric_class, str) else None, "not_established"
    profile_resolved = profile.get("status") == "resolved" and profile.get("edition") == "1989"
    if profile_resolved:
        return "K", "resolved_from_user_confirmed_source"
    return "K", "profile_unresolved"


def _frame_rule_link(frame_record: dict[str, Any]) -> dict[str, Any]:
    symbol = frame_record.get("symbol")
    classification = _GTOL_SYMBOL_CLASSIFICATION.get(symbol) if isinstance(symbol, str) else None
    if classification is None:
        return {
            "status": "symbol_unrecognized_or_unavailable",
            "mapping_status": "symbol_unrecognized_or_unavailable",
            "symbol": symbol,
            "class_k_rule_id": None,
            "reference_dimension": None,
        }
    characteristic = classification["class_k_characteristic"]
    rule = rule_for_characteristic(characteristic) if isinstance(characteristic, str) else None
    characteristic_rules = [
        candidate
        for candidate in class_k_rules()
        if isinstance(characteristic, str) and candidate["characteristic"] == characteristic
    ]
    range_rules = [
        candidate
        for candidate in characteristic_rules
        if candidate.get("min_exclusive_mm") is not None and candidate.get("max_inclusive_mm") is not None
    ]
    threshold_status = (
        "reference_dimension_required_to_select_range"
        if range_rules
        else rule.get("threshold_status")
        if isinstance(rule, dict)
        else None
    )
    return {
        **classification,
        "symbol": symbol,
        "class_k_rule_id": rule.get("rule_id") if isinstance(rule, dict) else None,
        "class_k_table_ref": rule.get("table_ref") if isinstance(rule, dict) else None,
        "class_k_reference_dimension": rule.get("reference_dimension") if isinstance(rule, dict) else None,
        "class_k_applicability_rule": rule.get("applicability_rule") if isinstance(rule, dict) else None,
        "class_k_threshold_status": threshold_status,
        "class_k_range_options": [
            {
                "min_exclusive_mm": candidate["min_exclusive_mm"],
                "max_inclusive_mm": candidate["max_inclusive_mm"],
                "threshold_mm": candidate["tolerance_mm"],
                "unit": candidate["unit"],
            }
            for candidate in range_rules
        ],
    }


def _manual_feature_links(source_report: dict[str, Any]) -> dict[tuple[Any, ...], dict[str, Any]]:
    """Index validated human links by the exact native frame locator."""
    links = source_report.get("geometric_tolerance_feature_links")
    if not isinstance(links, list):
        return {}
    fields = (
        "sheet",
        "view",
        "view_kind",
        "view_evidence_index",
        "annotation_name",
        "annotation_index",
        "frame_index",
    )
    indexed: dict[tuple[Any, ...], dict[str, Any]] = {}
    for link in links:
        if not isinstance(link, dict):
            continue
        locator = link.get("source_locator")
        feature_ref = link.get("physical_feature_ref")
        if not isinstance(locator, dict) or not isinstance(feature_ref, dict):
            continue
        if not all(field in locator for field in fields):
            continue
        if feature_ref.get("confidence") != "exact" or not isinstance(feature_ref.get("id"), str):
            continue
        key = tuple(locator[field] for field in fields)
        if key not in indexed:
            indexed[key] = link
    return indexed


def _profile_is_class_k(digest: dict[str, Any]) -> bool:
    drawing = digest.get("drawing")
    profile = drawing.get("general_tolerance_profile") if isinstance(drawing, dict) else None
    return (
        isinstance(profile, dict)
        and profile.get("status") == "resolved"
        and profile.get("edition") == "1989"
        and profile.get("geometric_class") == "K"
    )


def build_geometric_tolerance_review(digest: Any) -> dict[str, Any]:
    """Resolve class K rules and evaluate annotation-level applicability.

    A GTol frame is itself an explicit individual geometric-tolerance
    annotation, so the class-K default is not substituted for that annotation.
    The probe does not expose an exact physical-feature link or measured shape
    for the 19-report corpus; compliance therefore stays indeterminate, not
    passed/failed.
    """
    if not isinstance(digest, dict):
        digest = {}
    source_report = digest.get("source_report")
    if not isinstance(source_report, dict):
        source_report = {}
    annotation_view_evidence = source_report.get("annotation_view_evidence")
    if not isinstance(annotation_view_evidence, list):
        annotation_view_evidence = []
        annotation_evidence_present = False
    else:
        annotation_evidence_present = True

    annotation_scan_status = source_report.get("annotation_scan_status")
    annotations_requested = source_report.get("annotations_requested")
    document_units = source_report.get("document_units_evidence")
    document_units_status = document_units.get("status") if isinstance(document_units, dict) else None
    raw_length_unit_code = document_units.get("length_unit_code") if isinstance(document_units, dict) else None
    document_length_unit_code = (
        raw_length_unit_code
        if isinstance(raw_length_unit_code, int) and not isinstance(raw_length_unit_code, bool)
        else None
    )
    raw_length_unit_symbol = document_units.get("length_unit_symbol") if isinstance(document_units, dict) else None
    document_length_unit_symbol = raw_length_unit_symbol if isinstance(raw_length_unit_symbol, str) else None
    geometric_class, profile_status = _profile_class_status(digest)
    rules = [dict(rule) for rule in class_k_rules()]
    manual_feature_links = _manual_feature_links(source_report)

    frames: list[dict[str, Any]] = []
    incomplete_scan_structure = annotations_requested is True and not annotation_view_evidence
    gtol_annotations_total = 0
    gtol_annotations_with_frame_evidence = 0
    gtol_annotations_with_incomplete_evidence = 0
    frame_count_reported = 0
    frame_count_reported_known = True
    frames_with_xml = 0
    frames_with_parseable_xml = 0
    frames_with_complete_legacy_arrays = 0

    for view_index, view_evidence in enumerate(annotation_view_evidence):
        if not isinstance(view_evidence, dict):
            incomplete_scan_structure = True
            continue
        if view_evidence.get("status") not in {"returned", "empty"}:
            incomplete_scan_structure = True
        annotations = view_evidence.get("annotations")
        if not isinstance(annotations, list):
            incomplete_scan_structure = True
            continue
        for annotation_index, annotation in enumerate(annotations):
            if not isinstance(annotation, dict):
                incomplete_scan_structure = True
                continue
            annotation_type = annotation.get("annotation_type_code")
            if isinstance(annotation_type, bool) or annotation_type != 5:
                continue
            gtol_annotations_total += 1
            specific = annotation.get("specific_annotation_text_evidence")
            frame_evidence = specific.get("frame_evidence") if isinstance(specific, dict) else None
            if not isinstance(frame_evidence, dict):
                gtol_annotations_with_incomplete_evidence += 1
                continue

            gtol_annotations_with_frame_evidence += 1
            reported_count = frame_evidence.get("reported_frame_count")
            if isinstance(reported_count, int) and not isinstance(reported_count, bool) and reported_count >= 0:
                frame_count_reported += reported_count
            else:
                frame_count_reported_known = False
            raw_frames = frame_evidence.get("frames")
            if not isinstance(raw_frames, list):
                gtol_annotations_with_incomplete_evidence += 1
                continue
            annotation_evidence_incomplete = (
                frame_evidence.get("status") not in {"returned", "empty"}
                or frame_evidence.get("truncated") is True
                or annotation.get("specific_annotation_read_status") != "returned_object"
                or (
                    isinstance(reported_count, int)
                    and not isinstance(reported_count, bool)
                    and reported_count != len(raw_frames)
                )
            )

            for frame_index, frame in enumerate(raw_frames):
                if not isinstance(frame, dict):
                    annotation_evidence_incomplete = True
                    continue
                format_name = frame_evidence.get("format_name")
                if format_name == "GTOL_SW2021":
                    symbols = frame.get("symbols")
                    values = frame.get("values")
                    symbols_read = frame.get("symbols_read")
                    values_read = frame.get("values_read")
                    legacy_arrays_returned = (
                        isinstance(symbols, list)
                        and isinstance(values, list)
                        and isinstance(symbols_read, dict)
                        and symbols_read.get("read_status") == "returned_values"
                        and isinstance(values_read, dict)
                        and values_read.get("read_status") == "returned_values"
                    )
                    xml_status = "not_applicable_legacy_format"
                    xml_summary = {
                        "xml_parse_status": "not_applicable_legacy_format",
                        "legacy_symbols_raw": symbols if isinstance(symbols, list) else None,
                        "legacy_values_raw": values if isinstance(values, list) else None,
                    }
                    if legacy_arrays_returned:
                        frames_with_complete_legacy_arrays += 1
                    else:
                        annotation_evidence_incomplete = True
                else:
                    xml_read = frame.get("symbol_xml_read")
                    xml_status = xml_read.get("read_status") if isinstance(xml_read, dict) else None
                    xml_text = frame.get("symbol_xml")
                    xml_summary = _xml_value_summary(xml_text)
                    if isinstance(xml_text, str):
                        frames_with_xml += 1
                    if xml_summary.get("xml_parse_status") == "parsed":
                        frames_with_parseable_xml += 1
                    else:
                        annotation_evidence_incomplete = True
                    if xml_status != "returned":
                        annotation_evidence_incomplete = True

                locator = {
                    "sheet": view_evidence.get("sheet"),
                    "view": view_evidence.get("view"),
                    "view_kind": view_evidence.get("view_kind"),
                    "view_evidence_index": view_index,
                    "annotation_name": annotation.get("annotation_name"),
                    "annotation_index": annotation.get("index", annotation_index),
                    "frame_index": frame.get("index", frame_index + 1),
                }
                record: dict[str, Any] = {
                    "source_locator": locator,
                    "format_name": frame_evidence.get("format_name"),
                    "frame_status": frame.get("status"),
                    "symbol_xml_read_status": xml_status,
                    "value_interpretation_status": "raw_string_not_parsed_or_converted",
                }
                record.update(xml_summary)
                locator_key = tuple(
                    locator[field]
                    for field in (
                        "sheet",
                        "view",
                        "view_kind",
                        "view_evidence_index",
                        "annotation_name",
                        "annotation_index",
                        "frame_index",
                    )
                )
                feature_link = manual_feature_links.get(locator_key)
                feature_ref = (
                    feature_link.get("physical_feature_ref")
                    if isinstance(feature_link, dict)
                    else None
                )
                if isinstance(feature_ref, dict):
                    record["physical_feature_ref"] = feature_ref
                    record["physical_feature_link_source"] = feature_ref.get("source")
                record["class_k_rule_link"] = _frame_rule_link(record)
                record["applicability_assessment"] = {
                    "frame_contains_individual_geometric_tolerance": True,
                    "general_class_k_applies_to_annotation": False,
                    "status": "excluded_from_general_default_by_individual_tolerance",
                    "basis": (
                        "Le CSV confirmé limite les tolérances générales K aux caractéristiques sans "
                        "indication géométrique individuelle; ce cadre contient une tolérance GTol individuelle."
                    ),
                    "physical_feature_link_status": (
                        "exact_user_supplied_sidecar"
                        if isinstance(feature_ref, dict)
                        else "not_exposed_by_probe"
                    ),
                    "scope_note": (
                        "Cette décision porte sur l'annotation GTol, pas sur l'identité d'une face ou "
                        "d'une caractéristique physique sous-jacente."
                    ),
                }
                frames.append(record)
            if annotation_evidence_incomplete:
                gtol_annotations_with_incomplete_evidence += 1

    if not annotation_evidence_present or annotations_requested is False or annotation_scan_status in {
        "not_requested",
        "unavailable",
    }:
        raw_evidence_status = "unavailable"
    elif (
        annotation_scan_status != "returned"
        or incomplete_scan_structure
        or gtol_annotations_with_incomplete_evidence > 0
    ):
        raw_evidence_status = "partial"
    else:
        raw_evidence_status = "returned"

    symbol_counts = Counter(
        frame.get("symbol") for frame in frames if isinstance(frame.get("symbol"), str)
    )
    mapping_status_counts = Counter(
        frame.get("class_k_rule_link", {}).get("mapping_status", "unknown") for frame in frames
    )
    excluded_from_default_count = sum(
        frame.get("applicability_assessment", {}).get("status")
        == "excluded_from_general_default_by_individual_tolerance"
        for frame in frames
    )
    numeric_rule_count = sum(rule.get("tolerance_mm") is not None for rule in rules)
    conditional_rule_count = len(rules) - numeric_rule_count
    exact_feature_link_count = sum(
        isinstance(frame.get("physical_feature_ref"), dict)
        and frame["physical_feature_ref"].get("confidence") == "exact"
        for frame in frames
    )

    coverage = {
        "annotations_requested": annotations_requested,
        "annotation_scan_status": annotation_scan_status,
        "annotation_views_total": len(annotation_view_evidence),
        "gtol_annotations_total": gtol_annotations_total,
        "gtol_annotations_with_frame_evidence": gtol_annotations_with_frame_evidence,
        "gtol_annotations_with_incomplete_evidence": gtol_annotations_with_incomplete_evidence,
        "reported_frames_total": frame_count_reported if frame_count_reported_known else None,
        "extracted_frames_total": len(frames),
        "frames_with_xml": frames_with_xml,
        "frames_with_parseable_xml": frames_with_parseable_xml,
        "frames_with_complete_legacy_arrays": frames_with_complete_legacy_arrays,
        "class_k_rules_total": len(rules),
        "class_k_rules_with_numeric_thresholds": numeric_rule_count,
        "class_k_conditional_or_indirect_rules": conditional_rule_count,
        "gtol_frames_linked_to_a_class_k_rule": mapping_status_counts.get("linked_to_class_k_rule", 0),
        "gtol_frames_with_lexical_rule_candidate": mapping_status_counts.get("lexical_candidate_for_roundness_rule", 0),
        "gtol_frames_with_recognized_symbol_but_no_class_k_rule": mapping_status_counts.get(
            "recognized_symbol_no_class_k_rule_in_supplied_table",
            0,
        ),
        "gtol_frames_with_unrecognized_or_unavailable_symbol": mapping_status_counts.get(
            "symbol_unrecognized_or_unavailable",
            0,
        ),
        "gtol_mapping_status_counts": dict(sorted(mapping_status_counts.items())),
        "gtol_frames_excluded_from_general_default": excluded_from_default_count,
        "gtol_frames_with_exact_physical_feature_link": exact_feature_link_count,
        "gtol_frames_without_physical_feature_link": len(frames) - exact_feature_link_count,
        "gtol_symbol_counts": dict(sorted(symbol_counts.items())),
        "non_individually_toleranced_model_features_total": None,
        "non_individually_toleranced_model_features_status": "not_exposed_by_probe",
    }

    class_k_profile = _profile_is_class_k(digest)
    k_label_present = geometric_class == "K"
    review_status = (
        "evaluated"
        if class_k_profile
        else "profile_unresolved"
        if k_label_present
        else "not_applicable"
    )
    compliance_status = "indeterminate" if k_label_present else "not_applicable"
    if not frames:
        frame_summary = "Aucun cadre GTol n'a été extrait."
    else:
        frame_count_summary = (
            "1 cadre GTol a été extrait"
            if len(frames) == 1
            else f"{len(frames)} cadres GTol ont été extraits"
        )
        excluded_count_summary = (
            "1 tolérance individuelle est exclue"
            if excluded_from_default_count == 1
            else f"{excluded_from_default_count} tolérances individuelles sont exclues"
        )
        frame_summary = f"{frame_count_summary}; {excluded_count_summary} du défaut général K."
    if exact_feature_link_count:
        feature_link_summary = (
            f"{exact_feature_link_count}/{len(frames)} cadre(s) ont un lien exact déclaré par sidecar. "
        )
    else:
        feature_link_summary = "Aucun lien de cadre GTol vers une caractéristique n'est fourni. "
    evaluation_limitations = [
        "Les règles du CSV K et leurs dimensions de référence sont résolues; les lignes dépendant d'une caractéristique ou d'une tolérance dimensionnelle restent explicitement conditionnelles.",
        "Le rapport contient des cadres GTol individuels; aucun cadre n'est substitué par une tolérance générale K.",
        "Un lien exact de caractéristique fourni par sidecar est une association humaine tracée; il n'est pas une mesure géométrique ni une identité topologique vérifiée automatiquement.",
        "Le modèle CAO nominal ne constitue pas une mesure d'une pièce fabriquée et ne permet pas de certifier sa conformité réelle.",
        "Le parcours ne dénombre pas les caractéristiques du modèle sans tolérance géométrique individuelle; la couverture de ces caractéristiques n'est donc pas complète.",
        "Les valeurs XML GTol et leurs unités restent brutes; aucune comparaison numérique de conformité n'est faite.",
    ] if k_label_present else []
    if k_label_present and exact_feature_link_count < len(frames):
        evaluation_limitations.append(
            f"{len(frames) - exact_feature_link_count} cadre(s) GTol n'ont pas de lien exact vers une caractéristique physique."
        )
    return {
        "status": review_status,
        "standard": ISO_2768_2_1989,
        "geometric_class": geometric_class,
        "profile_status": profile_status,
        "raw_evidence_status": raw_evidence_status,
        "normative_table_status": "resolved_from_user_confirmed_csv",
        "applicability_status": (
            "feature_links_partially_resolved_geometry_unassessed"
            if class_k_profile and 0 < exact_feature_link_count < len(frames)
            else "feature_links_resolved_geometry_unassessed"
            if class_k_profile and frames and exact_feature_link_count == len(frames)
            else "annotation_level_reviewed_feature_level_unresolved"
            if class_k_profile
            else "profile_unresolved"
            if k_label_present
            else "not_applicable"
        ),
        "compliance_status": compliance_status,
        "document_units_status": document_units_status,
        "document_length_unit_code": document_length_unit_code,
        "document_length_unit_symbol": document_length_unit_symbol,
        "document_unit_evidence_role": "document_display_unit_only_not_proof_of_gtol_value_unit",
        "coverage": coverage,
        "table_rules": rules,
        "frames": frames,
        "source_provenance": {
            **class_k_source_provenance(),
            "official_catalog_url": ISO_2768_2_CATALOG_URL,
            "replacement_catalog_url": ISO_22081_2021_CATALOG_URL,
            "catalog_confirms_withdrawal_and_replacement": True,
        },
        "evaluation_limitations": evaluation_limitations,
        "reason": (
            "La classe K est évaluée au niveau des règles fournies et de l'applicabilité observable des cadres. "
            f"{frame_summary} {feature_link_summary} "
            "Les caractéristiques sans cadre ne sont pas recensées et la géométrie nominale n'est pas mesurée. "
            "La conformité géométrique réelle reste indéterminée; aucun verdict n'est revendiqué."
            if class_k_profile
            else "Aucune classe géométrique K résolue n'est associée à ce digest."
        ),
    }


__all__ = ["build_geometric_tolerance_review"]
