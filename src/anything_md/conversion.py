from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import quote

from contextlib import closing
from io import BytesIO


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | {".pdf", ".mp4"}


@dataclass(frozen=True)
class Section:
    label: str
    method: str
    text: str
    page: int | None = None
    warning: str | None = None
    seconds: int | None = None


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
        return Section(label, "OCR", "", page, f"{label}: install Tesseract and add its directory to PATH")
    except subprocess.TimeoutExpired:
        return Section(label, "OCR", "", page, f"{label}: OCR timed out")

    if result.returncode:
        details = result.stderr.decode("utf-8", errors="replace").strip()
        return Section(label, "OCR", "", page, f"{label}: {details or 'OCR failed'}")

    text = result.stdout.decode("utf-8", errors="replace").strip()
    warning = None if text else f"{label}: no text detected"
    return Section(label, "OCR", text, page, warning)


def extract(path, language):
    if path.suffix.lower() in IMAGE_SUFFIXES:
        return [ocr("Image", path, language)]
    if path.suffix.lower() == ".mp4":
        return extract_video(path, language)

    return extract_pdf(path, language)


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


def extract_video(path, language):
    from dataclasses import replace
    from datetime import timedelta

    executable = shutil.which("ffmpeg")
    if executable is None:
        raise ValueError("install FFmpeg and add its directory to PATH")

    interval = 2
    with TemporaryDirectory() as directory:
        frames = Path(directory)
        result = subprocess.run(
            [executable, "-nostdin", "-v", "error", "-i", str(path), "-an",
             "-vf", f"fps=1/{interval}:start_time=0:round=up,scale=720:-2", "-threads", "1",
             str(frames / "%09d.png")],
            capture_output=True, timeout=300, check=False,
        )
        if result.returncode:
            raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or "FFmpeg failed")
        sections = []
        for index, frame in enumerate(sorted(frames.glob("*.png"))):
            seconds = index * interval
            label = f"Video frame at {timedelta(seconds=seconds)}"
            sections.append(replace(ocr(label, frame, language), seconds=seconds))
        if not sections:
            raise ValueError("video contains no sampled frames")
        return sections


def render(source, destination, sections):
    try:
        relative = os.path.relpath(source, start=destination.parent)
        url = quote(Path(relative).as_posix(), safe="/")
    except ValueError:
        url = source.as_uri()

    title = re.sub(r"([\\`*_\[\]<>#])", r"\\\1", source.name).replace("\n", " ")
    lines = [f"# {title}", "", f"[Original file]({url})", ""]
    for section in sections:
        anchor = f"#page={section.page}" if section.page else ""
        if section.seconds is not None:
            anchor = f"#t={section.seconds}"
        lines.extend([
            f"## {section.label}", "",
            f"**Method**: {section.method} · [Source]({url}{anchor})", "",
        ])
        if section.warning:
            lines.extend([f"> {section.warning.replace(chr(10), ' ')}", ""])
        if section.text:
            # A fence preserves extracted text without interpreting its Markdown or HTML.
            longest = max((len(match) for match in re.findall(r"`+", section.text)), default=0)
            fence = "`" * max(3, longest + 1)
            lines.extend([fence, section.text, fence, ""])
    return "\n".join(lines)

