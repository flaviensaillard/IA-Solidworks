from __future__ import annotations

import unittest

from solidworks_review.iso2768_2 import (
    class_k_rules,
    class_k_source_provenance,
    resolve_class_k_threshold,
)


class ISO2768ClassKRuleTests(unittest.TestCase):
    def test_all_user_confirmed_rows_and_references_are_loaded(self) -> None:
        rules = class_k_rules()
        self.assertEqual(len(rules), 20)
        self.assertEqual(sum(rule["tolerance_mm"] is not None for rule in rules), 15)
        self.assertTrue(all(rule["reference_dimension"] for rule in rules))
        self.assertTrue(all(rule["applicability_rule"] for rule in rules))
        provenance = class_k_source_provenance()
        self.assertEqual(provenance["verification_status"], "user_confirmed_transcription_and_table_references")
        self.assertEqual(provenance["sha256"], "609eccf1238f646a7baab4e2cbee0ecd839e35cb261fdb0571abd8d61be25c70")

    def test_straightness_and_perpendicularity_use_their_stated_size_ranges(self) -> None:
        at_ten = resolve_class_k_threshold("straightness_and_flatness", reference_dimension_mm=10.0)
        above_ten = resolve_class_k_threshold("straightness_and_flatness", reference_dimension_mm=10.001)
        perpendicularity = resolve_class_k_threshold("perpendicularity", reference_dimension_mm=100.0)

        self.assertEqual(at_ten["threshold_mm"], 0.05)
        self.assertEqual(at_ten["table_ref"], "Table 4")
        self.assertEqual(above_ten["threshold_mm"], 0.1)
        self.assertEqual(perpendicularity["threshold_mm"], 0.4)
        self.assertIn("côté le plus court", perpendicularity["reference_dimension"])

    def test_symmetry_ranges_use_table_boundaries_without_extrapolation(self) -> None:
        at_100 = resolve_class_k_threshold("symmetry", reference_dimension_mm=100.0)
        above_100 = resolve_class_k_threshold("symmetry", reference_dimension_mm=100.001)
        at_300 = resolve_class_k_threshold("symmetry", reference_dimension_mm=300.0)
        above_300 = resolve_class_k_threshold("symmetry", reference_dimension_mm=300.001)
        at_3000 = resolve_class_k_threshold("symmetry", reference_dimension_mm=3000.0)
        above_3000 = resolve_class_k_threshold("symmetry", reference_dimension_mm=3000.001)

        self.assertEqual(at_100["threshold_mm"], 0.6)
        self.assertEqual(above_100["threshold_mm"], 0.6)
        self.assertEqual(at_300["threshold_mm"], 0.6)
        self.assertEqual(above_300["threshold_mm"], 0.8)
        self.assertEqual(at_3000["threshold_mm"], 1.0)
        self.assertEqual(above_3000["status"], "outside_supplied_table_ranges")
        self.assertIsNone(above_3000["threshold_mm"])

    def test_roundness_and_parallelism_keep_required_input_rules_explicit(self) -> None:
        missing_roundness_input = resolve_class_k_threshold("roundness")
        capped_roundness = resolve_class_k_threshold(
            "roundness",
            diameter_tolerance_magnitude_mm=0.3,
        )
        parallelism = resolve_class_k_threshold(
            "parallelism",
            reference_dimension_mm=120.0,
            dimensional_tolerance_magnitude_mm=0.6,
        )

        self.assertEqual(missing_roundness_input["status"], "conditional_input_missing")
        self.assertIsNone(missing_roundness_input["threshold_mm"])
        self.assertEqual(capped_roundness["threshold_mm"], 0.2)
        self.assertEqual(parallelism["straightness_threshold_mm"], 0.4)
        self.assertEqual(parallelism["threshold_mm"], 0.6)

    def test_circular_runout_coaxiality_and_total_runout_have_distinct_outcomes(self) -> None:
        circular_runout = resolve_class_k_threshold("circular_run_out")
        coaxiality = resolve_class_k_threshold("coaxiality")
        total_runout = resolve_class_k_threshold("total_run_out")
        cylindricity = resolve_class_k_threshold("cylindricity")

        self.assertEqual(circular_runout["threshold_mm"], 0.2)
        self.assertEqual(coaxiality["status"], "resolved_indirect_reference")
        self.assertEqual(coaxiality["threshold_mm"], 0.2)
        self.assertEqual(total_runout["status"], "not_specified_in_source_table")
        self.assertIsNone(total_runout["threshold_mm"])
        self.assertEqual(cylindricity["status"], "conditional_rule_no_single_numeric_threshold")

    def test_no_range_is_extrapolated(self) -> None:
        result = resolve_class_k_threshold("straightness_and_flatness", reference_dimension_mm=3000.1)
        self.assertEqual(result["status"], "outside_supplied_table_ranges")
        self.assertIsNone(result["threshold_mm"])


if __name__ == "__main__":
    unittest.main()
