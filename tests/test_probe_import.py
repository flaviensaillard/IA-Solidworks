from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from solidworks_review.analyzer import DigestValidationError, analyze_digest, validate_digest
from solidworks_review.geometric_tolerances import build_geometric_tolerance_review
from solidworks_review.probe_import import (
    SolidWorksProbeImportError,
    apply_angular_shorter_side_inputs,
    apply_provided_dimension_interpretations,
    apply_provided_dimension_role_interpretations,
    apply_provided_standard_note,
    import_solidworks_probe_report,
)
from solidworks_review.standards import resolve_general_tolerances


ROOT = Path(__file__).parents[1]
NATIVE_REPORT = ROOT / "reports" / "solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json"
ANONYMIZED_EDGE_CASE_FIXTURE = ROOT / "tests" / "fixtures" / "probe-edge-cases-anonymized.json"
DIMENSION_INTERPRETATION_SIDECAR = ROOT / "examples" / "24-019-5298-dimension-interpretations.json"


def read_native_report() -> dict:
    return json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))


def read_anonymized_edge_case_fixture() -> dict:
    return json.loads(ANONYMIZED_EDGE_CASE_FIXTURE.read_text(encoding="utf-8"))


def find_dimension(digest: dict, *, view_suffix: str, annotation_name: str) -> dict:
    return next(
        dimension
        for dimension in digest["dimensions"]
        if dimension["view"].endswith(view_suffix)
        and dimension["source_evidence"]["annotation_name"] == annotation_name
    )


