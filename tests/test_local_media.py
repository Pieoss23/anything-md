from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from anything_md.local_media import describe_image, require_local_vision, transcribe, whisper_model
from anything_md.conversion import extract_document
from anything_md.model import Block


class LocalMediaTest(unittest.TestCase):
    def test_missing_speech_model_never_downloads(self):
        whisper_model.cache_clear()
        constructor = MagicMock(side_effect=FileNotFoundError("model is not cached"))
        with patch.dict("sys.modules", {"faster_whisper": SimpleNamespace(WhisperModel=constructor)}):
            with self.assertRaises(FileNotFoundError):
                whisper_model("missing-model")
        constructor.assert_called_once_with("missing-model", device="cpu", compute_type="int8", local_files_only=True)

    def test_vision_error_preserves_ocr(self):
        with patch("anything_md.conversion.ocr", return_value=Block("Image", "OCR", "Visible text")), \
             patch("anything_md.local_media.describe_image", return_value=Block("Description", "local model", "", kind="description", error="model unavailable")):
            document = extract_document(Path("image.png"), vision_model="missing")
        self.assertEqual(document.status, "partial")
        self.assertEqual(document.blocks[0].text, "Visible text")
        self.assertEqual(document.blocks[1].status, "error")

    def test_cloud_is_rejected_before_image_request(self):
        with patch("anything_md.local_media.ollama_request") as request:
            with self.assertRaises(ValueError):
                require_local_vision("vision:cloud")
            request.assert_not_called()
        with patch("anything_md.local_media.ollama_request", return_value={
            "models": [{"name": "alias:latest", "remote_host": "https://example.com"}]
        }) as request:
            with self.assertRaises(ValueError):
                require_local_vision("alias")
            self.assertEqual(request.call_count, 1)

    def test_local_image_description_and_failure(self):
        from PIL import Image

        with TemporaryDirectory() as directory:
            path = Path(directory) / "image.png"
            Image.new("RGB", (20, 20), "red").save(path)
            replies = [{"models": [{"name": "vision:latest"}]},
                       {"capabilities": ["vision"]}, {"response": "Un quadrato rosso."}]
            with patch("anything_md.local_media.ollama_request", side_effect=replies) as request:
                block = describe_image(path, "vision")
            self.assertEqual(block.kind, "description")
            self.assertEqual(block.text, "Un quadrato rosso.")
            self.assertIn("images", request.call_args.args[1])
            with patch("anything_md.local_media.ollama_request", side_effect=TimeoutError("offline")):
                failed = describe_image(path, "vision")
            self.assertEqual(failed.status, "error")

    def test_speech_timestamps_and_absent_audio(self):
        container = MagicMock()
        container.__enter__.return_value.streams.audio = [object()]
        model = MagicMock()
        model.transcribe.return_value = (iter([SimpleNamespace(text=" Hello ", start=1.2, end=3.4)]), None)
        av = SimpleNamespace(open=MagicMock(return_value=container))
        with patch.dict("sys.modules", {"av": av}), \
             patch("anything_md.local_media.whisper_model", return_value=model):
            blocks = transcribe(Path("video.mp4"), "base")
        self.assertEqual((blocks[0].seconds, blocks[0].end_seconds), (1.2, 3.4))
        self.assertEqual(blocks[0].kind, "transcript")
        container.__enter__.return_value.streams.audio = []
        with patch.dict("sys.modules", {"av": av}), \
             patch("anything_md.local_media.whisper_model") as load:
            blocks = transcribe(Path("video.mp4"), "base")
            load.assert_not_called()
        self.assertEqual(blocks[0].warning, "No audio track")


if __name__ == "__main__":
    unittest.main()
