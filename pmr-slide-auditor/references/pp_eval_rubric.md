# PPTEval & Evidence Verification Scoring Rubric (`100` Points)

Independent Tier 3 Quality Gates (`Agent 11` & `Agent 12`) MUST score every delivered deck against these two `35 + 35 + 30 = 100` rubrics. Never self-grade; score from fresh context using actual compiled `.pptx`, rendered PNGs, and primary PDFs.

---

## Gate A: `Agent 11` (`Pro`) — Citation, Evidence & Instruction Rubric (`100` pts)

### 1. Verbatim & Numeric Accuracy (`35` pts)
- Every number, percentage, range, decimal, dose, needle size, duration, angle, outcome rate, and **study design label** (`prospective series` / `comparative cohort` / `RCT`) matches primary PDFs **100% verbatim** (slides + charts + spoken scripts + Q&A traps).
- Deduct `-0.5` to `-2.0` per unverified number, mislabeled `RCT` on a non-RCT series/cohort (`-1.0`), rounding slip, synthesized causal claim without direct textbook support, or missing caveat.

### 2. Citation Precision & Zero-Mixing (`35` pts)
- **Zero-Mixing:** Claims attributed to the exact source book & printed page (`1:1` PDF-to-`.pptx` audit).
- **Structural Parity (`verify_verbatim.py`):** `0` phantom footers, `0` orphaned superscripts, `0` digit-adjacent superscripts (`A1²`), `0` unexpanded `[[k]]` tokens, exact Deck ↔ References Slide parity.
- **Subtitle Quantitative Tagging:** Quantitative takeaways in subtitles carry matching superscripts where clinically ambiguous (`-0.5` if omitted).
- **Cross-Viewer, Canva Chart & No Silent Chart-to-KPI Downgrade:** `<c:strRef>`, `<c:noMultiLvlLbl val="0"/>`, and decimal `0%` across XML + `.xlsx` (`-2.0` if broken); deduct `-2.0` if `>= 3` values on the same denominator & study design are silently downgraded to Hero KPI without user approval.
- **Single-Source Stat Anchor & Cross-Slide Parity:** 1 KPI/stat card anchors to 1 user-selected primary textbook (deduct `-0.5` to `-1.0` for rapid-fire cross-book stat spam in a single block without user approval, or if summary slides like `Stepped Care`/`Take-Home` contradict content-slide KPIs).
- **Chronological Safety Flow & 1:1 Bullet-to-Script Priority Order:** Procedure complications MUST follow (never precede) their procedure, and spoken scripts must follow the exact priority order of on-screen card bullets (`-0.5` to `-1.0` if inverted).

### 3. Clinical Pedagogical Depth & Anti-Slop (`30` pts)
- **Lean Slide, Rich Script:** Concise `8–12` word cards; deep mechanisms, contraindications, and Staff Q&A Traps live in Speaker Notes.
- **Script Cleanliness & Presenter-Chunked Rhythm (`N/N` parity):** Format `script` into **2–4 short paragraphs separated by `\n\n`** (flag monolithic `> 550`-char single-block scripts); `0` `"เสมอ"`, `0` `Step 1..4` mechanical recitals, `0` parentheses/page refs `(p. X)` in `script`, `0` wrong color/percent references (`Slide ↔ Script Sync`), realistic cumulative timestamps matching Slide 01 intro, no double thank-you across final two slides.
- **Ambiguous Shorthand Ban:** `0` `NS` (*Normal Saline* clash), `lit`, `SQ`, standalone `meta`, `q2h`, or unexpanded early `CTR` (Topic or JC); `0` English AI Slop (`crucial`, `paramount`, `delve`, `landscape`, `notably`, `"In conclusion"`, `—`) in JC.

---

## Gate B: `Agent 12` (`Inherit`) — Visual & Design `PPTEval` Rubric (`100` pts)

Evaluated directly on rendered LibreOffice PNGs & Contact Sheet (`visual_qa_renderer.py`):

### 1. Content — Readability, Conciseness & Citation Clarity (`35` pts)
- Auditorium-ready typography (`14.0 pt` primary / `13.0–13.5 pt` dense grids; `Arial` with zero serif/glyph fallback), crisp line wrapping, legible `Ref:` footer & bottom-right `01 / N` pagination, clear superscript hierarchy.

### 2. Design — Layout Variety, Spacing & Visual Rhythm (`35` pts)
- **Visual-First Anti-Wall Split & Anti-Monotony:** `>= 50%` visual/chart/figure/diagram slides, `0` consecutive 3-slide identical archetypes, alternating `figure_side` (`left`/`right`/`top`), `0` Kitchen-Sink 2×2 grids mixing unrelated categories, split `>= 2` large Charts from `>= 3` Summary Cards, split 4-item DDx sets into `2+2` alongside real clinical photos when available, and use clinical-topic (or study-tagged, e.g., `(Taras RCT)`) 2-column headers (omitting redundant top Slide Title when headers cover both halves).
- **Scannable Zero-Semicolon `•` Bullets, Spatial Mapping & Ruthless Visual Priority:** Deduct `-1.0` to `-2.0` per card/Stepped-Care cell packing `>= 2` regimens/steps/risks into semicolon (`;`) or comma prose instead of line-broken `•` bullets (with explicit `Solutions` subheading when pairing risks + mitigations); verify `[Fig. X]` inline tags / 1:1 card-to-photo alignment for multi-panel figures; prefer pure `#FFFFFF` cards with semantic left accent bars over full tinted fills, and prioritize large auditorium-readable US/clinical photos over secondary text rows (optional 1 Hero Callout Pill or 1–2 bold-red board-exam keywords per slide).
- **Zero Collisions or Overflows:** `0` clipped text, `0` card/divider overflows, `0` title-vs-badge collisions (`callout_badge`), `0` truncated chart Y-axis labels, `0` misaligned table highlight boxes (`--mode jc`).

### 3. Coherence — Figures, Palette & Reference Symmetry (`30` pts)
- Pure `#FFFFFF` borderless textbook/vector plates (`Standard 25`, zero double/triple card frames), consistent Navy/Teal/Mint or chosen theme preset, semantic chart colors matching callouts, real textbook covers (`extract-covers`) + neutral fallback slot on References slide.

---

## Release Gate Threshold
- Minimum passing score per gate: **`>= 90 / 100`** with **`0` critical errors** from `slide_auditor_cli.py audit-deck` (or `verify-jc-deck --lang en`). Any post-audit edit invalidates prior passes until re-audited.
