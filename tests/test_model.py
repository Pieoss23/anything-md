from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

from anything_md.conversion import extract_document, extract_video, ocr, render
from anything_md.model import Block, Document
from scripts.create_demo import make_pdf


class ModelTest(unittest.TestCase):
    def test_document_states(self):
        text = Block("Page", "PDF text", "hello", page=1)
        empty = Block("Page", "PDF text", "", page=2)
        failed = Block("Image", "OCR", "", error="missing tool")
        for blocks, expected in [([], "no_text"), ([text], "ok"),
                                 ([empty], "no_text"), ([failed], "error"),
                                 ([text, empty], "partial"), ([empty, failed], "partial")]:
            with self.subTest(expected=expected, blocks=blocks):
                self.assertEqual(Document(Path("a.pdf"), "application/pdf", tuple(blocks)).status, expected)

    def test_real_pdf_and_image_share_contract(self):
        from PIL import Image

        with TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "mixed.pdf"
            make_pdf(pdf, ["Page one", None, "Page three"])
            # External OCR is mocked; PDF extraction is real.
            with patch("anything_md.conversion.subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"", b"")):
                document = extract_document(pdf)
                image_path = root / "image.png"
                Image.new("RGB", (30, 30), "white").save(image_path)
                image = extract_document(image_path)
            self.assertEqual(document.status, "partial")
            self.assertEqual([b.page for b in document.blocks], [1, 2, 3])
            self.assertEqual(image.media_type, "image/png")
            self.assertEqual(image.status, "no_text")
            markdown = render(pdf, root / "out.md", document)
            for fragment in ["Schema: anything-md/1", "Status: partial", "Page: 2", "#page=3", "Page three"]:
                self.assertIn(fragment, markdown)

    def test_ocr_failure_is_not_empty_content(self):
        with patch("anything_md.conversion.subprocess.run", side_effect=FileNotFoundError):
            block = ocr("Image", b"image", "eng")
        self.assertEqual(block.status, "error")
        self.assertIn("Tesseract", block.error)

    def test_video_adapter_retains_instants(self):
        def fake_ffmpeg(command, **kwargs):
            pattern = Path(command[-1])
            for index in (1, 2):
                (pattern.parent / f"{index:09d}.png").write_bytes(b"frame")
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with patch("anything_md.conversion.shutil.which", return_value="ffmpeg"), \
             patch("anything_md.conversion.subprocess.run", side_effect=fake_ffmpeg), \
             patch("anything_md.conversion.ocr", return_value=Block("Frame", "OCR", "visible text")):
            blocks = extract_video(Path("clip.mp4"), "eng")
        self.assertEqual([b.seconds for b in blocks], [0, 2])
        self.assertTrue(all(b.end_seconds is None for b in blocks))

    def test_render_preserves_literal_text_and_time_range(self):
        source = Path("clip.mp4")
        text = "# not a heading\n```\n<script>example</script>"
        block = Block("Speech", "transcription", text, seconds=0.5,
                      end_seconds=2.25, kind="transcript")
        document = Document(source, "video/mp4", (block,))
        markdown = render(source, Path("out.md"), document)
        self.assertIn("#t=0.5,2.25", markdown)
        self.assertIn("````\n" + text + "\n````", markdown)
        self.assertIn("Kind: transcript", markdown)
        with self.assertRaises(ValueError):
            Block("Invalid", "test", "", seconds=2, end_seconds=1)


if __name__ == "__main__":
    unittest.main()
