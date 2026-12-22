---
name: emg-guide
description: "Builds printable, iPad-ready vertical A4 bedside EMG/NCS execution guides ('จับมือทำในห้อง EMG') from real high-DPI crops of original textbook PDFs on SSD2 (default: Preston & Shapiro 2020 only; explicit override for Dumitru/Katirji/Kimura/Easy EMG/Perotto), zero-crop landmark photos, and a fill-in bedside worksheet. Triggers on: emg guide, bedside emg, จับมือทำ emg, คู่มือทำ emg, ทำ emg เคส, emg approach, R/O mononeuropathy/radiculopathy/entrapment (e.g., TTS, CTS, ulnar, peroneal, radial, carpal/cubital/tarsal tunnel)."
---

# Bedside EMG/NCS Execution Guide (`emg-guide`)

Generates a step-by-step, **zero-crop vertical A4 PDF** (`<workspace>/outputs/<Topic>_EMG_Guide.pdf`) built for direct bedside use on iPad inside the EMG room. Unlike `pmr-grand-round` (9-page conference/case reasoning & 3-era criteria), `emg-guide` focuses on **hands-on execution**: real cropped textbook boxes/tables/waveforms, full uncropped stimulation & needle landmark photos, and a fill-in bedside worksheet.

---

## Core Standards (Locked)

1. **Source Lock:** Default strictly to **Preston & Shapiro (4th Ed., 2020, Elsevier)** alone — zero silent blending with other textbooks. Switch to or compare against another textbook (`Dumitru 2e`, `Katirji 2e`, `Kimura 4e`, `Easy EMG 2022`, `McLean 2019`, `Delagi/Perotto 2011`) **only** when the user explicitly names it, and always isolate cross-book additions in clearly labeled boxes (e.g., `[เสริมนอก Shapiro]`).
2. **SSD2 Original PDF First (Hard Gate):** Always check `<EXTERNAL_SSD>/Study/Textbook/EMG/`, `<EXTERNAL_SSD>/Study/Textbook/Dumitru /`, and `<EXTERNAL_SSD>/Study/Textbook_Korat/EMG/` first and crop **240–300 DPI** plates directly from the original PDF. If SSD2 is unmounted or the requested PDF is missing, **STOP and notify the user** before falling back to `Hermes Agent/vault/` markdown/assets — never silently substitute degraded, inverted, or label-stripped vault images.
3. **Printed Page Numbers Only:** Verify and cite the **printed book page number** inside the PDF header/footer (e.g., Preston & Shapiro Normal Values = `p. 133`, not PDF `p. 145`; Ch. 27 TTS = `pp. 468–477`, not PDF `pp. 480–489`).
4. **Zero-Crop Framing:** Apply `object-fit: contain; width: 100%; height: 100%;` globally to all photos (studio background `#E6DFD3` matching Shapiro bedsheet photos; `#FFFFFF` for white-bg diagrams/boxes/tables/waveforms). Split dense NCS galleries across **2 pages** whenever there are >6 photos so every electrode, `Ground`, `G1`, `G2`, stimulator handle, toe, heel, and needle dot stays fully visible.
5. **Default Modular Toggles:**
   - **Provocative Tests:** **ON** — explicitly list what the locked textbook covers (e.g., `Tinel's sign`) and tag any standard extra bedside maneuvers clearly as `[เสริมนอก Shapiro]`.
   - **iPad Fill-In Bedside Worksheet:** **ON** — include a blank printable R/L NCS + EMG + impression/notes worksheet referencing the locked textbook's normal cutoffs.
   - **Ultrasound (NMUS):** **OFF** by default (add only when explicitly requested).
   - **Report Impression Templates:** **OFF** by default (add only when explicitly requested; use {{INSTITUTION}} wording if requested).

---

## Step 1: Locate & Index Original Textbook PDF
Run the bundled crop helper to confirm SSD2 mount status and locate exact **PDF page indices** for the target chapter, `Fig.`, `Box`, `Normal Adult Values`, and waveform figures:
```bash
python3 ~/.gemini/config/skills/emg-guide/scripts/crop_pdf_plates.py search --pdf "<path>" --terms "Tarsal Tunnel" "Box 27.1" "Box 27.2" "Fig. 27.5"
```
**Completion criterion:** Confirmed PDF path on SSD2, exact PDF page indices mapped to **printed page numbers**, and mount status verified (or stopped and alerted user if unmounted).

---

## Step 2: Crop & Visually Inspect Real Plates
1. Render low-res page previews (`dpi=130`) of the target chapter pages and read them via `read_file` to get exact fractional crop coordinates `(x0, y0, x1, y1)` before final cropping.
2. Crop all real plates at **240–280 DPI** using `crop_pdf_plates.py crop` into `<scratch>/crops/`:
   - Full-color anatomy & sensory innervation `Fig.` plates (zero SVG substitutes when original textbook plates exist).
   - Protocol `Box` plates (`NCS` + `EMG` boxes — omit redundant landmark prose inside Page 2 so Page 2 stays clean).
   - **Original Waveform `Fig.`** with full axis/row/column labels, scale bars, and dashed reference lines intact.
   - **Tight Normal Adult Values Tables** (trim excess blank margins/long citations so table text prints large and sharp; preserve every data row and bottom rule).
   - **Ch. 11 NCS & Ch. 13 Needle EMG** full uncropped photos (or direct PDF crops if vault `.webp` images are clipped/inverted).
