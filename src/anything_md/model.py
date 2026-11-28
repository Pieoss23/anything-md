"""Versioned, media-independent extraction result used by the Markdown renderer."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class Block:
    label: str
    method: str
    text: str
    page: int | None = None
    warning: str | None = None
    seconds: float | None = None
    kind: Literal["text", "transcript", "description"] = "text"
    end_seconds: float | None = None
    error: str | None = None

    def __post_init__(self):
        if self.page is not None and self.page < 1:
            raise ValueError("page must start at 1")
        if self.seconds is not None and self.seconds < 0:
            raise ValueError("seconds must be non-negative")
        if self.end_seconds is not None and (
            self.seconds is None or self.end_seconds < self.seconds
        ):
            raise ValueError("end_seconds requires a start and must not precede it")
        if self.kind not in {"text", "transcript", "description"}:
            raise ValueError(f"unsupported block kind: {self.kind}")

    @property
    def status(self):
        if self.error:
            return "error"
        if not self.text.strip():
            return "no_text"
        return "partial" if self.warning else "ok"


@dataclass(frozen=True)
class Document:
    source: Path
    media_type: str
    blocks: tuple[Block, ...]
    limitations: tuple[str, ...] = ()
    schema_version: str = "anything-md/1"
    metadata: dict = field(default_factory=dict)
    coverage: dict[str, str] = field(default_factory=dict)

    @property
    def status(self):
        statuses = [block.status for block in self.blocks]
        incomplete = any(value not in {"complete", "absent"} for value in self.coverage.values())
        if not statuses:
            return "partial" if incomplete else "no_text"
        if all(status == "error" for status in statuses):
            return "error"
        if "error" in statuses or "partial" in statuses:
            return "partial"
        if all(status == "no_text" for status in statuses):
            return "partial" if incomplete else "no_text"
        if "no_text" in statuses or incomplete:
            return "partial"
        return "ok"
