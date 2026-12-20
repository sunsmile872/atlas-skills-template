---
name: kku-digital-sign
description: End-to-end {{INSTITUTION}} Digital ID (.p12/.pfx) & Adobe Acrobat PDF signing workflow for macOS and Windows. Guides users to obtain their {{INSTITUTION}} Digital ID and Trust Certificate (TUCTrustedCert.fdf) from i.kku.ac.th, create a 100% transparent handwritten signature (.png and .pdf for Adobe Acrobat) via either background removal from a photo or an offline HTML Signature Pad, configure Adobe Acrobat Trusted Certificates, and cryptographically sign PDFs with pyhanko + visual signature placement.
---

# {{INSTITUTION}} Digital Sign (`kku-digital-sign`)

A cross-platform (**macOS & Windows**) skill for setting up **{{INSTITUTION}} Digital ID (`.p12` / `.pfx`)** with **Adobe Acrobat** and signing official PDF documents with a cryptographic certificate plus a 100% transparent handwritten signature.

> **Strict Requirement:** This skill uses **{{INSTITUTION}} Digital ID (`.p12` / `.pfx`)** only. Do **not** fall back to visual-only image stamping without a `.p12` certificate.

---

## Prerequisites & Local Config Directory

Store the user's personal signing assets in a dedicated user-only folder outside any git repo:
- **macOS / Linux:** `~/.config/kku-digital-id/` (set `chmod 700` on folder, `chmod 600` on `.p12`)
- **Windows:** `%USERPROFILE%\.config\kku-digital-id\`

Required Python packages (install once if missing):
```bash
pip install --upgrade pymupdf pillow "pyHanko[image-support]"
```

---

## Phase 1: First-Time Onboarding ({{INSTITUTION}} Digital ID + Adobe Acrobat)

Check if the user already has:
1. Their `.p12` / `.pfx` Digital ID file and password
2. `TUCTrustedCert.fdf` (Thai University Consortium Certification Authority)
3. Their transparent signature files (`signature.png` and `signature.pdf`)
4. **Adobe Acrobat** (or Adobe Acrobat Reader) installed

If any item is missing, guide the user through these exact steps:

### 1.1 Download {{INSTITUTION}} Digital ID & Trust Certificate
1. Have the user open **`https://i.kku.ac.th/`** and sign in with their {{INSTITUTION}} account (`@kku.ac.th` or `@kkumail.com`).
   - *Tip if Google 403 error appears:* Open an Incognito/Private window or a Chrome/Edge profile logged into their `@kku.ac.th` / `@kkumail.com` account so personal `@gmail.com` does not hijack the session.
2. In the left menu, select **Digital ID**.
3. Click **Download Trusted ID** -> saves `TUCTrustedCert.fdf`.
4. Click **Download** (green button) -> saves `<username>@kku.ac.th.p12` (or `.pfx`).
5. Click **Copy** next to **Digital ID Password** and save it securely:
   - **macOS:** Store in Login Keychain (`security add-generic-password -a "$USER" -s "kku-digital-id" -w "<PASSWORD>" -U`) or prompt at runtime.
   - **Windows:** Store in Windows Credential Manager or prompt at runtime (never hardcode passwords in scripts or markdown files).

### 1.2 Install Adobe Acrobat & Trust Certificate (`TUCTrustedCert.fdf`)
- **macOS:** If Adobe Acrobat Reader is not installed, guide user to download from `https://get.adobe.com/reader/`.
- **Windows:** Guide user to download Adobe Acrobat Reader from `https://get.adobe.com/reader/`.
- **Import Trust Certificate (`TUCTrustedCert.fdf`):**
  - Open `TUCTrustedCert.fdf` with **Adobe Acrobat** -> click **Set Contact Trust** -> check **Use this certificate as a trusted root** + **Certified documents** -> **OK**.
  - Verify that signed PDFs show the green **"Signed and all signatures are valid"** banner in Adobe Acrobat.

