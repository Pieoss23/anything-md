import argparse
from pathlib import Path
import sys

from .conversion import SUPPORTED_SUFFIXES, extract_document, render


def main(argv=None):
    parser = argparse.ArgumentParser(prog="anything-md")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [("convert", "Convert a file or directory"),
                            ("ingest", "Read photo/audio/video metadata and produce an agent document")]:
        convert = commands.add_parser(name, help=help_text)
        convert.add_argument("source", type=Path)
        convert.add_argument("--output", "-o", required=True, type=Path)
        convert.add_argument("--language", default="eng", help="Tesseract language, e.g. ita+eng")
        convert.add_argument("--force", action="store_true", help="Overwrite existing output")
        convert.add_argument("--vision-model", default="llava:7b" if name == "ingest" else None,
                             help="Installed local Ollama vision model for images/video frames")
        convert.add_argument("--audio-model", default="base" if name == "ingest" else None,
                             help="Cached faster-whisper model or local directory")
        convert.add_argument("--compact", action="store_true", help="Reduce repeated metadata and exactly duplicated text")
        convert.add_argument("--token-encoding", help="Optional tiktoken encoding for output token counts, e.g. cl100k_base")
        if name == "ingest":
            convert.add_argument("--no-vision", action="store_true", help="Skip generated descriptions; report as not requested")
            convert.add_argument("--no-audio", action="store_true", help="Skip speech recognition; report as not requested")
    export = commands.add_parser("export-pdf", help="Export PDF folder to CSV and JSON report (no OCR)")
    export.add_argument("source", type=Path)
    export.add_argument("--output", "-o", required=True, type=Path)
    export.add_argument("--force", action="store_true", help="Overwrite existing output")
    args = parser.parse_args(argv)

    source = args.source.resolve()
    output = args.output.resolve()
    suffixes = {".pdf"} if args.command == "export-pdf" else SUPPORTED_SUFFIXES
    if args.command == "ingest":
        from .ingestion import INGEST_SUFFIXES
        suffixes = INGEST_SUFFIXES
        if args.no_vision:
            args.vision_model = None
        if args.no_audio:
            args.audio_model = None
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
    elif source.is_file() and source.suffix.lower() in suffixes:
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

    encoding = None
    if args.token_encoding:
        try:
            import tiktoken
            encoding = tiktoken.get_encoding(args.token_encoding)
        except Exception as error:
            parser.error(f"token counter unavailable: {error}; install anything-md[metrics] and prepare the encoding cache")

    failed = warnings = 0
    total_standard = total_output = 0
    for path in paths:
        relative = path.relative_to(root)
        destination = output / relative.parent / f"{path.name}.md"
        try:
            if destination.exists() and not args.force:
                raise FileExistsError(f"output already exists: {destination}; use --force")
            if args.command == "ingest":
                from .ingestion import ingest, render_ingestion
                document = ingest(path, args.language, vision_model=args.vision_model, audio_model=args.audio_model)
                markdown = render_ingestion(document, destination)
            else:
                document = extract_document(path, args.language, vision_model=args.vision_model, audio_model=args.audio_model)
                markdown = render(path, destination, document)
            standard = markdown
            if args.compact:
                from .compact import render_compact
                markdown = render_compact(document, destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("w" if args.force else "x", encoding="utf-8", newline="\n") as handle:
                handle.write(markdown)
        except Exception as error:
            failed += 1
            print(f"ERROR {relative}: {error}", file=sys.stderr)
            continue

        if encoding:
            before = len(encoding.encode_ordinary(standard))
            after = len(encoding.encode_ordinary(markdown))
            total_standard += before
            total_output += after
            print(f"TOKENS {relative}: standard={before}, output={after} ({args.token_encoding})")
        issues = list(dict.fromkeys(block.error or block.warning for block in document.blocks if block.error or block.warning))
        if document.status != "ok":
            warnings += 1
            print(f"WARN  {relative}: {'; '.join(issues) or document.status}", file=sys.stderr)
        else:
            print(f"OK    {relative} -> {destination.relative_to(output)}")

    print(f"{len(paths) - failed - warnings} clean, {warnings} with warnings, {failed} failed")
    if encoding:
        reduction = 100 * (1 - total_output / total_standard) if total_standard else 0
        print(f"TOKENS total: standard={total_standard}, output={total_output}, reduction={reduction:.1f}% ({args.token_encoding})")
    return int(bool(failed or warnings))


if __name__ == "__main__":
    sys.exit(main())

