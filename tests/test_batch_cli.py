from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from solidworks_review.batch_cli import _write_json_new, main


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "probe-edge-cases-anonymized.json"


def write_input_batch(directory: Path) -> tuple[Path, Path]:
    source = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report_path = directory / "renamed-report.json"
    raw = (json.dumps(source, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    report_path.write_bytes(raw)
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
                "drawing_file_name": source["drawing_file_name"],
                "report_path": r"C:\\other-pc\\original-name.json",
                "status": "completed",
                "report_sha256": hashlib.sha256(raw).hexdigest(),
            }
        ],
    }
    manifest_path = directory / "solidworks-extractor-batch-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report_path, manifest_path


class BatchCLITests(unittest.TestCase):
    def test_output_inside_input_folder_is_excluded_and_existing_result_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            _report_path, _manifest_path = write_input_batch(directory)
            previous_output = directory / "previous-review.json"
            previous_output.write_text(
                json.dumps({"format": "solidworks_review_batch", "schema_version": "0.1.0"}),
                encoding="utf-8",
            )
            output_path = directory / "solidworks-review-batch.json"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main([str(directory), "--output", str(output_path)])

            self.assertEqual(status, 0, stderr.getvalue())
            result = json.loads(output_path.read_text(encoding="utf-8"))
            original_output = output_path.read_bytes()
            self.assertEqual(result["manifest_verification_status"], "verified")
            self.assertEqual(result["summary"]["drawings_analyzed"], 1)

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                second_status = main([str(directory), "--output", str(output_path)])

            self.assertEqual(second_status, 2)
            self.assertEqual(output_path.read_bytes(), original_output)

    def test_exclusive_writer_does_not_overwrite_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "review.json"
            path.write_text("original bytes", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                _write_json_new(path, {"result": True})
            self.assertEqual(path.read_text(encoding="utf-8"), "original bytes")

    def test_nonexistent_reports_directory_returns_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main([str(Path(temporary_directory) / "missing"), "--output", str(Path(temporary_directory) / "out.json")])

        self.assertEqual(status, 2)
        self.assertIn("dossier de rapports introuvable", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
