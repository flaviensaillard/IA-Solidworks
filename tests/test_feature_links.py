from __future__ import annotations

import unittest

from solidworks_review.feature_links import FeatureLinkInputError, apply_provided_feature_links
from solidworks_review.geometric_tolerances import build_geometric_tolerance_review


class ProvidedFeatureLinkTests(unittest.TestCase):
    def make_digest(self) -> dict:
        frame = {
            "index": 1,
            "status": "returned",
            "symbol_xml_read": {"read_status": "returned"},
            "symbol_xml": (
                "<GtolFrame><ToleranceSymbol>IGTOL-PERP</ToleranceSymbol>"
                "<ToleranceRangeInfo><PrimaryToleranceValue>0.4</PrimaryToleranceValue>"
                "</ToleranceRangeInfo></GtolFrame>"
            ),
        }
        annotation = {
            "index": 2,
            "annotation_name": "GTol1",
            "annotation_type_code": 5,
            "specific_annotation_read_status": "returned_object",
            "specific_annotation_text_evidence": {
                "frame_evidence": {
                    "format_name": "GTOL_SW2022",
                    "status": "returned",
                    "reported_frame_count": 1,
                    "truncated": False,
                    "frames": [frame],
                }
            },
        }
        view = {
            "sheet": "Sheet1",
            "view": "Front",
            "view_kind": "model_view",
            "status": "returned",
            "model_file_name": "part.SLDPRT",
            "configuration": "Default",
            "model_scope": "part.SLDPRT|Default",
            "annotations": [annotation],
        }
        return {
            "schema_version": "0.1.0",
            "origin": "solidworks_extractor",
            "drawing": {
                "file_name": "drawing.SLDDRW",
                "general_tolerance_profile": {
                    "status": "resolved",
                    "edition": "1989",
                    "geometric_class": "K",
                },
            },
            "dimensions": [
                {
                    "annotation_id": "Sheet1/Front/D1",
                    "sheet": "Sheet1",
                    "view": "Front",
                    "model_file_name": "part.SLDPRT",
                    "configuration": "Default",
                    "model_scope": "part.SLDPRT|Default",
                    "physical_feature_ref": None,
                }
            ],
            "source_report": {
                "annotations_requested": True,
                "annotation_scan_status": "returned",
                "annotation_view_evidence": [view],
            },
        }

    @staticmethod
    def make_sidecar() -> dict:
        return {
            "schema_version": "0.1.0",
            "drawing_file_name": "drawing.SLDDRW",
            "links": [
                {
                    "target": "dimension",
                    "annotation_id": "Sheet1/Front/D1",
                    "feature_id": "part.SLDPRT@Default::HoleWizard1",
                    "model_file_name": "part.SLDPRT",
                    "configuration": "Default",
                    "source": "Association vérifiée dans l'arbre du modèle par le BE.",
                },
                {
                    "target": "geometric_tolerance_frame",
                    "source_locator": {
                        "sheet": "Sheet1",
                        "view": "Front",
                        "view_kind": "model_view",
                        "view_evidence_index": 0,
                        "annotation_name": "GTol1",
                        "annotation_index": 2,
                        "frame_index": 1,
                    },
                    "feature_id": "part.SLDPRT@Default::HoleWizard1",
                    "model_file_name": "part.SLDPRT",
                    "configuration": "Default",
                    "source": "Association vérifiée dans l'arbre du modèle par le BE.",
                },
            ],
        }

    def test_dimension_and_gtol_links_are_applied_without_mutating_inputs(self) -> None:
        digest = self.make_digest()
        sidecar = self.make_sidecar()

        linked = apply_provided_feature_links(digest, sidecar)

        self.assertIsNone(digest["dimensions"][0]["physical_feature_ref"])
        self.assertNotIn("geometric_tolerance_feature_links", digest["source_report"])
        self.assertEqual(
            linked["dimensions"][0]["physical_feature_ref"]["id"],
            "part.SLDPRT@Default::HoleWizard1",
        )
        self.assertEqual(
            linked["dimensions"][0]["physical_feature_ref"]["resolution_method"],
            "external_sidecar",
        )
        review = build_geometric_tolerance_review(linked)
        self.assertEqual(review["compliance_status"], "indeterminate")
        self.assertEqual(review["coverage"]["gtol_frames_with_exact_physical_feature_link"], 1)
        self.assertEqual(review["coverage"]["gtol_frames_without_physical_feature_link"], 0)
        self.assertEqual(
            review["frames"][0]["applicability_assessment"]["physical_feature_link_status"],
            "exact_user_supplied_sidecar",
        )
        self.assertEqual(
            review["applicability_status"],
            "feature_links_resolved_geometry_unassessed",
        )
        self.assertIn("nominal", " ".join(review["evaluation_limitations"]).casefold())

    def test_drawing_model_and_configuration_mismatches_are_rejected(self) -> None:
        digest = self.make_digest()
        sidecar = self.make_sidecar()
        sidecar["drawing_file_name"] = "another.SLDDRW"
        with self.assertRaisesRegex(FeatureLinkInputError, "autre dessin"):
            apply_provided_feature_links(digest, sidecar)

        sidecar = self.make_sidecar()
        sidecar["links"][0]["model_file_name"] = "another.SLDPRT"
        with self.assertRaisesRegex(FeatureLinkInputError, "ne correspond pas"):
            apply_provided_feature_links(digest, sidecar)

        sidecar = self.make_sidecar()
        sidecar["links"][0]["configuration"] = "Other"
        with self.assertRaisesRegex(FeatureLinkInputError, "configuration du sidecar"):
            apply_provided_feature_links(digest, sidecar)

    def test_model_scope_is_checked_against_imported_source_evidence(self) -> None:
        for target_index in (0, 1):
            with self.subTest(target_index=target_index):
                digest = self.make_digest()
                dimension = digest["dimensions"][0]
                for field in ("model_file_name", "configuration", "model_scope"):
                    dimension.pop(field)
                dimension["source_evidence"] = {
                    "model_file_name": "part.SLDPRT",
                    "configuration": "Default",
                    "model_scope": "part.SLDPRT|Default",
                }
                view = digest["source_report"]["annotation_view_evidence"][0]
                for field in ("model_file_name", "configuration", "model_scope"):
                    view.pop(field)

                sidecar = self.make_sidecar()
                sidecar["links"] = [sidecar["links"][target_index]]
                sidecar["links"][0]["model_file_name"] = "wrong.SLDPRT"

                with self.assertRaisesRegex(FeatureLinkInputError, "ne correspond pas"):
                    apply_provided_feature_links(digest, sidecar)

        digest = self.make_digest()
        dimension = digest["dimensions"][0]
        for field in ("model_file_name", "configuration", "model_scope"):
            dimension.pop(field)
        dimension["source_evidence"] = {
            "model_file_name": "part.SLDPRT",
            "configuration": "Default",
            "model_scope": "part.SLDPRT|Default",
        }
        view = digest["source_report"]["annotation_view_evidence"][0]
        for field in ("model_file_name", "configuration", "model_scope"):
            view.pop(field)
        sidecar = self.make_sidecar()
        sidecar["links"] = [sidecar["links"][1]]

        linked = apply_provided_feature_links(digest, sidecar)
        link = linked["source_report"]["geometric_tolerance_feature_links"][0]
        self.assertEqual(
            link["physical_feature_ref"]["model_scope_verification"],
            "verified_against_native_view",
        )

    def test_frame_link_must_match_exact_unique_native_locator(self) -> None:
        digest = self.make_digest()
        sidecar = self.make_sidecar()
        sidecar["links"] = [sidecar["links"][1]]
        sidecar["links"][0]["source_locator"]["frame_index"] = 2

        with self.assertRaisesRegex(FeatureLinkInputError, "n'identifie aucun cadre GTol"):
            apply_provided_feature_links(digest, sidecar)

    def test_duplicate_targets_and_unknown_fields_are_rejected(self) -> None:
        digest = self.make_digest()
        sidecar = self.make_sidecar()
        sidecar["links"].append(dict(sidecar["links"][0]))

        with self.assertRaisesRegex(FeatureLinkInputError, "cible dupliquée"):
            apply_provided_feature_links(digest, sidecar)

        sidecar = self.make_sidecar()
        sidecar["links"][0]["guessed"] = True
        with self.assertRaisesRegex(FeatureLinkInputError, "champs manquants ou non pris en charge"):
            apply_provided_feature_links(digest, sidecar)

    def test_dimension_link_can_be_used_without_annotation_scan(self) -> None:
        digest = self.make_digest()
        digest["source_report"] = {}
        sidecar = self.make_sidecar()
        sidecar["links"] = [sidecar["links"][0]]

        linked = apply_provided_feature_links(digest, sidecar)

        self.assertEqual(
            linked["dimensions"][0]["physical_feature_ref"]["confidence"],
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
