from __future__ import annotations

import unittest

from solidworks_review.iso286 import ISO286ResolutionError, resolve_iso286_fit


class ISO286FitResolutionTests(unittest.TestCase):
    def test_e8_hole_uses_fundamental_deviation_plus_it8(self) -> None:
        resolved = resolve_iso286_fit("E8", feature_type="hole", nominal_mm=4.0)

        self.assertEqual(resolved["standard"], "ISO 286-1:2010")
        self.assertEqual(resolved["lower_deviation"], 0.020)
        self.assertEqual(resolved["upper_deviation"], 0.038)
        self.assertEqual(resolved["lower_limit_value"], 4.020)
        self.assertEqual(resolved["upper_limit_value"], 4.038)
        self.assertEqual(resolved["fundamental_deviation_symbol"], "EI")
        self.assertEqual(resolved["fundamental_deviation_um"], 20.0)
        self.assertEqual(resolved["IT_grade"], "IT8")
        self.assertEqual(resolved["tolerance_width_um"], 18.0)
        self.assertEqual(resolved["size_range"]["notation"], "3 < D ≤ 6 mm")
        self.assertEqual(resolved["normalization_method"], "iso286_designation_resolved")
        self.assertEqual(len(resolved["source_provenance"]["sources"]), 2)

    def test_h7_hole_obeys_size_interval_boundaries_from_supplied_it_table(self) -> None:
        at_six = resolve_iso286_fit("H7", feature_type="hole", nominal_mm=6.0)
        above_six = resolve_iso286_fit("H7", feature_type="hole", nominal_mm=6.000001)

        self.assertEqual(at_six["lower_deviation"], 0.0)
        self.assertEqual(at_six["upper_deviation"], 0.012)
        self.assertEqual(at_six["tolerance_width_um"], 12.0)
        self.assertEqual(at_six["size_range"]["notation"], "3 < D ≤ 6 mm")
        self.assertEqual(above_six["lower_deviation"], 0.0)
        self.assertEqual(above_six["upper_deviation"], 0.014)
        self.assertEqual(above_six["tolerance_width_um"], 14.0)
        self.assertEqual(above_six["size_range"]["notation"], "6 < D ≤ 10 mm")

    def test_g6_shaft_uses_es_as_upper_deviation(self) -> None:
        resolved = resolve_iso286_fit("g6", feature_type="shaft", nominal_mm=7.0)

        self.assertEqual(resolved["fundamental_deviation_symbol"], "es")
        self.assertEqual(resolved["fundamental_deviation_um"], -5.0)
        self.assertEqual(resolved["tolerance_width_um"], 9.0)
        self.assertEqual(resolved["lower_deviation"], -0.014)
        self.assertEqual(resolved["upper_deviation"], -0.005)
        self.assertEqual(resolved["lower_limit_value"], 6.986)
        self.assertEqual(resolved["upper_limit_value"], 6.995)

    def test_unscoped_designations_or_wrong_feature_getter_are_rejected(self) -> None:
        for designation, feature_type in (("H7", "shaft"), ("h7", "hole"), ("F7", "hole")):
            with self.subTest(designation=designation, feature_type=feature_type):
                with self.assertRaises(ISO286ResolutionError):
                    resolve_iso286_fit(designation, feature_type=feature_type, nominal_mm=4.0)

    def test_out_of_range_nominal_is_not_extrapolated(self) -> None:
        with self.assertRaisesRegex(ISO286ResolutionError, "aucune plage"):
            resolve_iso286_fit("H7", feature_type="hole", nominal_mm=4000.0)


if __name__ == "__main__":
    unittest.main()
