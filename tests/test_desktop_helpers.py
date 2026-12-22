from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from solidworks_review.desktop import (
    _batch_report_paths,
    _same_file_path,
    _write_review_export,
)


class DesktopHelperTests(unittest.TestCase):
    def test_batch_picker_skips_manifest_and_previous_review_exports(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_report = directory / "drawing.json"
            source_report.write_text(json.dumps({"drawing_file_name": "drawing.SLDDRW"}), encoding="utf-8")
            manifest = directory / "solidworks-extractor-batch-manifest.json"
            manifest.write_text(json.dumps({"format": "solidworks_native_extractor_batch_manifest"}), encoding="utf-8")
            review_output = directory / "review.json"
            review_output.write_text(json.dumps({"format": "solidworks_review_batch"}), encoding="utf-8")
            unrelated_json = directory / "notes.json"
            unrelated_json.write_text(json.dumps({"note": "not an analysis export"}), encoding="utf-8")
            corrupt_json = directory / "corrupt.json"
            corrupt_json.write_text("{", encoding="utf-8")

            paths = _batch_report_paths(directory, manifest)

        self.assertEqual(
            paths,
            [corrupt_json, source_report, unrelated_json],
        )

    def test_review_export_never_overwrites_without_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "review.json"
            path.write_text("source evidence", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                _write_review_export(path, {"format": "solidworks_review_batch"}, overwrite=False)
            self.assertEqual(path.read_text(encoding="utf-8"), "source evidence")

            _write_review_export(path, {"format": "solidworks_review_batch"}, overwrite=True)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"format": "solidworks_review_batch"})
            self.assertEqual(list(Path(temporary_directory).glob("*.tmp")), [])

    def test_same_file_detection_includes_hard_links_when_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = Path(temporary_directory) / "source.json"
            alias = Path(temporary_directory) / "alias.json"
            source.write_text("source", encoding="utf-8")
            try:
                alias.hardlink_to(source)
            except OSError:
                self.skipTest("hard links are not supported in this temporary directory")

            self.assertTrue(_same_file_path(source, alias))


if __name__ == "__main__":
    unittest.main()