3. **Inspection Gate:** Open **every** cropped PNG with `read_file` to confirm exact label pairing (e.g., `Left/Right` row vs. column order, `Peroneal ankle vs. below FH vs. above FN`, `TP vs. FDL`), zero sliced letters/footnotes, and intact scale bars.

**Completion criterion:** Every cropped plate visually verified via `read_file`; zero unverified pairings and zero clipped borders.

---

## Step 3: Build Vertical A4 Guide HTML & Compile PDF
Adapt the palette and zero-crop CSS tokens in [`templates/emg_guide_tokens.css`](templates/emg_guide_tokens.css) (Dark Navy `#0F223D`, Teal `#0E8A8A`, Mint `#3BC9A4`, studio bedsheet `#E6DFD3`, crisp Thai+English system fonts). Write working HTML to `<scratch>/guide.html` and follow this default page flow (expand freely to keep photos large):

1. **Page 1 — History, PE, Provocative Tests & Real Anatomy:** Hero + prevalence/pitfall mindset banner → `1. ซักประวัติ` (incl. DM/PVD red flag) → `2. ตรวจร่างกาย & Provocative Tests` (with `[เสริมนอก Shapiro]` badge when applicable) → `2.5` real cropped anatomy & sensory plates (plus any user-supplied diagrams).
2. **Page 2 — Approach Flowchart & Real Protocol Boxes:** Concise SVG localization flowchart → Step 0 temperature/distance strip → real cropped **NCS `Box`** + **EMG `Box`** (side-by-side) → DM/PVD safety caution & key distances.
3. **Page 3 (and Page 4 if >6 NCS photos) — NCS Landmarks (Zero-Crop):** Core distal/special studies big & uncropped first, then routine/exclusion studies (e.g., `Sural`, `Peroneal`, `H-reflex`).
4. **Needle EMG Landmarks Page (Zero-Crop):** Real Ch. 13 insertion photos grouped by compartment/localization role + textbook needle pitfalls.
5. **Normal Values, Criteria, Waveform & Mimics:** Real cropped Normal Adult Values tables (tightly framed, printed page cited) + operational diagnostic criteria + real cropped comparison waveform + mimics differentiation table.
6. **Final Page — Optional Add-On Photos & iPad Bedside Worksheet:** Any optional textbook setup photos (`object-fit: contain`) + clean **Fill-In Bedside NCS/EMG Worksheet** (HN/Side/Temp/DM-PVD, R/L columns, textbook cutoffs, EMG table, Impression/Notes box) + 5–6 item Pre-Room Quick Checklist.

Compile to `<workspace>/outputs/<Topic>_EMG_Guide.pdf` using headless Chrome:
```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --no-pdf-header-footer \
  --print-to-pdf="<output.pdf>" "file://<scratch>/guide.html"
```
(When updating/merging PDFs via PyMuPDF directly, keep JPEG streams as `compress=False` + `/Filter /DCTDecode`.)

---

## Step 4: Mandatory Visual Render QA & Delivery
1. Render **every page** of the compiled PDF to PNG (`dpi=130`) via `fitz` and check page count, A4 dimensions (`595×842 pt`), and non-blank pixel extrema.
2. Open **every single rendered PNG** via `read_file` to verify:
   - Zero cropped photos (`Ground`, `G1`, `G2`, toes, heels, stimulator handles, needle dots all intact).
   - Zero clipped table rows, half-cut footnotes, flex-wrap bugs, or missing footers (`หน้า X / N`).
   - Exact printed page numbers and verified waveform orientation (`Left/Right`, scale bars).
   - Zero unrequested NMUS or report template bloat.
3. Fix any defect, rebuild, and re-inspect affected pages before replying with a concise `file://` link and page map.

---

## Default SSD2 Textbook Paths (Check Mount First)
- **Preston & Shapiro (4th Ed., 2020):** `<EXTERNAL_SSD>/Study/Textbook/EMG/David Preston, Barbara Shapiro - Electromyography and Neuromuscular Disorders_ Clinical-Electrophysiologic-Ultrasound Correlations (2020, Elsevier) - libgen.li.pdf`
- **Easy EMG (2022):** `<EXTERNAL_SSD>/Study/Textbook/EMG/Lyn D Weiss, Jay M. Weiss, Julie K. Silver - Easy EMG_ A Guide to Performing Nerve Conduction Studies and Electromyography (2022, Elsevier) - libgen.li.pdf`
- **McLean EMG Guide (2019):** `<EXTERNAL_SSD>/Study/Textbook/EMG/Samuel K. Chu, Prakash Jayabalan, Christopher J. Visco - McLean EMG Guide (2019, Demos Medical) - libgen.li.pdf`
- **Delagi / Perotto (2011):** `<EXTERNAL_SSD>/Study/Textbook/EMG/Edward F. Delagi, John, M.D. Iazzetti, Aldo O., M.D. Perotto, Da - Anatomical Guide for the Electromyographer_ The Limbs and Trunk (2011, Charles C Thomas Pub Ltd) - libgen.li.pdf`
- **Dumitru EMG 2e (3 parts):** `<EXTERNAL_SSD>/Study/Textbook/Dumitru /`
- **Katirji 2e & Kimura 4e:** `<EXTERNAL_SSD>/Study/Textbook_Korat/EMG/`
