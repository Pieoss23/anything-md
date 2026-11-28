"""Create tiny deterministic PDFs without additional dependencies."""

from pathlib import Path
import sys


def make_pdf(path, pages):
    objects = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for text in pages:
        page_id = len(objects) + 1
        kids.append(f"{page_id} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] "
            f"/Resources << /Font << /F1 3 0 R >> /XObject << /Im {page_id + 2} 0 R >> >> "
            f"/Contents {page_id + 1} 0 R >>".encode()
        )
        content = (f"BT /F1 12 Tf 40 350 Td ({text}) Tj ET".encode("latin-1")
                   if text is not None else b"q 100 0 0 100 40 250 cm /Im Do Q")
        objects.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")
        objects.append(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
                       b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\nstream\n"
                       b"\xff\x00\x00\nendstream")
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def create_demo(root):
    make_pdf(root / "simple.pdf", ['Caffè, "demo"'])
    make_pdf(root / "nested" / "multiple.PDF", ["First page", "Second page"])
    make_pdf(root / "mixed.pdf", ["Page one", None, "Page three"])
    make_pdf(root / "images.pdf", [None])
    (root / "broken.pdf").write_bytes(b"This is not a PDF")


if __name__ == "__main__":
    create_demo(Path(sys.argv[1] if len(sys.argv) > 1 else "output/demo-input"))
