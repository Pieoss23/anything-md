import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import quote

from contextlib import closing
from io import BytesIO

from .model import Block, Document


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | {".pdf", ".mp4"}


# Compatibility for callers of the original extraction functions.
Section = Block


def ocr(label, image, language, page=None):
    executable = shutil.which("tesseract")
    if executable is None and os.name == "nt":
        for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            directory = os.environ.get(variable)
            if directory:
                candidate = Path(directory) / "Tesseract-OCR" / "tesseract.exe"
                if candidate.is_file():
                    executable = str(candidate)
                    break

    try:
        if isinstance(image, Path):
            data = image.read_bytes()
        else:
            data = image
        result = subprocess.run(
            [executable or "tesseract", "stdin", "stdout", "-l", language],
            input=data, capture_output=True, timeout=120, check=False,
        )
    except FileNotFoundError:
        message = f"{label}: install Tesseract and add its directory to PATH"
        return Section(label, "OCR", "", page, message, error=message)
    except subprocess.TimeoutExpired:
        message = f"{label}: OCR timed out"
        return Section(label, "OCR", "", page, message, error=message)

    if result.returncode:
        details = result.stderr.decode("utf-8", errors="replace").strip()
        message = f"{label}: {details or 'OCR failed'}"
        return Section(label, "OCR", "", page, message, error=message)

    text = result.stdout.decode("utf-8", errors="replace").strip()
    warning = None if text else f"{label}: no text detected"
    return Section(label, "OCR", text, page, warning)


def extract(path, language):
    if path.suffix.lower() in IMAGE_SUFFIXES:
        return [ocr("Image", path, language)]
    if path.suffix.lower() == ".mp4":
        return extract_video(path, language)

    return extract_pdf(path, language)


def document_from_blocks(source, blocks, *, vision_model=None, audio_model=None):
    suffix = source.suffix.lower()
    media_types = {
        ".pdf": "application/pdf", ".mp4": "video/mp4", ".png": "image/png",
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".tif": "image/tiff",
        ".tiff": "image/tiff", ".webp": "image/webp",
    }
    if suffix == ".pdf":
        limitations = ("Reading order and table layout are best-effort.",
                       "Images on pages with embedded text are not interpreted.")
    elif suffix == ".mp4":
        limitations = ("OCR samples one frame every 2 seconds; intervening content may be missed.",
                       "Audio and visual scenes are not transcribed or described.")
    else:
        limitations = ("OCR extracts text only; visual content is not described.",)
    if suffix in IMAGE_SUFFIXES and vision_model:
        limitations = ("OCR and generated visual descriptions may contain errors; verify against the original.",)
    elif suffix == ".mp4" and (vision_model or audio_model):
        limitations = (
            "Frames are sampled every 2 seconds; brief events may be missed. Repeated frames are retained.",
            "Generated visual descriptions may contain errors." if vision_model else "Visual scenes are not described.",
            "Speech recognition may contain errors; music and other sounds are not described." if audio_model else "Audio is not transcribed.",
        )
    return Document(source, media_types.get(suffix, "application/octet-stream"), tuple(blocks), limitations)


def extract_document(path, language="eng", *, vision_model=None, audio_model=None):
    if path.suffix.lower() == ".mp4" and (vision_model or audio_model):
        blocks = extract_video(path, language, vision_model=vision_model)
        if audio_model:
            from .local_media import transcribe
            blocks.extend(transcribe(path, audio_model))
            blocks.sort(key=lambda block: block.seconds if block.seconds is not None else -1)
    else:
        blocks = extract(path, language)
        if path.suffix.lower() in IMAGE_SUFFIXES and vision_model:
            from .local_media import describe_image
            blocks.append(describe_image(path, vision_model))
    return document_from_blocks(path, blocks, vision_model=vision_model, audio_model=audio_model)


