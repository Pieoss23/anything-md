import argparse
from pathlib import Path
import sys

from .conversion import SUPPORTED_SUFFIXES, extract, render


def main(argv=None):
    parser = argparse.ArgumentParser(prog="anything-md")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("convert", help="Convert a file or directory")
    convert.add_argument("source", type=Path)
    convert.add_argument("--output", "-o", required=True, type=Path)
    convert.add_argument("--language", default="eng", help="Tesseract language, e.g. ita+eng")
    convert.add_argument("--force", action="store_true", help="Overwrite existing output")
    export = commands.add_parser("export-pdf", help="Export PDF folder to CSV and JSON report (no OCR)")
    export.add_argument("source", type=Path)
    export.add_argument("--output", "-o", required=True, type=Path)
    export.add_argument("--force", action="store_true", help="Overwrite existing output")
    args = parser.parse_args(argv)

    source = args.source.resolve()
    output = args.output.resolve()
    suffixes = {".pdf"} if args.command == "export-pdf" else SUPPORTED_SUFFIXES
    if args.command == "export-pdf" and not source.is_dir():
        parser.error("export-pdf source must be a directory")
    if source.is_dir():
        if output == source:
            parser.error("output must differ from the source directory")
        root = source
        paths = sorted(
            path for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in suffixes
            and (not output.is_relative_to(source) or not path.is_relative_to(output))
        )
    elif source.is_file() and source.suffix.lower() in SUPPORTED_SUFFIXES:
        root = source.parent
        paths = [source]
    else:
        parser.error(f"unsupported or missing source: {source}")

    if not paths:
        parser.error("no supported files found")

    if args.command == "export-pdf":
        from .batch import export_pdf

        try:
            return export_pdf(paths, source, output, force=args.force)
        except OSError as error:
            parser.error(str(error))

    failed = warnings = 0
    for path in paths:
        relative = path.relative_to(root)
        destination = output / relative.parent / f"{path.name}.md"
        try:
            sections = extract(path, args.language)
            markdown = render(path, destination, sections)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("w" if args.force else "x", encoding="utf-8", newline="\n") as handle:
                handle.write(markdown)
        except Exception as error:
            failed += 1
            print(f"ERROR {relative}: {error}", file=sys.stderr)
            continue

        issues = [section.warning for section in sections if section.warning]
        if issues:
            warnings += 1
            print(f"WARN  {relative}: {'; '.join(issues)}", file=sys.stderr)
        else:
            print(f"OK    {relative} -> {destination.relative_to(output)}")

    print(f"{len(paths) - failed - warnings} clean, {warnings} with warnings, {failed} failed")
    return int(bool(failed or warnings))


if __name__ == "__main__":
    sys.exit(main())

