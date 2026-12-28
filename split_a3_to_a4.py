"""Split A3-landscape exam spreads into A4-portrait pages, one per panel.

Auto-detects how many panels (2, 3, 4 ...) the landscape sheet contains by
looking for full-height blank gutters, then cuts there instead of blindly
halving the page (which would slice through the middle panel of a 3-up sheet).

Typical use (rotated scans, same as 六上期末复习题.pdf):
    python split_a3_to_a4.py input.pdf --sheets 1 -o out.pdf
    python split_a3_to_a4.py input.pdf --all    -o out_全本.pdf

Options:
  --sheets 1,3-5 / --all   which source sheets to convert (default: 1)
  --panels auto|2|3|4|5    panels per sheet (default: auto detect)
  --rotate auto|ccw|cw|none
                       auto (default) = detect orientation first: landscape
                       scans are left alone, portrait scans are rotated CCW 90°
  --source auto|jpeg|render  auto = embedded JPEG when available, else 300dpi render
  --margin 5               print margin in mm on every side (default: 5)
  -o PATH                  output PDF (default: <input>_A4拆分.pdf)
"""
import argparse
import io
import os
import sys

import fitz  # PyMuPDF
import numpy as np
from PIL import Image

MM = 72.0 / 25.4
A4_W, A4_H = 210 * MM, 297 * MM          # 595.276 x 841.890 pt