### 1.3 Import `.p12` into Adobe Acrobat (for manual Acrobat signing)
1. In Adobe Acrobat: **Preferences / Settings -> Signatures -> Identities & Trusted Certificates -> More...**
2. **Digital IDs -> Add ID -> A file** -> browse to `<username>@kku.ac.th.p12` -> enter password.
3. **Signatures -> Creation & Appearance -> More... -> New...**:
   - Choose **Imported graphic -> File...** -> select the generated `signature.pdf` (Adobe Acrobat requires `.pdf` for crisp vector/transparent custom signature appearances!).
   - Uncheck unnecessary text labels (Logo, Distinguished Name, etc.) if a clean signature-only look is desired -> **OK**.

---

## Phase 2: Create the User's Transparent Signature (`.png` + `.pdf`)

Offer the user two ways to create their signature:

### Option A: From a Photo or Scan of Handwritten Signature (Recommended if they have paper + pen)
1. Ask the user to sign with a dark pen (black or dark blue) on plain white paper and take a well-lit photo (or scan).
2. Run `scripts/prepare_signature.py`:
   ```bash
   python scripts/prepare_signature.py \
     --input "/path/to/photo.jpg" \
     --out-dir "~/.config/kku-digital-id" \
     --name "signature"
   ```
   - Automatically removes white/gray paper background using adaptive luminance/alpha thresholding, preserves dark ink strokes, trims transparent margins with padding, and outputs:
     - `signature.png` (100% transparent RGBA PNG for `pyhanko` / Python signing)
     - `signature.pdf` (clean PDF page sized to the signature for **Adobe Acrobat Custom Appearance**)
   - Also performs a visual/alpha verification check and prints bounding-box & transparency stats.
   - Visually inspect the generated `signature.png` (or render `signature.pdf`) before proceeding.

### Option B: Draw Directly in Offline HTML Signature Pad
1. Open `assets/signature_pad.html` in the user's browser (`open` on macOS, `start` on Windows).
2. The user draws their signature using mouse, trackpad, touch screen, or Apple Pencil / stylus, adjusts pen thickness/color (Black or Dark Blue), and clicks **Download Transparent PNG**.
3. Convert the downloaded PNG into both `signature.png` + `signature.pdf` in `~/.config/kku-digital-id/` using:
   ```bash
   python scripts/prepare_signature.py \
     --input "/path/to/downloaded_signature.png" \
     --out-dir "~/.config/kku-digital-id" \
     --name "signature"
   ```

---

## Phase 3: Sign PDFs with {{INSTITUTION}} Digital ID (`.p12` + Transparent Signature)

Use `scripts/sign_pdf.py` to cryptographically sign a PDF with `pyhanko` and embed the visual transparent signature at the exact signature line.

### 3.1 Locate the Signature Position
- **Auto-detect anchor text** (e.g. `ลงชื่อ`, `ผู้เบิก`, `Signature`) using `--anchor "ลงชื่อ"` (with optional `--offset-x`, `--offset-y`, `--width`, `--height`), **OR**
- **Explicit coordinates** using `--page 1 --rect "x1,y1,x2,y2"` (PDF points from bottom-left, or use `--inspect` to preview page dimensions and anchor matches first).

### 3.2 Run `sign_pdf.py`
```bash
python scripts/sign_pdf.py \
  --pdf "/path/to/document.pdf" \
  --p12 "~/.config/kku-digital-id/user@kku.ac.th.p12" \
  --sig "~/.config/kku-digital-id/signature.png" \
  --anchor "ลงชื่อ" \
  --out "/path/to/document_signed.pdf"
```
- The script prompts securely for the `.p12` password via `getpass` (or reads `{{INSTITUTION}}_P12_PASSWORD` env var / macOS Keychain `kku-digital-id` if `--keychain` is passed on macOS). **Never pass passwords on the CLI history or store them in plaintext files.**
- After signing, `sign_pdf.py` automatically renders the signed page to a temporary PNG via `PyMuPDF` (`fitz`) and verifies pixel distribution so you can visually confirm the signature placement and transparency.
- Open the signed PDF in **Adobe Acrobat** to confirm the signature appears cleanly and validates against `TUCTrustedCert.fdf`.
