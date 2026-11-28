from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

from PIL import Image

from anything_md.ingestion import ingest, render_ingestion, timeline
from anything_md.metadata import image_metadata
from anything_md.model import Block, Document


class IngestionTest(unittest.TestCase):
    def test_photo_metadata_and_orientation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "photo.jpg"
            exif = Image.Exif()
            exif[274] = 6
            exif[271] = "Synthetic camera"
            exif[306] = "2026:01:02 03:04:05"
            Image.new("RGB", (40, 20), "red").save(path, exif=exif)
            metadata = image_metadata(path)
            self.assertEqual(metadata["stored_dimensions"], [40, 20])
            self.assertEqual(metadata["display_dimensions"], [20, 40])
            self.assertEqual(metadata["exif"]["Make"], "Synthetic camera")
            self.assertNotIn("GPS", metadata["exif"])
            with patch("anything_md.ingestion.ocr", return_value=Block("Text", "OCR", "Visible")):
                document = ingest(path, vision_model=None)
            self.assertEqual(document.coverage["visual_description"], "not_requested")
            md = render_ingestion(document, Path(directory) / "photo.md")
            self.assertIn("Synthetic camera", md)
            self.assertIn("Visible", md)

    def test_overlapping_speech_is_not_split_into_invented_words(self):
        blocks = (Block("Frame", "OCR", "Panel", seconds=0),
                  Block("Speech", "ASR", "Stop the machine now.", seconds=1, end_seconds=3, kind="transcript"),
                  Block("Frame", "OCR", "Stopped", seconds=2),
                  Block("Frame", "OCR", "Done", seconds=4))
        document = Document(Path("a.mp4"), "video/mp4", blocks, metadata={"duration_seconds": 5})
        windows = timeline(document)
        overlap = next(active for start, end, active in windows if start == 2)
        self.assertEqual({i for i, _ in overlap}, {2, 3})
        md = render_ingestion(document, Path("a.md"))
        self.assertEqual(md.count("Stop the machine now."), 1)
        self.assertIn("B2: speech continues", md)
        self.assertIn("#t=1,3", md)
        self.assertIn("sample at 00:02.000", md)

    def test_audio_survives_visual_failure_and_keeps_offset(self):
        metadata = {"start_seconds": "10", "duration_seconds": "8", "streams": [
            {"codec_type": "video"}, {"codec_type": "audio", "start_time": "12"}]}
        speech = [Block("Speech", "ASR", "Hello", seconds=0.5, end_seconds=1.5, kind="transcript")]
        with patch("anything_md.ingestion.media_metadata", return_value=metadata), \
             patch("anything_md.ingestion.extract_video", side_effect=RuntimeError("decoder failed")), \
             patch("anything_md.ingestion.transcribe", return_value=speech):
            document = ingest(Path("video.mp4"))
        block = next(b for b in document.blocks if b.kind == "transcript")
        self.assertEqual((block.seconds, block.end_seconds), (2.5, 3.5))
        self.assertEqual(document.coverage["visual_sampling"], "error")
        self.assertEqual(document.coverage["speech"], "complete")
        self.assertEqual(document.status, "partial")

    def test_missing_metadata_does_not_drop_speech(self):
        with patch("anything_md.ingestion.media_metadata", side_effect=RuntimeError("no ffprobe")), \
             patch("anything_md.ingestion.transcribe", return_value=[Block("Speech", "ASR", "Hello", kind="transcript")]):
            document = ingest(Path("voice.wav"))
        self.assertEqual(document.coverage["metadata"], "error")
        self.assertTrue(any(b.text == "Hello" for b in document.blocks))

    def test_no_audio_is_distinct_from_unanalyzed_audio(self):
        with patch("anything_md.ingestion.media_metadata", return_value={"streams": [{"codec_type": "video"}]}), \
             patch("anything_md.ingestion.extract_video", return_value=[Block("Frame", "OCR", "hello", seconds=0)]), \
             patch("anything_md.ingestion.transcribe") as transcribe:
            document = ingest(Path("silent.mp4"))
        transcribe.assert_not_called()
        self.assertEqual(document.coverage["speech"], "absent")
        self.assertTrue(any(b.warning == "No audio track" for b in document.blocks))

    @unittest.skipUnless(shutil.which("ffprobe"), "ffprobe is required")
    def test_real_audio_metadata_cli_and_batch_isolation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with wave.open(str(root / "tone.wav"), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b"\0\0" * 16000)
            (root / "broken.wav").write_bytes(b"not audio")
            result = subprocess.run([sys.executable, "-m", "anything_md.cli", "ingest", str(root),
                                     "--output", str(root / "out"), "--no-audio", "--no-vision"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            md = (root / "out/tone.wav.md").read_text(encoding="utf-8")
            self.assertIn('"sample_rate": "16000"', md)
            self.assertIn(r"speech: not\_requested", md)
            self.assertIn("metadata: error", (root / "out/broken.wav.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
