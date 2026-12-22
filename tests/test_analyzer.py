from __future__ import annotations

import json
import unittest
from pathlib import Path

from solidworks_review.analyzer import DigestValidationError, analyze_digest, validate_digest


FIXTURE = Path(__file__).parents[1] / "examples" / "digest-synthetic.json"


def general_tolerance(lower: float = -0.2, upper: float = 0.2) -> dict:
    return {
        "status": "resolved",
        "lower_deviation": lower,
        "upper_deviation": upper,
        "unit": "mm",
        "standard": "ISO 2768-1:1989",
        "class": "m",
        "rule_ref": "test fixture only",
    }


def dimension(
    annotation_id: str,
    *,
    feature: str | None,
    value: float = 21.3,
    kind: str = "diameter",
    individual: dict | None = None,
    role: str = "driving",
    confidence: str = "exact",
    pattern_count: int = 1,
) -> dict:
    feature_ref = None if feature is None else {"id": feature, "confidence": confidence}
    return {
        "annotation_id": annotation_id,
        "sheet": "Sheet1",
        "view": "Front",
        "displayed_text": f"Ø{value:g}" if kind == "diameter" else f"{value:g}",
        "measurement_kind": kind,
        "value": value,
        "unit": "mm",
        "role": role,
        "pattern_count": pattern_count,
        "physical_feature_ref": feature_ref,
        "individual_tolerance": individual,
        "general_tolerance_reference": general_tolerance(),
    }


def digest(dimensions: list[dict]) -> dict:
    return {
        "schema_version": "0.1.0",
        "origin": "synthetic_fixture",
        "drawing": {
            "file_name": "test.slddrw",
            "solidworks_version": None,
            "standard_note": "ISO 2768-mK",
        },
        "dimensions": dimensions,
        "extraction_errors": [],
    }


class DuplicateDimensionTests(unittest.TestCase):
    def test_same_hole_and_same_diameter_is_reported_as_duplicate(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="hole-1", value=7.6),
                dimension("D2", feature="hole-1", value=7.6),
            ])
        )
        self.assertEqual([f["rule_id"] for f in result["findings"]], ["DIM-SAME-FEATURE-DUPLICATE"])
        self.assertEqual(result["findings"][0]["evidence"]["physical_feature_ref"], "hole-1")
        self.assertEqual(result["findings"][0]["evidence"]["dimensions"][0]["annotation_id"], "D1")

    def test_different_holes_with_same_diameter_are_not_duplicates(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="hole-1", value=8.2),
                dimension("D2", feature="hole-2", value=8.2),
            ])
        )
        self.assertEqual(result["findings"], [])

    def test_same_hole_with_different_nominal_values_is_a_conflict(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="hole-1", value=16.4),
                dimension("D2", feature="hole-1", value=16.6),
            ])
        )
        self.assertEqual(result["findings"][0]["rule_id"], "DIM-SAME-FEATURE-VALUE-CONFLICT")
        self.assertEqual(result["findings"][0]["severity"], "high")

    def test_same_hole_with_different_tolerances_is_a_conflict(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="hole-1", value=24.3, individual={"lower_deviation": -0.2, "upper_deviation": 0.2, "unit": "mm"}),
                dimension("D2", feature="hole-1", value=24.3, individual={"lower_deviation": -0.5, "upper_deviation": 0.5, "unit": "mm"}),
            ])
        )
        self.assertEqual(result["findings"][0]["rule_id"], "DIM-SAME-FEATURE-TOLERANCE-CONFLICT")

    def test_inferred_feature_reference_does_not_create_a_definitive_duplicate(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="maybe-hole-1", value=9.7, confidence="inferred"),
                dimension("D2", feature="maybe-hole-1", value=9.7, confidence="inferred"),
            ])
        )
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["coverage"]["dimensions_with_inferred_feature_ref"], 2)

    def test_reference_dimensions_are_not_grouped_as_driving_dimensions(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="hole-1", value=13.8, role="driving"),
                dimension("D2", feature="hole-1", value=13.8, role="reference"),
            ])
        )
        self.assertEqual(result["findings"], [])

    def test_pattern_count_is_part_of_the_semantic_key(self) -> None:
        result = analyze_digest(
            digest([
                dimension("D1", feature="pattern-1", value=19.4, pattern_count=1),
                dimension("D2", feature="pattern-1", value=19.4, pattern_count=4),
            ])
        )
        self.assertEqual(result["findings"], [])

    def test_unknown_pattern_count_does_not_create_a_duplicate_finding(self) -> None:
        first = dimension("D1", feature="pattern-1", value=19.4)
        second = dimension("D2", feature="pattern-1", value=19.4)
        first["pattern_count"] = None
        second["pattern_count"] = None
        result = analyze_digest(digest([first, second]))
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["coverage"]["dimensions_with_pattern_count"], 0)
        self.assertEqual(result["coverage"]["dimensions_without_pattern_count"], 2)


