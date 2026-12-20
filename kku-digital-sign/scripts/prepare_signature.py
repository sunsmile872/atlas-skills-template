#!/usr/bin/env python3
"""
Convert a handwritten signature photo/scan (or transparent PNG from Signature Pad)
into a clean, cropped, 100% transparent PNG + PDF for {{INSTITUTION}} Digital ID & Adobe Acrobat.

Cross-platform (macOS / Windows / Linux).
Dependencies: pillow, pymupdf (fitz)
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

try:
    import pymupdf as fitz
except ImportError:
    import fitz
from PIL import Image, ImageOps


def remove_paper_background(img: Image.Image, threshold: int = 205, soft_band: int = 35) -> Image.Image:
    """Convert light paper background to 100% transparent while preserving dark/blue ink."""
    rgba = ImageOps.exif_transpose(img).convert("RGBA")
    pixels = rgba.getdata()

    # Check if image already has substantial transparency (e.g. from HTML signature pad)
    alpha_values = [p[3] for p in pixels]
    transparent_count = sum(1 for a in alpha_values if a < 250)
    if transparent_count > len(alpha_values) * 0.20:
        return rgba

    new_pixels = []
    low = max(0, threshold - soft_band)
    for r, g, b, _ in pixels:
        # Perceived luminance
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        # Saturation/chroma helps keep blue ink even if slightly lighter
        chroma = max(r, g, b) - min(r, g, b)
        effective_lum = lum - (chroma * 0.35)

        if effective_lum >= threshold:
            new_pixels.append((0, 0, 0, 0))
        elif effective_lum <= low:
            new_pixels.append((r, g, b, 255))
        else:
            alpha = int(255 * (threshold - effective_lum) / max(1, (threshold - low)))
            new_pixels.append((r, g, b, max(0, min(255, alpha))))

    out = Image.new("RGBA", rgba.size)
    out.putdata(new_pixels)
    return out


def crop_to_ink(img: Image.Image, padding: int = 16) -> Image.Image:
    """Crop RGBA image tightly to non-transparent ink bounding box plus padding."""
    alpha = img.getchannel("A")
    # Ignore near-zero alpha noise (< 12)
    mask = alpha.point(lambda v: 255 if v >= 12 else 0)
    bbox = mask.getbbox()
    if not bbox:
        raise ValueError("No signature strokes detected. Check image lighting or lower --threshold.")

    x1 = max(0, bbox[0] - padding)
    y1 = max(0, bbox[1] - padding)
    x2 = min(img.width, bbox[2] + padding)
    y2 = min(img.height, bbox[3] + padding)
    return img.crop((x1, y1, x2, y2))


def export_signature_pdf(png_path: Path, pdf_path: Path, target_width_pt: float = 180.0) -> None:
    """Create a clean, transparent single-page PDF sized to the signature for Adobe Acrobat."""
    with Image.open(png_path) as im:
        w_px, h_px = im.size
    aspect = h_px / max(1, w_px)
    w_pt = target_width_pt
    h_pt = round(target_width_pt * aspect, 2)

    doc = fitz.open()
    page = doc.new_page(width=w_pt, height=h_pt)
    page.insert_image(fitz.Rect(0, 0, w_pt, h_pt), filename=str(png_path), keep_proportion=True)
    doc.save(str(pdf_path), deflate=True, garbage=3)
    doc.close()


def verify_outputs(png_path: Path, pdf_path: Path) -> None:
    """Verify PNG alpha transparency and PDF renderability."""
    with Image.open(png_path) as im:
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        extrema = alpha.getextrema()
        if extrema[0] != 0:
            raise RuntimeError(f"Expected transparent background (min alpha 0), got {extrema}")
        if extrema[1] < 100:
            raise RuntimeError(f"Signature strokes too faint (max alpha {extrema[1]})")

    doc = fitz.open(str(pdf_path))
    pix = doc[0].get_pixmap(dpi=150, alpha=True)
    if pix.width < 10 or pix.height < 10:
        raise RuntimeError("Rendered PDF signature is unexpectedly small.")
    doc.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare transparent PNG + PDF signature for {{INSTITUTION}} Digital ID.")
    parser.add_argument("--input", required=True, help="Path to signature photo, scan, or PNG")
    parser.add_argument("--out-dir", default="~/.config/kku-digital-id", help="Output directory")
    parser.add_argument("--name", default="signature", help="Base filename without extension")
    parser.add_argument("--threshold", type=int, default=205, help="White paper luminance threshold (0-255)")
    parser.add_argument("--padding", type=int, default=16, help="Crop padding in pixels")
    args = parser.parse_args()

    in_path = Path(args.input).expanduser().resolve()
    if not in_path.is_file():
        print(f"Error: input file not found: {in_path}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    png_out = out_dir / f"{args.name}.png"
    pdf_out = out_dir / f"{args.name}.pdf"

    with Image.open(in_path) as raw:
        transparent = remove_paper_background(raw, threshold=args.threshold)
        cropped = crop_to_ink(transparent, padding=args.padding)
        cropped.save(png_out, format="PNG")

    export_signature_pdf(png_out, pdf_out)
    verify_outputs(png_out, pdf_out)

    print(f"PNG saved: {png_out} ({cropped.width}x{cropped.height} px)")
    print(f"PDF saved: {pdf_out} (for Adobe Acrobat Custom Signature Appearance)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
