"""Read file metadata without asking a generative model to guess it."""

from fractions import Fraction
import json
import subprocess


AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm"}


def image_metadata(path):
    from PIL import ExifTags, Image, ImageOps

    def readable(value):
        if isinstance(value, bytes):
            return f"<binary: {len(value)} bytes>"
        if isinstance(value, (list, tuple)):
            return [readable(item) for item in value]
        if isinstance(value, dict):
            return {str(key): readable(item) for key, item in value.items()}
        if value is None or isinstance(value, (str, int, float)):
            return value
        return str(value)

    with Image.open(path) as image:
        exif = image.getexif()
        # IFD pointers are addresses, not metadata values. Read their contents.
        values = {ExifTags.TAGS.get(key, str(key)): readable(value)
                  for key, value in exif.items() if key not in {34665, 34853, 40965}}
        for tag, names, label in [(34665, ExifTags.TAGS, "Exif"), (34853, ExifTags.GPSTAGS, "GPS")]:
            if tag in exif:
                values[label] = {names.get(key, str(key)): readable(value)
                                 for key, value in exif.get_ifd(tag).items()}
        with ImageOps.exif_transpose(image) as displayed:
            dimensions = list(displayed.size)
        return {
            "reader": "Pillow", "size_bytes": path.stat().st_size,
            "format": image.format, "stored_dimensions": list(image.size),
            "display_dimensions": dimensions, "color_mode": image.mode,
            "image_count": getattr(image, "n_frames", 1), "exif": values,
            "text_tags": {key: value for key, value in image.info.items() if isinstance(value, str)},
        }


def media_metadata(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True, timeout=30, check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or "ffprobe failed")
    data = json.loads(result.stdout)
    container = data.get("format", {})
    streams = []
    fields = ("index", "codec_type", "codec_name", "width", "height", "sample_rate",
              "channels", "channel_layout", "duration", "start_time", "tags")
    for stream in data.get("streams", []):
        item = {key: stream[key] for key in fields if key in stream}
        flags = {key: value for key, value in stream.get("disposition", {}).items() if value}
        if flags:
            item["disposition"] = flags
        if stream.get("avg_frame_rate") not in (None, "0/0"):
            item["frame_rate"] = str(Fraction(stream["avg_frame_rate"]))
        streams.append(item)
    return {
        "reader": "ffprobe", "size_bytes": path.stat().st_size,
        "format": container.get("format_name"), "duration_seconds": container.get("duration"),
        "start_seconds": container.get("start_time"), "tags": container.get("tags", {}),
        "streams": streams,
    }
