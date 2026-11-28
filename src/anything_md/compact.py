"""Compact Markdown without summarizing or rewriting extracted text."""

import os
import json
import re
from pathlib import Path
from urllib.parse import quote


def render_compact(document, destination):
    def escape(value):
        return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", value).replace("\r", " ").replace("\n", " ")

    try:
        url = quote(Path(os.path.relpath(document.source, destination.parent)).as_posix(), safe="/")
    except ValueError:
        url = document.source.as_uri()
    methods = list(dict.fromkeys(block.method for block in document.blocks))
    lines = [f"# {escape(document.source.name)}", "",
             f"[Source]({url}) | {document.schema_version}/compact | {document.media_type} | {document.status}", ""]
    if document.metadata or document.coverage:
        details = json.dumps({"metadata": document.metadata, "coverage": document.coverage}, ensure_ascii=False)
        fence = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", details)), default=0))
        lines.extend([fence, details, fence, ""])
    lines.extend(f"m{index}: {escape(method)}" for index, method in enumerate(methods, 1))
    lines.append("")
    lines.extend(f"> Limit: {escape(limit)}" for limit in document.limitations)
    lines.append("")
    seen = {}
    for index, block in enumerate(document.blocks, 1):
        location = []
        if block.page is not None:
            location.append(f"page={block.page}")
        if block.seconds is not None:
            time = f"t={block.seconds:g}"
            if block.end_seconds is not None:
                time += f",{block.end_seconds:g}"
            location.append(time)
        if not location:
            location.append(escape(block.label))
        method = f"m{methods.index(block.method) + 1}"
        lines.extend([f"## B{index} | {' | '.join(location)} | {block.kind}/{method}/{block.status}", ""])
        if block.error:
            lines.extend([f"> Error: {escape(block.error)}", ""])
        if block.warning and block.warning != block.error:
            lines.extend([f"> Warning: {escape(block.warning)}", ""])
        # Exact matches only, within the same kind AND extraction method.
        # Keep every occurrence in sequence, including its original locator.
        key = (block.kind, block.method, block.text)
        reference = f"Same content as B{seen[key]}." if key in seen else None
        if reference and len(reference) < len(block.text):
            lines.extend([reference, ""])
        elif block.text:
            seen.setdefault(key, index)
            longest = max((len(m) for m in re.findall(r"`+", block.text)), default=0)
            fence = "`" * max(3, longest + 1)
            lines.extend([fence, block.text, fence, ""])
    return "\n".join(lines)
