#!/usr/bin/env python3
"""
Cryptographically sign a PDF using a {{INSTITUTION}} Digital ID (.p12/.pfx) and embed
a 100% transparent handwritten signature image via pyHanko.

Cross-platform (macOS / Windows / Linux).
Dependencies: pymupdf, pillow, pyHanko[image-support]
"""

from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path
import platform
import subprocess
import sys

try:
    import pymupdf as fitz
except ImportError:
    import fitz

from PIL import Image
from pyhanko.pdf_utils.images import PdfImage
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from pyhanko.stamp import StaticStampStyle


def get_p12_password(args: argparse.Namespace) -> str:
    """Retrieve .p12 password from env var, macOS Keychain (optional), or getpass prompt."""
    env_name = args.password_env
    if env_name and os.environ.get(env_name):
        return os.environ[env_name]

    if args.keychain and platform.system() == "Darwin":
        try:
            res = subprocess.run(
                ["security", "find-generic-password", "-s", args.keychain, "-w"],
                capture_output=True,
                text=True,
                check=True,
            )
            pw = res.stdout.strip()
            if pw:
                return pw
        except subprocess.CalledProcessError:
            pass

    return getpass.getpass("Enter {{INSTITUTION}} Digital ID (.p12) password: ")


def inspect_pdf(pdf_path: Path, anchor: str | None) -> None:
    """Print page dimensions and optional anchor text bounding boxes."""
    doc = fitz.open(str(pdf_path))
    print(f"PDF: {pdf_path} ({len(doc)} pages)")
    for idx, page in enumerate(doc):
        r = page.rect
        print(f"  Page {idx + 1}: {r.width:.1f} x {r.height:.1f} pt")
        if anchor:
            hits = page.search_for(anchor)
            for h in hits:
                # Convert PyMuPDF top-left y to PDF bottom-left y
                y1_pdf = r.height - h.y1
                y2_pdf = r.height - h.y0
                print(
                    f"    Anchor '{anchor}' -> top-left=({h.x0:.1f},{h.y0:.1f},{h.x1:.1f},{h.y1:.1f}) "
                    f"| PDF bottom-left=({h.x0:.1f},{y1_pdf:.1f},{h.x1:.1f},{y2_pdf:.1f})"
                )
    doc.close()


def find_anchor_rect(
    pdf_path: Path,
    anchor: str,
    page_num: int | None,
    width_pt: float,
    height_pt: float,
    offset_x: float,
    offset_y: float,
) -> tuple[int, tuple[float, float, float, float]]:
    """Find anchor text and compute PDF bottom-left signature box (x1, y1, x2, y2)."""
    doc = fitz.open(str(pdf_path))
    try:
        pages = [page_num - 1] if page_num else range(len(doc))
        for p_idx in pages:
            page = doc[p_idx]
            hits = page.search_for(anchor)
            if hits:
                h = hits[-1]
                page_h = page.rect.height
                # Default: place signature right next to/slightly above anchor baseline
                x1 = h.x1 + offset_x
                y1 = (page_h - h.y1) + offset_y
                x2 = x1 + width_pt
                y2 = y1 + height_pt
                return p_idx, (round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2))
    finally:
        doc.close()

    raise ValueError(f"Anchor text '{anchor}' not found in PDF. Use --inspect or --rect.")


