# anything-md

Turn PDFs, images and MP4 videos into Markdown you can trace back to the source. Everything runs locally.

```sh
python -m pip install .
anything-md convert ./examples --output ./output
```

For image and scanned-page OCR, install Tesseract. On Windows, standard installations under Program Files are detected automatically. For other locations, add Tesseract to PATH. English is the default. Install the Italian language data and add `--language ita+eng` for bilingual input. A PDF with selectable text can be converted without Tesseract.

## What you get

One Markdown file per source, with a link to the original. PDF sections link to individual pages and identify whether the text was embedded or extracted with OCR. A directory conversion keeps the relative folder structure and includes the input extension in the output name, so `guide.pdf` and `guide.png` produce separate files.

The CLI processes the rest of the batch when an input fails and exits with status 1 if any file fails or needs attention. Existing output is protected by default. Pass `--force` to regenerate it.

## Scope of v0.1

PDF, PNG, JPEG, TIFF, WebP and MP4. MP4 requires FFmpeg on PATH. The converter applies OCR to a frame every two seconds starting at zero and links each section to its timestamp. Audio tracks are not transcribed. OCR runs on PDF pages without non-whitespace embedded text. A page that already has embedded text may also contain images whose text is omitted. Reading order and table layout are best-effort. Keep the source files available for the relative links to work.

Audio transcription and animated GIFs are candidates for later releases.

## PDF dataset export (first version)

Export a folder of PDFs recursively with one command, entirely locally:

```sh
anything-md export-pdf ./my-pdfs --output ./output/dataset
```

This command uses the existing PDFium parser with OCR disabled. It writes
`pages.csv` (UTF-8, columns `file,pagina,testo`) and `report.json`.
Each non-empty text page becomes one CSV row. Paths are relative to the input
folder, use `/` separators, and retain the original extension. Page numbers
start at 1 and are never renumbered when empty pages are skipped. CSV quoting
preserves commas, quotes and multiline text. Files are processed in sorted order;
only PDFs are included (case-insensitive extension). An output directory nested
inside the input is excluded from discovery.

The JSON report is an array with one entry per PDF:

```json
{
  "file": "mixed.pdf",
  "status": "partial",
  "pages_exported": 2,
  "pages_without_text": [2],
  "error": null
}
```

Statuses are `ok`, `partial` (some pages have no text), `no_text` (no pages
have extractable text), and `error`. For an opening or extraction error, the
report includes the exception message and the batch continues. Failed files
export no rows; their empty-page list is unknown and represented by `[]`.
Exit status is 0 when all PDFs are `ok`, 1 when any PDF needs attention,
and 2 for invalid input or output failures. Outputs are protected unless
`--force` is supplied. A folder with no PDFs is an input error.

### Reproducible demo

From the repository root, with Python 3.10+:

```sh
python -m pip install -e .
python scripts/create_demo.py
anything-md export-pdf output/demo-input --output output/demo-result --force
python -m unittest discover -s tests -v
```

The generator creates a simple PDF, a two-page PDF in a subfolder, a mixed PDF
with an image on page 2, an image-only PDF, and a deliberately invalid PDF.
The export intentionally exits with status 1, but produces both complete outputs:

```text
5 PDFs, 5 pages exported
```

Excerpt from `output/demo-result/pages.csv`:

```csv
file,pagina,testo
mixed.pdf,1,Page one
mixed.pdf,3,Page three
nested/multiple.PDF,1,First page
nested/multiple.PDF,2,Second page
simple.pdf,1,"Caffè, ""demo"""
```

### Limits and design choices

This export extracts embedded text only: no OCR, web interface, audio, video,
external services, table reconstruction or semantic field extraction. Image-only
pages are reported, not interpreted; a page containing text plus an image exports
only its embedded text. Reading order and font encoding depend on the source PDF.
Page numbers refer to physical pages, not printed page labels. Password-protected
PDFs that cannot be opened are reported as errors.

Extraction completes for one PDF before its rows are written, so a failed PDF
cannot contribute a misleading partial dataset. Memory use therefore scales with
the text of the largest PDF. Output writes are not transactional: disk failures
can leave incomplete outputs and stop the command. `convert` retains its existing
Markdown and OCR behavior. No new runtime dependencies are required.

