# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools", "numpy", "opencv-python-headless", "pypdfium2", "reportlab", "zxing-cpp"]
# ///
"""Build poster/poster.pdf (18 x 24 in): one QR code, damaged one byte at a time until it stops reading.

poster/steps.js makes the codes with this repo's encoder. The finished PDF is then rendered, and every
printed code is cut out and read with ZXing and OpenCV. The build fails if either cannot read a code the
poster says reads, or if any reader or setting gets anything out of the last one.

Usage (needs Node 18+):
  uv run poster/build.py                   # build, then check every code
  uv run poster/build.py --preview out.png # also save a picture of the poster
"""
import argparse
import io
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
import zxingcpp
from fontTools.ttLib import TTFont as FontFile
from reportlab.lib.colors import CMYKColor
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

HERE = Path(__file__).resolve().parent
OUT = HERE / "poster.pdf"

W, H = 18 * inch, 24 * inch
BLACK = CMYKColor(0, 0, 0, 1)
MUTED = CMYKColor(0, 0, 0, 0.65)
RED = CMYKColor(0, 1, 0.9, 0.3)    # a cell that should be white; dark enough to read as black
PINK = CMYKColor(0, 0.24, 0.16, 0)  # a cell that should be black; light enough to read as white

COLS = 4
CELL = 8.0           # points per QR cell, 2.8 mm
LEFT = 74.0          # left edge of the first code; the last column ends the same distance from the right
TOP = 1398.0         # top edge of the first row of codes
ROW = 326.0          # from one row to the next
QUIET = 4            # empty cells every reader needs around a code


def register_fonts():
    for name, file in (
        ("Serif", "newsreader-latin-400-normal"), ("Serif-Medium", "newsreader-latin-500-normal"),
        ("Mono", "ibm-plex-mono-latin-400-normal"), ("Mono-Medium", "ibm-plex-mono-latin-500-normal"),
    ):
        # reportlab reads TrueType, not WOFF; unwrap in memory so the committed font stays as published.
        font = FontFile(HERE / "fonts" / f"{file}.woff", recalcTimestamp=False)
        font.flavor = None
        buf = io.BytesIO()
        font.save(buf)
        buf.seek(0)
        pdfmetrics.registerFont(TTFont(name, buf))


def text(c, s, x, y, size, font="Serif", color=BLACK):
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawString(x, y, s)


def paragraph(c, s, x, y, width, size, leading, **kw):
    line = ""
    for word in s.split():
        trial = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(trial, kw.get("font", "Serif"), size) > width:
            text(c, line, x, y, size, **kw)
            y, line = y - leading, word
        else:
            line = trial
    text(c, line, x, y, size, **kw)
    return y - leading


