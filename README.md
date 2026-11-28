# anything-md

Turn media into reusable Markdown that agents can ingest without processing the
original file again. Photo, audio and video ingestion includes measured metadata
and explicitly labeled observations. Video speech and visual observations share
one timeline. Everything runs locally. Existing PDF conversion and CSV export
remain available; compact output is an optional optimization.

```sh
python -m pip install .
anything-md convert ./examples --output ./output
```

For image and scanned-page OCR, install Tesseract. On Windows, standard installations under Program Files are detected automatically. For other locations, add Tesseract to PATH. English is the default. Install the Italian language data and add `--language ita+eng` for bilingual input. A PDF with selectable text can be converted without Tesseract.

## Photo, audio and video ingestion for agents

`ingest` creates an `anything-md/2` document with file metadata, analysis coverage,
content and source references. It is distinct from the backward-compatible
`convert` command. A directory is processed recursively; unrelated formats are
skipped, and one failed component or file does not discard successful results.

Prepare local dependencies and models once (network is needed for downloads):

```sh
python -m pip install -e ".[audio]"
python -c "from faster_whisper.utils import download_model; download_model('base')"
ollama pull llava:7b
```

Install FFmpeg/ffprobe and Tesseract, and start Ollama. Then run:

```sh
anything-md ingest ./media --output ./output/ingested
```

The defaults are `--vision-model llava:7b --audio-model base`, using already
installed local models only. Change them to other locally installed compatible
models, or explicitly use `--no-vision` / `--no-audio`; skipped analysis is recorded
as `not_requested`. LLaVA descriptions remain experimental and require review.

| Pipeline | Operations currently implemented |
| --- | --- |
| Photo | Pillow metadata and EXIF (including available GPS/date/device tags), displayed orientation, OCR, generated visual description, original-image link |
| Audio | ffprobe metadata and tags, local speech recognition with original segment timestamps |
| Video | ffprobe container/track metadata, frame OCR and optional descriptions every 2 seconds, speech recognition, timeline combining overlapping audio and visual evidence |

Supported ingestion extensions: PNG, JPEG, TIFF, WebP; WAV, MP3, M4A, FLAC,
OGG, AAC; MP4, MOV, MKV, WebM. Actual codec support depends on the local decoders.
Metadata values come from the file, not AI inference; absent fields are not
guessed. EXIF pointers are expanded, while binary payloads are represented by
their byte lengths. For multi-image files, only the first image is analyzed and
the remaining coverage is flagged. Only the first audio track is transcribed;
other tracks remain visible in metadata.

### Video audio is part of the video

The audiovisual timeline is built from frame instants and speech segment
boundaries, including the first audio track's start offset relative to the
container. Each interval brings together the visual observations and speech that
overlap it. A sentence spanning intervals appears once, followed by continuation
references; it is never divided into invented word-level timings. Frame
descriptions are labeled as samples, not assertions about the whole interval.
The full transcript is retained in the timeline, so it is not duplicated in a
second section. Music, non-speech sounds and tone are not represented by speech
recognition and are explicitly marked as not implemented.

These are synchronization windows, **not detected scenes**. The pipeline does
not infer that an on-screen person is speaking, or that one event caused another.
When vision fails, audio is still processed; when audio fails, visual evidence
is retained. A missing audio track, disabled analysis, no detected speech and an
extraction error are distinct results. No detected speech does not mean silence.

### What is still missing from the target pipelines

The target includes topic summaries, voice/tone analysis, speaker separation,
music and sound-event descriptions, scene changes, continuous action recognition
and important-event summaries. These are **not implemented** yet. Coverage lists
them explicitly instead of presenting the output as a complete screenplay.
The document is `partial` (exit status 1) when analysis is incomplete or requires
review; this does not mean no output was produced. A file-opening failure can
produce an error document with available metadata and diagnostic blocks.

Local checks cover photo EXIF/orientation, standalone speech audio, video with
speech, silent video, overlapping segments, missing components and a video with
audio starting about two seconds after the images. Examples from the current
local working folder can be tried with:

```sh
anything-md ingest examples/thumbnail.png --output output/ingest-demo --force
anything-md ingest output/local-media-input/speech.wav --output output/ingest-demo --force
anything-md ingest output/local-media-input/speech.mp4 --output output/ingest-demo --force
```

