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
                    "geometric_class_resolution": {"status": "resolved_from_user_confirmed_csv"},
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

    def test_without_native_annotation_evidence_resolves_table_but_keeps_compliance_indeterminate(self) -> None:
        review = build_geometric_tolerance_review(self.make_digest())

        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["profile_status"], "resolved_from_user_confirmed_source")
        self.assertEqual(review["raw_evidence_status"], "unavailable")
        self.assertEqual(review["normative_table_status"], "resolved_from_user_confirmed_csv")
        self.assertEqual(review["compliance_status"], "indeterminate")
        self.assertEqual(review["coverage"]["gtol_annotations_total"], 0)
        self.assertEqual(review["coverage"]["class_k_rules_total"], 20)
        self.assertEqual(review["coverage"]["class_k_rules_with_numeric_thresholds"], 15)
        self.assertEqual(review["source_provenance"]["verification_status"], "user_confirmed_transcription_and_table_references")
        self.assertFalse(review["source_provenance"]["independently_verified_by_software"])
        self.assertIn("lien exact", " ".join(review["evaluation_limitations"]).casefold())
        self.assertIn("Aucun cadre GTol", review["reason"])
        self.assertIn("indéterminée", review["reason"])

    def test_unresolved_k_profile_does_not_claim_rules_were_applied_to_the_drawing(self) -> None:
        digest = self.make_digest()
        digest["drawing"]["general_tolerance_profile"]["status"] = "unresolved"
        digest["drawing"]["general_tolerance_profile"].pop("edition")

        review = build_geometric_tolerance_review(digest)

        self.assertEqual(review["status"], "profile_unresolved")
        self.assertEqual(review["profile_status"], "profile_unresolved")
        self.assertEqual(review["applicability_status"], "profile_unresolved")
        self.assertEqual(review["compliance_status"], "indeterminate")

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
        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["compliance_status"], "indeterminate")
        self.assertEqual(frame["class_k_rule_link"]["class_k_table_ref"], "Table 5")
        self.assertEqual(frame["class_k_rule_link"]["characteristic"], "perpendicularity")
        self.assertEqual(
            frame["class_k_rule_link"]["class_k_threshold_status"],
            "reference_dimension_required_to_select_range",
        )
        self.assertEqual(len(frame["class_k_rule_link"]["class_k_range_options"]), 4)
        self.assertEqual(review["coverage"]["gtol_frames_linked_to_a_class_k_rule"], 1)
        self.assertEqual(review["coverage"]["gtol_frames_with_lexical_rule_candidate"], 0)
        self.assertEqual(
            frame["applicability_assessment"]["status"],
            "excluded_from_general_default_by_individual_tolerance",
        )
        self.assertEqual(frame["applicability_assessment"]["physical_feature_link_status"], "not_exposed_by_probe")
        self.assertNotIn("lower_deviation", frame)
        self.assertNotIn("upper_deviation", frame)

    def test_lexical_circularity_match_is_not_counted_as_a_confirmed_k_rule_link(self) -> None:
        xml = "<GtolFrame><ToleranceSymbol>IGTOL-CIRC</ToleranceSymbol></GtolFrame>"
        source_report = self.make_source_report(self.make_annotation(xml))

        review = build_geometric_tolerance_review(self.make_digest(source_report))

        link = review["frames"][0]["class_k_rule_link"]
        self.assertEqual(link["mapping_status"], "lexical_candidate_for_roundness_rule")
        self.assertIsNotNone(link["class_k_rule_id"])
        self.assertEqual(review["coverage"]["gtol_frames_linked_to_a_class_k_rule"], 0)
        self.assertEqual(review["coverage"]["gtol_frames_with_lexical_rule_candidate"], 1)

    def test_unrecognized_gtol_symbol_is_counted_without_forcing_a_rule(self) -> None:
        xml = "<GtolFrame><ToleranceSymbol>IGTOL-UNKNOWN</ToleranceSymbol></GtolFrame>"
        source_report = self.make_source_report(self.make_annotation(xml))

        review = build_geometric_tolerance_review(self.make_digest(source_report))

        link = review["frames"][0]["class_k_rule_link"]
        self.assertEqual(link["mapping_status"], "symbol_unrecognized_or_unavailable")
        self.assertIsNone(link["class_k_rule_id"])
        self.assertEqual(review["coverage"]["gtol_frames_with_unrecognized_or_unavailable_symbol"], 1)

    def test_malformed_frame_xml_makes_raw_inventory_partial_and_keeps_locator(self) -> None:
        source_report = self.make_source_report(self.make_annotation("<GtolFrame><broken>"))
        review = build_geometric_tolerance_review(self.make_digest(source_report))

        self.assertEqual(review["raw_evidence_status"], "partial")
        self.assertEqual(review["coverage"]["gtol_annotations_with_incomplete_evidence"], 1)
        self.assertEqual(review["frames"][0]["xml_parse_status"], "malformed")
        self.assertEqual(review["frames"][0]["source_locator"]["frame_index"], 1)
        self.assertIsNone(review["frames"][0].get("symbol"))
        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["compliance_status"], "indeterminate")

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
        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["compliance_status"], "indeterminate")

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
        self.assertEqual(review["status"], "evaluated")
        self.assertEqual(review["compliance_status"], "indeterminate")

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
        self.assertEqual(review["compliance_status"], "indeterminate")


if __name__ == "__main__":
    unittest.main()