def extract_pdf(path, language="eng", *, use_ocr=True):
    import pypdfium2 as pdfium

    sections = []
    with pdfium.PdfDocument(str(path)) as document:
        for index in range(len(document)):
            number = index + 1
            label = f"Page {number}"
            with closing(document[index]) as page:
                with closing(page.get_textpage()) as text_page:
                    text = text_page.get_text_bounded().strip()
                if text:
                    sections.append(Section(label, "PDF text", text, number))
                    continue
                if not use_ocr:
                    sections.append(Section(label, "PDF text", "", number))
                    continue
                with closing(page.render(scale=3)) as bitmap:
                    with BytesIO() as buffer:
                        bitmap.to_pil().save(buffer, format="PNG")
                        sections.append(ocr(label, buffer.getvalue(), language, number))
    if not sections:
        raise ValueError("PDF contains no pages")
    return sections


def extract_video(path, language, *, vision_model=None, start_seconds=0.0, normalize_timestamps=False):
    from dataclasses import replace
    from datetime import timedelta

    executable = shutil.which("ffmpeg")
    if executable is None:
        raise ValueError("install FFmpeg and add its directory to PATH")

    interval = 2
    video_filter = f"fps=1/{interval}:start_time=0:round=up,scale=720:-2"
    if normalize_timestamps:
        video_filter = "setpts=PTS-STARTPTS," + video_filter
    with TemporaryDirectory() as directory:
        frames = Path(directory)
        result = subprocess.run(
            [executable, "-nostdin", "-v", "error", "-i", str(path), "-map", "0:v:0", "-an",
             "-vf", video_filter, "-threads", "1",
             str(frames / "%09d.png")],
            capture_output=True, timeout=300, check=False,
        )
        if result.returncode:
            raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or "FFmpeg failed")
        sections = []
        for index, frame in enumerate(sorted(frames.glob("*.png"))):
            seconds = index * interval + start_seconds
            label = f"Video frame at {timedelta(seconds=seconds)}"
            sections.append(replace(ocr(label, frame, language), seconds=seconds))
            if vision_model:
                from .local_media import describe_image
                sections.append(replace(describe_image(frame, vision_model),
                                        label=f"Visual description at {timedelta(seconds=seconds)}", seconds=seconds))
        if not sections:
            raise ValueError("video contains no sampled frames")
        return sections


def render(source, destination, sections):
    document = sections if isinstance(sections, Document) else document_from_blocks(source, sections)
    source = document.source
    try:
        relative = os.path.relpath(source, start=destination.parent)
        url = quote(Path(relative).as_posix(), safe="/")
    except ValueError:
        url = source.as_uri()

    def escape(value):
        return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", value).replace("\r", " ").replace("\n", " ")

    title = escape(source.name)
    lines = [f"# {title}", "", f"[Original file]({url})", "",
             f"- Schema: {document.schema_version}", f"- Media type: {document.media_type}",
             f"- Status: {document.status}", ""]
    if source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        lines.extend([f"![Original image]({url})", ""])
    if document.limitations:
        lines.extend(["## Extraction limits", ""])
        lines.extend(f"- {escape(limit)}" for limit in document.limitations)
        lines.append("")
    for section in document.blocks:
        anchor = f"#page={section.page}" if section.page else ""
        if section.seconds is not None:
            anchor = f"#t={section.seconds:g}"
            if section.end_seconds is not None:
                anchor += f",{section.end_seconds:g}"
        lines.extend([
            f"## {escape(section.label)}", "",
            f"- Kind: {section.kind}", f"- Status: {section.status}",
            f"- Method: {escape(section.method)}", f"- Source: [Original]({url}{anchor})",
        ])
        if section.page is not None:
            lines.append(f"- Page: {section.page}")
        if section.seconds is not None:
            lines.append(f"- Start seconds: {section.seconds:g}")
        if section.end_seconds is not None:
            lines.append(f"- End seconds: {section.end_seconds:g}")
        lines.append("")
        if section.error:
            lines.extend([f"> Error: {escape(section.error)}", ""])
        if section.warning:
            if section.warning != section.error:
                lines.extend([f"> Warning: {escape(section.warning)}", ""])
        if section.text:
            # A fence preserves extracted text without interpreting its Markdown or HTML.
            longest = max((len(match) for match in re.findall(r"`+", section.text)), default=0)
            fence = "`" * max(3, longest + 1)
            lines.extend([fence, section.text, fence, ""])
    return "\n".join(lines)