These local media fixtures are not included in a fresh clone; use your own files
or run the synthetic integration tests with `python -m unittest discover -s tests -v`.
`--compact` also retains metadata and coverage but renders flat ordered blocks
instead of the full audiovisual timeline.

## What you get

One Markdown file per source, with a link to the original. PDF sections link to individual pages and identify whether the text was embedded or extracted with OCR. A directory conversion keeps the relative folder structure and includes the input extension in the output name, so `guide.pdf` and `guide.png` produce separate files.

The CLI processes the rest of the batch when an input fails and exits with status 1 if any file fails or needs attention. Existing output is protected by default. Pass `--force` to regenerate it.

## Compact context for AI

```sh
anything-md convert ./examples --output ./output/compact --compact
```

`--compact` reduces repeated metadata and exactly duplicated content without
summarizing or rewriting extracted text. It writes the source link once, assigns
short method IDs, and keeps an ordered block for every page/frame/speech segment.
Repeated text from the same method and content kind becomes `Same content as B1.`
when that reference is shorter. Original pages and time ranges remain visible.
Different numbers, whitespace, extraction methods or content kinds are not merged.
Warnings, errors and extraction limitations are retained. Images are linked rather
than embedded in compact output; this is text context, not visual equivalence.

Example excerpt (the source and method legend appear above these blocks):

```markdown
## B1 | t=0 | text/m1/ok

Restart completed at 14:20.

## B2 | t=2 | text/m1/ok

Same content as B1.
```

Actual extracted text is fenced to preserve literal Markdown characters. Send the
whole document, or resolve `B` references before splitting it into independent
chunks. Compact output is not a lossless representation of the original media:
it preserves the extracted text and its occurrences, subject to extraction limits.
It does not infer PDF headings, remove repeated headers within pages, summarize
speech, or select content based on a question. Default verbose output is unchanged.

### Measure token savings

Optional setup (downloads the tokenizer package and vocabulary, not your files):

```sh
python -m pip install -e ".[metrics]"
python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
```

Then count locally with the cached vocabulary:

```sh
anything-md convert ./examples --output ./output/compact --compact --token-encoding cl100k_base --force
```

The command prints per-file and aggregate token counts, comparing verbose and
selected output rendered from the **same extraction**, without repeating OCR or
model inference. It names the encoding explicitly. A new/uncached encoding can
require a vocabulary download; prepare the cache before working offline.

These are text-token counts for the chosen encoding, not a universal AI bill or
a comparison against uploading images/video directly. Other tokenizers, chat
wrappers and multimodal inputs have different costs. Savings depend on the input;
a document containing mostly unique text has little removable overhead. Adding
generated visual descriptions can increase tokens and introduce incorrect facts,
so vision remains opt-in. No summary is silently substituted for source content.

Measured locally with `cl100k_base` (verbose and compact from identical extraction):

| Input | Verbose tokens | Compact tokens | Reduction |
| --- | ---: | ---: | ---: |
| Local collection of 15 PDF/image/video examples | 36,814 | 32,542 | 11.6% |
| Synthetic speech video with repeated on-screen text | 491 | 241 | 50.9% |

Resolving duplicate references reproduced the exact extracted text and occurrence
order for all 16 outputs. These are smoke-test results, not a general compression
benchmark; the personal local collection is not included in the public repository.

## Scope of v0.1

### Shared Markdown contract: `anything-md/1`

All current `convert` adapters use the same pipeline:
`source file -> Document with ordered Blocks -> Markdown`.
`model.py` defines this contract independently of extraction and rendering.
The existing `convert` and `export-pdf` commands remain available; CSV columns
and batch report fields are unchanged.

Each Markdown document records its schema version, original-file link, MIME
type, extraction status, and known extraction limits. Each block records its
kind, status, method and source link, plus its original page or timestamp when
available. Pages start at 1; timestamps are seconds from the start of the media.
An optional end timestamp represents an interval. Video OCR produces instants,
not invented intervals. Block order is extraction order.

| Status | Meaning |
| --- | --- |
| `ok` | All blocks contain text without reported errors or warnings |
| `no_text` | No blocks contain text, and none failed |
| `partial` | A mixture of text and empty blocks, any warning, or some failed blocks |
| `error` | All blocks failed extraction |

