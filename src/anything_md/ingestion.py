"""Media ingestion: measured metadata and aligned audiovisual evidence."""

from dataclasses import replace
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import quote

from .conversion import IMAGE_SUFFIXES, extract_video, ocr
from .local_media import describe_image, transcribe
from .metadata import AUDIO_SUFFIXES, VIDEO_SUFFIXES, image_metadata, media_metadata
from .model import Block, Document


INGEST_SUFFIXES = IMAGE_SUFFIXES | AUDIO_SUFFIXES | VIDEO_SUFFIXES


def ingest(path, language="eng", *, vision_model="llava:7b", audio_model="base"):
    blocks = []
    metadata = {}
    coverage = {}
    is_image = path.suffix.lower() in IMAGE_SUFFIXES
    is_video = path.suffix.lower() in VIDEO_SUFFIXES
    try:
        metadata = image_metadata(path) if is_image else media_metadata(path)
        coverage["metadata"] = "complete"
    except Exception as error:
        blocks.append(Block("Metadata extraction", "Pillow" if is_image else "ffprobe", "", error=str(error)))
        coverage["metadata"] = "error"

    limits = ["Metadata is read from the file, not independently verified. Missing tags are not inferred."]
    if not is_image and coverage["metadata"] == "error":
        limits.append("Container timing is unavailable; timestamps are decoder-relative and track alignment could not be verified.")
    if is_image:
        # Both OCR and vision see the displayed EXIF orientation.
        from PIL import Image, ImageOps
        from io import BytesIO

        try:
            with Image.open(path) as original, ImageOps.exif_transpose(original) as image, BytesIO() as buffer:
                image.convert("RGB").save(buffer, format="PNG")
                blocks.append(ocr("Text in image", buffer.getvalue(), language))
        except Exception as error:
            blocks.append(Block("Text in image", "OCR", "", error=str(error)))
        coverage["text_recognition"] = "error" if blocks[-1].error else "complete"
        if vision_model:
            blocks.append(describe_image(path, vision_model))
            coverage["visual_description"] = "error" if blocks[-1].error else "needs_review"
        else:
            coverage["visual_description"] = "not_requested"
        if metadata.get("image_count", 1) > 1:
            coverage["additional_images"] = "not_implemented"
            limits.append("Only the first image/frame is analyzed in multi-image files.")
        limits.append("Visual descriptions are generated interpretations, not verified facts.")
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".tif": "image/tiff", ".tiff": "image/tiff", ".webp": "image/webp"}[path.suffix.lower()]
    else:
        if is_video:
            try:
                videos = [s for s in metadata.get("streams", []) if s.get("codec_type") == "video"]
                offset = max(0.0, float(videos[0].get("start_time", 0) or 0) - float(metadata.get("start_seconds") or 0)) if videos else 0
                visual = extract_video(path, language, vision_model=vision_model,
                                       start_seconds=offset, normalize_timestamps=True)
                blocks.extend(visual)
                coverage["visual_sampling"] = "sampled"
                coverage["visual_description"] = (
                    "not_requested" if not vision_model else
                    "error" if any(b.error for b in visual if b.kind == "description") else "needs_review"
                )
                if len(videos) > 1:
                    coverage["additional_video_tracks"] = "not_implemented"
                    limits.append("Only the first video track is analyzed; other tracks are listed in metadata.")
            except Exception as error:
                blocks.append(Block("Visual extraction", "FFmpeg", "", error=str(error)))
                coverage["visual_sampling"] = "error"
            coverage["continuous_actions_and_scene_changes"] = "not_implemented"
            limits.append("Visual observations are sampled every 2 seconds, not continuous scenes or action recognition.")
            limits.append("Audio and visual observations share timestamps; simultaneity does not establish speaker identity or causality.")
        streams = [s for s in metadata.get("streams", []) if s.get("codec_type") == "audio"]
        if coverage["metadata"] == "complete" and not streams:
            coverage["speech"] = "absent"
            blocks.append(Block("Audio", "ffprobe", "", kind="transcript", warning="No audio track"))
        elif audio_model:
            speech = transcribe(path, audio_model)
            # PyAV decodes the first audio stream from its own beginning. Align
            # its relative timestamps to the container timeline used by FFmpeg.
            if streams:
                offset = max(0.0, float(streams[0].get("start_time", 0) or 0) - float(metadata.get("start_seconds") or 0))
                speech = [replace(b, seconds=b.seconds + offset,
                                  end_seconds=None if b.end_seconds is None else b.end_seconds + offset)
                          if b.seconds is not None else b for b in speech]
            blocks.extend(speech)
            coverage["speech"] = "error" if any(b.error for b in speech) else "complete"
            if len(streams) > 1:
                coverage["additional_audio_tracks"] = "not_implemented"
                limits.append("Only the first audio track is transcribed; other tracks are listed in metadata.")
        else:
            coverage["speech"] = "not_requested"
        coverage["tone_speakers_music_and_sounds"] = "absent" if coverage["speech"] == "absent" else "not_implemented"
        coverage["topic_and_key_event_summary"] = "not_implemented"
        limits.append("Speech is transcribed; tone, speaker identity, music and sound events are not inferred from the transcript.")
        limits.append("No detected speech does not mean silence. There is no automatic topic or key-action summary yet.")
        mime = ({".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska", ".webm": "video/webm"}
                if is_video else {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
                                  ".flac": "audio/flac", ".ogg": "audio/ogg", ".aac": "audio/aac"})[path.suffix.lower()]
    blocks.sort(key=lambda block: block.seconds if block.seconds is not None else -1)
    return Document(path, mime, tuple(blocks), tuple(limits), "anything-md/2", metadata, coverage)


