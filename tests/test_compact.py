from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from anything_md.compact import render_compact
from anything_md.model import Block, Document
from scripts.create_demo import make_pdf


class CompactTest(unittest.TestCase):
    def test_duplicates_preserve_timeline_and_distinct_methods(self):
        text = "Repeated content, including 24 boxes and an exact number: 12.50."
        blocks = (
            Block("Frame", "OCR", text, seconds=0),
            Block("Frame", "OCR", text, seconds=2),
            Block("Speech", "Whisper", text, seconds=3, end_seconds=4, kind="transcript"),
            Block("Frame", "OCR", text.replace("12.50", "12.51"), seconds=6),
        )
        md = render_compact(Document(Path("a.mp4"), "video/mp4", blocks), Path("a.md"))
        self.assertEqual(md.count(text), 2)
        self.assertIn("Same content as B1.", md)
        self.assertIn("t=2", md)
        self.assertIn("t=3,4", md)
        self.assertIn("12.51", md)
        self.assertLess(md.index("t=2"), md.index("t=3,4"))

    def test_empty_pages_errors_and_literal_text(self):
        content = "# Heading\n```\n<|endoftext|>\nTotal: 20,00"
        blocks = (Block("Page 1", "PDF", content, page=1),
                  Block("Page 2", "PDF", "", page=2),
                  Block("Page 3", "OCR", "", page=3, error="tool unavailable"))
        md = render_compact(Document(Path("a.pdf"), "application/pdf", blocks), Path("a.md"))
        self.assertIn("````\n" + content + "\n````", md)
        self.assertIn("page=2 | text/m1/no_text", md)
        self.assertIn("page=3 | text/m2/error", md)
        self.assertIn("tool unavailable", md)

    def test_real_cli(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "repeat.pdf"
            text = "Same content on two physical pages, with amount 24.50."
            make_pdf(pdf, [text, text])
            result = subprocess.run([sys.executable, "-m", "anything_md.cli", "convert",
                                     str(pdf), "--output", str(root / "out"), "--compact"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            md = (root / "out/repeat.pdf.md").read_text(encoding="utf-8")
            self.assertEqual(md.count(text), 1)
            self.assertIn("page=2", md)
            self.assertIn("Same content as B1.", md)
