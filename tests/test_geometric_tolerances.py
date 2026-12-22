from __future__ import annotations

import unittest

from solidworks_review.geometric_tolerances import build_geometric_tolerance_review


class GeometricToleranceReviewTests(unittest.TestCase):
    def make_digest(self, source_report: dict | None = None) -> dict:
        return {
            "schema_version": "0.1.0",
            "origin": "solidworks_extractor",
            "drawing": {
                "file_name": "geometric.slddrw",
                "general_tolerance_profile": {
                    "status": "resolved",
                    "edition": "1989",
                    "geometric_class": "K",
                    "geometric_class_resolution": {"status": "not_implemented"},
                },
            },
            "source_report": source_report,
        }

    def make_annotation(self, xml: str, *, frame_status: str = "returned") -> dict:
        return {
            "index": 3,
            "annotation_name": "GTol1",
            "annotation_type_code": 5,
            "specific_annotation_read_status": "returned_object",
            "specific_annotation_text_evidence": {
                "interface": "IGtol",
                "interface_read_status": "returned",
                "status": "returned",
                "frame_evidence": {
                    "format_name": "GTOL_SW2022",
                    "status": "returned",
                    "reported_frame_count": 1,
                    "truncated": False,
                    "frames": [
                        {
                            "index": 1,
                            "status": frame_status,
                            "symbol_xml_read": {"read_status": "returned"},
                            "symbol_xml": xml,
                        }
                    ],
                },
            },
        }

    def make_source_report(self, annotation: dict, *, scan_status: str = "returned") -> dict:
        return {
            "annotations_requested": True,
            "annotation_scan_status": scan_status,
            "document_units_evidence": {
                "status": "returned",
                "length_unit_code": 0,
                "length_unit_symbol": "mm",
                "display_units_only": True,
            },
            "annotation_view_evidence": [
                {
                    "sheet": "Sheet1",
                    "view": "Sheet1",
                    "view_kind": "sheet",
                    "status": "returned",
                    "annotations": [annotation],
                }
            ],
        }

    def test_without_native_annotation_evidence_class_k_is_not_evaluated(self) -> None:
        review = build_geometric_tolerance_review(self.make_digest())

        self.assertEqual(review["status"], "not_evaluated")
        self.assertEqual(review["profile_status"], "recognized_not_resolved")
        self.assertEqual(review["raw_evidence_status"], "unavailable")
        self.assertEqual(review["normative_table_status"], "not_implemented_not_verified_against_official_iso_text")
        self.assertEqual(review["compliance_status"], "not_assessed")
        self.assertEqual(review["coverage"]["gtol_annotations_total"], 0)
        self.assertFalse(review["source_provenance"]["official_1989_table_text_verified"])
        self.assertEqual(
            review["evaluation_blockers"],
            [
                "official_iso_2768_2_1989_table_text_not_verified",
                "reference_dimensions_and_applicability_not_established",
                "individual_geometric_tolerance_precedence_not_implemented",
            ],
        )
        self.assertIn("n'est pas évaluée", review["reason"])

    def test_gtol_frame_is_summarized_as_raw_evidence_without_k_conformity(self) -> None:
        xml = (
            "<GtolFrame><ToleranceSymbol>IGTOL-PERP</ToleranceSymbol>"
            "<ToleranceRangeInfo><PrimaryToleranceValue>0,4</PrimaryToleranceValue>"
            "<PrimaryRangeSymbol></PrimaryRangeSymbol></ToleranceRangeInfo>"
            "<DatumCompartment><DatumDetail><DatumLetter>A</DatumLetter></DatumDetail></DatumCompartment>"
            "</GtolFrame>"
        )
        source_report = self.make_source_report(self.make_annotation(xml))
        review = build_geometric_tolerance_review(self.make_digest(source_report))

        self.assertEqual(review["raw_evidence_status"], "returned")
        self.assertEqual(review["document_units_status"], "returned")
        self.assertEqual(review["document_length_unit_code"], 0)
        self.assertEqual(review["document_length_unit_symbol"], "mm")
        self.assertEqual(
            review["document_unit_evidence_role"],
            "document_display_unit_only_not_proof_of_gtol_value_unit",
        )
        self.assertEqual(review["coverage"]["gtol_annotations_total"], 1)
        self.assertEqual(review["coverage"]["reported_frames_total"], 1)
        self.assertEqual(review["coverage"]["frames_with_parseable_xml"], 1)
        self.assertEqual(len(review["frames"]), 1)
        frame = review["frames"][0]
        self.assertEqual(frame["symbol"], "IGTOL-PERP")
        self.assertEqual(frame["primary_tolerance_value_raw"], "0,4")
        self.assertEqual(frame["datum_letters_raw"], ["A"])
        self.assertEqual(frame["datum_letters_status"], "returned")
        self.assertEqual(frame["value_interpretation_status"], "raw_string_not_parsed_or_converted")
        self.assertEqual(frame["source_locator"]["annotation_name"], "GTol1")
        self.assertEqual(review["status"], "not_evaluated")
        self.assertEqual(review["compliance_status"], "not_assessed")
        self.assertNotIn("lower_deviation", frame)
        self.assertNotIn("upper_deviation", frame)

    def test_malformed_frame_xml_makes_raw_inventory_partial_and_keeps_locator(self) -> None:
        source_report = self.make_source_report(self.make_annotation("<GtolFrame><broken>"))
        review = build_geometric_tolerance_review(self.make_digest(source_report))

        self.assertEqual(review["raw_evidence_status"], "partial")
        self.assertEqual(review["coverage"]["gtol_annotations_with_incomplete_evidence"], 1)
        self.assertEqual(review["frames"][0]["xml_parse_status"], "malformed")
        self.assertEqual(review["frames"][0]["source_locator"]["frame_index"], 1)
        self.assertIsNone(review["frames"][0].get("symbol"))
        self.assertEqual(review["status"], "not_evaluated")

    def test_empty_annotation_view_is_valid_when_the_scan_reports_returned(self) -> None:
        source_report = {
            "annotations_requested": True,
            "annotation_scan_status": "returned",
            "annotation_view_evidence": [
                {
                    "sheet": "Sheet1",
                    "view": "View1",
                    "view_kind": "model_view",
                    "status": "empty",
                    "annotations": [],
                }
            ],
        }

        review = build_geometric_tolerance_review(self.make_digest(source_report))

        self.assertEqual(review["raw_evidence_status"], "returned")
        self.assertEqual(review["coverage"]["gtol_annotations_total"], 0)
        self.assertEqual(review["coverage"]["extracted_frames_total"], 0)
        self.assertEqual(review["status"], "not_evaluated")

    def test_legacy_gtol_arrays_are_preserved_raw_without_xml_conversion(self) -> None:
        annotation = self.make_annotation("", frame_status="returned")
        specific = annotation["specific_annotation_text_evidence"]
        frame_evidence = specific["frame_evidence"]
        frame_evidence["format_name"] = "GTOL_SW2021"
        frame = frame_evidence["frames"][0]
        frame.pop("symbol_xml")
        frame.pop("symbol_xml_read")
        frame["symbols"] = ["<GTOL-ANGULAR>", "MMC", "", "A", "", ""]
        frame["values"] = ["0.1", "A", "", ""]
        frame["symbols_read"] = {"read_status": "returned_values"}
        frame["values_read"] = {"read_status": "returned_values"}
        review = build_geometric_tolerance_review(self.make_digest(self.make_source_report(annotation)))

        self.assertEqual(review["raw_evidence_status"], "returned")
        self.assertEqual(review["coverage"]["frames_with_complete_legacy_arrays"], 1)
        self.assertEqual(review["frames"][0]["xml_parse_status"], "not_applicable_legacy_format")
        self.assertEqual(review["frames"][0]["legacy_symbols_raw"][0], "<GTOL-ANGULAR>")
        self.assertEqual(review["frames"][0]["legacy_values_raw"][0], "0.1")
        self.assertIsNone(review["frames"][0].get("primary_tolerance_value_raw"))
        self.assertEqual(review["status"], "not_evaluated")

    def test_partial_annotation_scan_is_not_reported_as_complete(self) -> None:
        xml = "<GtolFrame><ToleranceSymbol>IGTOL-SYMMETRY</ToleranceSymbol></GtolFrame>"
        source_report = self.make_source_report(
            self.make_annotation(xml),
            scan_status="partial",
        )
        review = build_geometric_tolerance_review(self.make_digest(source_report))

        self.assertEqual(review["raw_evidence_status"], "partial")
        self.assertEqual(review["coverage"]["annotation_scan_status"], "partial")
        self.assertEqual(review["frames"][0]["symbol"], "IGTOL-SYMMETRY")
        self.assertEqual(review["compliance_status"], "not_assessed")


if __name__ == "__main__":
    unittest.main()
