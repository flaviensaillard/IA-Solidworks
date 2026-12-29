from __future__ import annotations

import unittest

from dimension_quality import (
    find_duplicate_dimensions,
    find_possible_overdimensioned_chains,
    features_without_annotations,
    summarize_quality,
)


def make_dim(
    annotation_id: str,
    value_mm: float,
    entities: tuple[str, ...] = ("edge-a", "edge-b"),
    *,
    view: str = "Vue 1",
    sheet: str = "Feuille 1",
    reference: bool = False,
    parenthesized: bool = False,
    angular: bool = False,
) -> dict:
    result = {
        "annotation_id": annotation_id,
        "sheet": sheet,
        "view": view,
        "view_context_id": f"{sheet}/{view}",
        "system_value": value_mm / 1000.0,
        "dimension_type_code": 1 if angular else 0,
        "model_dimension_type_code": 1 if angular else 0,
        "diametric": False,
        "attached_entities": [
            {"reference_fingerprint_sha256": entity} if entity else {}
            for entity in entities
        ],
        "reference_dimension_evidence": {
            "display_dimension_is_reference": {"read_status": "returned", "value": reference},
            "dimension_is_reference": {"read_status": "returned", "value": reference},
        },
        "display_text_parts": {
            "prefix": "(" if parenthesized else "",
            "suffix": ")" if parenthesized else "",
        },
    }
    if angular:
        result["angular_shorter_side_length"] = None
    return result


class DuplicateTests(unittest.TestCase):
    def test_same_view_duplicate_is_an_error(self) -> None:
        dims = [make_dim("A", 10), make_dim("B", 10.02)]
        issues = find_duplicate_dimensions(dims)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["severity"], "error")
        self.assertEqual(set(issues[0]["dimension_ids"]), {"A", "B"})

    def test_different_values_are_not_duplicates(self) -> None:
        self.assertEqual(find_duplicate_dimensions([make_dim("A", 10), make_dim("B", 11)]), [])

    def test_tolerance_does_not_depend_on_rounding_bucket(self) -> None:
        dims = [make_dim("A", 10.04), make_dim("B", 10.06)]
        self.assertEqual(len(find_duplicate_dimensions(dims)), 1)

    def test_cross_view_repetition_is_only_a_warning(self) -> None:
        dims = [make_dim("A", 10, view="Vue 1"), make_dim("B", 10, view="Vue 2")]
        same_view = find_duplicate_dimensions(dims)
        cross_view = find_duplicate_dimensions(dims, across_views=True)
        self.assertEqual(same_view, [])
        self.assertEqual(len(cross_view), 1)
        self.assertEqual(cross_view[0]["severity"], "warning")

    def test_single_entity_diameter_duplicate_is_detected(self) -> None:
        dims = [make_dim("A", 10, entities=("face-a",)), make_dim("B", 10, entities=("face-a",))]
        self.assertEqual(len(find_duplicate_dimensions(dims)), 1)

    def test_missing_entity_identity_is_inconclusive(self) -> None:
        dims = [make_dim("A", 10, entities=("edge-a", None)), make_dim("B", 10, entities=("edge-a", None))]
        self.assertEqual(find_duplicate_dimensions(dims), [])
        quality = summarize_quality(dims)
        self.assertGreater(quality["counts"]["unresolved_dimensions"], 0)
        self.assertTrue(quality["manual_review_required"])

    def test_explicit_and_parenthesized_reference_dimensions_are_excluded(self) -> None:
        dims = [
            make_dim("A", 10),
            make_dim("B", 10, reference=True),
            make_dim("C", 10, parenthesized=True),
        ]
        self.assertEqual(find_duplicate_dimensions(dims), [])

    def test_angular_dimension_is_not_a_linear_duplicate(self) -> None:
        dims = [make_dim("A", 10, angular=True), make_dim("B", 10, angular=True)]
        self.assertEqual(find_duplicate_dimensions(dims), [])


class ChainTests(unittest.TestCase):
    def test_sum_chain_is_reported_as_warning(self) -> None:
        dims = [
            make_dim("AB", 10, entities=("A", "B")),
            make_dim("BC", 20, entities=("B", "C")),
            make_dim("AC", 30, entities=("A", "C")),
        ]
        issues = find_possible_overdimensioned_chains(dims)
        self.assertTrue(any(issue["rule"] == "POSSIBLE_OVERDIMENSIONED_CHAIN" for issue in issues))
        self.assertTrue(all(issue["severity"] == "warning" for issue in issues))

    def test_large_snapshot_is_marked_not_exhaustive(self) -> None:
        dims = [make_dim(f"D{index}", index + 1) for index in range(251)]
        issues = find_possible_overdimensioned_chains(dims)
        self.assertEqual(issues[0]["rule"], "CHAIN_CHECK_NOT_RUN")

    def test_unrelated_values_do_not_make_a_chain(self) -> None:
        dims = [
            make_dim("AB", 10, entities=("A", "B")),
            make_dim("BC", 20, entities=("B", "C")),
            make_dim("AC", 31, entities=("A", "C")),
        ]
        self.assertEqual(find_possible_overdimensioned_chains(dims), [])


class FeatureTests(unittest.TestCase):
    def test_only_known_zero_annotation_counts_are_candidates(self) -> None:
        features = [
            {"name": "Hole1", "applied_annotation_count": 0, "suppressed": False},
            {"name": "Plane1", "applied_annotation_count": None, "suppressed": False},
            {"name": "Fillet1", "applied_annotation_count": 0, "suppressed": True},
            {"name": "Slot1", "applied_annotation_count": 2, "suppressed": False},
        ]
        result = features_without_annotations(features)
        self.assertEqual([item["name"] for item in result], ["Hole1"])


if __name__ == "__main__":
    unittest.main()