class ToleranceComparisonTests(unittest.TestCase):
    def test_plus_minus_point_five_is_more_permissive_than_point_two(self) -> None:
        result = analyze_digest(
            digest([
                dimension(
                    "L1",
                    feature="edge-1",
                    value=11.2,
                    kind="linear",
                    individual={"lower_deviation": -0.5, "upper_deviation": 0.5, "unit": "mm"},
                )
            ])
        )
        finding = result["findings"][0]
        self.assertEqual(finding["rule_id"], "TOL-INDIVIDUAL-WIDER-THAN-GENERAL")
        self.assertIn("plus permissive", finding["title"])
        self.assertEqual(finding["norm_reference"]["class"], "m")

    def test_equal_tolerance_is_reported_as_informational(self) -> None:
        result = analyze_digest(
            digest([
                dimension(
                    "L1",
                    feature="edge-1",
                    value=15.6,
                    kind="linear",
                    individual={"lower_deviation": -0.2, "upper_deviation": 0.2, "unit": "mm"},
                )
            ])
        )
        finding = result["findings"][0]
        self.assertEqual(finding["rule_id"], "TOL-INDIVIDUAL-EQUAL-TO-GENERAL")
        self.assertEqual(finding["severity"], "info")

    def test_tighter_tolerance_is_not_called_unnecessary(self) -> None:
        result = analyze_digest(
            digest([
                dimension(
                    "L1",
                    feature="edge-1",
                    value=22.4,
                    kind="linear",
                    individual={"lower_deviation": -0.1, "upper_deviation": 0.1, "unit": "mm"},
                )
            ])
        )
        finding = result["findings"][0]
        self.assertEqual(finding["rule_id"], "TOL-INDIVIDUAL-TIGHTER-THAN-GENERAL")
        self.assertEqual(finding["severity"], "info")
        self.assertIn("ne permet pas de la qualifier d'inutile", finding["message"])

    def test_partially_shifted_interval_requires_review(self) -> None:
        result = analyze_digest(
            digest([
                dimension(
                    "L1",
                    feature="edge-1",
                    value=27.1,
                    kind="linear",
                    individual={"lower_deviation": -0.1, "upper_deviation": 0.5, "unit": "mm"},
                )
            ])
        )
        self.assertEqual(result["findings"][0]["rule_id"], "TOL-INDIVIDUAL-DIFFERS-FROM-GENERAL")

    def test_unresolved_general_profile_does_not_guess(self) -> None:
        item = dimension(
            "L1",
            feature="edge-1",
            value=18.3,
            kind="linear",
            individual={"lower_deviation": -0.5, "upper_deviation": 0.5, "unit": "mm"},
        )
        item["general_tolerance_reference"] = {"status": "unresolved", "reason": "edition missing"}
        data = digest([item])
        data["drawing"]["standard_note"] = "ISO 2768-fK"
        result = analyze_digest(data)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["coverage"]["dimensions_with_resolved_general_tolerance_reference"], 0)


