---
name: textbook-study
description: "Builds clean, linear-reading Google Docs (Sarabun, Navy/Teal, full-width 240-DPI cropped original plates) to teach clinical and medical topics from SSD2 textbooks (Preston & Shapiro, Easy EMG, Katirji, Dumitru, Braddom, DeLisa, Frontera, etc.) using direct cause-and-effect physiology, bedside order, auto-recommended primary book selection when multiple books are provided, complementary cross-book plates tagged separately, and auto-paired QR + clickable full URLs when real audio/video exists. Triggers on: textbook study, เรียนเรื่อง ... จาก textbook, สรุปสอนจาก ... เป็น doc/google doc, สไตล์ late response, ขอไฟล์ doc สอนเรื่อง."
---

# Textbook Study (`textbook-study`)

Creates a **Private native Google Doc** at My Drive root (modeled on `EMG Guide — M Wave, F Wave, A Wave & H Reflex`) optimized for effortless linear reading and deep clinical comprehension. Keep intermediate `.docx` files strictly in `<scratch>/` so `outputs/` stays free of duplicate Word files.

*(Use `emg-guide` instead when the user asks for a printable vertical A4 bedside EMG PDF with fill-in worksheet; use `book-summary` for whole-book 3-Tier executive summaries.)*

---

## Locked Style & Source Standards

1. **Direct Physiology, Zero Forced Metaphors:** Explain every concept in crisp Thai `Cause → Effect` order (`กลไก → สิ่งที่เห็น/ได้ยิน → จุดแยกกับตัวที่คล้ายกัน`), reserving analogies strictly for literal physical intuition (e.g., volume conduction direction or electrode distance filtering).
2. **Primary Textbook + Complementary SSD2 Scout:** Lock numeric cutoffs and reference tables to the **single primary textbook** named by the user (zero number-blending across books). Always scout sibling textbooks on SSD2 (e.g., `Easy EMG`, `Katirji`, `Dumitru`, `McLean`, `Braddom`, `DeLisa`, `Frontera`) for **unique missing figures, side-by-side contrasts, or high-yield board pearls**, and label every external addition `[เสริมนอก <เล่มหลัก> · <ชื่อเล่มเสริม> p. X]`.
3. **Printed Page Numbers Only:** Verify the PDF-to-printed offset on every source book and cite printed page numbers in headings, captions, and references.
4. **No Artificial Page Squeezing:** Include every unique figure that teaches a distinct point; skip only genuine duplicates. Pair **every** figure with a 1-line `ดูจุดนี้ในรูป:` cue explaining what the reader should notice inside that plate.
5. **Bedside / Real-Exam Order:** Structure sections in the order a clinician performs and interprets the test or evaluates the patient (`Overview → Setup/Technique → Step-by-Step Findings → Differential Patterns → Correlation/Timeline → Summary Tables`), never as a raw textbook figure dump.
6. **Audio/Video Pairing (Conditional, All-4 Rule):** Enable **automatically only when real recordings exist** on SSD2 or reputable academic YouTube (e.g., EMG waveforms, gait, dysphagia, heart/lung sounds, spasticity). Whenever media is attached, include **all 4 elements**:
   - Compact scannable QR code (`0.56 in`) beside the pattern
   - Hyperlinked title text
   - **Visible, clickable full URL** (`ลิงก์: https://...`) for copy/paste and mobile/print use
   - **Master Links Table** at the end of the appendix summarizing every unique URL
   - Tag media separately from textbook prose (`[ไฟล์เสริมนอก <เล่มหลัก>]`).
7. **Google Doc Only & No Quiz by Default:** Upload and convert the `.docx` to a **Private native Google Doc** at My Drive root (no duplicate `.docx` in `outputs/`). Iterate using **`gdrive mutate update`** in-place to preserve the Document ID and link. Omit quizzes unless explicitly requested.

---

