from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from solidworks_review.batch_review import BatchReviewError, analyze_batch


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "probe-edge-cases-anonymized.json"


def write_fixture(directory: Path, name: str = "renamed-report.json") -> tuple[Path, dict, str]:
    source = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw = (json.dumps(source, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path = directory / name
    path.write_bytes(raw)
    return path, source, hashlib.sha256(raw).hexdigest()


def write_manifest(directory: Path, source: dict, report_hash: str) -> Path:
    manifest = {
        "format": "solidworks_native_extractor_batch_manifest",
        "schema_version": "1.0.0",
        "extractor_name": "solidworks_extractor",
        "extractor_version": "1.0.0",
        "requested_count": 1,
        "completed_count": 1,
        "failed_count": 0,
        "read_only": True,
        "entries": [
            {
                "index": 1,
                "drawing_file_name": source.get("drawing_file_name"),
                "report_path": r"C:\\some-other-pc\\renamed-on-upload.json",
                "status": "completed",
                "report_sha256": report_hash,
            }
        ],
    }
    path = directory / "solidworks-extractor-batch-manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


class BatchReviewTests(unittest.TestCase):
    def test_reports_match_manifest_by_hash_not_local_filename_and_inputs_are_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, source, report_hash = write_fixture(directory, "24-019-97.json")
            original_bytes = report_path.read_bytes()
            manifest_path = write_manifest(directory, source, report_hash)

            review = analyze_batch([report_path], manifest_path=manifest_path)

            self.assertEqual(review["manifest_verification_status"], "verified")
            self.assertEqual(review["summary"]["drawings_analyzed"], 1)
            self.assertEqual(review["reports"][0]["input_file_name"], "24-019-97.json")
            self.assertEqual(review["reports"][0]["drawing_file_name"], source["drawing_file_name"])
            self.assertEqual(review["reports"][0]["report_sha256"], report_hash)
            self.assertEqual(report_path.read_bytes(), original_bytes)

    def test_manifest_mismatch_is_reported_as_partial_not_silently_trusted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, source, _report_hash = write_fixture(directory)
            manifest_path = write_manifest(directory, source, "a" * 64)

            review = analyze_batch([report_path], manifest_path=manifest_path)

        self.assertEqual(review["manifest_verification_status"], "partial_or_mismatched")
        self.assertEqual(review["summary"]["drawings_analyzed"], 0)
        self.assertEqual(review["manifest"]["missing_reports"], [source["drawing_file_name"]])
        self.assertEqual(review["manifest"]["unmatched_input_files"], [report_path.name])

    def test_single_report_can_be_reviewed_without_a_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            report_path, source, _report_hash = write_fixture(Path(temporary_directory))
            review = analyze_batch([report_path])

        self.assertEqual(review["manifest_verification_status"], "not_checked")
        self.assertEqual(review["summary"]["drawings_analyzed"], 1)
        self.assertEqual(review["reports"][0]["drawing_file_name"], source["drawing_file_name"])

    def test_duplicate_report_content_is_not_double_counted_or_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, source, report_hash = write_fixture(directory, "first.json")
            duplicate_path = directory / "renamed-copy.json"
            duplicate_path.write_bytes(report_path.read_bytes())
            manifest_path = write_manifest(directory, source, report_hash)

            review = analyze_batch([report_path, duplicate_path], manifest_path=manifest_path)

        self.assertEqual(review["manifest_verification_status"], "partial_or_mismatched")
        self.assertEqual(review["summary"]["drawings_analyzed"], 1)
        self.assertEqual(review["manifest"]["duplicate_input_files"], [duplicate_path.name])
        self.assertEqual(len(review["analysis_errors"]), 1)

    def test_manifest_cannot_also_be_loaded_as_a_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, source, report_hash = write_fixture(directory)
            manifest_path = write_manifest(directory, source, report_hash)
            with self.assertRaisesRegex(BatchReviewError, "pas aussi être traité"):
                analyze_batch([report_path, manifest_path], manifest_path=manifest_path)

    def test_boolean_manifest_counts_do_not_pass_integer_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, source, report_hash = write_fixture(directory)
            manifest_path = write_manifest(directory, source, report_hash)
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            payload["requested_count"] = True
            payload["completed_count"] = True
            manifest_path.write_text(json.dumps(payload), encoding="utf-8")

            review = analyze_batch([report_path], manifest_path=manifest_path)

        self.assertEqual(review["manifest_verification_status"], "partial_or_mismatched")

    def test_empty_input_and_invalid_manifest_format_fail_closed(self) -> None:
        with self.assertRaisesRegex(BatchReviewError, "au moins un rapport"):
            analyze_batch([])
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            report_path, _source, report_hash = write_fixture(directory)
            manifest_path = write_manifest(directory, {}, report_hash)
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            payload["format"] = "unknown"
            manifest_path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(BatchReviewError, "Format de manifeste"):
                analyze_batch([report_path], manifest_path=manifest_path)


if __name__ == "__main__":
    unittest.main()
