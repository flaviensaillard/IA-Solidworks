"""Evidence inventory for ISO 2768-2 geometric-tolerance review.

This module deliberately does not resolve class K values or assess conformity.
The official ISO catalogue identifies ISO 2768-2:1989 as withdrawn and replaced
by ISO 22081:2021, but the normative table values used by secondary references
have not been checked against an official copy of the 1989 text. Raw SolidWorks
GTol frames are inventoried only; their values are neither converted nor
compared with a general-tolerance table.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from .standards import ISO_2768_2_1989

ISO_2768_2_CATALOG_URL = "https://www.iso.org/standard/7749.html"
ISO_22081_2021_CATALOG_URL = "https://www.iso.org/standard/72514.html"
_MAX_GTOL_XML_CHARS = 100_000
_K_EVALUATION_BLOCKERS = [
    "official_iso_2768_2_1989_table_text_not_verified",
    "reference_dimensions_and_applicability_not_established",
    "individual_geometric_tolerance_precedence_not_implemented",
]


def _local_tag(tag: Any) -> str | None:
    if not isinstance(tag, str):
        return None
    return tag.rsplit("}", 1)[-1]


def _direct_child(parent: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in list(parent) if _local_tag(child.tag) == name), None)


def _xml_value_summary(xml_text: Any) -> dict[str, Any]:
    """Extract selected XML text fields without interpreting numbers or units."""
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
    resolution = profile.get("geometric_class_resolution")
    if isinstance(resolution, dict) and resolution.get("status") == "not_implemented":
        return "K", "recognized_not_resolved"
    if profile.get("status") == "resolved" and profile.get("edition") == "1989":
        return "K", "recognized_not_resolved"
    return "K", "profile_unresolved"


def build_geometric_tolerance_review(digest: Any) -> dict[str, Any]:
    """Summarize raw GTol frame evidence while explicitly leaving K unevaluated."""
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
    }
    return {
        "status": "not_evaluated",
        "standard": ISO_2768_2_1989,
        "geometric_class": geometric_class,
        "profile_status": profile_status,
        "raw_evidence_status": raw_evidence_status,
        "normative_table_status": "not_implemented_not_verified_against_official_iso_text",
        "evaluation_blockers": list(_K_EVALUATION_BLOCKERS),
        "compliance_status": "not_assessed",
        "document_units_status": document_units_status,
        "document_length_unit_code": document_length_unit_code,
        "document_length_unit_symbol": document_length_unit_symbol,
        "document_unit_evidence_role": "document_display_unit_only_not_proof_of_gtol_value_unit",
        "coverage": coverage,
        "frames": frames,
        "source_provenance": {
            "official_catalog_url": ISO_2768_2_CATALOG_URL,
            "replacement_catalog_url": ISO_22081_2021_CATALOG_URL,
            "catalog_confirms_withdrawal_and_replacement": True,
            "official_1989_table_text_verified": False,
        },
        "reason": (
            "ISO 2768-2:1989 classe K n'est pas évaluée. Le catalogue officiel confirme le retrait de cette édition "
            "et son remplacement par ISO 22081:2021, mais les valeurs tabulaires disponibles ici ne sont pas "
            "vérifiées contre le texte officiel de 1989. Les cadres GTol sont des preuves brutes: leurs valeurs "
            "ne sont pas converties, comparées ni substituées à une tolérance individuelle. L'évaluation générale "
            "nécessiterait aussi une caractéristique et ses dimensions de référence suffisamment établies."
        ),
    }


__all__ = ["build_geometric_tolerance_review"]