def verify_signed_render(out_pdf: Path, page_idx: int) -> None:
    """Render the signed PDF page with PyMuPDF to confirm it opens and draws cleanly."""
    doc = fitz.open(str(out_pdf))
    pix = doc[page_idx].get_pixmap(dpi=150)
    if pix.width < 100 or pix.height < 100:
        raise RuntimeError("Signed PDF page rendered unexpectedly small.")
    doc.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sign PDF with {{INSTITUTION}} Digital ID (.p12) + transparent signature.")
    parser.add_argument("--pdf", required=True, help="Input PDF path")
    parser.add_argument("--inspect", action="store_true", help="Inspect pages/anchor positions and exit")
    parser.add_argument("--p12", help="Path to {{INSTITUTION}} Digital ID .p12 / .pfx file")
    parser.add_argument("--sig", help="Path to transparent signature .png file")
    parser.add_argument("--out", help="Output signed PDF path (default: <input>_signed.pdf)")
    parser.add_argument("--page", type=int, default=None, help="1-based page number (default: last/anchor page)")
    parser.add_argument("--anchor", default=None, help="Anchor text to place signature near (e.g. 'ลงชื่อ')")
    parser.add_argument("--rect", default=None, help="Explicit PDF box 'x1,y1,x2,y2' from bottom-left")
    parser.add_argument("--width", type=float, default=120.0, help="Signature box width in pt (default: 120)")
    parser.add_argument("--height", type=float, default=45.0, help="Signature box height in pt (default: 45)")
    parser.add_argument("--offset-x", type=float, default=10.0, help="X offset from anchor right edge in pt")
    parser.add_argument("--offset-y", type=float, default=-10.0, help="Y offset from anchor baseline in pt")
    parser.add_argument("--field-name", default="{{INSTITUTION}}Signature1", help="PDF signature field name")
    parser.add_argument("--reason", default="Digitally signed with {{INSTITUTION}} Digital ID", help="Signature reason")
    parser.add_argument("--password-env", default="{{INSTITUTION}}_P12_PASSWORD", help="Env var holding .p12 password")
    parser.add_argument("--keychain", default="", help="macOS Keychain service name (e.g. kku-digital-id)")
    args = parser.parse_args()

    pdf_path = Path(args.pdf).expanduser().resolve()
    if not pdf_path.is_file():
        print(f"Error: PDF not found: {pdf_path}", file=sys.stderr)
        return 1

    if args.inspect:
        inspect_pdf(pdf_path, args.anchor)
        return 0

    if not args.p12 or not args.sig:
        print("Error: --p12 and --sig are required when signing.", file=sys.stderr)
        return 1

    p12_path = Path(args.p12).expanduser().resolve()
    sig_path = Path(args.sig).expanduser().resolve()
    if not p12_path.is_file():
        print(f"Error: .p12 file not found: {p12_path}", file=sys.stderr)
        return 1
    if not sig_path.is_file():
        print(f"Error: signature PNG not found: {sig_path}", file=sys.stderr)
        return 1

    out_path = Path(args.out).expanduser().resolve() if args.out else pdf_path.with_name(f"{pdf_path.stem}_signed.pdf")

    # Determine target page and rectangle
    if args.rect:
        coords = tuple(float(v.strip()) for v in args.rect.split(","))
        if len(coords) != 4:
            print("Error: --rect must be 'x1,y1,x2,y2'", file=sys.stderr)
            return 1
        doc = fitz.open(str(pdf_path))
        total_pages = len(doc)
        doc.close()
        page_idx = (args.page - 1) if args.page else (total_pages - 1)
        box = coords
    elif args.anchor:
        page_idx, box = find_anchor_rect(
            pdf_path,
            args.anchor,
            args.page,
            args.width,
            args.height,
            args.offset_x,
            args.offset_y,
        )
    else:
        print("Error: specify either --anchor or --rect.", file=sys.stderr)
        return 1

    password = get_p12_password(args)
    signer = signers.SimpleSigner.load_pkcs12(
        pfx_file=str(p12_path),
        passphrase=password.encode("utf-8"),
    )

    sig_img = Image.open(sig_path).convert("RGBA")
    stamp_style = StaticStampStyle(
        background=PdfImage(sig_img),
        background_opacity=1.0,
        border_width=0,
    )

    meta = signers.PdfSignatureMetadata(
        field_name=args.field_name,
        reason=args.reason,
    )
    pdf_signer = signers.PdfSigner(
        signature_meta=meta,
        signer=signer,
        stamp_style=stamp_style,
        new_field_spec=fields.SigFieldSpec(
            sig_field_name=args.field_name,
            on_page=page_idx,
            box=box,
        ),
    )

    with open(pdf_path, "rb") as inf:
        w = IncrementalPdfFileWriter(inf)
        with open(out_path, "wb") as outf:
            pdf_signer.sign_pdf(w, output=outf)

    verify_signed_render(out_path, page_idx)
    print(f"Signed PDF saved: {out_path} (page {page_idx + 1}, box={box})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