def slot(i, code):
    """Top left corner of slot i. Slot 0 holds the explanation, so code n sits in slot n + 1."""
    step = (W - 2 * LEFT - code) / (COLS - 1)
    return LEFT + (i % COLS) * step, TOP - (i // COLS) * ROW


def draw_code(c, step, clean, x, top):
    """Merge neighboring cells of one color into a single path, so no hairline shows between them."""
    n = len(clean)
    for color, wanted in ((BLACK, (True, True)), (RED, (True, False)), (PINK, (False, True))):
        path = c.beginPath()
        for r in range(n):
            col = 0
            while col < n:
                run = col
                while run < n and (step["dark"][r][run], clean[r][run]) == wanted:
                    run += 1
                if run > col:
                    path.rect(x + col * CELL, top - (r + 1) * CELL, (run - col) * CELL, CELL)
                col = max(run, col + 1)
        c.setFillColor(color)
        c.drawPath(path, stroke=0, fill=1)


def build(p):
    register_fonts()
    # invariant: no build date or random ID, so the same code always gives the same bytes.
    c = Canvas(str(OUT), pagesize=(W, H), invariant=1, pageCompression=1, initialFontName="Serif")
    c.setTitle(f"This QR code dies at byte {p['limit'] + 1}")
    c.setAuthor("Quentin.Code")
    c.setSubject("Reed-Solomon error correction, one broken byte at a time")

    text(c, "This QR code dies", LEFT - 4, H - 166, 124, "Serif-Medium")
    text(c, f"at byte {p['limit'] + 1}.", LEFT - 4, H - 280, 124, "Serif-Medium")

    code = p["size"] * CELL
    x, top = slot(0, code)
    y = paragraph(
        c, f"A QR code stores spare bytes worked out from its message. This one has {p['dataBytes']} bytes of "
        f"message and {p['parityBytes']} spares. Each code has one more broken byte than the last. A reader uses up two "
        f"spares to find and fix each one, so it can save {p['limit']}.",
        x, top - 15, code + 6, 19, 24.5)
    y -= 6
    for color, label in ((RED, "should be white"), (PINK, "should be black")):
        y -= 2
        c.setFillColor(color)
        c.rect(x, y - 1, 13, 13, stroke=0, fill=1)
        text(c, label, x + 22, y, 15, "Mono")
        y -= 21

    boxes = []
    for i, step in enumerate(p["steps"]):
        x, top = slot(i + 1, code)
        draw_code(c, step, p["clean"], x, top)
        color = BLACK if step["reads"] else RED
        base = top - code - (QUIET + 1.7) * CELL
        text(c, f"{step['broken']} broken", x, base, 17, "Mono-Medium", color)
        verdict = "reads" if step["reads"] else "fails"
        c.drawRightString(x + code, base, verdict)
        boxes.append((x, top, code))

    text(c, "Point your phone at any of them.", LEFT, 62, 19)
    c.setFont("Mono", 13)
    c.setFillColor(MUTED)
    c.drawRightString(W - LEFT, 62, p["text"].removeprefix("https://").rstrip("/"))
    c.showPage()
    c.save()
    return boxes


def zxing(img, **kw):
    return [r.text for r in zxingcpp.read_barcodes(img, **kw)]


def opencv(img):
    ok, texts, *_ = cv2.QRCodeDetector().detectAndDecodeMulti(img)
    return [t for t in texts if t] if ok else []


def conditions(gray):
    """The same printed code as several cameras might see it."""
    h, w = gray.shape
    yield "straight on", gray
    yield "blurred", cv2.GaussianBlur(gray, (0, 0), w / 37 * 0.3)
    yield "dim, low contrast", (gray * 0.45 + 40).astype(np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[0.08 * w, 0.05 * h], [0.95 * w, 0], [w, h], [0, 0.93 * h]])
    yield "at an angle", cv2.warpPerspective(gray, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=255)


def check(p, boxes, preview):
    pdf = pdfium.PdfDocument(OUT)
    if len(pdf) != 1 or pdf[0].get_size() != (W, H):
        raise SystemExit("the poster is not a single 18 x 24 in page")
    if b"/Helvetica" in OUT.read_bytes():
        raise SystemExit("a font is not embedded")
    dpi = 150
    page = pdf[0].render(scale=dpi / 72).to_numpy()[:, :, :3]  # BGR
    if preview:
        cv2.imwrite(preview, page)
    gray = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
    k = dpi / 72
    reads = 0
    for step, (x, top, code) in zip(p["steps"], boxes):
        q = QUIET * CELL
        img = gray[int((H - top - q) * k):int((H - top + code + q) * k), int((x - q) * k):int((x + code + q) * k)]
        for name, view in conditions(img):
            view = np.ascontiguousarray(view)
            got = {"ZXing": zxing(view), "OpenCV": opencv(view)}
            where = f"{step['broken']} broken, {name}"
            if step["reads"]:
                for reader, texts in got.items():
                    if texts != [p["text"]]:
                        raise SystemExit(f"{where}: {reader} read {texts}")
                    reads += 1
            elif any(got.values()):
                raise SystemExit(f"{where}: should not read, but got {got}")
    print(f"{OUT.name}: {OUT.stat().st_size // 1024} KB. {sum(s['reads'] for s in p['steps'])} codes read by ZXing and "
          f"OpenCV in 4 conditions ({reads} reads); the one with {p['limit'] + 1} broken bytes never read.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preview", metavar="PNG", help="also save a picture of the poster")
    args = ap.parse_args()
    p = json.loads(subprocess.run(["node", HERE / "steps.js"], capture_output=True, text=True, check=True).stdout)
    check(p, build(p), args.preview)


if __name__ == "__main__":
    main()