def parse_args():
    p = argparse.ArgumentParser(description=__doc__,
                               formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", help="source PDF")
    p.add_argument("-o", "--output", help="output PDF path")
    p.add_argument("--sheets", default="1",
                   help="sheet numbers to convert, e.g. 1,3-5 (default: 1)")
    p.add_argument("--all", action="store_true", help="convert every sheet")
    p.add_argument("--rotate", choices=["auto", "ccw", "cw", "none"], default="auto",
                   help="auto detects landscape/portrait first (default: auto)")
    p.add_argument("--source", choices=["auto", "jpeg", "render"], default="auto")
    p.add_argument("--panels", default="auto",
                   help="panels per sheet: auto, 2, 3, 4 or 5 (default: auto detect)")
    p.add_argument("--margin", type=float, default=5.0, help="margin in mm (default: 5)")
    p.add_argument("--quality", type=int, default=93, help="JPEG quality (default: 93)")
    return p.parse_args()


def extract_jpegs(path):
    """Pull /DCTDecode JPEG streams straight out of the PDF (no recompression)."""
    data = open(path, "rb").read()
    out, pos = [], 0
    while True:
        s = data.find(b"/Subtype/Image", pos)
        if s < 0:
            break
        j = data.find(b"stream", s) + 6
        while data[j:j + 1] in (b"\r", b"\n"):
            j += 1
        if data[j:j + 2] != b"\xff\xd8":
            pos = j
            continue
        e = data.find(b"\xff\xd9", j) + 2
        out.append(data[j:e])
        pos = e
    return out


def iter_sheets(path, source, idxs, log=print):
    """Yield (page_index, image) lazily for the selected sheets only.

    Loading every page at once would need GBs of RAM for a 40-page 300dpi scan.
    """
    d = fitz.open(path)
    npages = len(d)
    d.close()
    if source in ("auto", "jpeg"):
        raw = extract_jpegs(path)
        if raw and (source == "jpeg" or len(raw) == npages):
            log(f"source: {npages} PDF pages, {len(raw)} embedded JPEGs (lossless extract)")
            for i in idxs:
                yield i, Image.open(io.BytesIO(raw[i])).convert("RGB")
            return
        if source == "jpeg":
            sys.exit("ERROR: no embedded JPEG streams found; try --source render")
    log(f"source: {npages} PDF pages, rendering {len(idxs)} selected page(s) at 300 dpi")
    d = fitz.open(path)
    try:
        for i in idxs:
            pix = d[i].get_pixmap(matrix=fitz.Matrix(300 / 72, 300 / 72), alpha=False)
            yield i, Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    finally:
        d.close()


def rotate(im, mode, log=print):
    """Restore a readable landscape spread before cutting (or detect it)."""
    if mode == "auto":
        if im.width > im.height:
            log(f"  orientation: landscape {im.width}x{im.height} -> no rotation")
            return im
        log(f"  orientation: portrait scan {im.width}x{im.height} -> rotate CCW 90°")
        return im.transpose(Image.Transpose.ROTATE_90)
    if mode == "ccw":
        return im.transpose(Image.Transpose.ROTATE_90)
    if mode == "cw":
        return im.transpose(Image.Transpose.ROTATE_270)
    return im


def find_cut(im, log=print):
    """Exact vertical center line; nudge into the nearest blank gutter if needed."""
    mid = im.width // 2
    ink = (np.asarray(im.convert("L"), dtype=np.uint8) < 150).mean(axis=0)
    local = lambda x: ink[max(0, x - 5):x + 6].max()
    if local(mid) <= 0.02:
        return mid
    cands = [x for x in range(mid - 80, mid + 81)
             if ink[max(0, x - 3):x + 4].max() < 0.012]
    if not cands:
        return mid
    x = min(cands, key=lambda c: abs(c - mid))
    log(f"  gutter nudge: {mid} -> {x} ({x - mid:+d}px, "
          f"{abs(x-mid)/im.width*100:.2f}% of width)")
    return x


def _column_ink(im):
    """Smoothed fraction of dark pixels in each column."""
    g = np.asarray(im.convert("L"), dtype=np.uint8)
    ink = (g < 170).mean(axis=0).astype(float)
    k = max(3, int(im.width / 400) | 1)
    return np.convolve(ink, np.ones(k) / k, mode="same")


def _blank_runs(mask):
    runs, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def detect_panels(im, panels="auto", log=print):
    """Return cut x-positions [0, ..., width]; len(cuts)-1 = number of panels."""
    w = im.width
    sm = _column_ink(im)
    body = sm[sm > 0]
    if body.size:
        # low quantile, but never so high that ordinary text columns look blank
        blank_thr = max(0.0015, min(float(np.percentile(body, 12)),
                                   0.25 * float(np.median(body))))
    else:
        blank_thr = 0.002
    content_thr = max(0.002, blank_thr * 1.5)
    content = np.where(sm > content_thr)[0]
    left, right = (int(content[0]), int(content[-1])) if content.size else (0, w - 1)
    span = max(1, right - left)
    min_gap = max(3, int(w * 0.004))
    gutters = [(a + b) / 2 for a, b in _blank_runs(sm <= blank_thr)
               if a > left and b < right and b - a >= min_gap]

    if panels != "auto":
        n = int(panels)
        if n < 1 or n > 5:
            sys.exit("ERROR: --panels must be between 1 and 5 (or auto)")
        cuts = None
    else:
        # Score N=3..5: every ideal cut must land on a real blank gutter,
        # panel widths must be reasonably even, cuts close to the ideal grid.
        # N=2 is handled by the proven center-line logic below.
        best = None
        for n in range(3, 6):
            ideal = [left + k * span / n for k in range(1, n)]
            tol = 0.28 * span / n
            cuts, ok = [], True
            for x in ideal:
                near = [g for g in gutters if abs(g - x) <= tol]
                if not near:
                    ok = False
                    break
                cuts.append(min(near, key=lambda g: abs(g - x)))
            if not ok:
                continue
            bounds = [left] + cuts + [right]
            widths = np.diff(bounds)
            cv = float(widths.std() / widths.mean()) if widths.mean() else 1.0
            if cv > 0.30:
                continue
            drift = float(np.mean([abs(c - i) for c, i in zip(cuts, ideal)])) / w
            score = float(np.mean([sm[int(c)] for c in cuts])) + 0.02 * cv + 0.05 * drift
            if best is None or score < best[0]:
                best = (score, n, cuts)
        if best is None:
            n, cuts = 2, None       # no reliable gutter grid -> legacy 2-panel fallback
        else:
            n, cuts = best[1], best[2]
        if cuts:
            log(f"  detected {n} 版（按版心沟槽切分，沟槽 x={[round(c) for c in cuts]} / {w}px）")
        else:
            log(f"  detected {n} 版（竖直中线切分，含中缝微调）")

    if n == 1:
        return [0, w]
    if cuts is None:                # explicit N or fallback: even grid + nudge
        cuts = [round(k * w / n) for k in range(1, n)]
        cuts = [find_cut(im, log) if n == 2 and k == 1 else c
                for k, c in enumerate(cuts, 1)]
    first, last = 0, w
    if panels == "auto" and n >= 3:
        pad = max(2, int(w * 0.005))   # trim only dead-white margins, keep all content
        first, last = max(0, left - pad), min(w, right + pad + 1)
    return [first] + [int(round(c)) for c in cuts] + [last]


def add_half(doc, img, label, margin, quality, log=print):
    """Place one half-sheet on a new A4 portrait page, uniform scale, centered."""
    m = margin * MM
    page = doc.new_page(width=A4_W, height=A4_H)
    box_w, box_h = A4_W - 2 * m, A4_H - 2 * m
    iw, ih = img.size
    scale = min(box_w / iw, box_h / ih)       # uniform -> no distortion
    w, h = iw * scale, ih * scale
    x0 = m + (box_w - w) / 2.0
    y0 = m + (box_h - h) / 2.0
    rect = fitz.Rect(x0, y0, x0 + w, y0 + h)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, subsampling=0, optimize=True)
    page.insert_image(rect, stream=buf.getvalue(), keep_proportion=True)
    log(f"  {label}: {iw}x{ih} -> A4 rect, margins "
          f"L{x0/MM:.2f} T{y0/MM:.2f} R{(A4_W-x0-w)/MM:.2f} "
          f"B{(A4_H-y0-h)/MM:.2f} mm")


