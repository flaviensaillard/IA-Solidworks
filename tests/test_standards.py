from __future__ import annotations

import copy
import unittest

from solidworks_review.analyzer import analyze_digest, validate_digest
from solidworks_review.standards import resolve_general_tolerances


class GeneralToleranceResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.standard_note = "ISO 2768 mK"

    def make_dimension(
        self,
        *,
        annotation_id: str = "D1",
        value: float = 12.0,
        kind: str = "linear",
        unit: str = "mm",
        role: str = "driving",
        individual_tolerance: dict | None = None,
        shorter_side: dict | None = None,
    ) -> dict:
        dimension = {
            "annotation_id": annotation_id,
            "measurement_kind": kind,
            "value": value,
            "unit": unit,
            "role": role,
            "individual_tolerance": individual_tolerance,
            "general_tolerance_reference": {"status": "unresolved", "reason": "initial"},
        }
        if shorter_side is not None:
            dimension["angular_shorter_side_length"] = shorter_side
        return dimension

    def make_digest(
        self,
        dimensions: list[dict] | None = None,
        *,
        standard_note: str | None = "ISO 2768 mK",
        notes: list[dict] | None = None,
        origin: str = "synthetic_fixture",
        source_report: dict | None = None,
    ) -> dict:
        return {
            "schema_version": "0.1.0",
            "origin": origin,
            "source_report": source_report,
            "drawing": {
                "file_name": "tolerances.slddrw",
                "solidworks_version": None,
                "standard_note": standard_note,
            },
            "notes": notes or [],
            "dimensions": dimensions or [self.make_dimension()],
            "extraction_errors": [],
            "extraction_warnings": [],
        }

    def resolve_one(self, dimension: dict, **digest_options) -> dict:
        return resolve_general_tolerances(
            self.make_digest([dimension], **digest_options)
        )["dimensions"][0]["general_tolerance_reference"]

    def test_expected_unversioned_notation_resolves_to_project_1989_profile(self) -> None:
        digest = self.make_digest([self.make_dimension(value=12.0)])

        resolved = resolve_general_tolerances(digest)
        reference = resolved["dimensions"][0]["general_tolerance_reference"]
        profile = resolved["drawing"]["general_tolerance_profile"]

        self.assertEqual(reference["status"], "resolved")
        self.assertEqual(reference["standard"], "ISO 2768-1:1989")
        self.assertEqual(reference["class"], "m")
        self.assertEqual(reference["lower_deviation"], -0.2)
        self.assertEqual(reference["upper_deviation"], 0.2)
        self.assertEqual(profile["profile_id"], "ISO 2768-mK:1989")
        self.assertEqual(profile["edition_resolution"], "unversioned_shorthand_resolved_to_project_target_1989")
        self.assertEqual(profile["geometric_class_resolution"]["standard"], "ISO 2768-2:1989")
        self.assertEqual(profile["geometric_class_resolution"]["class"], "K")
        self.assertEqual(profile["geometric_class_resolution"]["status"], "resolved_from_user_confirmed_csv")
        self.assertEqual(
            profile["geometric_class_resolution"]["thresholds_status"],
            "table_rules_resolved_and_conditional_rules_explicit",
        )
        self.assertEqual(
            profile["geometric_class_resolution"]["applicability_status"],
            "general_rule_only_for_features_without_individual_geometric_tolerance",
        )
        self.assertEqual(
            profile["geometric_class_resolution"]["source_provenance"]["verification_status"],
            "user_confirmed_transcription_and_table_references",
        )
        self.assertIn("conformité du modèle", profile["geometric_class_resolution"]["reason"])
        self.assertIn("not_verified_against_official_iso_text", reference["source_provenance"]["verification_status"])
        self.assertTrue(reference["source_provenance"]["urls"])
        self.assertEqual(digest["dimensions"][0]["general_tolerance_reference"]["reason"], "initial")

    def test_note_detection_reads_returned_note_and_keeps_its_id_and_raw_text(self) -> None:
        digest = self.make_digest(
            [self.make_dimension(value=6.0)],
            standard_note=None,
            notes=[
                {
                    "note_id": "N-ISO",
                    "text": "Toutes les cotes non spécifiées : ISO 2768 mK",
                    "status": "returned",
                }
            ],
            source_report={"note_scan_status": "returned", "notes_requested": True},
        )

        resolved = resolve_general_tolerances(digest)
        reference = resolved["dimensions"][0]["general_tolerance_reference"]
        profile = resolved["drawing"]["general_tolerance_profile"]

        self.assertEqual(reference["status"], "resolved")
        self.assertEqual(reference["upper_deviation"], 0.1)
        self.assertEqual(resolved["drawing"]["standard_note"], "ISO 2768-mK:1989")
        self.assertEqual(resolved["drawing"]["standard_note_source"], "detected_notes")
        self.assertEqual(resolved["drawing"]["general_tolerance_profile"]["source_note_ids"], ["N-ISO"])
        self.assertIn("Toutes les cotes non spécifiées : ISO 2768 mK", digest["notes"][0]["text"])
        self.assertEqual(reference["profile_note_ids"], ["N-ISO"])
        self.assertEqual(
            resolve_general_tolerances(resolved)["drawing"]["general_tolerance_profile"],
            profile,
        )

    def test_linear_table_boundaries_and_provenance(self) -> None:
        cases = [
            (0.5, 0.1, "0.5 ≤ l ≤ 3 mm"),
            (3.0, 0.1, "0.5 ≤ l ≤ 3 mm"),
            (3.000001, 0.1, "3 < l ≤ 6 mm"),
            (6.0, 0.1, "3 < l ≤ 6 mm"),
            (6.000001, 0.2, "6 < l ≤ 30 mm"),
            (30.0, 0.2, "6 < l ≤ 30 mm"),
            (30.000001, 0.3, "30 < l ≤ 120 mm"),
            (120.0, 0.3, "30 < l ≤ 120 mm"),
            (120.000001, 0.5, "120 < l ≤ 400 mm"),
            (400.0, 0.5, "120 < l ≤ 400 mm"),
            (400.000001, 0.8, "400 < l ≤ 1000 mm"),
            (1000.0, 0.8, "400 < l ≤ 1000 mm"),
            (1000.000001, 1.2, "1000 < l ≤ 2000 mm"),
            (2000.0, 1.2, "1000 < l ≤ 2000 mm"),
            (2000.000001, 2.0, "2000 < l ≤ 4000 mm"),
            (4000.0, 2.0, "2000 < l ≤ 4000 mm"),
        ]
        for value, magnitude, range_label in cases:
            with self.subTest(value=value):
                reference = self.resolve_one(self.make_dimension(value=value))
                self.assertEqual(reference["status"], "resolved")
                self.assertAlmostEqual(reference["lower_deviation"], -magnitude)
                self.assertAlmostEqual(reference["upper_deviation"], magnitude)
                self.assertEqual(reference["unit"], "mm")
                self.assertEqual(reference["range"], range_label)
                self.assertIn("tableau 1", reference["rule_ref"])
                self.assertTrue(reference["rule_id"].startswith("ISO2768-1-1989-T1-M-LINEAR"))
                self.assertEqual(reference["nominal_value"], value)
                self.assertEqual(reference["tolerance_notation"], f"±{magnitude:.1f} mm")

    def test_linear_dimensions_outside_table_are_unresolved_not_extrapolated(self) -> None:
        for value, expected in (
            (0.499, "inférieure à 0,5 mm"),
            (0.0, "strictement positive"),
            (-2.0, "strictement positive"),
            (4000.001, "dépasse 4000 mm"),
        ):
            with self.subTest(value=value):
                reference = self.resolve_one(self.make_dimension(value=value))
                self.assertEqual(reference["status"], "unresolved")
                self.assertIn(expected, reference["reason"])

    def test_units_and_measurement_kinds_are_respected(self) -> None:
        wrong_unit = self.resolve_one(self.make_dimension(value=12, unit="deg"))
        self.assertEqual(wrong_unit["status"], "unresolved")
        self.assertIn("unité", wrong_unit["reason"])

        for kind in ("radius", "chamfer", "thread", "hole_callout", "other"):
            with self.subTest(kind=kind):
                reference = self.resolve_one(self.make_dimension(kind=kind))
                self.assertEqual(reference["status"], "not_applicable")

        for kind in ("linear", "diameter", "depth"):
            with self.subTest(kind=kind):
                reference = self.resolve_one(self.make_dimension(kind=kind, value=12))
                self.assertEqual(reference["status"], "resolved")

    def test_individual_tolerance_prevents_general_tolerance_substitution(self) -> None:
        individual = {"lower_deviation": -0.04, "upper_deviation": 0.04, "unit": "mm"}
        reference = self.resolve_one(
            self.make_dimension(value=10, individual_tolerance=individual)
        )
        self.assertEqual(reference["status"], "resolved")
        self.assertFalse(reference["applies_to_dimension"])
        self.assertEqual(reference["application_status"], "overridden_by_individual")
        self.assertEqual(reference["lower_deviation"], -0.2)
        self.assertEqual(reference["upper_deviation"], 0.2)

    def test_native_tolerance_read_must_confirm_none_before_general_is_applied(self) -> None:
        none_evidence = {
            "status": "returned",
            "type_code": 0,
            "type_read_status": "returned",
        }
        no_tolerance = self.make_dimension(value=10)
        no_tolerance["source_evidence"] = {"dimension_tolerance_evidence": none_evidence}
        digest = self.make_digest([no_tolerance], origin="solidworks_extractor")
        self.assertEqual(
            resolve_general_tolerances(digest)["dimensions"][0]["general_tolerance_reference"]["status"],
            "resolved",
        )

        missing_evidence = self.make_dimension(value=10)
        missing_evidence["source_evidence"] = {}
        ref_missing = self.resolve_one(
            missing_evidence,
            origin="solidworks_extractor",
        )
        self.assertEqual(ref_missing["status"], "unresolved")
        self.assertIn("lecture de la tolérance individuelle", ref_missing["reason"])

        invalid_individual = self.make_dimension(value=10)
        invalid_individual["source_evidence"] = {
            "dimension_tolerance_evidence": {
                "status": "returned",
                "type_code": 2,
                "type_read_status": "returned",
            }
        }
        ref_invalid = self.resolve_one(invalid_individual, origin="solidworks_extractor")
        self.assertEqual(ref_invalid["status"], "unresolved")
        self.assertIn("limites n'ont pas été normalisées", ref_invalid["reason"])

    def test_basic_and_reference_dimensions_do_not_receive_general_tolerance(self) -> None:
        basic = self.make_dimension(value=10)
        basic["source_evidence"] = {
            "dimension_tolerance_evidence": {
                "status": "returned",
                "type_code": 1,
                "type_read_status": "returned",
            }
        }
        reference = self.resolve_one(basic, origin="solidworks_extractor")
        self.assertEqual(reference["status"], "not_applicable")
        self.assertIn("dimension de base", reference["reason"])

        reference_dimension = self.resolve_one(self.make_dimension(role="reference"))
        self.assertEqual(reference_dimension["status"], "not_applicable")
        unknown_role = self.resolve_one(self.make_dimension(role="unknown"))
        self.assertEqual(unknown_role["status"], "unresolved")

    def test_angular_table_uses_only_explicit_shorter_side_length(self) -> None:
        cases = [
            (10.0, 1.0, "±1°", None),
            (10.000001, 0.5, "±30′", 30),
            (50.0, 0.5, "±30′", 30),
            (50.000001, 1 / 3, "±20′", 20),
            (120.0, 1 / 3, "±20′", 20),
            (120.000001, 1 / 6, "±10′", 10),
            (400.0, 1 / 6, "±10′", 10),
            (400.000001, 1 / 12, "±5′", 5),
            (1000.0, 1 / 12, "±5′", 5),
        ]
        for side_length, magnitude, notation, arcminutes in cases:
            with self.subTest(shorter_side=side_length):
                dimension = self.make_dimension(
                    value=135,
                    kind="angle",
                    unit="deg",
                    shorter_side={"value": side_length, "unit": "mm", "source": "explicit test evidence"},
                )
                reference = self.resolve_one(dimension)
                self.assertEqual(reference["status"], "resolved")
                self.assertAlmostEqual(reference["lower_deviation"], -magnitude, places=11)
                self.assertAlmostEqual(reference["upper_deviation"], magnitude, places=11)
                self.assertEqual(reference["unit"], "deg")
                self.assertEqual(reference["tolerance_notation"], notation)
                self.assertEqual(reference["angular_deviation_arcminutes"], arcminutes)
                self.assertEqual(reference["angular_shorter_side_length"], side_length)
                self.assertEqual(
                    reference["angular_shorter_side_length_source"],
                    "explicit test evidence",
                )
                self.assertIn("tableau 2", reference["rule_ref"])

    def test_angular_shorter_side_requires_traceable_external_provenance(self) -> None:
        missing_source = self.make_dimension(
            value=135,
            kind="angle",
            unit="deg",
            shorter_side={"value": 40, "unit": "mm"},
        )
        reference = self.resolve_one(missing_source)
        self.assertEqual(reference["status"], "unresolved")
        self.assertIn("provenance", reference["reason"])

        invalid_digest = self.make_digest([missing_source])
        validate_digest(invalid_digest)
        self.assertEqual(
            analyze_digest(invalid_digest)["general_tolerance_references"][0]["status"],
            "unresolved",
        )

    def test_angle_value_never_substitutes_for_missing_shorter_side(self) -> None:
        reference = self.resolve_one(self.make_dimension(value=135, kind="angle", unit="deg"))
        self.assertEqual(reference["status"], "unresolved")
        self.assertIn("côté le plus court est manquante", reference["reason"])
        self.assertIn("seule valeur de l'angle", reference["reason"])

        invalid_side = self.make_dimension(
            value=45,
            kind="angle",
            unit="deg",
            shorter_side={"value": 12, "unit": "deg", "source": "explicit test evidence"},
        )
        invalid_reference = self.resolve_one(invalid_side)
        self.assertEqual(invalid_reference["status"], "unresolved")
        self.assertIn("exprimée en mm", invalid_reference["reason"])

        nonpositive_side = self.make_dimension(
            value=45,
            kind="angle",
            unit="deg",
            shorter_side={"value": 0, "unit": "mm", "source": "explicit test evidence"},
        )
        self.assertEqual(self.resolve_one(nonpositive_side)["status"], "unresolved")

    def test_profile_edition_class_conflict_and_partial_scan_are_unresolved(self) -> None:
        cases = [
            ("ISO 2768-fK", None, None, "n'est pas ISO 2768-mK:1989"),
            ("ISO 2768-mK:2021", None, None, "n'est pas ISO 2768-mK:1989"),
            (
                "ISO 2768-mK:1989",
                [{"note_id": "N2", "text": "ISO 2768-fK:1989", "status": "returned"}],
                {"note_scan_status": "returned"},
                "incompatibles",
            ),
            (
                None,
                [{"note_id": "N3", "text": "ISO 2768-mK:1989", "status": "returned"}],
                {"note_scan_status": "partial"},
                "parcours des notes est partiel",
            ),
            (
                None,
                [{"note_id": "N4", "view_kind": "model_view", "text": "ISO 2768 mK", "status": "returned"}],
                {"note_scan_status": "returned", "notes_requested": True},
                "localisation ou son texte",
            ),
            ("ISO 2768", None, None, "classe n'est pas lisible"),
        ]
        for standard_note, notes, source_report, expected_reason in cases:
            with self.subTest(standard_note=standard_note, notes=notes):
                digest = self.make_digest(
                    [self.make_dimension()],
                    standard_note=standard_note,
                    notes=notes,
                    source_report=source_report,
                )
                result = resolve_general_tolerances(digest)
                self.assertEqual(result["drawing"]["general_tolerance_profile"]["status"], "unresolved")
                reference = result["dimensions"][0]["general_tolerance_reference"]
                self.assertEqual(reference["status"], "unresolved")
                self.assertIn(expected_reason, reference["reason"])

    def test_native_reports_use_project_default_only_when_no_iso_declaration_is_present(self) -> None:
        native_dimension = self.make_dimension(value=12.0)
        native_dimension["source_evidence"] = {
            "dimension_tolerance_evidence": {
                "status": "returned",
                "type_code": 0,
                "type_read_status": "returned",
            }
        }
        native_report = self.make_digest(
            [native_dimension],
            standard_note=None,
            notes=[],
            origin="solidworks_extractor",
            source_report={"note_scan_status": "returned", "notes_requested": True},
        )
        defaulted = resolve_general_tolerances(native_report)
        self.assertEqual(defaulted["drawing"]["standard_note"], "ISO 2768 mK")
        self.assertEqual(defaulted["drawing"]["standard_note_source"], "project_default")
        self.assertIn("tous les dessins", defaulted["drawing"]["standard_note_provenance"])
        self.assertEqual(
            defaulted["drawing"]["general_tolerance_profile"]["declarations"][0]["source"],
            "project_default",
        )
        self.assertEqual(defaulted["dimensions"][0]["general_tolerance_reference"]["status"], "resolved")
        self.assertTrue(
            any("valeur par défaut du projet" in warning for warning in defaulted["extraction_warnings"])
        )

        insufficient_evidence = copy.deepcopy(native_report)
        insufficient_evidence["dimensions"][0]["source_evidence"] = {}
        profile_without_dimension_proof = resolve_general_tolerances(insufficient_evidence)
        self.assertEqual(
            profile_without_dimension_proof["drawing"]["general_tolerance_profile"]["status"],
            "resolved",
        )
        self.assertEqual(
            profile_without_dimension_proof["dimensions"][0]["general_tolerance_reference"]["status"],
            "unresolved",
        )
        self.assertIn(
            "lecture de la tolérance individuelle",
            profile_without_dimension_proof["dimensions"][0]["general_tolerance_reference"]["reason"],
        )

        unknown_role = copy.deepcopy(native_report)
        unknown_role["dimensions"][0]["role"] = "unknown"
        profile_with_unknown_role = resolve_general_tolerances(unknown_role)
        self.assertEqual(
            profile_with_unknown_role["drawing"]["general_tolerance_profile"]["status"],
            "resolved",
        )
        self.assertEqual(
            profile_with_unknown_role["dimensions"][0]["general_tolerance_reference"]["status"],
            "unresolved",
        )
        self.assertIn(
            "rôle de la cote",
            profile_with_unknown_role["dimensions"][0]["general_tolerance_reference"]["reason"],
        )

        incomplete_scan = self.make_digest(
            [self.make_dimension(value=12.0)],
            standard_note=None,
            notes=[],
            origin="solidworks_extractor",
            source_report={"note_scan_status": "partial", "notes_requested": True},
        )
        defaulted_after_incomplete_scan = resolve_general_tolerances(incomplete_scan)
        self.assertEqual(
            defaulted_after_incomplete_scan["drawing"]["general_tolerance_profile"]["status"],
            "resolved",
        )
        self.assertEqual(defaulted_after_incomplete_scan["drawing"]["standard_note_source"], "project_default")
        self.assertEqual(
            defaulted_after_incomplete_scan["dimensions"][0]["general_tolerance_reference"]["status"],
            "unresolved",
        )
        self.assertIn(
            "tolérance individuelle",
            defaulted_after_incomplete_scan["dimensions"][0]["general_tolerance_reference"]["reason"],
        )

        ambiguous_note = self.make_digest(
            [self.make_dimension(value=12.0)],
            standard_note=None,
            notes=[
                {
                    "note_id": "N-AMBIGUOUS",
                    "view_kind": "title_block",
                    "text": "ISO 2768",
                    "status": "returned",
                }
            ],
            origin="solidworks_extractor",
            source_report={"note_scan_status": "returned", "notes_requested": True},
        )
        not_defaulted_after_ambiguous_note = resolve_general_tolerances(ambiguous_note)
        self.assertEqual(
            not_defaulted_after_ambiguous_note["drawing"]["general_tolerance_profile"]["status"],
            "unresolved",
        )
        self.assertNotEqual(
            not_defaulted_after_ambiguous_note["drawing"].get("standard_note_source"),
            "project_default",
        )

        conflicting_note = self.make_digest(
            [self.make_dimension(value=12.0)],
            standard_note=None,
            notes=[
                {
                    "note_id": "N-OTHER",
                    "view_kind": "title_block",
                    "text": "ISO 2768-fH:1989",
                    "status": "returned",
                }
            ],
            origin="solidworks_extractor",
            source_report={"note_scan_status": "returned", "notes_requested": True},
        )
        unresolved = resolve_general_tolerances(conflicting_note)
        self.assertEqual(unresolved["drawing"]["general_tolerance_profile"]["status"], "unresolved")
        self.assertNotEqual(unresolved["drawing"].get("standard_note_source"), "project_default")

        other_general_note = self.make_digest(
            [self.make_dimension(value=12.0)],
            standard_note=None,
            notes=[
                {
                    "note_id": "N-OTHER-GENERAL",
                    "view_kind": "title_block",
                    "text": "General tolerance: DIN 7168",
                    "status": "returned",
                }
            ],
            origin="solidworks_extractor",
            source_report={"note_scan_status": "returned", "notes_requested": True},
        )
        not_overridden = resolve_general_tolerances(other_general_note)
        self.assertEqual(not_overridden["drawing"]["general_tolerance_profile"]["status"], "not_found")
        self.assertNotEqual(not_overridden["drawing"].get("standard_note_source"), "project_default")

    def test_unconfirmed_note_status_and_no_profile_do_not_apply_table(self) -> None:
        note = {"note_id": "N1", "text": "ISO 2768-mK:1989", "status": "error"}
        result = resolve_general_tolerances(
            self.make_digest(
                [self.make_dimension()],
                standard_note=None,
                notes=[note],
                source_report={"note_scan_status": "returned"},
            )
        )
        self.assertEqual(result["dimensions"][0]["general_tolerance_reference"]["status"], "unresolved")

        no_note = resolve_general_tolerances(self.make_digest([self.make_dimension()], standard_note=None))
        self.assertEqual(no_note["drawing"]["general_tolerance_profile"]["status"], "not_found")
        self.assertNotEqual(no_note["drawing"].get("standard_note_source"), "project_default")
        self.assertEqual(no_note["dimensions"][0]["general_tolerance_reference"]["status"], "unresolved")

        notes_not_supplied = self.make_digest([self.make_dimension()], standard_note=None)
        del notes_not_supplied["notes"]
        unresolved_scan = resolve_general_tolerances(notes_not_supplied)
        self.assertEqual(unresolved_scan["drawing"]["general_tolerance_profile"]["status"], "unresolved")
        self.assertIn(
            "parcours des notes n'est pas confirmé",
            unresolved_scan["drawing"]["general_tolerance_profile"]["reason"],
        )

    def test_explicitly_resolved_input_is_preserved_and_resolver_is_idempotent(self) -> None:
        dimension = self.make_dimension(value=12)
        existing = {
            "status": "resolved",
            "lower_deviation": -0.7,
            "upper_deviation": 0.8,
            "unit": "mm",
            "standard": "CUSTOM",
            "class": "X",
            "rule_ref": "authoritative upstream resolver",
        }
        dimension["general_tolerance_reference"] = copy.deepcopy(existing)
        first = resolve_general_tolerances(self.make_digest([dimension]))
        second = resolve_general_tolerances(first)
        self.assertEqual(first["dimensions"][0]["general_tolerance_reference"], existing)
        self.assertEqual(second["dimensions"][0]["general_tolerance_reference"], existing)
        validate_digest(first)

    def test_individual_comparison_report_carries_rule_and_source_provenance(self) -> None:
        dimension = self.make_dimension(
            value=12,
            individual_tolerance={"lower_deviation": -0.5, "upper_deviation": 0.5, "unit": "mm"},
        )
        report = analyze_digest(self.make_digest([dimension]))

        finding = next(item for item in report["findings"] if item["rule_id"].startswith("TOL-INDIVIDUAL"))
        norm_reference = finding["norm_reference"]
        self.assertEqual(norm_reference["rule_id"], "ISO2768-1-1989-T1-M-LINEAR-6-30")
        self.assertIn("tableau 1", norm_reference["rule_ref"])
        self.assertTrue(norm_reference["source_provenance"]["urls"])
        self.assertEqual(report["coverage"]["dimensions_with_general_tolerance_applied"], 0)
        self.assertEqual(report["coverage"]["dimensions_with_general_tolerance_overridden_by_individual"], 1)
        self.assertEqual(
            finding["evidence"]["general_tolerance_reference"]["range"],
            "6 < l ≤ 30 mm",
        )
        report_reference = report["general_tolerance_references"][0]
        self.assertEqual(report_reference["application_status"], "overridden_by_individual")
        self.assertTrue(report_reference["source_provenance"]["urls"])

    def test_analyzer_exposes_profile_coverage_and_keeps_no_finding_nonconclusive(self) -> None:
        digest = self.make_digest([self.make_dimension(value=12)])
        report = analyze_digest(digest)
        self.assertEqual(report["coverage"]["general_tolerance_profile_status"], "resolved")
        self.assertEqual(report["coverage"]["dimensions_with_resolved_general_tolerance_reference"], 1)
        self.assertEqual(report["coverage"]["dimensions_with_general_tolerance_applied"], 1)
        self.assertEqual(report["findings"], [])
        self.assertTrue(any("not proof" in limitation for limitation in report["limitations"]))


if __name__ == "__main__":
    unittest.main()