## Step 1: Locate PDFs, Auto-Recommend Primary Book & Scout Siblings
1. Confirm `<EXTERNAL_SSD>` is mounted and locate candidate PDFs (stop and notify the user if unmounted or missing).
2. **Primary Book Selection Gate (when multiple books are given or no primary book is named):** Fast-scan every candidate for `(a) edition year`, `(b) dedicated chapter & page depth`, `(c) normative/diagnostic tables`, and `(d) figure clarity`. Present a crisp 4-column comparison table and **recommend 1 primary book**, then **wait for user confirmation before cropping** *(prioritize breadth + normative authority for resident/board study; pick newer edition/clearer plates on ties)*.
3. Extract chapter headings, `Fig.`, `Table`, and `Box` indices plus the exact `PDF Page = Printed Page + offset` on the confirmed primary book.
4. Scan sibling textbooks on SSD2 for complementary figures/pearls missing from the primary book.
5. Check SSD2 audio/video folders (and search academic YouTube only if gaps remain for a media-relevant topic).

**Completion criterion:** Confirmed primary book + exact printed page map + list of kept primary plates, complementary external plates (tagged), and verified real media paths/URLs (or confirmed none exist).

---

## Step 2: Crop Plates at 240 DPI & Visually Inspect Every Crop
1. Check exact caption bottom coordinates with `page.get_text("blocks")` in PyMuPDF (`fitz`) before cropping so zero caption lines or footnotes are clipped and zero stray body text sneaks in.
2. Crop all selected plates at **240 DPI** into `<scratch>/crops/`, plus generate a custom HTML/SVG→PNG diagram whenever a hands-on spatial technique (e.g., needle quadrants/depths) lacks a clear plate in the textbook.
3. Build a labeled contact sheet and open it with `read_file` to verify crisp axes, scale bars, complete captions, and clean borders. Re-crop any defect before building.

**Completion criterion:** Every plate visually inspected via `read_file`; zero clipped captions or stray lines.

---

## Step 3: Build Scratch DOCX via `StudyDoc` Helper & Audit
Reuse [`scripts/gdoc_builder.py`](scripts/gdoc_builder.py) (`Sarabun` font, Navy `#0F223D` / Teal `#0E777C` / Amber `#9A4E00` external tags / Red `#8B1E1E` YouTube strips, recursive `**bold**` / `*italic*` / `` `code` `` parser):
1. Write `<scratch>/build_doc.py` importing `StudyDoc` from `~/.gemini/config/skills/textbook-study/scripts/gdoc_builder.py`.
2. Add **every** media item via `doc.slim_qr(...)` (auto-prints visible clickable URL and populates the appendix `doc.links_table(...)`). Set Drive audio folders to `Anyone with the link (reader)` **only** when the user explicitly approves sharing those media clips; keep the Google Doc itself **Private**.
3. Run `doc.audit()` to verify:
   - `backticks == 0` and `double_stars == 0`
   - When media is included: `visible_urls == 2 × unique_urls` (once inside `slim_qr`, once inside `links_table`).

**Completion criterion:** Scratch `.docx` saved with zero raw markdown tokens and 100% URL parity.

---

## Step 4: Upload / Update Native Google Doc & Verify Live Export
1. **New Doc:**
   ```bash
   gdrive mutate upload "<scratch>/<Name>.docx" --mime-type "application/vnd.google-apps.document"
   gdrive mutate rename "$DOC_ID" "<Title>"
   ```
   **Update Existing Doc (preserves ID, link, permissions):**
   ```bash
   gdrive mutate update "$DOC_ID" "<scratch>/<Name>.docx" --mime-type "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
   ```
   Wrap Drive CLI calls in retry backoff (`sleep 10, 20, 30`) when hitting shared-project `rateLimitExceeded`.
2. Export live PDF via `gdocs readonly export "$DOC_ID" --format pdf --output "<scratch>/qa.pdf"`.
3. Verify `pages`, `blank_pages == 0`, `backticks == 0`, `double_stars == 0`, `clickable_links`, and `visible_urls`.
4. Render contact sheets + close-ups of page 1, a media-card page (if any), and the final appendix page, and inspect them via `read_file`. Fix defects and re-update in-place before delivering the clickable Google Doc URL.

**Completion criterion:** Live Google Doc exported and visually verified via `read_file`, zero raw markdown, zero blank pages, clean Drive root location reported.
