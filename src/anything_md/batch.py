"""Export embedded PDF text, retaining source paths and original page numbers."""

import csv
import json

from .conversion import extract_pdf


def export_pdf(paths, root, output, *, force=False):
    output.mkdir(parents=True, exist_ok=True)
    destinations = [output / "pages.csv", output / "report.json"]
    if not force:
        for destination in destinations:
            if destination.exists():
                raise FileExistsError(f"output already exists: {destination}; use --force")

    results = []
    with destinations[0].open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "pagina", "testo"])
        for path in paths:
            result = {
                "file": path.relative_to(root).as_posix(),
                "status": "error",
                "pages_exported": 0,
                "pages_without_text": [],
                "error": None,
            }
            try:
                # Extract a whole file before writing: failed PDFs export no rows.
                sections = extract_pdf(path, use_ocr=False)
            except Exception as error:
                result["error"] = f"{type(error).__name__}: {error}"
            else:
                for section in sections:
                    if section.text:
                        writer.writerow([result["file"], section.page, section.text])
                        result["pages_exported"] += 1
                    else:
                        result["pages_without_text"].append(section.page)
                result["status"] = (
                    "no_text" if not result["pages_exported"] else
                    "partial" if result["pages_without_text"] else "ok"
                )
            results.append(result)

    destinations[1].write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{len(results)} PDFs, {sum(r['pages_exported'] for r in results)} pages exported")
    print(f"CSV: {destinations[0]}\nReport: {destinations[1]}")
    return int(any(r["status"] != "ok" for r in results))