def select(spec, total, do_all):
    if do_all:
        return list(range(total))
    out = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a) - 1, int(b)))
        elif part:
            out.append(int(part) - 1)
    bad = [i for i in out if i < 0 or i >= total]
    if bad:
        sys.exit(f"ERROR: sheet(s) out of range (document has {total} sheets)")
    return out


def default_output(path):
    return os.path.splitext(path)[0] + "_A4拆分.pdf"


def process(path, output=None, sheets_spec="1", do_all=False,
            rotation="auto", source="auto", margin=5.0, quality=93,
            panels="auto", log=print):
    """Convert selected sheets into A4 pages. Returns (output_path, page_count)."""
    d = fitz.open(path)
    npages = len(d)
    d.close()
    idxs = select(sheets_spec, npages, do_all)
    out = output or default_output(path)

    doc = fitz.open()
    total = 0
    for n, (i, src_im) in enumerate(iter_sheets(path, source, idxs, log), 1):
        im = rotate(src_im, rotation, log)
        w, h = im.size
        if w < h:
            log(f"  warning: sheet {i+1} is still portrait ({w}x{h}); "
                f"check --rotate")
        cuts = detect_panels(im, panels, log)
        count = len(cuts) - 1
        for k in range(count):
            x0, x1 = cuts[k], cuts[k + 1]
            if count == 2 and k == 0:
                x1 += w % 2              # legacy 2-panel: share center column
            elif k < count - 1:
                x1 = min(w, x1 + 1)      # 1px overlap at gutters
            total += 1
            add_half(doc, im.crop((x0, 0, x1, h)),
                     f"sheet {i+1} panel {k+1}/{count} -> page {total}",
                     margin, quality, log)
    doc.save(out, garbage=4, deflate=True)
    doc.close()
    log(f"saved {out}  ({len(idxs)} sheets -> {total} A4 pages, "
        f"{os.path.getsize(out)} bytes)")
    return out, total


def main():
    a = parse_args()
    process(a.input, a.output, a.sheets, a.all, a.rotate,
            a.source, a.margin, a.quality, a.panels)


if __name__ == "__main__":
    main()