def timeline(document):
    """Return temporal windows and original blocks overlapping each window.

    Frame observations remain instants. Speech crossing a boundary is included
    in both windows, with its full original range (never guessed word timings).
    """
    timed = [(i, b) for i, b in enumerate(document.blocks, 1) if b.seconds is not None]
    if not timed:
        return []
    starts = {0.0} | {b.seconds for _, b in timed} | {b.end_seconds for _, b in timed if b.end_seconds is not None}
    try:
        duration = float(document.metadata.get("duration_seconds") or 0)
    except (TypeError, ValueError):
        duration = 0
    if not math.isfinite(duration):
        duration = 0
    duration = max(duration, max((b.end_seconds or b.seconds) for _, b in timed))
    if duration > max(starts):
        starts.add(duration)
    boundaries = sorted(starts)
    windows = []
    for position, start in enumerate(boundaries):
        end = boundaries[position + 1] if position + 1 < len(boundaries) else start
        active = [(i, b) for i, b in timed if
                  (b.seconds == start if b.end_seconds is None or b.end_seconds == b.seconds
                   else b.seconds < end and b.end_seconds > start)]
        if active or end > start:
            windows.append((start, end, active))
    return windows


def render_ingestion(document, destination):
    def escape(value):
        return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", str(value)).replace("\r", " ").replace("\n", " ")

    def literal(text):
        longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
        fence = "`" * max(3, longest + 1)
        return [fence, text, fence, ""]

    def clock(seconds):
        milliseconds = round(seconds * 1000)
        minutes, milliseconds = divmod(milliseconds, 60000)
        seconds, milliseconds = divmod(milliseconds, 1000)
        return f"{minutes:02}:{seconds:02}.{milliseconds:03}"

    try:
        url = quote(Path(os.path.relpath(document.source, destination.parent)).as_posix(), safe="/")
    except ValueError:
        url = document.source.as_uri()
    lines = [f"# {escape(document.source.name)}", "", f"[Original]({url})", "",
             f"Schema: {document.schema_version} | Type: {document.media_type} | Status: {document.status}", "",
             "## File metadata", ""]
    lines.extend(literal(json.dumps(document.metadata, ensure_ascii=False, indent=2)))
    lines.extend(["## Analysis coverage", ""])
    lines.extend(f"- {escape(key)}: {escape(value)}" for key, value in document.coverage.items())
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {escape(limit)}" for limit in document.limitations)
    lines.append("")
    if document.media_type in {"image/png", "image/jpeg", "image/webp"}:
        lines.extend([f"![Original image]({url})", ""])
    seen = set()

    def emit(index, block):
        anchor = ""
        if block.seconds is not None:
            anchor = f"#t={block.seconds:g}"
            if block.end_seconds is not None:
                anchor += f",{block.end_seconds:g}"
        label = "Speech" if block.kind == "transcript" else "Visual description (generated)" if block.kind == "description" else block.label
        if index in seen:
            lines.extend([f"- B{index}: speech continues; see its full segment above. [Source]({url}{anchor})", ""])
            return
        seen.add(index)
        lines.extend([f"#### B{index}: {escape(label)}", "",
                      f"Method: {escape(block.method)} | Status: {block.status} | [Source]({url}{anchor})", ""])
        if block.seconds is not None:
            timing = f"{clock(block.seconds)}–{clock(block.end_seconds)}" if block.end_seconds is not None else f"sample at {clock(block.seconds)}"
            lines.extend([f"Original timing: {timing}", ""])
        if block.error:
            lines.extend([f"> Error: {escape(block.error)}", ""])
        if block.warning and block.warning != block.error:
            lines.extend([f"> Warning: {escape(block.warning)}", ""])
        if block.text:
            lines.extend(literal(block.text))

    untimed = [(i, b) for i, b in enumerate(document.blocks, 1) if b.seconds is None]
    if untimed:
        lines.extend(["## Image content and processing notes" if document.media_type.startswith("image/") else "## Processing notes", ""])
        for index, block in untimed:
            emit(index, block)
    windows = timeline(document)
    if windows:
        lines.extend(["## Audiovisual timeline" if document.media_type.startswith("video/") else "## Audio timeline", "",
                      "Windows align evidence in time; they are not detected scenes. Speech retains its full original segment range.", ""])
        for start, end, blocks in windows:
            lines.extend([f"### {clock(start)}–{clock(end)}", ""])
            if not blocks:
                lines.extend(["No extracted observations in this interval; this does not establish silence or absence of action.", ""])
            for index, block in blocks:
                emit(index, block)
    return "\n".join(lines)