class SolidWorksProbeImportTests(unittest.TestCase):
    def test_anonymized_fit_case_preserves_text_and_rejects_ambiguous_designations(self) -> None:
        digest = import_solidworks_probe_report(read_anonymized_edge_case_fixture())
        fit = find_dimension(digest, view_suffix="VIEW-A", annotation_name="D-FIT")
        raw_tolerance = fit["source_evidence"]["dimension_tolerance_evidence"]

        self.assertEqual(raw_tolerance["type_names"], ["swTolFIT", "swTolMETRIC"])
        self.assertEqual(
            raw_tolerance["fit_designation_evidence"]["hole_fit"]["designation"],
            "FIT-HOLE-EXAMPLE",
        )
        self.assertEqual(
            raw_tolerance["fit_designation_evidence"]["shaft_fit"]["designation"],
            "FIT-SHAFT-EXAMPLE",
        )
        self.assertFalse(raw_tolerance["fit_designation_evidence"]["numeric_limits_inferred"])
        self.assertFalse(raw_tolerance["minimum"]["valid"])
        self.assertEqual(raw_tolerance["minimum"]["system_value"], 0.0)
        self.assertIsNone(fit["individual_tolerance"])
        self.assertIsNone(fit["individual_limit"])
        self.assertNotEqual(fit["general_tolerance_reference"]["status"], "resolved")
        self.assertTrue(
            any("exactement une désignation FIT non vide" in item for item in digest["extraction_warnings"])
        )
        validate_digest(digest)

    def test_anonymized_min_case_keeps_invalid_zero_unresolved(self) -> None:
        digest = import_solidworks_probe_report(read_anonymized_edge_case_fixture())
        minimum = find_dimension(digest, view_suffix="VIEW-A", annotation_name="D-MIN")
        raw_tolerance = minimum["source_evidence"]["dimension_tolerance_evidence"]

        self.assertEqual(raw_tolerance["type_names"], ["swTolMIN"])
        self.assertFalse(raw_tolerance["minimum"]["valid"])
        self.assertEqual(raw_tolerance["minimum"]["system_value"], 0.0)
        self.assertIsNone(minimum["individual_tolerance"])
        self.assertEqual(minimum["general_tolerance_reference"]["status"], "unresolved")
        self.assertIsNone(minimum["individual_limit"])
        self.assertTrue(
            any("swTolMIN est présent" in item and "tolérance nulle" in item for item in digest["extraction_warnings"])
        )
        validate_digest(digest)

    def test_supported_fit_designation_resolves_from_iso286_without_using_invalid_api_zeros(self) -> None:
        report = copy.deepcopy(read_anonymized_edge_case_fixture())
        report["drawing_file_name"] = "FIT-TEST.SLDDRW"
        raw = next(item for item in report["dimensions"] if item.get("annotation_name") == "D-FIT")
        raw["system_value"] = 0.008
        raw["display_text_parts"]["prefix"] = "<MOD-DIAM>"
        fit_evidence = raw["dimension_tolerance_evidence"]["fit_designation_evidence"]
        fit_evidence["hole_fit"]["designation"] = "H7"
        fit_evidence["shaft_fit"]["designation"] = ""

        digest = import_solidworks_probe_report(report)
        fit = find_dimension(digest, view_suffix="VIEW-A", annotation_name="D-FIT")

        self.assertEqual(fit["measurement_kind"], "diameter")
        self.assertEqual(fit["individual_tolerance"]["lower_deviation"], 0.0)
        self.assertEqual(fit["individual_tolerance"]["upper_deviation"], 0.014)
        self.assertEqual(fit["individual_tolerance"]["designation"], "H7")
        self.assertEqual(fit["individual_tolerance"]["normalization_method"], "iso286_designation_resolved")
        self.assertEqual(fit["source_evidence"]["dimension_tolerance_evidence"]["minimum"]["system_value"], 0.0)
        self.assertFalse(fit["source_evidence"]["dimension_tolerance_evidence"]["minimum"]["valid"])
        validate_digest(digest)

    def test_exact_user_confirmed_sw_tol_min_case_is_a_resolved_one_sided_limit(self) -> None:
        report = copy.deepcopy(read_anonymized_edge_case_fixture())
        report["drawing_file_name"] = "24-019-4122.SLDDRW"
        raw = next(item for item in report["dimensions"] if item.get("annotation_name") == "D-MIN")
        raw["annotation_id"] = "Feuille1/Vue en coupe G-G/RD2"
        raw["annotation_name"] = "RD2"
        raw["system_value"] = 0.007
        reference = raw["reference_dimension_evidence"]
        reference["display_dimension_is_reference"]["value"] = True
        reference["dimension_is_reference"]["value"] = True
        reference["show_parenthesis"]["value"] = False

        digest = import_solidworks_probe_report(report)
        minimum = next(item for item in digest["dimensions"] if item["annotation_id"] == raw["annotation_id"])
        limit = minimum["individual_limit"]

        self.assertEqual(minimum["value"], 7.0)
        self.assertEqual(minimum["role"], "driving")
        self.assertEqual(limit["status"], "resolved")
        self.assertEqual(limit["limit_type"], "minimum")
        self.assertEqual(limit["limit_value"], 7.0)
        self.assertIsNone(limit["opposite_limit"])
        self.assertEqual(limit["opposite_limit_status"], "not_specified")
        self.assertEqual(limit["application_status"], "user_confirmed_applicable")
        self.assertEqual(minimum["general_tolerance_reference"]["status"], "not_applicable")
        self.assertTrue(minimum["source_evidence"]["dimension_tolerance_evidence"]["minimum"]["system_value"] == 0.0)
        validate_digest(digest)

        analysis = analyze_digest(digest)
        self.assertEqual(len(analysis["individual_limits"]), 1)
        self.assertEqual(analysis["individual_limits"][0]["limit_value"], 7.0)
        self.assertEqual(analysis["coverage"]["dimensions_with_resolved_individual_limit"], 1)

        tampered = copy.deepcopy(digest)
        tampered_dimension = next(
            item for item in tampered["dimensions"] if item["annotation_id"] == raw["annotation_id"]
        )
        tampered_dimension["individual_limit"]["source_provenance"]["annotation_id"] = "Feuille1/Vue/RD3"
        with self.assertRaisesRegex(DigestValidationError, "ne correspond pas à la cote"):
            validate_digest(tampered)

    def test_sw_tol_min_confirmation_does_not_apply_to_another_drawing_or_annotation(self) -> None:
        for drawing_name, annotation_id in (
            ("another-drawing.SLDDRW", "Feuille1/Vue en coupe G-G/RD2"),
            ("24-019-4122.SLDDRW", "Feuille1/Vue en coupe G-G/RD3"),
        ):
            with self.subTest(drawing_name=drawing_name, annotation_id=annotation_id):
                report = copy.deepcopy(read_anonymized_edge_case_fixture())
                report["drawing_file_name"] = drawing_name
                raw = next(item for item in report["dimensions"] if item.get("annotation_name") == "D-MIN")
                raw["annotation_id"] = annotation_id
                raw["annotation_name"] = annotation_id.rsplit("/", 1)[-1]
                raw["system_value"] = 0.007

                digest = import_solidworks_probe_report(report)
                minimum = next(item for item in digest["dimensions"] if item["annotation_id"] == annotation_id)

                self.assertIsNone(minimum["individual_limit"])
                self.assertEqual(minimum["source_evidence"]["dimension_tolerance_evidence"]["minimum"]["system_value"], 0.0)
                validate_digest(digest)

    def test_anonymized_attachment_types_are_preserved_without_resolving_nulls(self) -> None:
        digest = import_solidworks_probe_report(read_anonymized_edge_case_fixture())
        dimension = find_dimension(digest, view_suffix="VIEW-A", annotation_name="D-ATTACH")
        entities = dimension["source_evidence"]["attached_entities"]

        self.assertEqual(
            [(item["type_code"], item["selection_enum_name"]) for item in entities],
            [
                (10, "swSelSKETCHSEGS"),
                (24, "swSelEXTSKETCHSEGS"),
                (39, "swSelCTHREADS"),
                (103, "swSelCENTERLINES"),
                (0, "swSelNOTHING"),
            ],
        )
        self.assertEqual(entities[-1]["resolution_status"], "ambiguous_null_entity")
        self.assertTrue(entities[-1]["is_null"])
        self.assertIsNone(dimension["physical_feature_ref"])
        validate_digest(digest)

    def test_anonymized_gtol_k_case_resolves_rules_and_individual_precedence_without_geometry_verdict(self) -> None:
        digest = import_solidworks_probe_report(read_anonymized_edge_case_fixture())
        review = build_geometric_tolerance_review(digest)

        self.assertEqual(digest["drawing"]["general_tolerance_profile"]["geometric_class"], "K")
        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["normative_table_status"], "resolved_from_user_confirmed_csv")
        self.assertEqual(review["coverage"]["class_k_rules_total"], 20)
        self.assertEqual(review["coverage"]["class_k_rules_with_numeric_thresholds"], 15)
        self.assertEqual(review["frames"][0]["primary_tolerance_value_raw"], "0.4")
        self.assertEqual(review["frames"][0]["value_interpretation_status"], "raw_string_not_parsed_or_converted")
        self.assertNotIn("lower_deviation", review["frames"][0])
        self.assertNotIn("upper_deviation", review["frames"][0])
        self.assertEqual(review["compliance_status"], "indeterminate")
        self.assertEqual(
            review["frames"][0]["applicability_assessment"]["status"],
            "excluded_from_general_default_by_individual_tolerance",
        )
        validate_digest(digest)

    def test_archived_native_report_normalizes_values_and_keeps_uncertainty(self) -> None:
        source = read_native_report()
        digest = import_solidworks_probe_report(source)

        self.assertEqual(digest["schema_version"], "0.1.0")
        self.assertEqual(digest["origin"], "solidworks_extractor")
        self.assertEqual(digest["drawing"]["file_name"], "24-019-5298.SLDDRW")
        self.assertEqual(digest["drawing"]["solidworks_version"], "31.5.0")
        self.assertIsNone(digest["drawing"]["standard_note"])
        self.assertIsNone(digest["drawing"]["units"])
        self.assertEqual(len(digest["dimensions"]), 31)
        self.assertEqual(digest["source_report"]["read_only"], True)
        self.assertEqual(
            digest["source_report"]["system_value_unit_note"],
            source["system_value_unit_note"],
        )
        self.assertEqual(
            digest["source_report"]["drawing_path_scope_sha256"],
            source["drawing_path_scope_sha256"],
        )
        self.assertEqual(digest["source_report"]["limitations"], source["limitations"])

        diameter = find_dimension(
            digest,
            view_suffix="Vue de mise en plan1",
            annotation_name="RD19",
        )
        self.assertEqual(diameter["measurement_kind"], "diameter")
        self.assertAlmostEqual(diameter["value"], 8.1)
        self.assertEqual(diameter["unit"], "mm")
        self.assertEqual(diameter["role"], "unknown")
        self.assertEqual(diameter["role_evidence"]["status"], "unresolved")
        self.assertEqual(diameter["role_evidence"]["driven_state"], 1)
        self.assertEqual(diameter["role_evidence"]["reference_marker_status"], "unavailable")
        self.assertIsNone(diameter["pattern_count"])
        self.assertIsNone(diameter["displayed_text"])
        self.assertIsNone(diameter["physical_feature_ref"])
        self.assertIsNone(diameter["individual_tolerance"])
        self.assertEqual(diameter["general_tolerance_reference"]["status"], "unresolved")
        self.assertIn("attached_entities", diameter["source_evidence"])
        self.assertAlmostEqual(diameter["source_evidence"]["system_value"], 0.0081)
        self.assertEqual(diameter["source_evidence"]["system_value_unit"], "m")

        # This is the raw API-only interpretation; the user-confirmed PDF correction
        # is applied and provenance-tested in test_user_sidecar_corrects_rd2_value_and_unit_without_losing_api_evidence.
        raw_rd2 = find_dimension(
            digest,
            view_suffix="Vue de mise en plan3",
            annotation_name="RD2",
        )
        self.assertEqual(raw_rd2["measurement_kind"], "angle")
        self.assertAlmostEqual(raw_rd2["value"], 135.0)
        self.assertEqual(raw_rd2["unit"], "deg")
        self.assertEqual(raw_rd2["source_evidence"]["system_value_unit"], "rad")

        radius = find_dimension(
            digest,
            view_suffix="Vue de mise en plan1",
            annotation_name="RD14",
        )
        self.assertEqual(radius["measurement_kind"], "radius")
        self.assertAlmostEqual(radius["value"], 5.0)

        thread = find_dimension(
            digest,
            view_suffix="Vue de mise en plan1",
            annotation_name="RD16",
        )
        self.assertEqual(thread["measurement_kind"], "thread")

        hole_callout = find_dimension(
            digest,
            view_suffix="Vue de mise en plan1",
            annotation_name="RD17",
        )
        self.assertEqual(hole_callout["measurement_kind"], "hole_callout")

        self.assertTrue(digest["extraction_warnings"])
        validate_digest(digest)

    def test_extractor_version_is_preserved_as_source_provenance(self) -> None:
        source = read_native_report()
        source["extractor_version"] = "0.2.0"

        digest = import_solidworks_probe_report(source)

        self.assertEqual(digest["source_report"]["extractor_version"], "0.2.0")
        validate_digest(digest)

    def test_view_context_and_raw_position_evidence_are_preserved(self) -> None:
        source = read_native_report()
        source["extractor_version"] = "0.3.0"
        source["view_context_evidence"] = [
            {
                "view_context_id": "S001/V001",
                "sheet": "Feuille1",
                "view": "Vue de détail B",
                "view_kind": "model_view",
                "view_to_sheet_transform_evidence": {
                    "method": "IView.GetXform",
                    "read_status": "returned",
                    "data": {"origin_sheet_mm": [120.0, 80.0], "scale": 2.0},
                },
                "model_to_view_transform_evidence": {
                    "method": "IView.GetViewXform",
                    "read_status": "returned",
                    "data": {"scale": 2.0},
                },
            }
        ]
        source["dimensions"][0]["view_context_id"] = "S001/V001"
        source["dimensions"][0]["position_evidence"] = {
            "method": "IAnnotation.GetPosition",
            "read_status": "returned",
            "raw_system_values_m": [0.12, 0.08, 0.0],
            "normalized_mm": [120.0, 80.0, 0.0],
            "transformation_applied": False,
            "coordinate_frame_status": "not_determined_by_probe",
        }
        source["document_units_evidence"] = {
            "method": "IModelDoc2.GetUnits",
            "status": "returned",
            "length_unit_code": 0,
            "length_unit_name": "swMM",
            "length_unit_symbol": "mm",
            "raw_values": [0, 0, 0, 2, 0],
            "display_units_only": True,
        }
        source["annotations_requested"] = True
        source["annotation_scan_status"] = "returned"
        source["annotation_view_evidence"] = [
            {
                "sheet": "Feuille1",
                "view": "Vue A",
                "status": "returned",
                "annotations": [
                    {
                        "annotation_name": "Note 1",
                        "specific_annotation_text": "Non-valable pour exécution",
                    }
                ],
            }
        ]

        digest = import_solidworks_probe_report(source)

        self.assertEqual(digest["source_report"]["view_context_evidence"], source["view_context_evidence"])
        self.assertEqual(digest["source_report"]["annotations_requested"], True)
        self.assertEqual(digest["source_report"]["annotation_scan_status"], "returned")
        self.assertEqual(digest["source_report"]["annotation_view_evidence"], source["annotation_view_evidence"])
        self.assertEqual(
            digest["source_report"]["document_units_evidence"],
            source["document_units_evidence"],
        )
        self.assertEqual(digest["dimensions"][0]["source_evidence"]["view_context_id"], "S001/V001")
        self.assertEqual(
            digest["dimensions"][0]["source_evidence"]["position_evidence"],
            source["dimensions"][0]["position_evidence"],
        )
        validate_digest(digest)

    def test_invalid_extractor_version_is_rejected(self) -> None:
        source = read_native_report()
        source["extractor_version"] = 2

        with self.assertRaisesRegex(SolidWorksProbeImportError, "extractor_version"):
            import_solidworks_probe_report(source)

    def test_document_units_evidence_must_be_an_object(self) -> None:
        source = read_native_report()
        source["document_units_evidence"] = [0, 0, 0, 2, 0]

        with self.assertRaisesRegex(SolidWorksProbeImportError, "document_units_evidence"):
            import_solidworks_probe_report(source)

    def test_user_sidecar_corrects_rd2_value_and_unit_without_losing_api_evidence(self) -> None:
        source = read_native_report()
        source["drawing_file_name"] = "24-019-5298-copie.SLDDRW"
        raw_dimension = next(
            item
            for item in source["dimensions"]
            if item.get("annotation_id") == "Feuille1/Vue de mise en plan3/RD2"
        )
        raw_dimension.update(
            {
                "system_value": 2.356194490192346,
                "model_dimension_type_code": 1,
                "dimension_type_code": -1,
                "position_mm": [25.989575, 21.831551, 0.0],
                "driven_state": 1,
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 0,
                    "type_read_status": "returned",
                },
                "reference_dimension_evidence": {
                    "display_dimension_is_reference": {"read_status": "returned", "value": True},
                    "dimension_is_reference": {"read_status": "returned", "value": True},
                    "show_parenthesis": {"read_status": "returned", "value": False},
                },
                "display_text_parts": {
                    "prefix": None,
                    "suffix": None,
                    "callout_above": None,
                    "callout_below": None,
                },
                "display_text_part_evidence": {
                    name: {"read_status": "null_return"}
                    for name in ("prefix", "suffix", "callout_above", "callout_below")
                },
            }
        )

        raw_digest = import_solidworks_probe_report(source)
        raw_dimension_digest = next(
            item for item in raw_digest["dimensions"] if item["annotation_id"] == raw_dimension["annotation_id"]
        )
        self.assertEqual(raw_dimension_digest["measurement_kind"], "angle")
        self.assertAlmostEqual(raw_dimension_digest["value"], 135.0)
        self.assertEqual(raw_dimension_digest["unit"], "deg")
        self.assertEqual(raw_dimension_digest["role"], "driving")
        self.assertEqual(raw_dimension_digest["role_evidence"]["status"], "explicit_non_reference")
        self.assertEqual(
            raw_dimension_digest["role_evidence"]["method"],
            "reference_consensus_with_parentheses_disabled",
        )
        self.assertTrue(raw_dimension_digest["role_evidence"]["semantic_flags_differ_from_parenthesis_setting"])

        sidecar = json.loads(DIMENSION_INTERPRETATION_SIDECAR.read_text(encoding="utf-8"))
        corrected_digest = apply_provided_dimension_interpretations(raw_digest, sidecar)
        corrected_dimension = next(
            item
            for item in corrected_digest["dimensions"]
            if item["annotation_id"] == raw_dimension["annotation_id"]
        )
        self.assertEqual(corrected_dimension["measurement_kind"], "linear")
        self.assertEqual(corrected_dimension["value"], 135.0)
        self.assertEqual(corrected_dimension["unit"], "mm")
        self.assertEqual(corrected_dimension["role"], "driving")
        self.assertEqual(corrected_dimension["role_evidence"]["status"], "explicit_non_reference")
        self.assertEqual(
            corrected_dimension["role_evidence"]["method"],
            "reference_consensus_with_parentheses_disabled",
        )
        self.assertEqual(
            corrected_dimension["measurement_interpretation_evidence"]["original"],
            {"measurement_kind": "angle", "value": 135.0, "unit": "deg"},
        )
        self.assertEqual(
            corrected_dimension["measurement_interpretation_evidence"]["provided"],
            {"measurement_kind": "linear", "value": 135.0, "unit": "mm"},
        )
        self.assertEqual(corrected_dimension["source_evidence"]["model_dimension_type_code"], 1)
        self.assertEqual(corrected_dimension["source_evidence"]["dimension_type_code"], -1)
        self.assertEqual(corrected_dimension["source_evidence"]["system_value"], 2.356194490192346)
        self.assertEqual(raw_dimension_digest["measurement_kind"], "angle")
        self.assertEqual(raw_dimension_digest["unit"], "deg")
        validate_digest(corrected_digest)

        corrected_digest["drawing"]["standard_note"] = "ISO 2768 mK"
        tolerance = resolve_general_tolerances(corrected_digest)["dimensions"][
            corrected_digest["dimensions"].index(corrected_dimension)
        ]["general_tolerance_reference"]
        self.assertEqual(tolerance["status"], "resolved")
        self.assertEqual(tolerance["tolerance_notation"], "±0.5 mm")

    def test_dimension_interpretation_sidecar_rejects_unknown_annotation_and_unit_mismatch(self) -> None:
        digest = import_solidworks_probe_report(read_native_report())
        digest["drawing"]["file_name"] = "24-019-5298-copie.SLDDRW"
        sidecar = json.loads(DIMENSION_INTERPRETATION_SIDECAR.read_text(encoding="utf-8"))

        wrong_drawing = copy.deepcopy(digest)
        wrong_drawing["drawing"]["file_name"] = "another-drawing.SLDDRW"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "sidecar vise un autre dessin"):
            apply_provided_dimension_interpretations(wrong_drawing, sidecar)

        missing = copy.deepcopy(sidecar)
        missing["dimension_interpretations"][0]["annotation_id"] = "FeuilleX/ViewX/RD999"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "annotation_id absent du digest"):
            apply_provided_dimension_interpretations(digest, missing)

        wrong_unit = copy.deepcopy(sidecar)
        wrong_unit["dimension_interpretations"][0]["unit"] = "deg"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "cote non angulaire doit être en millimètres"):
            apply_provided_dimension_interpretations(digest, wrong_unit)

    def test_parentheses_mark_reference_but_driven_state_alone_does_not(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 0,
            "type_read_status": "returned",
        }
        raw_dimension["display_text_parts"] = {
            "prefix": None,
            "suffix": None,
            "callout_above": None,
            "callout_below": None,
        }
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "null_return"},
            "suffix": {"read_status": "null_return"},
        }

        without_marker_digest = import_solidworks_probe_report(source)
        without_marker = without_marker_digest["dimensions"][0]
        self.assertEqual(without_marker["role"], "unknown")
        self.assertEqual(without_marker["role_evidence"]["status"], "unresolved")
        self.assertEqual(without_marker["role_evidence"]["reference_marker_status"], "unavailable")
        self.assertEqual(without_marker["role"], "unknown")
        raw_dimension["display_text_parts"] = {"prefix": "", "suffix": ""}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": ""},
            "suffix": {"read_status": "returned", "text": ""},
        }
        empty_fragments = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(empty_fragments["role"], "unknown")
        self.assertEqual(empty_fragments["role_evidence"]["reference_marker_status"], "unavailable")
        without_marker_digest["drawing"]["standard_note"] = "ISO 2768 mK"
        unresolved = resolve_general_tolerances(without_marker_digest)["dimensions"][0][
            "general_tolerance_reference"
        ]
        self.assertEqual(unresolved["status"], "unresolved")
        self.assertIn("rôle de la cote", unresolved["reason"])

        raw_dimension["driven_state"] = 2
        raw_dimension["display_text_parts"] = {"prefix": "(", "suffix": ")"}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": "("},
            "suffix": {"read_status": "returned", "text": ")"},
        }
        with_marker_digest = import_solidworks_probe_report(source)
        with_marker = with_marker_digest["dimensions"][0]
        self.assertEqual(with_marker["role"], "reference")
        self.assertEqual(with_marker["role_evidence"]["status"], "detected")
        self.assertEqual(with_marker["role_evidence"]["method"], "parentheses_in_display_text_parts")
        with_marker_digest["drawing"]["standard_note"] = "ISO 2768 mK"
        not_applicable = resolve_general_tolerances(with_marker_digest)["dimensions"][0][
            "general_tolerance_reference"
        ]
        self.assertEqual(not_applicable["status"], "not_applicable")
        self.assertIn("cote de référence", not_applicable["reason"])

        raw_dimension["display_text_parts"] = {"callout_above": "(commentaire)"}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "null_return"},
            "suffix": {"read_status": "null_return"},
            "callout_above": {"read_status": "returned", "text": "(commentaire)"},
        }
        callout_only = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(callout_only["role"], "driving")
        self.assertEqual(callout_only["role_evidence"]["status"], "cad_state_only")
        self.assertEqual(callout_only["role_evidence"]["reference_marker_status"], "unavailable")

    def test_semantic_api_consensus_with_matching_display_evidence_classifies_role(self) -> None:
        for is_reference in (False, True):
            with self.subTest(is_reference=is_reference):
                source = read_native_report()
                raw_dimension = source["dimensions"][0]
                raw_dimension.update(
                    {
                        "system_value": 0.015,
                        "model_dimension_type_code": 0,
                        "dimension_type_code": 2,
                        "driven_state": 1,
                        "dimension_tolerance_evidence": {
                            "status": "returned",
                            "type_code": 0,
                            "type_read_status": "returned",
                        },
                        "reference_dimension_evidence": {
                            "status": "returned",
                            "display_dimension_is_reference": {
                                "method": "IDisplayDimension.IsReferenceDim",
                                "read_status": "returned",
                                "value": is_reference,
                            },
                            "dimension_is_reference": {
                                "method": "IDimension.IsReference",
                                "read_status": "returned",
                                "value": is_reference,
                            },
                            "show_parenthesis": {
                                "method": "IDisplayDimension.ShowParenthesis getter",
                                "read_status": "returned",
                                "value": is_reference,
                            },
                        },
                        "display_text_parts": {
                            "prefix": "",
                            "suffix": "",
                            "callout_above": "",
                            "callout_below": "",
                        },
                        "display_text_part_evidence": {
                            "prefix": {"read_status": "returned", "text": ""},
                            "suffix": {"read_status": "returned", "text": ""},
                        },
                    }
                )
                digest = import_solidworks_probe_report(source)
                dimension = digest["dimensions"][0]
                self.assertEqual(
                    dimension["role"],
                    "reference" if is_reference else "driving",
                )
                self.assertEqual(
                    dimension["role_evidence"]["status"],
                    "detected" if is_reference else "explicit_non_reference",
                )
                self.assertEqual(dimension["role_evidence"]["driven_state"], 1)
                digest["drawing"]["standard_note"] = "ISO 2768 mK"
                result = resolve_general_tolerances(digest)["dimensions"][0][
                    "general_tolerance_reference"
                ]
                self.assertEqual(
                    result["status"],
                    "not_applicable" if is_reference else "resolved",
                )
                if not is_reference:
                    self.assertEqual(result["tolerance_notation"], "±0.2 mm")

    def test_show_parenthesis_false_without_semantic_role_evidence_stays_unknown(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "error", "value": None},
            "dimension_is_reference": {"read_status": "error", "value": None},
            "show_parenthesis": {"read_status": "returned", "value": False},
        }
        raw_dimension["display_text_parts"] = {"prefix": "", "suffix": ""}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": ""},
            "suffix": {"read_status": "returned", "text": ""},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "unknown")
        self.assertEqual(dimension["role_evidence"]["status"], "unresolved")
        self.assertEqual(dimension["role_evidence"]["reference_marker_status"], "unavailable")

    def test_show_parenthesis_without_semantic_flags_classifies_the_display_only(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "error", "value": None},
            "dimension_is_reference": {"read_status": "error", "value": None},
            "show_parenthesis": {"read_status": "returned", "value": True},
        }
        raw_dimension["display_text_parts"] = {"prefix": "", "suffix": ""}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": ""},
            "suffix": {"read_status": "returned", "text": ""},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "reference")
        self.assertEqual(dimension["role_evidence"]["method"], "idisplaydimension_show_parenthesis")
        self.assertEqual(dimension["role_evidence"]["reference_marker_status"], "unavailable")

    def test_parenthesized_display_conflicting_with_semantic_false_stays_unresolved(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "returned", "value": False},
            "dimension_is_reference": {"read_status": "returned", "value": False},
            "show_parenthesis": {"read_status": "returned", "value": True},
        }
        raw_dimension["display_text_parts"] = {"prefix": "", "suffix": ""}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": ""},
            "suffix": {"read_status": "returned", "text": ""},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "unknown")
        self.assertEqual(dimension["role_evidence"]["status"], "conflict")
        self.assertTrue(dimension["role_evidence"]["semantic_flags_differ_from_parenthesis_setting"])

    def test_disagreeing_semantic_flags_without_display_evidence_stay_unresolved(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "returned", "value": True},
            "dimension_is_reference": {"read_status": "returned", "value": False},
            "show_parenthesis": {"read_status": "error", "value": None},
        }
        raw_dimension["display_text_parts"] = {"prefix": "18", "suffix": "mm"}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": "18"},
            "suffix": {"read_status": "returned", "text": "mm"},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "unknown")
        self.assertEqual(dimension["role_evidence"]["status"], "conflict")
        self.assertEqual(dimension["role_evidence"]["reference_marker_status"], "not_detected")

    def test_agreeing_positive_semantic_flags_without_display_marker_stay_unknown(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "returned", "value": True},
            "dimension_is_reference": {"read_status": "returned", "value": True},
            "show_parenthesis": {"read_status": "error", "value": None},
        }
        raw_dimension["display_text_parts"] = {"prefix": None, "suffix": None}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "null_return"},
            "suffix": {"read_status": "null_return"},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "unknown")
        self.assertEqual(dimension["role_evidence"]["status"], "unresolved")
        self.assertEqual(
            dimension["role_evidence"]["method"],
            "no_explicit_drawing_reference_marker",
        )
        self.assertIsNone(dimension["role_evidence"]["semantic_flags_differ_from_parenthesis_setting"])

    def test_semantic_consensus_true_with_parentheses_disabled_classifies_driving(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension.update(
            {
                "system_value": 0.135,
                "model_dimension_type_code": 0,
                "dimension_type_code": 2,
                "driven_state": 1,
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 1,
                    "type_read_status": "returned",
                },
                "reference_dimension_evidence": {
                    "display_dimension_is_reference": {"read_status": "returned", "value": True},
                    "dimension_is_reference": {"read_status": "returned", "value": True},
                    "show_parenthesis": {"read_status": "returned", "value": False},
                },
                "display_text_parts": {"prefix": "", "suffix": ""},
                "display_text_part_evidence": {
                    "prefix": {"read_status": "returned", "text": ""},
                    "suffix": {"read_status": "returned", "text": ""},
                },
            }
        )
        digest = import_solidworks_probe_report(source)
        dimension = digest["dimensions"][0]
        self.assertEqual(dimension["role"], "driving")
        self.assertEqual(dimension["role_evidence"]["status"], "explicit_non_reference")
        self.assertEqual(
            dimension["role_evidence"]["method"],
            "reference_consensus_with_parentheses_disabled",
        )
        self.assertTrue(dimension["role_evidence"]["semantic_flags_differ_from_parenthesis_setting"])
        digest["drawing"]["standard_note"] = "ISO 2768 mK"
        result = resolve_general_tolerances(digest)["dimensions"][0]["general_tolerance_reference"]
        self.assertEqual(result["status"], "not_applicable")
        self.assertIn("dimension de base", result["reason"])

    def test_positive_semantic_consensus_with_parentheses_disabled_resolves_general_tolerance(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension.update(
            {
                "system_value": 0.108,
                "model_dimension_type_code": 0,
                "dimension_type_code": 5,
                "diametric": True,
                "driven_state": 1,
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 0,
                    "type_names": ["swTolNONE"],
                    "type_read_status": "returned",
                },
                "reference_dimension_evidence": {
                    "display_dimension_is_reference": {"read_status": "returned", "value": True},
                    "dimension_is_reference": {"read_status": "returned", "value": True},
                    "show_parenthesis": {"read_status": "returned", "value": False},
                },
                "display_text_parts": {"prefix": "<MOD-DIAM>", "suffix": ""},
                "display_text_part_evidence": {
                    "prefix": {"read_status": "returned", "text": "<MOD-DIAM>"},
                    "suffix": {"read_status": "returned", "text": ""},
                },
            }
        )
        digest = import_solidworks_probe_report(source)
        dimension = digest["dimensions"][0]
        self.assertEqual(dimension["measurement_kind"], "diameter")
        self.assertEqual(dimension["value"], 108.0)
        self.assertEqual(dimension["role"], "driving")
        self.assertEqual(
            dimension["role_evidence"]["method"],
            "reference_consensus_with_parentheses_disabled",
        )
        digest["drawing"]["standard_note"] = "ISO 2768 mK"
        result = resolve_general_tolerances(digest)["dimensions"][0]["general_tolerance_reference"]
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["tolerance_notation"], "±0.3 mm")

    def test_parenthesis_text_conflicting_with_show_flag_leaves_role_unresolved(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["driven_state"] = 1
        raw_dimension["reference_dimension_evidence"] = {
            "display_dimension_is_reference": {"read_status": "returned", "value": False},
            "dimension_is_reference": {"read_status": "returned", "value": False},
            "show_parenthesis": {"read_status": "returned", "value": False},
        }
        raw_dimension["display_text_parts"] = {"prefix": "(", "suffix": ")"}
        raw_dimension["display_text_part_evidence"] = {
            "prefix": {"read_status": "returned", "text": "("},
            "suffix": {"read_status": "returned", "text": ")"},
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertEqual(dimension["role"], "unknown")
        self.assertEqual(dimension["role_evidence"]["status"], "conflict")
        self.assertEqual(dimension["role_evidence"]["method"], "conflicting_reference_signals")

    def test_report_analysis_exposes_gaps_instead_of_claiming_compliance(self) -> None:
        digest = import_solidworks_probe_report(read_native_report())
        report = analyze_digest(digest)

        self.assertEqual(report["origin"], "solidworks_extractor")
        self.assertEqual(report["source_report"]["probe_kind"], "solidworks_drawing_attachment_diagnostic")
        self.assertEqual(report["coverage"]["dimensions_total"], 31)
        self.assertEqual(report["coverage"]["dimensions_with_exact_feature_ref"], 0)
        self.assertEqual(report["coverage"]["dimensions_without_exact_feature_ref"], 31)
        self.assertEqual(report["coverage"]["dimensions_with_resolved_general_tolerance_reference"], 0)
        self.assertEqual(report["coverage"]["dimensions_with_unresolved_general_tolerance_reference"], 27)
        self.assertEqual(report["coverage"]["dimensions_with_not_applicable_general_tolerance_reference"], 4)
        self.assertEqual(report["drawing"]["general_tolerance_profile"]["status"], "resolved")
        self.assertEqual(report["drawing"]["standard_note_source"], "project_default")
        self.assertEqual(report["coverage"]["dimensions_with_displayed_text"], 0)
        self.assertEqual(report["coverage"]["dimensions_with_individual_tolerance"], 0)
        self.assertEqual(report["coverage"]["notes_total"], 0)
        self.assertEqual(report["coverage"]["notes_scan_status"], "not_available")
        self.assertEqual(report["coverage"]["dimensions_without_pattern_count"], 31)
        role_report = next(
            item
            for item in report["general_tolerance_references"]
            if item["annotation_id"] == "Feuille1/Vue de mise en plan1/RD19"
        )
        self.assertEqual(role_report["role"], "unknown")
        self.assertEqual(role_report["role_evidence"]["reference_marker_status"], "unavailable")
        self.assertEqual(report["coverage"]["extraction_errors"], [])
        self.assertTrue(report["coverage"]["extraction_warnings"])
        self.assertEqual(report["findings"], [])
        self.assertTrue(any("not proof" in item for item in report["limitations"]))

    def test_native_source_identity_feature_links_and_unresolved_angular_evidence_are_preserved(self) -> None:
        source = read_anonymized_edge_case_fixture()
        source["extraction_kind"] = "solidworks_native_drawing_extraction"
        source["drawing_source_identity"] = {
            "file_name": source["drawing_file_name"],
            "sha256": "a" * 64,
            "integrity_status": "unchanged_during_extraction",
        }
        source["read_only_execution_evidence"] = {
            "drawing_open_method": "ISldWorks.OpenDoc6",
            "source_hash_unchanged": True,
        }
        source["model_identity_evidence"] = [
            {"model_identity_id": "M0001", "configuration": "Default", "file_identity": {"sha256": "b" * 64}}
        ]
        source["annotation_feature_link_scope"] = "display_dimensions_with_directly_attached_faces_only"
        source["annotation_feature_links"] = [
            {"link_id": "FL00001", "annotation_id": "D-LINK", "feature_name": "Cut-Extrude1"}
        ]
        source["dimensions"][0]["model_identity_id"] = "M0001"
        source["dimensions"][0]["annotation_feature_link_ids"] = ["FL00001"]
        source["dimensions"][0]["angular_shorter_side_measurement_evidence"] = {
            "status": "unresolved",
            "value": None,
            "reason": "no exact side measurement",
        }

        digest = import_solidworks_probe_report(source)

        self.assertEqual(digest["source_report"]["extraction_kind"], source["extraction_kind"])
        self.assertEqual(digest["source_report"]["drawing_source_identity"], source["drawing_source_identity"])
        self.assertEqual(digest["source_report"]["read_only_execution_evidence"], source["read_only_execution_evidence"])
        self.assertEqual(digest["source_report"]["model_identity_evidence"], source["model_identity_evidence"])
        self.assertEqual(
            digest["source_report"]["annotation_feature_link_scope"],
            source["annotation_feature_link_scope"],
        )
        self.assertEqual(digest["source_report"]["annotation_feature_links"], source["annotation_feature_links"])
        self.assertEqual(
            digest["dimensions"][0]["source_evidence"]["angular_shorter_side_measurement_evidence"],
            source["dimensions"][0]["angular_shorter_side_measurement_evidence"],
        )
        self.assertEqual(digest["dimensions"][0]["source_evidence"]["model_identity_id"], "M0001")

    def test_import_does_not_mutate_the_source_report(self) -> None:
        source = read_native_report()
        before = copy.deepcopy(source)
        import_solidworks_probe_report(source)
        self.assertEqual(source, before)

    def test_unknown_dimension_parameter_type_fails_closed(self) -> None:
        source = read_native_report()
        source["dimensions"][0]["model_dimension_type_code"] = 99
        with self.assertRaisesRegex(SolidWorksProbeImportError, "n'a pas d'unité normalisée connue"):
            import_solidworks_probe_report(source)

    def test_missing_or_nonfinite_system_value_fails_closed(self) -> None:
        for value in (None, float("nan"), float("inf"), "0.01", True):
            with self.subTest(value=value):
                source = read_native_report()
                source["dimensions"][0]["system_value"] = value
                with self.assertRaises(SolidWorksProbeImportError):
                    import_solidworks_probe_report(source)

    def test_unsupported_or_non_read_only_report_is_rejected(self) -> None:
        source = read_native_report()
        source["read_only"] = False
        with self.assertRaisesRegex(SolidWorksProbeImportError, "read_only: true"):
            import_solidworks_probe_report(source)

        source = read_native_report()
        source["probe_kind"] = "solidworks_drawing_view_edge_visibility_diagnostic"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "probe_kind non pris en charge"):
            import_solidworks_probe_report(source)

    def test_unknown_units_are_not_silently_converted(self) -> None:
        source = read_native_report()
        source["system_value_unit_note"] = "Unités inconnues"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "conversion refusée"):
            import_solidworks_probe_report(source)

    def test_duplicate_or_missing_annotation_ids_are_rejected(self) -> None:
        source = read_native_report()
        source["dimensions"][1]["annotation_id"] = source["dimensions"][0]["annotation_id"]
        with self.assertRaisesRegex(SolidWorksProbeImportError, "annotation_id dupliqué"):
            import_solidworks_probe_report(source)

        source = read_native_report()
        source["dimensions"][0]["annotation_id"] = None
        with self.assertRaisesRegex(SolidWorksProbeImportError, "annotation_id doit être renseigné"):
            import_solidworks_probe_report(source)

    def test_unknown_display_type_is_kept_as_other_when_unit_type_is_known(self) -> None:
        source = read_native_report()
        source["dimensions"][0]["dimension_type_code"] = 987
        digest = import_solidworks_probe_report(source)
        self.assertEqual(digest["dimensions"][0]["measurement_kind"], "other")
        self.assertEqual(digest["dimensions"][0]["unit"], "mm")
        self.assertEqual(digest["dimensions"][0]["source_evidence"]["dimension_type_code"], 987)

    def test_verified_diameter_and_linear_radial_display_types_are_classified(self) -> None:
        cases = (
            (6, False, "diameter"),
            (14, False, "radius"),
            (14, True, "diameter"),
            (14, 1, "diameter"),
            (15, None, "diameter"),
            (15, False, "radius"),
        )
        for display_type, diametric, expected in cases:
            with self.subTest(display_type=display_type, diametric=diametric):
                source = read_native_report()
                raw_dimension = source["dimensions"][0]
                raw_dimension["dimension_type_code"] = display_type
                raw_dimension["diametric"] = diametric
                raw_dimension["display_text_parts"] = {}
                digest = import_solidworks_probe_report(source)
                self.assertEqual(digest["dimensions"][0]["measurement_kind"], expected)

    def test_explicit_chamfer_callouts_are_not_classified_as_general_linear_dimensions(self) -> None:
        cases = (
            (0, 2, {"prefix": "C"}),
            (1, 3, {"prefix": "CHANFREIN"}),
            (1, 3, {"callout_above": "5 × 45°"}),
            (1, 3, {"callout_above": "5 x 45 <MOD-DEG>"}),
        )
        for parameter_type, display_type, text_parts in cases:
            with self.subTest(parameter_type=parameter_type, text_parts=text_parts):
                source = read_native_report()
                raw_dimension = source["dimensions"][0]
                raw_dimension["model_dimension_type_code"] = parameter_type
                raw_dimension["dimension_type_code"] = display_type
                raw_dimension["display_text_parts"] = text_parts
                digest = import_solidworks_probe_report(source)
                self.assertEqual(digest["dimensions"][0]["measurement_kind"], "chamfer")

    def test_valid_individual_tolerance_limits_are_normalized_and_preserved(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["system_value"] = 0.01
        raw_dimension["model_dimension_type_code"] = 0
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 2,
            "type_names": ["swTolBILAT"],
            "type_name_mapping_status": "matched",
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "method": "IDimensionTolerance.GetMinValue2",
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
            "maximum": {
                "method": "IDimensionTolerance.GetMaxValue2",
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }

        digest = import_solidworks_probe_report(source)

        dimension = digest["dimensions"][0]
        self.assertAlmostEqual(dimension["value"], 10.0)
        self.assertEqual(dimension["individual_tolerance"]["unit"], "mm")
        self.assertAlmostEqual(dimension["individual_tolerance"]["lower_deviation"], -0.2)
        self.assertAlmostEqual(dimension["individual_tolerance"]["upper_deviation"], 0.2)
        self.assertEqual(
            dimension["source_evidence"]["dimension_tolerance_evidence"]["type_names"],
            ["swTolBILAT"],
        )
        validate_digest(digest)

    def test_fit_with_tolerance_uses_only_valid_signed_api_deviations(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["system_value"] = 0.02
        raw_dimension["model_dimension_type_code"] = 0
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 8,
            "type_names": ["swTolFITWITHTOL"],
            "type_name_mapping_status": "matched",
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "method": "IDimensionTolerance.GetMinValue2",
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.00004,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
            "maximum": {
                "method": "IDimensionTolerance.GetMaxValue2",
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.000007,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }

        digest = import_solidworks_probe_report(source)

        dimension = digest["dimensions"][0]
        self.assertAlmostEqual(dimension["value"], 20.0)
        self.assertEqual(
            dimension["individual_tolerance"],
            {"lower_deviation": -0.04, "upper_deviation": -0.007, "unit": "mm"},
        )
        evidence = dimension["source_evidence"]["dimension_tolerance_evidence"]
        self.assertEqual(evidence["type_code"], 8)
        self.assertEqual(evidence["minimum"]["system_value"], -0.00004)
        self.assertEqual(evidence["maximum"]["system_value"], -0.000007)
        validate_digest(digest)

    def test_symmetric_tolerance_uses_valid_maximum_as_mirrored_magnitude(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["system_value"] = 0.01
        raw_dimension["model_dimension_type_code"] = 0
        symmetric_warning = "Type de tolérance présent, mais les deux bornes numériques ne sont pas déclarées valides par SolidWorks."
        raw_dimension["warnings"] = [symmetric_warning]
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 4,
            "type_names": ["swTolSYMMETRIC"],
            "type_name_mapping_status": "matched",
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "method": "IDimensionTolerance.GetMinValue2",
                "read_status": "returned",
                "validity_code": 1,
                "system_value": 0.0,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": False,
            },
            "maximum": {
                "method": "IDimensionTolerance.GetMaxValue2",
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.00004,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }

        digest = import_solidworks_probe_report(source)
        tolerance = digest["dimensions"][0]["individual_tolerance"]

        self.assertEqual(tolerance["unit"], "mm")
        self.assertAlmostEqual(tolerance["lower_deviation"], -0.04)
        self.assertAlmostEqual(tolerance["upper_deviation"], 0.04)
        self.assertEqual(tolerance["normalization_method"], "symmetric_maximum_mirrored")
        self.assertEqual(
            digest["dimensions"][0]["source_evidence"]["dimension_tolerance_evidence"]["minimum"]["validity_code"],
            1,
        )
        self.assertEqual(digest["dimensions"][0]["source_evidence"]["warnings"], [symmetric_warning])
        self.assertFalse(any(symmetric_warning in warning for warning in digest["extraction_warnings"]))
        validate_digest(digest)

        digest["dimensions"][0]["general_tolerance_reference"] = {
            "status": "resolved",
            "lower_deviation": -0.02,
            "upper_deviation": 0.02,
            "unit": "mm",
            "standard": "ISO 2768-1:1989",
            "class": "m",
            "rule_ref": "test-only reference",
        }
        report = analyze_digest(digest)
        finding = next(item for item in report["findings"] if item["rule_id"] == "TOL-INDIVIDUAL-WIDER-THAN-GENERAL")
        self.assertEqual(
            finding["evidence"]["dimension"]["effective_tolerance"]["normalization_method"],
            "symmetric_maximum_mirrored",
        )

    def test_symmetric_tolerance_is_not_mirrored_without_exact_validity_pattern(self) -> None:
        base_evidence = {
            "status": "returned",
            "type_code": 4,
            "type_names": ["swTolSYMMETRIC"],
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "read_status": "returned",
                "validity_code": 1,
                "system_value": 0.0,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": False,
            },
            "maximum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.00004,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }
        invalid_variants = []
        invalid_maximum = copy.deepcopy(base_evidence)
        invalid_maximum["maximum"].update(validity_code=1, valid=False)
        invalid_variants.append(invalid_maximum)
        unavailable_minimum = copy.deepcopy(base_evidence)
        unavailable_minimum["minimum"].update(read_status="error")
        invalid_variants.append(unavailable_minimum)
        negative_magnitude = copy.deepcopy(base_evidence)
        negative_magnitude["maximum"]["system_value"] = -0.00004
        invalid_variants.append(negative_magnitude)

        for evidence in invalid_variants:
            with self.subTest(evidence=evidence):
                source = read_native_report()
                source["dimensions"][0]["dimension_tolerance_evidence"] = evidence
                digest = import_solidworks_probe_report(source)
                self.assertIsNone(digest["dimensions"][0]["individual_tolerance"])

    def test_angular_individual_tolerance_deviations_are_converted_to_degrees(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["model_dimension_type_code"] = 1
        raw_dimension["system_value"] = 0.7853981633974483
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 2,
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.01,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
            "maximum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.02,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }

        dimension = import_solidworks_probe_report(source)["dimensions"][0]

        self.assertEqual(dimension["individual_tolerance"]["unit"], "deg")
        self.assertAlmostEqual(dimension["individual_tolerance"]["lower_deviation"], -0.572957795)
        self.assertAlmostEqual(dimension["individual_tolerance"]["upper_deviation"], 1.14591559)

    def test_ambiguous_fit_alias_is_kept_but_usable_valid_limits_are_imported(self) -> None:
        source = read_native_report()
        raw_dimension = source["dimensions"][0]
        raw_dimension["system_value"] = 0.01
        raw_dimension["model_dimension_type_code"] = 0
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 7,
            "type_names": ["swTolFIT", "swTolMETRIC"],
            "type_name_mapping_status": "matched",
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.0001,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
            "maximum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.0001,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }
        dimension = import_solidworks_probe_report(source)["dimensions"][0]
        self.assertAlmostEqual(dimension["individual_tolerance"]["lower_deviation"], -0.1)
        self.assertEqual(
            dimension["source_evidence"]["dimension_tolerance_evidence"]["type_names"],
            ["swTolFIT", "swTolMETRIC"],
        )

    def test_thread_h7_and_invalid_fit_callouts_never_use_linear_general_tolerance(self) -> None:
        def source_with_profile() -> dict:
            report = read_native_report()
            report["notes_requested"] = True
            report["note_scan_status"] = "returned"
            report["notes"] = [
                {
                    "note_id": "N00001",
                    "sheet": "Feuille1",
                    "view": None,
                    "view_kind": "title_block",
                    "name": "ToleranceNote",
                    "text": "ISO 2768-mK:1989",
                    "source_method": "ISheet.TitleBlock.GetNotes -> INote.GetText",
                    "status": "returned",
                    "warnings": [],
                }
            ]
            report["note_view_evidence"] = [{"sheet": "Feuille1", "status": "returned"}]
            return report

        thread_report = source_with_profile()
        thread_raw = thread_report["dimensions"][0]
        thread_raw.update(
            {
                "system_value": 0.005,
                "model_dimension_type_code": 0,
                "dimension_type_code": 2,
                "diametric": False,
                "display_text_parts": {"prefix": None, "suffix": None, "callout_above": None, "callout_below": None},
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 0,
                    "type_names": ["swTolNONE"],
                    "minimum": {"read_status": "returned", "validity_code": 1, "system_value": None, "valid": False},
                    "maximum": {"read_status": "returned", "validity_code": 1, "system_value": None, "valid": False},
                },
                "callout_text_evidence": {
                    "api_evidence": {
                        "status": "text_returned",
                        "sources": [
                            {
                                "source": "IDisplayDimension.GetHoleCallout",
                                "read_status": "returned_text",
                                "text": "M5",
                            }
                        ],
                    },
                    "text_characterization": {
                        "status": "returned",
                        "text_sources": [
                            {"source": "IDisplayDimension.GetHoleCallout", "text": "M5"}
                        ],
                        "thread_designation_matches": [{"text": "M5"}],
                        "numeric_limits_inferred": False,
                    },
                },
            }
        )
        thread = import_solidworks_probe_report(thread_report)["dimensions"][0]
        self.assertEqual(thread["measurement_kind"], "thread")
        self.assertEqual(thread["value"], 5.0)
        self.assertIsNone(thread["individual_tolerance"])
        self.assertEqual(thread["general_tolerance_reference"]["status"], "not_applicable")
        self.assertEqual(
            thread["source_evidence"]["callout_text_evidence"],
            thread_raw["callout_text_evidence"],
        )

        h7_report = source_with_profile()
        h7_raw = h7_report["dimensions"][0]
        h7_raw.update(
            {
                "model_dimension_type_code": 0,
                "dimension_type_code": 2,
                "diametric": False,
                "display_text_parts": {},
                "dimension_tolerance_evidence": {"status": "returned", "type_code": 0, "type_names": ["swTolNONE"]},
                "callout_text_evidence": {
                    "api_evidence": {"status": "text_returned", "sources": []},
                    "text_characterization": {
                        "status": "returned",
                        "text_sources": [{"source": "IDisplayDimension.GetHoleCallout", "text": "Ø12 H7"}],
                        "h7_designation_matches": [{"text": "H7"}],
                        "numeric_limits_inferred": False,
                    },
                },
            }
        )
        h7 = import_solidworks_probe_report(h7_report)["dimensions"][0]
        self.assertEqual(h7["measurement_kind"], "other")
        self.assertEqual(h7["general_tolerance_reference"]["status"], "not_applicable")

        unresolved_callout_report = source_with_profile()
        unresolved_callout_raw = unresolved_callout_report["dimensions"][0]
        unresolved_callout_raw.update(
            {
                "model_dimension_type_code": 0,
                "dimension_type_code": 2,
                "diametric": False,
                "display_text_parts": {},
                "dimension_tolerance_evidence": {"status": "returned", "type_code": 0},
                "callout_text_evidence": {
                    "api_evidence": {
                        "status": "object_returned",
                        "sources": [
                            {
                                "source": "IDisplayDimension.GetHoleCallout",
                                "read_status": "returned_object",
                            }
                        ],
                    },
                    "text_characterization": {
                        "status": "no_text_returned",
                        "text_sources": [],
                        "numeric_limits_inferred": False,
                    },
                },
            }
        )
        unresolved_callout = import_solidworks_probe_report(unresolved_callout_report)["dimensions"][0]
        self.assertEqual(unresolved_callout["measurement_kind"], "hole_callout")
        self.assertEqual(unresolved_callout["general_tolerance_reference"]["status"], "not_applicable")

        fit_report = source_with_profile()
        fit_raw = fit_report["dimensions"][0]
        fit_raw.update(
            {
                "model_dimension_type_code": 0,
                "dimension_type_code": 2,
                "diametric": False,
                "display_text_parts": {},
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 7,
                    "type_names": ["swTolFIT", "swTolMETRIC"],
                    "bounds_value_semantics": "signed_deviation_from_nominal",
                    "minimum": {
                        "read_status": "returned",
                        "validity_code": 1,
                        "system_value": -0.0001,
                        "value_semantics": "signed_deviation_from_nominal",
                        "valid": False,
                    },
                    "maximum": {
                        "read_status": "returned",
                        "validity_code": 1,
                        "system_value": 0.0001,
                        "value_semantics": "signed_deviation_from_nominal",
                        "valid": False,
                    },
                },
                "callout_text_evidence": {
                    "api_evidence": {"status": "no_callout_returned", "sources": []},
                    "text_characterization": {
                        "status": "no_text_returned",
                        "text_sources": [],
                        "fit_tolerance_type_code": 7,
                        "fit_tolerance_type_names": ["swTolFIT", "swTolMETRIC"],
                        "numeric_limits_inferred": False,
                    },
                },
            }
        )
        fit = import_solidworks_probe_report(fit_report)["dimensions"][0]
        self.assertEqual(fit["measurement_kind"], "other")
        self.assertIsNone(fit["individual_tolerance"])
        self.assertEqual(fit["general_tolerance_reference"]["status"], "not_applicable")
        fit_evidence = fit["source_evidence"]["dimension_tolerance_evidence"]
        self.assertFalse(fit_evidence["minimum"]["valid"])
        self.assertEqual(fit_evidence["minimum"]["system_value"], -0.0001)
        self.assertFalse(fit_evidence["maximum"]["valid"])
        self.assertEqual(fit_evidence["maximum"]["system_value"], 0.0001)

    def test_invalid_tolerance_bound_is_not_promoted_to_digest(self) -> None:
        source = read_native_report()
        source["dimensions"][0]["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 2,
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "read_status": "returned",
                "validity_code": 1,
                "system_value": -0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": False,
            },
            "maximum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }
        digest = import_solidworks_probe_report(source)
        self.assertIsNone(digest["dimensions"][0]["individual_tolerance"])
        self.assertTrue(any("borne minimum" in warning for warning in digest["extraction_warnings"]))

    def test_returned_general_tolerance_note_is_detected_but_limits_stay_conservative(self) -> None:
        source = read_native_report()
        source["notes_requested"] = True
        source["note_scan_status"] = "returned"
        source["notes"] = [
            {
                "note_id": "N00001",
                "sheet": "Feuille1",
                "view": None,
                "view_kind": "title_block",
                "name": "GeneralTolerance",
                "text": "ISO 2768-mK:1989",
                "source_method": "ISheet.TitleBlock.GetNotes -> INote.GetText",
                "status": "returned",
                "warnings": [],
            }
        ]
        source["note_view_evidence"] = [{"sheet": "Feuille1", "status": "returned"}]

        digest = import_solidworks_probe_report(source)

        self.assertEqual(digest["notes"][0]["text"], "ISO 2768-mK:1989")
        self.assertEqual(digest["notes"][0]["view_kind"], "title_block")
        self.assertEqual(digest["notes"][0]["source_evidence"], source["notes"][0])
        self.assertEqual(digest["drawing"]["standard_note"], "ISO 2768-mK:1989")
        self.assertEqual(digest["drawing"]["general_tolerance_profile"]["status"], "resolved")
        self.assertTrue(any("Le résolveur dimensionnel applique" in item for item in digest["extraction_warnings"]))
        self.assertTrue(
            any(
                "seules les désignations ISO 2768-mK:1989" in item
                for item in digest["extraction_warnings"]
            )
        )
        validate_digest(digest)
        report = analyze_digest(digest)
        self.assertEqual(report["coverage"]["notes_total"], 1)
        self.assertEqual(report["coverage"]["notes_with_text"], 1)
        self.assertEqual(report["coverage"]["notes_scan_status"], "returned")

    def test_iso_note_resolves_verified_linear_dimension_without_individual_tolerance(self) -> None:
        source = read_native_report()
        source["notes_requested"] = True
        source["note_scan_status"] = "returned"
        source["notes"] = [
            {
                "note_id": "N-ISO",
                "sheet": "Feuille1",
                "view": None,
                "view_kind": "title_block",
                "name": "GeneralTolerance",
                "text": "ISO 2768 mK",
                "source_method": "ISheet.TitleBlock.GetNotes -> INote.GetText",
                "status": "returned",
                "warnings": [],
            }
        ]
        source["note_view_evidence"] = [{"sheet": "Feuille1", "status": "returned"}]
        raw_dimension = source["dimensions"][0]
        raw_dimension["system_value"] = 0.01
        raw_dimension["model_dimension_type_code"] = 0
        raw_dimension["dimension_type_code"] = 2
        raw_dimension["driven_state"] = 2
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 0,
            "type_names": ["swTolNONE"],
            "type_read_status": "returned",
            "minimum": {"read_status": "returned", "validity_code": 1, "valid": False},
            "maximum": {"read_status": "returned", "validity_code": 1, "valid": False},
        }

        digest = import_solidworks_probe_report(source)
        dimension = digest["dimensions"][0]
        reference = dimension["general_tolerance_reference"]

        self.assertEqual(digest["drawing"]["general_tolerance_profile"]["status"], "resolved")
        self.assertEqual(dimension["measurement_kind"], "linear")
        self.assertEqual(dimension["role"], "driving")
        self.assertIsNone(dimension["individual_tolerance"])
        self.assertEqual(reference["status"], "resolved")
        self.assertAlmostEqual(dimension["value"], 10.0)
        self.assertEqual(reference["lower_deviation"], -0.2)
        self.assertEqual(reference["upper_deviation"], 0.2)
        self.assertEqual(reference["rule_id"], "ISO2768-1-1989-T1-M-LINEAR-6-30")
        self.assertEqual(reference["profile_note_ids"], ["N-ISO"])
        validate_digest(digest)

    def test_explicit_shorter_side_length_resolves_angular_class_m_tolerance(self) -> None:
        import math

        source = read_native_report()
        source["notes_requested"] = True
        source["note_scan_status"] = "returned"
        source["notes"] = [
            {
                "note_id": "N-ISO",
                "view_kind": "title_block",
                "text": "ISO 2768 mK",
                "status": "returned",
            }
        ]
        raw_dimension = source["dimensions"][0]
        raw_dimension["model_dimension_type_code"] = 1
        raw_dimension["dimension_type_code"] = 3
        raw_dimension["system_value"] = math.radians(135.0)
        raw_dimension["driven_state"] = 2
        raw_dimension["angular_shorter_side_length"] = {
            "value": 40.0,
            "unit": "mm",
            "source": "explicit probe evidence",
        }
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 0,
            "type_names": ["swTolNONE"],
            "type_read_status": "returned",
        }

        digest = import_solidworks_probe_report(source)
        dimension = digest["dimensions"][0]

        self.assertEqual(dimension["measurement_kind"], "angle")
        self.assertEqual(dimension["unit"], "deg")
        self.assertAlmostEqual(dimension["value"], 135.0)
        self.assertEqual(dimension["angular_shorter_side_length"]["value"], 40.0)
        self.assertEqual(
            dimension["angular_shorter_side_length"]["source"],
            "explicit probe evidence",
        )
        self.assertEqual(dimension["general_tolerance_reference"]["status"], "resolved")
        self.assertEqual(dimension["general_tolerance_reference"]["tolerance_notation"], "±30′")
        self.assertEqual(dimension["general_tolerance_reference"]["lower_deviation"], -0.5)
        self.assertEqual(dimension["general_tolerance_reference"]["upper_deviation"], 0.5)
        self.assertEqual(
            dimension["general_tolerance_reference"]["angular_shorter_side_length_source"],
            "explicit probe evidence",
        )
        review = analyze_digest(digest)
        reported_reference = next(
            item
            for item in review["general_tolerance_references"]
            if item["annotation_id"] == dimension["annotation_id"]
        )
        self.assertEqual(
            reported_reference["angular_shorter_side_length_source"],
            "explicit probe evidence",
        )
        validate_digest(digest)

    def test_provided_dimension_role_sidecar_is_scoped_and_preserves_api_evidence(self) -> None:
        digest = import_solidworks_probe_report(read_native_report())
        target = find_dimension(
            digest,
            view_suffix="Vue de mise en plan1",
            annotation_name="RD19",
        )
        self.assertEqual(target["role"], "unknown")
        original_role_evidence = copy.deepcopy(target["role_evidence"])
        original_digest = copy.deepcopy(digest)
        sidecar = {
            "schema_version": "0.1.0",
            "drawing_file_name": digest["drawing"]["file_name"],
            "role_interpretations": [
                {
                    "annotation_id": target["annotation_id"],
                    "role": "driving",
                    "source": "PDF de validation, page 1: dimension visible sans parenthèses.",
                }
            ],
        }

        interpreted = apply_provided_dimension_role_interpretations(digest, sidecar)
        interpreted_target = next(
            dimension for dimension in interpreted["dimensions"]
            if dimension["annotation_id"] == target["annotation_id"]
        )
        self.assertEqual(digest, original_digest)
        self.assertEqual(interpreted_target["role"], "driving")
        self.assertEqual(interpreted_target["role_evidence"], original_role_evidence)
        self.assertEqual(
            interpreted_target["role_interpretation_evidence"],
            {
                "status": "provided",
                "method": "external_sidecar",
                "original_role": "unknown",
                "provided_role": "driving",
                "source": sidecar["role_interpretations"][0]["source"],
            },
        )
        self.assertTrue(
            any("interprétation visuelle de rôle" in warning for warning in interpreted["extraction_warnings"])
        )
        validate_digest(interpreted)

        wrong_drawing = copy.deepcopy(sidecar)
        wrong_drawing["drawing_file_name"] = "other-drawing.SLDDRW"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "vise un autre dessin"):
            apply_provided_dimension_role_interpretations(digest, wrong_drawing)

        wrong_annotation = copy.deepcopy(sidecar)
        wrong_annotation["role_interpretations"][0]["annotation_id"] = "Sheet1/View1/Missing"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "annotation_id absent du digest"):
            apply_provided_dimension_role_interpretations(digest, wrong_annotation)

        with self.assertRaisesRegex(SolidWorksProbeImportError, "rôle.*n'est pas unknown"):
            apply_provided_dimension_role_interpretations(interpreted, sidecar)

    def test_user_provided_standard_note_resolves_profile_with_explicit_provenance(self) -> None:
        source_digest = import_solidworks_probe_report(read_native_report())
        original_digest = copy.deepcopy(source_digest)
        sidecar = {
            "schema_version": "0.1.0",
            "standard_note": "ISO 2768 mK",
            "source": "L'utilisateur confirme que cette mention figure au cartouche de tous les plans.",
        }

        provided_digest = apply_provided_standard_note(source_digest, sidecar)
        self.assertEqual(source_digest, original_digest)
        self.assertEqual(provided_digest["drawing"]["standard_note"], "ISO 2768 mK")
        self.assertEqual(provided_digest["drawing"]["standard_note_source"], "provided")
        self.assertEqual(
            provided_digest["drawing"]["standard_note_provenance"],
            sidecar["source"],
        )
        self.assertIn(
            "La désignation de tolérance générale a été fournie explicitement",
            " ".join(provided_digest["extraction_warnings"]),
        )

        report = analyze_digest(provided_digest)
        self.assertEqual(report["drawing"]["general_tolerance_profile"]["status"], "resolved")
        self.assertEqual(report["drawing"]["general_tolerance_profile"]["source_note_ids"], [])
        self.assertEqual(report["drawing"]["standard_note_source"], "provided")
        self.assertEqual(report["drawing"]["standard_note_provenance"], sidecar["source"])

        with self.assertRaisesRegex(SolidWorksProbeImportError, "source doit décrire"):
            apply_provided_standard_note(
                source_digest,
                {"schema_version": "0.1.0", "standard_note": "ISO 2768 mK", "source": " "},
            )

    def test_external_sidecar_maps_exactly_and_never_overwrites_existing_data(self) -> None:
        digest = {
            "dimensions": [
                {
                    "annotation_id": "Sheet1/View1/Angle1",
                    "measurement_kind": "angle",
                    "value": 135.0,
                    "unit": "deg",
                    "general_tolerance_reference": {"status": "unresolved"},
                    "source_evidence": {},
                }
            ]
        }
        sidecar = {
            "schema_version": "0.1.0",
            "angular_shorter_side_lengths": [
                {
                    "annotation_id": "Sheet1/View1/Angle1",
                    "value": 40.0,
                    "unit": "mm",
                    "source": "mesure contrôlée en atelier",
                }
            ],
        }

        merged = apply_angular_shorter_side_inputs(digest, sidecar)
        dimension = merged["dimensions"][0]
        self.assertEqual(
            dimension["angular_shorter_side_length"],
            {"value": 40.0, "unit": "mm", "source": "mesure contrôlée en atelier"},
        )
        self.assertEqual(
            dimension["source_evidence"]["angular_shorter_side_length_input_method"],
            "external_sidecar",
        )
        self.assertNotIn("angular_shorter_side_length", digest["dimensions"][0])

        unknown_id = copy.deepcopy(sidecar)
        unknown_id["angular_shorter_side_lengths"][0]["annotation_id"] = "absent"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "absent du digest"):
            apply_angular_shorter_side_inputs(digest, unknown_id)

        duplicate_id = copy.deepcopy(sidecar)
        duplicate_id["angular_shorter_side_lengths"].append(
            copy.deepcopy(duplicate_id["angular_shorter_side_lengths"][0])
        )
        with self.assertRaisesRegex(SolidWorksProbeImportError, "dupliqué"):
            apply_angular_shorter_side_inputs(digest, duplicate_id)

        with self.assertRaisesRegex(SolidWorksProbeImportError, "existe déjà"):
            apply_angular_shorter_side_inputs(merged, sidecar)

    def test_external_angular_length_without_provenance_stays_unresolved(self) -> None:
        import math

        for source_value in (None, "", 42):
            with self.subTest(source=source_value):
                source = read_native_report()
                source["notes_requested"] = True
                source["note_scan_status"] = "returned"
                source["notes"] = [
                    {
                        "note_id": "N-ISO",
                        "view_kind": "title_block",
                        "text": "ISO 2768 mK",
                        "status": "returned",
                    }
                ]
                raw_dimension = source["dimensions"][0]
                raw_dimension["model_dimension_type_code"] = 1
                raw_dimension["dimension_type_code"] = 3
                raw_dimension["system_value"] = math.radians(135.0)
                raw_dimension["driven_state"] = 2
                raw_dimension["angular_shorter_side_length"] = {
                    "value": 40.0,
                    "unit": "mm",
                    "source": source_value,
                }
                raw_dimension["dimension_tolerance_evidence"] = {
                    "status": "returned",
                    "type_code": 0,
                    "type_names": ["swTolNONE"],
                    "type_read_status": "returned",
                }

                digest = import_solidworks_probe_report(source)
                dimension = digest["dimensions"][0]
                self.assertEqual(dimension["general_tolerance_reference"]["status"], "unresolved")
                self.assertIn("provenance", dimension["general_tolerance_reference"]["reason"])
                self.assertEqual(
                    dimension["source_evidence"]["angular_shorter_side_length"]["source"],
                    source_value,
                )
                validate_digest(digest)

    def test_duplicate_or_malformed_notes_are_rejected(self) -> None:
        source = read_native_report()
        source["notes"] = [
            {"note_id": "N1", "text": "A"},
            {"note_id": "N1", "text": "B"},
        ]
        with self.assertRaisesRegex(SolidWorksProbeImportError, "note_id dupliqué"):
            import_solidworks_probe_report(source)

        source["notes"] = [{"note_id": "N2", "text": 42}]
        with self.assertRaisesRegex(SolidWorksProbeImportError, "text doit être une chaîne"):
            import_solidworks_probe_report(source)

    def test_invalid_source_warnings_are_rejected(self) -> None:
        source = read_native_report()
        source["dimensions"][0]["warnings"] = "unexpected string"
        with self.assertRaisesRegex(SolidWorksProbeImportError, "warnings doit être une liste"):
            import_solidworks_probe_report(source)

    def test_extraction_warning_contract_is_validated(self) -> None:
        digest = import_solidworks_probe_report(read_native_report())
        digest["extraction_warnings"] = ["ok", 1]
        with self.assertRaises(DigestValidationError):
            validate_digest(digest)


if __name__ == "__main__":
    unittest.main()
