#!/usr/bin/env python3
"""Helper CLI for emg-guide: verify SSD2 textbook PDFs, search exact PDF pages,
render previews, and crop 240-300 DPI textbook plates cleanly."""
import argparse
import os
import sys
import fitz
from PIL import Image, ImageStat

DEFAULT_SHAPIRO = (
    "<EXTERNAL_SSD>/Study/Textbook/EMG/"
    "David Preston, Barbara Shapiro - Electromyography and Neuromuscular Disorders_"
    " Clinical-Electrophysiologic-Ultrasound Correlations (2020, Elsevier) - libgen.li.pdf"
)


def require_pdf(path: str) -> str:
    if not os.path.exists(path):
        print(f"ERROR: Textbook PDF not found: {path}", file=sys.stderr)
        if path.startswith("<EXTERNAL_SSD>"):
            print("STOP: <EXTERNAL_SSD> appears unmounted or moved. Notify user before falling back to vault.", file=sys.stderr)
        sys.exit(2)
    return path


def cmd_check(_args):
    roots = [
        "<EXTERNAL_SSD>/Study/Textbook/EMG",
        "<EXTERNAL_SSD>/Study/Textbook/Dumitru ",
        "<EXTERNAL_SSD>/Study/Textbook_Korat/EMG",
    ]
    found = 0
    for r in roots:
        if os.path.isdir(r):
            print(f"[OK] {r}")
            for fn in sorted(os.listdir(r)):
                if fn.lower().endswith(".pdf") and not fn.startswith("._"):
                    sz = os.path.getsize(os.path.join(r, fn)) / (1024 * 1024)
                    print(f"     - {fn} ({sz:.1f} MB)")
                    found += 1
        else:
            print(f"[MISSING] {r}")
    if found == 0:
        sys.exit(2)


def cmd_search(args):
    doc = fitz.open(require_pdf(args.pdf))
    start = max(0, args.start - 1) if args.start else 0
    end = min(len(doc), args.end) if args.end else len(doc)
    print(f"PDF: {os.path.basename(args.pdf)} ({len(doc)} pages) | Scanning {start+1}..{end}")
    for i in range(start, end):
        txt = doc[i].get_text()
        matched = [t for t in args.terms if t.lower() in txt.lower()]
        if matched:
            print(f"  PDF p.{i+1:4d}: {matched}")


def cmd_preview(args):
    doc = fitz.open(require_pdf(args.pdf))
    os.makedirs(args.out_dir, exist_ok=True)
    for pno in args.pages:
        pix = doc[pno - 1].get_pixmap(dpi=args.dpi, alpha=False)
        out = os.path.join(args.out_dir, f"pdf_p{pno}.png")
        pix.save(out)
        print(f"Saved preview {out} ({pix.width}x{pix.height} px)")


def cmd_crop(args):
    doc = fitz.open(require_pdf(args.pdf))
    page = doc[args.page - 1]
    w, h = page.rect.width, page.rect.height
    x0, y0, x1, y1 = args.rect
    clip = fitz.Rect(w * x0, h * y0, w * x1, h * y1)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    pix = page.get_pixmap(dpi=args.dpi, clip=clip, alpha=False)
    pix.save(args.out)
    im = Image.open(args.out).convert("RGB")
    ext = ImageStat.Stat(im).extrema
    print(f"Cropped {args.out}: PDF p.{args.page} -> {im.size[0]}x{im.size[1]} px (ratio {im.size[0]/im.size[1]:.2f}), extrema={ext}")


def cmd_qa_pdf(args):
    doc = fitz.open(require_pdf(args.pdf))
    os.makedirs(args.out_dir, exist_ok=True)
    print(f"QA PDF: {args.pdf} ({len(doc)} pages)")
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=args.dpi, alpha=False)
        out = os.path.join(args.out_dir, f"page_{i+1}.png")
        pix.save(out)
        ext = ImageStat.Stat(Image.open(out).convert("RGB")).extrema
        print(f"  Page {i+1}: {page.rect.width:.0f}x{page.rect.height:.0f} pt -> {pix.width}x{pix.height} px, extrema={ext}")


def main():
    p = argparse.ArgumentParser(description="emg-guide PDF plate crop & QA helper")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="Verify SSD2 EMG textbook PDFs are mounted and readable")

    s = sub.add_parser("search", help="Find PDF page indices matching keywords")
    s.add_argument("--pdf", default=DEFAULT_SHAPIRO)
    s.add_argument("--terms", nargs="+", required=True)
    s.add_argument("--start", type=int)
    s.add_argument("--end", type=int)

    pv = sub.add_parser("preview", help="Render low-DPI previews of target PDF pages")
    pv.add_argument("--pdf", default=DEFAULT_SHAPIRO)
    pv.add_argument("--pages", nargs="+", type=int, required=True)
    pv.add_argument("--out-dir", required=True)
    pv.add_argument("--dpi", type=int, default=130)

    c = sub.add_parser("crop", help="Crop fractional region (x0 y0 x1 y1 in 0..1) at high DPI")
    c.add_argument("--pdf", default=DEFAULT_SHAPIRO)
    c.add_argument("--page", type=int, required=True)
    c.add_argument("--rect", nargs=4, type=float, required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--dpi", type=int, default=260)

    q = sub.add_parser("qa-pdf", help="Render every output PDF page to PNG for visual QA")
    q.add_argument("--pdf", required=True)
    q.add_argument("--out-dir", required=True)
    q.add_argument("--dpi", type=int, default=130)

    args = p.parse_args()
    {"check": cmd_check, "search": cmd_search, "preview": cmd_preview, "crop": cmd_crop, "qa-pdf": cmd_qa_pdf}[args.cmd](args)


if __name__ == "__main__":
    main()
