import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.create_demo import create_demo
from anything_md.batch import export_pdf


class BatchTest(unittest.TestCase):
    def test_real_cli(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "input", root / "result"
            create_demo(source)
            command = [sys.executable, "-m", "anything_md.cli", "export-pdf",
                       str(source), "--output", str(output)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            with (output / "pages.csv").open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows, [
                {"file": "mixed.pdf", "pagina": "1", "testo": "Page one"},
                {"file": "mixed.pdf", "pagina": "3", "testo": "Page three"},
                {"file": "nested/multiple.PDF", "pagina": "1", "testo": "First page"},
                {"file": "nested/multiple.PDF", "pagina": "2", "testo": "Second page"},
                {"file": "simple.pdf", "pagina": "1", "testo": 'Caffè, "demo"'},
            ])
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual([r["status"] for r in report],
                             ["error", "no_text", "partial", "ok", "ok"])
            self.assertEqual([r["pages_exported"] for r in report], [0, 0, 2, 2, 1])
            self.assertEqual(report[1]["pages_without_text"], [1])
            self.assertEqual(report[2]["pages_without_text"], [2])
            self.assertTrue(report[0]["error"])
            original = (output / "pages.csv").read_bytes()
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            self.assertEqual((output / "pages.csv").read_bytes(), original)
            self.assertEqual(subprocess.run(command + ["--force"], capture_output=True).returncode, 1)

    def test_extraction_error_continues_without_ocr(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("anything_md.batch.extract_pdf", side_effect=[RuntimeError("extraction failed"), []]) as extract:
                self.assertEqual(export_pdf([root / "a.pdf", root / "b.pdf"], root, root / "out"), 1)
            self.assertEqual(extract.call_count, 2)
            self.assertEqual(extract.call_args.kwargs, {"use_ocr": False})
            report = json.loads((root / "out/report.json").read_text())
            self.assertIn("extraction failed", report[0]["error"])
            self.assertEqual(report[1]["status"], "no_text")


if __name__ == "__main__":
    unittest.main()