`ok` describes the configured extraction, not complete understanding of the
source. Known limitations are always listed separately. File-opening failures
still use the CLI error path and do not generate a Markdown document.

Default adapters produce `text` blocks. Optional local inference produces
`transcript` and `description` blocks, keeping speech recognition and generated
descriptions distinct from source text. Tables, exported video frame assets,
DOCX and spreadsheets require future adapters/schema work. Standalone audio is
supported by `ingest`.

The renderer uses CommonMark-compatible headings, lists, links and fenced text.
Extracted content stays literal inside fences, so source text cannot accidentally
become Markdown markup. It does not infer headings or reconstruct tables.
For example, a text-only PDF conversion includes:

````markdown
# service-note.pdf

[Original file](../examples/service-note.pdf)

- Schema: anything-md/1
- Media type: application/pdf
- Status: ok

## Page 1

- Kind: text
- Status: ok
- Method: PDF text
- Source: [Original](../examples/service-note.pdf#page=1)
- Page: 1

```
Extracted text appears here.
```
````

Try the shared format without external tools:

```sh
anything-md convert examples/service-note.pdf --output output/standard-demo --force
python -m unittest discover -s tests -v
```

Image and video conversion retain their existing Tesseract/FFmpeg requirements.

PDF, PNG, JPEG, TIFF, WebP and MP4. MP4 requires FFmpeg on PATH. The converter applies OCR to a frame every two seconds starting at zero and links each section to its timestamp. Audio tracks are not transcribed. OCR runs on PDF pages without non-whitespace embedded text. A page that already has embedded text may also contain images whose text is omitted. Reading order and table layout are best-effort. Keep the source files available for the relative links to work.

Standalone audio inputs are supported by `ingest`; animated GIFs remain future work.

## Optional local image understanding and video speech

The default command still performs OCR only. Enable these components explicitly:

- `--vision-model NAME`: describe images and sampled MP4 frames using a locally
  installed Ollama vision model. Each description is labeled as generated and
  retains the source timestamp. PNG/JPEG/WebP Markdown also embeds the original
  image through a relative link.
- `--audio-model NAME_OR_PATH`: transcribe MP4 speech using a cached
  faster-whisper model, with start/end timestamps. No audio track and no detected
  speech are reported separately from extraction failures.

Initial setup downloads software/model weights; conversion uses local inference.
Install and start [Ollama](https://ollama.com), then download a supported vision
model. For example, `ollama pull llava:7b`. Model compatibility depends on your
Ollama version. Models must be installed before conversion; the converter never
downloads them automatically.

```sh
python -m pip install -e ".[audio]"
python -c "from faster_whisper.utils import download_model; download_model('base')"
ollama pull llava:7b
anything-md convert examples/thumbnail.png --output output/local-vision --vision-model llava:7b
anything-md convert examples/service-note.mp4 --output output/local-video --vision-model llava:7b --audio-model base
```

The shipped `service-note.mp4` in the local example collection has no audio track;
use an MP4 containing speech to exercise transcription. This file may be absent
in a fresh clone, where only the synthetic PDFs are tracked.

Ollama requests use only `127.0.0.1:11434`, bypass proxies, reject redirects and
reject cloud/remote model metadata before sending image data. Speech models load
with `local_files_only=True`. Speech runs on CPU with int8 quantization to avoid
requiring a separate CUDA setup; Ollama manages the vision model's GPU use.
PyAV is constrained below version 17 for the tested faster-whisper decoding API.

Visual descriptions are interpretations, not ground truth. The current video
pipeline describes one frame every two seconds, keeps repeated frames, and can
be slow on long videos. It does not describe background sounds or infer events
between sampled frames. Per-component failures remain visible in Markdown while
successful OCR/transcription is retained; attention cases exit with status 1.
The PDF/CSV pipeline is unchanged by these options.

In the local smoke test, `base` recognized the warehouse sentence but made a
word error elsewhere. LLaVA also inferred unsupported details and misread an
on-screen time. Descriptions are therefore prompted to cover visual layout only,
leaving literal text/numbers to the separate OCR block. This prompt reduces scope;
it did not eliminate hallucinations in the test. Generated descriptions always
carry a review warning (`partial` status / exit 1). Treat vision as experimental,
not as verified extracted facts. Always compare with the linked source.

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