class DigestContractTests(unittest.TestCase):
    def test_note_records_are_validated_and_included_in_coverage(self) -> None:
        data = digest([])
        data["notes"] = [
            {
                "note_id": "N1",
                "sheet": "Sheet1",
                "view": None,
                "view_kind": "title_block",
                "text": "ISO 2768-mK",
                "source_evidence": {"source_method": "ISheet.TitleBlock.GetNotes"},
            }
        ]
        report = analyze_digest(data)
        self.assertEqual(report["coverage"]["notes_total"], 1)
        self.assertEqual(report["coverage"]["notes_with_text"], 1)
        self.assertEqual(report["coverage"]["notes_scan_status"], "not_available")

        malformed = digest([])
        malformed["notes"] = [{"note_id": "N2"}]
        with self.assertRaisesRegex(DigestValidationError, "text doit être présent"):
            validate_digest(malformed)

    def test_native_gtol_frames_are_exposed_without_a_k_conformity_verdict(self) -> None:
        data = digest([])
        data["origin"] = "solidworks_extractor"
        data["source_report"] = {
            "annotations_requested": True,
            "annotation_scan_status": "returned",
            "annotation_view_evidence": [
                {
                    "sheet": "Sheet1",
                    "view": "Sheet1",
                    "view_kind": "sheet",
                    "status": "returned",
                    "annotations": [
                        {
                            "index": 1,
                            "annotation_name": "GTol1",
                            "annotation_type_code": 5,
                            "specific_annotation_read_status": "returned_object",
                            "specific_annotation_text_evidence": {
                                "frame_evidence": {
                                    "format_name": "GTOL_SW2022",
                                    "status": "returned",
                                    "reported_frame_count": 1,
                                    "truncated": False,
                                    "frames": [
                                        {
                                            "index": 1,
                                            "status": "returned",
                                            "symbol_xml_read": {"read_status": "returned"},
                                            "symbol_xml": (
                                                "<GtolFrame><ToleranceSymbol>IGTOL-SYMMETRY</ToleranceSymbol>"
                                                "<ToleranceRangeInfo><PrimaryToleranceValue>0,6</PrimaryToleranceValue>"
                                                "</ToleranceRangeInfo></GtolFrame>"
                                            ),
                                        }
                                    ],
                                }
                            },
                        }
                    ],
                }
            ],
        }

        report = analyze_digest(data)

        self.assertEqual(report["geometric_tolerance_review"]["status"], "evaluated")
        self.assertEqual(
            report["geometric_tolerance_review"]["normative_table_status"],
            "resolved_from_user_confirmed_csv",
        )
        self.assertEqual(report["geometric_tolerance_review"]["compliance_status"], "indeterminate")
        self.assertTrue(
            any(
                "class K table rules are resolved from the user-supplied CSV" in item
                for item in report["limitations"]
            )
        )
        self.assertFalse(
            any(
                "no K value or applicability is resolved" in item
                for item in report["limitations"]
            )
        )
        self.assertEqual(report["geometric_tolerance_review"]["frames"][0]["symbol"], "IGTOL-SYMMETRY")
        self.assertEqual(report["geometric_tolerance_review"]["frames"][0]["primary_tolerance_value_raw"], "0,6")
        self.assertEqual(report["coverage"]["geometric_tolerance_annotations_total"], 1)
        self.assertEqual(report["coverage"]["geometric_tolerance_frames_total"], 1)
        self.assertEqual(report["findings"], [])

    def test_synthetic_fixture_runs(self) -> None:
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = analyze_digest(data)
        rule_ids = {finding["rule_id"] for finding in result["findings"]}
        self.assertIn("DIM-SAME-FEATURE-DUPLICATE", rule_ids)
        self.assertIn("TOL-INDIVIDUAL-WIDER-THAN-GENERAL", rule_ids)
        self.assertEqual(result["coverage"]["dimensions_total"], 4)

    def test_repeated_annotation_ids_are_rejected(self) -> None:
        with self.assertRaises(DigestValidationError):
            validate_digest(digest([dimension("D1", feature="hole-1"), dimension("D1", feature="hole-1")] ))

    def test_unknown_tolerance_normalization_method_is_rejected(self) -> None:
        item = dimension(
            "L1",
            feature="edge-1",
            kind="linear",
            individual={
                "lower_deviation": -0.04,
                "upper_deviation": 0.04,
                "unit": "mm",
                "normalization_method": "guessed_from_text",
            },
        )
        with self.assertRaisesRegex(DigestValidationError, "normalization_method n'est pas pris en charge"):
            validate_digest(digest([item]))

    def test_invalid_tolerance_order_is_rejected(self) -> None:
        item = dimension(
            "L1",
            feature="edge-1",
            kind="linear",
            individual={"lower_deviation": 0.5, "upper_deviation": -0.5, "unit": "mm"},
        )
        with self.assertRaises(DigestValidationError):
            validate_digest(digest([item]))

    def test_malformed_enum_values_are_reported_as_validation_errors(self) -> None:
        item = dimension("D1", feature="hole-1")
        item["unit"] = []
        with self.assertRaises(DigestValidationError):
            validate_digest(digest([item]))

        item = dimension("D2", feature="hole-2")
        item["physical_feature_ref"]["confidence"] = []
        with self.assertRaises(DigestValidationError):
            validate_digest(digest([item]))


if __name__ == "__main__":
    unittest.main()
