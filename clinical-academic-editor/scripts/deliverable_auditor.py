#!/usr/bin/env python3
"""
deliverable_auditor.py (v2.0)
Read-only 4-Pillar Deliverable Auditor for clinical/PM&R, patient-facing, and clinic Markdown drafts:
  Pillar 1: Citation forward/reverse integrity (+ optional live API pass)
  Pillar 2: Statistical & SOT triangulation (p-value bounds, subgroup arithmetic, percentage check, EPV >= 10)
  Pillar 3: LaTeX math delimiter balance & SI unit spacing
  Pillar 4: Register-aware Anti-Slop v2 (SSOT lexicon, Thai calques, Thai Translationese,
            dual-language sentence complexity, Patient Readability Guard, Cross-Lingual Echo,
            2-Tier Severity: 🔴 Must Fix [Gate-Blocking] vs 🟡 Style Polish)
Emits deliverable_audit_report.md with SHA-256 invariance proof.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_LEXICON_PATH = (
    Path.home() / ".gemini/config/skills/academic-humanizer/assets/antislop_lexicon.json"
)

# Minimal built-in fallback if central SSOT lexicon is unavailable (standalone portability)
FALLBACK_LEXICON: Dict[str, Any] = {
    "schema_version": "2.0-fallback",
    "registers": ["clinical_academic", "patient_facing", "clinic_copy", "general_thai"],
    "rules": {
        "universal_en_banned": [
            {"id": "en_crucial", "pattern": r"\bcrucial\b", "match_type": "regex", "severity": "style_polish", "registers": ["clinical_academic", "clinic_copy", "general_thai"], "hint": "Avoid AI hype word 'crucial'"},
            {"id": "en_paramount", "pattern": r"\bparamount\b", "match_type": "regex", "severity": "style_polish", "registers": ["clinical_academic", "clinic_copy", "general_thai"], "hint": "Avoid AI hype word 'paramount'"},
            {"id": "en_delve", "pattern": r"\bdelves?\b|\bdelving\b", "match_type": "regex", "severity": "style_polish", "registers": ["clinical_academic", "clinic_copy", "general_thai"], "hint": "Avoid AI tell 'delve'"},
            {"id": "en_landscape", "pattern": r"\blandscape\b", "match_type": "regex", "severity": "style_polish", "registers": ["clinical_academic", "clinic_copy", "general_thai"], "hint": "Avoid abstract 'landscape'"},
        ],
        "thai_medical_calques": [
            {"id": "th_calque_ppt", "pattern": "ธรณีความเจ็บปวด", "match_type": "literal", "severity": "must_fix", "registers": ["clinical_academic"], "hint": "ใช้ 'ระดับความไวต่อแรงกดเจ็บ (PPT)' หรือ 'ค่า PPT'"},
            {"id": "th_calque_conservative", "pattern": "อนุรักษนิยม", "match_type": "literal", "severity": "must_fix", "registers": ["clinical_academic"], "hint": "ใช้ 'แบบรัดกุม (conservative)' หรือทับศัพท์ 'conservative'"},
            {"id": "th_calque_double_blind", "pattern": "ปกปิดสองทาง", "match_type": "literal", "severity": "must_fix", "registers": ["clinical_academic"], "hint": "ใช้ 'double-blind' หรือ 'แบบปกปิดทั้งสองฝ่าย (Double-Blind)'"},
        ],
    },
    "cross_lingual_pairs": [],
}

SI_UNSPACED_RE = re.compile(r"\b(\d+(?:\.\d+)?)(mmHg|mg|mcg|mL|cm|mm|kg|ms|Hz)\b")
P_VAL_RE = re.compile(r"\bp\s*([=<>≤≥])\s*(0?\.\d+|1\.0+)\b", re.I)
SUBGROUP_SUM_RE = re.compile(
    r"\bN\s*=\s*(\d+)\s*\([^)]*?=\s*(\d+)\s*,\s*[^)]*?=\s*(\d+)\)", re.I
)
PCT_CHECK_RE = re.compile(r"\b(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)")
EPV_RE = re.compile(r"\bEPV\s*[=:<≤≥]\s*(\d+(?:\.\d+)?)\b", re.I)
REF_HEADER_RE = re.compile(
    r"^(#{1,3})\s+(?:(?:หัวข้อที่\s*)?\d+[\.:]?\s*)?(?:References|Bibliography|เอกสารอ้างอิง)(?=$|\s|\(|:|และ)",
    re.I | re.M,
)
REF_LINE_RE = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+")
INLINE_BRACKET_RE = re.compile(r"\[(\d+(?:\s*[-,]\s*\d+)*)\]")
MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
THAI_CHAR_RE = re.compile(r"[\u0E00-\u0E7F]")
ASCII_ALPHA_RE = re.compile(r"[A-Za-z]")
THAI_CONNECTOR_OPENER_RE = re.compile(
    r"^\s*(?:นอกจากนี้|ยิ่งไปกว่านั้น|อย่างไรก็ตาม|ในทางกลับกัน|กล่าวโดยสรุป|ทั้งนี้|อนึ่ง)(?:\s|,|[^\u0E00-\u0E7F]|$)"
)
THAI_CLAUSE_STACK_RE = re.compile(
    r"(?:ซึ่ง|อัน(?:เป็น|นำไปสู่)|โดยที่|เพื่อที่จะ|ทำให้|ส่งผลให้|ทั้งนี้|กล่าวคือ|รวมถึง)"
)
THAI_SENTENCE_SPLIT_RE = re.compile(
    r"(?:\[\d+(?:\s*[-,]\s*\d+)*\]\s*|(?<=[.!?])\s+|;\s+|\s+(?=(?:อย่างไรก็ตาม|นอกจากนี้|ดังนั้น|ขณะเดียวกัน|ส่วน|ทั้งนี้|แม้ว่า|แต่จนถึงปัจจุบัน)))"
)
UNBROKEN_THAI_WALL_RE = re.compile(r"[\u0E00-\u0E7F]{180,}")
PIS_TITLE_LINE_LABEL_RE = re.compile(r"(?:ชื่อโครงการวิจัย|ชื่อเรื่อง|Project\s+Title)", re.I)
PIS_ICF_TITLE_EMBED_RE = re.compile(r"(?:เข้าร่วมการวิจัยเรื่อง|โครงการวิจัยเรื่อง)\s*\*\*[^*\n]+\*\*")
INLINE_HEADER_BULLET_RE = re.compile(r"^\s*[-*]\s+\*\*[^*\n]{2,40}:\*\*\s+")

PATIENT_REGISTER_HINTS = re.compile(
    r"(?:pis|icf|consent|patient[_ -]?guide|handout|แผ่นพับ|ใบชี้แจง|คำแนะนำผู้ป่วย|หนังสือแสดงความยินยอม|เอกสารชี้แจงอาสาสมัคร)",
    re.I,
)
CLINIC_REGISTER_HINTS = re.compile(
    r"(?:clinic|aesthetic|filler|botox|juvederm|restylane|คลินิก|ความงาม|ฟิลเลอร์|โบท็อก)",
    re.I,
)


def sha256_file(path: str) -> str:
    """Return hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_lexicon(lexicon_path: Optional[str] = None) -> Tuple[Dict[str, Any], str]:
    """Load SSOT Anti-Slop lexicon JSON with graceful fallback."""
    target = Path(lexicon_path) if lexicon_path else DEFAULT_LEXICON_PATH
    if target.is_file():
        try:
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f), str(target)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Warning: failed to load lexicon {target} ({exc}); using fallback.", file=sys.stderr)
    return FALLBACK_LEXICON, "built-in-fallback"


def detect_register(doc_path: str, text: str, requested: str) -> str:
    """Resolve target audience register ('auto' inspects filename + first heading/lines)."""
    if requested != "auto":
        return requested
    fname = os.path.basename(doc_path)
    first_chunk = "\n".join(text.splitlines()[:15])
    probe = f"{fname}\n{first_chunk}"
    if PATIENT_REGISTER_HINTS.search(probe):
        return "patient_facing"
    if CLINIC_REGISTER_HINTS.search(probe):
        return "clinic_copy"
    return "clinical_academic"


def strip_code_blocks(text: str) -> str:
    """Remove fenced code blocks and inline code spans (for math/stats checks)."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`\n]+`", "", text)


def extract_body_lines_for_antislop(text: str) -> List[Tuple[int, str]]:
    """
    Return 1-indexed (lineno, line) pairs for prose auditing, strictly excluding:
      - YAML frontmatter (lines 1..closing ---)
      - Fenced code blocks (``` ... ```)
      - Reference/Bibliography section block ONLY (from REF_HEADER_RE until next heading of <= level)
    Inline backticks (`term`) are unwrapped so terms inside backticks remain auditable.
    """
    lines = text.splitlines()
    result: List[Tuple[int, str]] = []
    in_fence = False
    in_frontmatter = False
    ref_skip_level: Optional[int] = None

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()

        if idx == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue

        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        hm = MD_HEADING_RE.match(raw_line)
        if hm:
            level = len(hm.group(1))
            if ref_skip_level is not None and level <= ref_skip_level:
                ref_skip_level = None
            if REF_HEADER_RE.match(raw_line):
                ref_skip_level = level
                continue

        if ref_skip_level is not None:
            continue

        # Strip markdown link URLs `[label](https://...)` -> `label` so URLs don't trigger prose rules
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw_line)
        # Unwrap inline code spans (`term` -> term) so backticked jargon/calques are still visible
        cleaned = re.sub(r"`([^`\n]+)`", r"\1", cleaned)
        result.append((idx, cleaned))

    return result


def make_snippet(line: str, start: int, end: int, radius: int = 32) -> str:
    s = max(0, start - radius)
    e = min(len(line), end + radius)
    frag = line[s:e].strip().replace("|", "\\|")
    prefix = "…" if s > 0 else ""
    suffix = "…" if e < len(line) else ""
    return f"{prefix}{frag}{suffix}"


def has_thai_explanation_nearby(line: str, start: int, end: int) -> bool:
    """
    For patient_facing mode: return True if an English/clinical term is accompanied by
    a plain-Thai explanation on the same line, e.g.:
      - 'ระดับความไวต่อแรงกดเจ็บ (PPT)' or 'กลุ่มควบคุมหลอก (sham)'
      - 'PPT (ระดับความไวต่อแรงกดเจ็บ)' or 'double-blind (ทั้งท่านและผู้วัดไม่ทราบกลุ่ม)'
      - 'หรือเรียกว่า ...'
    """
    before = line[max(0, start - 70):start]
    after = line[end:min(len(line), end + 70)]

    # Pattern 1: Thai phrase followed by parentheses containing the term
    if "(" in before and ")" not in before.split("(")[-1]:
        pre_paren = before.rsplit("(", 1)[0]
        if len(THAI_CHAR_RE.findall(pre_paren[-50:])) >= 4:
            return True

    # Pattern 2: Term immediately followed by parentheses containing Thai explanation
    m_after = re.match(r"\s*\(([^)]{4,100})\)", after)
    if m_after and len(THAI_CHAR_RE.findall(m_after.group(1))) >= 4:
        return True

    # Pattern 3: Explicative Thai cue immediately adjacent ('หมายถึง', 'คือ', 'หรือ')
    if re.search(r"(?:หมายถึง|คือ|หรือ(?:ที่)?เรียกว่า)\s*", before[-25:] + after[:25]):
        if len(THAI_CHAR_RE.findall(before + after)) >= 6:
            return True

    return False


def check_pillar1_citations(
    text: str, doc_path: str, run_live: bool, library: Optional[str] = None
) -> Tuple[List[str], int]:
    """Check forward/reverse inline-to-bibliography alignment."""
    findings: List[str] = []
    m = REF_HEADER_RE.search(text)
    if m:
        ref_level = len(m.group(1))
        body_before = text[: m.start()]
        tail = text[m.end() :]
        next_sec = re.search(rf"^#{{1,{ref_level}}}\s+", tail, re.M)
        ref_block = tail[: next_sec.start()] if next_sec else tail
        body_after = tail[next_sec.start() :] if next_sec else ""
        body = body_before + "\n" + body_after
    else:
        body = text
        ref_block = ""

    bib_nums = set()
    for line in ref_block.splitlines():
        rm = REF_LINE_RE.match(line)
        if rm:
            bib_nums.add(int(rm.group(1) or rm.group(2)))

    cited_nums = set()
    for bm in INLINE_BRACKET_RE.finditer(body):
        for part in bm.group(1).split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                if a.strip().isdigit() and b.strip().isdigit():
                    cited_nums.update(range(int(a.strip()), int(b.strip()) + 1))
            elif part.isdigit():
                cited_nums.add(int(part))

    missing = sorted(cited_nums - bib_nums)
    unused = sorted(bib_nums - cited_nums)
    if missing:
        findings.append(f"Orphan in-text citations missing from References: `{missing}`")
    if unused:
        findings.append(f"Uncited entries in References: `{unused}`")

    if run_live and bib_nums:
        engine = os.path.join(os.path.dirname(__file__), "citation_engine.py")
        cmd = [sys.executable, engine, "audit-2pass", doc_path]
        if library:
            cmd.extend(["--library", library])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            findings.append(f"citation_engine.py exited with error: {res.stderr.strip()}")
        else:
            findings.append(f"Live 2-pass citation audit ran: `{res.stdout.strip()}`")

    deduction = 10 * len(missing) + 5 * len(unused)
    return findings, deduction


def check_pillar2_stats(text: str, sot_path: Optional[str] = None) -> Tuple[List[str], int]:
    """Validate p-values, subgroup sums, percentage arithmetic, and EPV >= 10."""
    findings: List[str] = []
    deduction = 0

    for pm in P_VAL_RE.finditer(text):
        op, raw = pm.group(1), pm.group(2)
        val = float(raw)
        if op == "=" and val == 0.0:
            findings.append(f"Invalid exact zero p-value `{pm.group(0)}` -> use `p < 0.001`.")
            deduction += 8
        elif val > 1.0 or val < 0.0:
            findings.append(f"Out-of-bounds p-value `{pm.group(0)}`.")
            deduction += 10

    for sm in SUBGROUP_SUM_RE.finditer(text):
        total, a, b = int(sm.group(1)), int(sm.group(2)), int(sm.group(3))
        if a + b != total:
            findings.append(f"Subgroup arithmetic mismatch: `{sm.group(0)}` ({a} + {b} != {total}).")
            deduction += 10

    for pcm in PCT_CHECK_RE.finditer(text):
        k, n, pct = int(pcm.group(1)), int(pcm.group(2)), float(pcm.group(3))
        if n > 0:
            expected = (k / n) * 100.0
            if abs(expected - pct) > 0.6:
                findings.append(
                    f"Percentage mismatch `{pcm.group(0)}` (expected ~{expected:.1f}%)."
                )
                deduction += 5

    for em in EPV_RE.finditer(text):
        epv = float(em.group(1))
        if epv < 10.0:
            findings.append(f"Peduzzi EPV warning: `{em.group(0)}` (< 10 events per variable).")
            deduction += 8

    if sot_path and os.path.exists(sot_path):
        with open(sot_path, "r", encoding="utf-8") as sf:
            sot_txt = sf.read()
        sot_n = re.findall(r"\bN\s*=\s*(\d+)\b", sot_txt)
        doc_n = re.findall(r"\bN\s*=\s*(\d+)\b", text)
        if sot_n and doc_n and sot_n[0] not in doc_n:
            findings.append(
                f"SOT sample size `N = {sot_n[0]}` not matched in draft (`{doc_n[:3]}`)."
            )
            deduction += 10

    return findings, deduction


def check_pillar3_latex_si(prose: str) -> Tuple[List[str], int]:
    """Check balanced LaTeX delimiters and spaced SI units."""
    findings: List[str] = []
    deduction = 0

    cleaned = prose.replace(r"\$", "")
    display_count = len(re.findall(r"\$\$", cleaned))
    if display_count % 2 != 0:
        findings.append(f"Unbalanced display math `$$` delimiters (count = {display_count}).")
        deduction += 10

    no_display = re.sub(r"\$\$.*?\$\$", "", cleaned, flags=re.S)
    inline_count = len(re.findall(r"\$", no_display))
    if inline_count % 2 != 0:
        findings.append(f"Unbalanced inline math `$` delimiters (count = {inline_count}).")
        deduction += 10

    si_hits = [m.group(0) for m in SI_UNSPACED_RE.finditer(prose)]
    if si_hits:
        findings.append(f"Unspaced SI units found (add space): `{sorted(set(si_hits))}`")
        deduction += min(15, 3 * len(set(si_hits)))

    return findings, deduction


def _compile_rule_pattern(rule: Dict[str, Any]) -> re.Pattern:
    pat_str = rule["pattern"]
    mtype = rule.get("match_type", "literal")
    case_sensitive = bool(rule.get("case_sensitive", False))
    if mtype == "regex":
        flags = 0 if case_sensitive else re.I
        return re.compile(pat_str, flags)
    flags = 0 if (case_sensitive or not ASCII_ALPHA_RE.search(pat_str)) else re.I
    return re.compile(re.escape(pat_str), flags)


def is_submission_document(doc_path: str, force_flag: bool = False) -> bool:
    """Detect external submission documents (Protocol, Manuscript, PIS/ICF, CRF, Pitch) while skipping internal backend docs."""
    if force_flag:
        return True
    base = os.path.basename(doc_path).lower()
    internal_markers = (
        "sot", "roadmap", "project", "agents", "playbook", "diary",
        "master_source", "readme", "audit_report", "plan_", "walkthrough",
    )
    if any(tok in base for tok in internal_markers):
        return False
    submission_markers = (
        "protocol", "manuscript", "pis", "icf", "crf", "pitch", "handout", "proposal", "draft",
    )
    return any(tok in base for tok in submission_markers)


SUBMISSION_META_LEAK_RE = re.compile(
    r"(Option\s+E\+|Lean\s+v\d|LOCK-EP\d|1:1\s+Verbatim|ตัวกำหนดขนาดกลุ่มตัวอย่างโดยตรง|"
    r"ไม่นับค่าตอบแทน(?:อาสาสมัคร)?เป็นประโยชน์|SUB-01\s+(?:ข้อ\s*[12]\.\d|ส่วนที่\s*2)|จึงไม่ต้องยื่นแบบ\s*SUB-10)",
    re.I,
)
INLINE_BACKTICK_RE = re.compile(r"`[^`\n]+`")
ASCII_CMP_RE = re.compile(r"(?<![<>=!])(?:>=|<=)(?!=)")


def check_pillar4_antislop(
    text: str,
    register: str,
    lexicon: Dict[str, Any],
    sot_path: Optional[str] = None,
    submission_ready: bool = False,
) -> Tuple[List[str], List[str], int]:
    """
    Register-aware Anti-Slop v2 audit returning:
      (must_fix_findings, style_polish_findings, total_deduction)
    """
    must_fix: List[str] = []
    style_polish: List[str] = []
    seen_rule_line = set()

    body_lines = extract_body_lines_for_antislop(text)
    full_body = "\n".join(line for _, line in body_lines)

    # Track patient-facing terms that WERE explained in plain Thai anywhere in the doc
    explained_terms_in_doc: set[str] = set()
    if register == "patient_facing":
        for group_items in lexicon.get("rules", {}).values():
            for rule in group_items:
                if register not in rule.get("registers", []):
                    continue
                if not rule.get("requires_thai_explanation_nearby"):
                    continue
                pat = _compile_rule_pattern(rule)
                for _, line in body_lines:
                    for m in pat.finditer(line):
                        if has_thai_explanation_nearby(line, m.start(), m.end()):
                            explained_terms_in_doc.add(m.group(0).lower())

    # Track lines that carry the verbatim official project title (mandatory 1:1 parity in EC{{INSTITUTION}} PIS/ICF)
    pis_title_lines: set[int] = set()
    if register == "patient_facing":
        for idx_i, (ln, ltxt) in enumerate(body_lines):
            if PIS_TITLE_LINE_LABEL_RE.search(ltxt):
                pis_title_lines.add(ln)
                # Official EC{{INSTITUTION}} template often puts title value (plain or **bold**) on the very next line
                if idx_i + 1 < len(body_lines) and not re.match(
                    r"^(?:[-*]\s+|#)", body_lines[idx_i + 1][1].lstrip()
                ):
                    pis_title_lines.add(body_lines[idx_i + 1][0])

    # Track (lineno, pattern_text) already flagged by thai_medical_calques to enrich (not duplicate) Cross-Lingual Echo
    calque_hit_index: Dict[Tuple[int, str], int] = {}

    # 1. Lexicon rules (register-scoped)
    for group_name, items in lexicon.get("rules", {}).items():
        for rule in items:
            if register not in rule.get("registers", []):
                continue
            rid = rule.get("id", group_name)
            sev = rule.get("severity", "style_polish")
            hint = rule.get("hint", "")
            req_thai_exp = bool(rule.get("requires_thai_explanation_nearby", False))

            compiled = _compile_rule_pattern(rule)

            for lineno, line in body_lines:
                scan_line = line
                if req_thai_exp:
                    if lineno in pis_title_lines or (lineno <= 12 and line.lstrip().startswith("#")):
                        continue
                    # Mask verbatim embedded official project title in ICF legal consent clause
                    scan_line = PIS_ICF_TITLE_EMBED_RE.sub("เข้าร่วมการวิจัยเรื่อง [OFFICIAL_TITLE]", line)
                for m in compiled.finditer(scan_line):
                    matched_txt = m.group(0)
                    if req_thai_exp:
                        if has_thai_explanation_nearby(scan_line, m.start(), m.end()):
                            continue
                        if matched_txt.lower() in explained_terms_in_doc:
                            continue
                    key = (rid, lineno)
                    if key in seen_rule_line:
                        continue
                    seen_rule_line.add(key)
                    snip = make_snippet(scan_line, m.start(), m.end())
                    entry = f"**L{lineno}** [`{matched_txt}`] ({group_name}): {hint} — *\"{snip}\"*"
                    if sev == "must_fix":
                        calque_hit_index[(lineno, matched_txt)] = len(must_fix)
                        must_fix.append(entry)
                    else:
                        style_polish.append(entry)

    # 2. Em-dash check in prose (explicitly ignore empty-cell table placeholders like `| — |` and headings)
    for lineno, line in body_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            # Only flag em-dash inside a table if it sits between words inside a cell (not standalone `| — |`)
            for cell in stripped.strip("|").split("|"):
                if "—" in cell and cell.strip() != "—":
                    c_idx = cell.find("—")
                    snip = make_snippet(cell, c_idx, c_idx + 1)
                    style_polish.append(
                        f"**L{lineno}** [`—`] (formatting): Em-dash in prose cell -> use colon, comma, or parentheses — *\"{snip}\"*"
                    )
                    break
        elif "—" in line:
            idx = line.find("—")
            snip = make_snippet(line, idx, idx + 1)
            style_polish.append(
                f"**L{lineno}** [`—`] (formatting): Em-dash in prose -> replace with comma, colon, parentheses, or split sentence — *\"{snip}\"*"
            )

    # 3. Thai Connective Stacking (3+ consecutive prose paragraphs starting with boilerplate Thai connectives)
    consecutive_connectives: List[Tuple[int, str]] = []
    for lineno, line in body_lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("#", "|", "-", "*", ">")):
            if len(consecutive_connectives) >= 3:
                lines_str = ", ".join(f"L{ln}" for ln, _ in consecutive_connectives)
                style_polish.append(
                    f"**{lines_str}** (thai_connective_stacking): {len(consecutive_connectives)} consecutive paragraphs open with formulaic Thai connectives (`นอกจากนี้/ยิ่งไปกว่านั้น/อย่างไรก็ตาม/กล่าวโดยสรุป`)."
                )
            consecutive_connectives = []
            continue
        m_conn = THAI_CONNECTOR_OPENER_RE.match(stripped)
        if m_conn:
            consecutive_connectives.append((lineno, m_conn.group(0).strip()))
        else:
            if len(consecutive_connectives) >= 3:
                lines_str = ", ".join(f"L{ln}" for ln, _ in consecutive_connectives)
                style_polish.append(
                    f"**{lines_str}** (thai_connective_stacking): {len(consecutive_connectives)} consecutive paragraphs open with formulaic Thai connectives."
                )
            consecutive_connectives = []
    if len(consecutive_connectives) >= 3:
        lines_str = ", ".join(f"L{ln}" for ln, _ in consecutive_connectives)
        style_polish.append(
            f"**{lines_str}** (thai_connective_stacking): {len(consecutive_connectives)} consecutive paragraphs open with formulaic Thai connectives."
        )

    # 4. Inline-header list spam (`- **Header:** ...` >= 5 consecutive bullets in patient_facing / clinic_copy)
    if register in ("patient_facing", "clinic_copy", "general_thai"):
        run_lines: List[int] = []
        for lineno, line in body_lines:
            if INLINE_HEADER_BULLET_RE.match(line):
                run_lines.append(lineno)
            else:
                if len(run_lines) >= 5:
                    style_polish.append(
                        f"**L{run_lines[0]}–L{run_lines[-1]}** (inline_header_list_spam): {len(run_lines)} consecutive `- **Header:**` bullets -> convert to natural prose or concise plain bullets."
                    )
                run_lines = []
        if len(run_lines) >= 5:
            style_polish.append(
                f"**L{run_lines[0]}–L{run_lines[-1]}** (inline_header_list_spam): {len(run_lines)} consecutive `- **Header:**` bullets -> convert to natural prose or concise plain bullets."
            )

    # 5. Dual-Language Sentence Complexity Check (English word count + Thai char/clause-stacking)
    en_long_hits: List[str] = []
    th_long_hits: List[str] = []
    for lineno, line in body_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "|", ">", "---")):
            continue
        thai_cnt = len(THAI_CHAR_RE.findall(stripped))
        ascii_cnt = len(ASCII_ALPHA_RE.findall(stripped))
        total_alpha = thai_cnt + ascii_cnt
        if total_alpha < 40:
            continue

        thai_ratio = thai_cnt / total_alpha
        if thai_ratio >= 0.25:
            # Thai / mixed clinical prose:
            # Split multi-sentence Thai paragraphs at citations & Thai sentence transition markers
            plain_line = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", stripped)
            plain_line = re.sub(r"\*\*([^*]+)\*\*", r"\1", plain_line)
            if UNBROKEN_THAI_WALL_RE.search(plain_line):
                th_long_hits.append(f"L{lineno} (unbroken Thai wall >=180 chars without spaces)")
                continue
            segments = [s.strip() for s in THAI_SENTENCE_SPLIT_RE.split(plain_line) if s.strip()]
            for seg in segments:
                seg_conns = THAI_CLAUSE_STACK_RE.findall(seg)
                if len(seg) > 320 and len(seg_conns) >= 4:
                    th_long_hits.append(
                        f"L{lineno} ({len(seg)} chars, {len(seg_conns)} stacked connectors)"
                    )
                    break
        else:
            # English prose: split into sentences and check > 45 words
            for sent in re.split(r"(?<=[.!?])\s+", stripped):
                words = sent.split()
                if len(words) > 45:
                    en_long_hits.append(f"L{lineno} ({len(words)} words)")

    if en_long_hits:
        style_polish.append(
            f"English clause-stacked sentences (>45 words): {len(en_long_hits)} found ({', '.join(en_long_hits[:6])})"
        )
    if th_long_hits:
        style_polish.append(
            f"Thai clause-stacked / unbroken long sentences: {len(th_long_hits)} found ({', '.join(th_long_hits[:6])})"
        )

    # 6. Cross-Lingual Echo Check (Bilingual documents or paired with SOT.md)
    sot_text = ""
    if sot_path and os.path.exists(sot_path):
        with open(sot_path, "r", encoding="utf-8") as sf:
            sot_text = sf.read()

    en_source_text = full_body + "\n" + sot_text
    has_thai_body = len(THAI_CHAR_RE.findall(full_body)) >= 40

    if register == "clinical_academic" and has_thai_body:
        for pair in lexicon.get("cross_lingual_pairs", []):
            en_re = re.compile(pair["en_pattern"], re.I)
            en_match = en_re.search(en_source_text)
            if not en_match:
                continue
            for calque in pair.get("banned_th_calques", []):
                for lineno, line in body_lines:
                    if calque in line:
                        existing_idx = calque_hit_index.get((lineno, calque))
                        if existing_idx is not None:
                            # Enrich existing calque hit with Cross-Lingual Echo context instead of double-counting
                            must_fix[existing_idx] = (
                                must_fix[existing_idx]
                                + f" [Cross-Lingual Echo with `{en_match.group(0)}`]"
                            )
                        else:
                            idx = line.find(calque)
                            snip = make_snippet(line, idx, idx + len(calque))
                            must_fix.append(
                                f"**L{lineno}** [Cross-Lingual Echo: `{en_match.group(0)}` ↔ `{calque}`]: "
                                f"ใช้ `{pair.get('preferred_th', en_match.group(0))}` แทน — *\"{snip}\"*"
                            )
                        break

    # 7. Submission-Ready Structural Anti-AI Guard (External docs only; skips SOT/Playbook/internal notes)
    if submission_ready:
        backtick_lines: List[str] = []
        ascii_cmp_lines: List[str] = []
        wall_lines: List[str] = []
        for lineno, line in body_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("[[FIGURE:"):
                continue
            for m_meta in SUBMISSION_META_LEAK_RE.finditer(line):
                snip = make_snippet(line, m_meta.start(), m_meta.end())
                must_fix.append(
                    f"**L{lineno}** [`{m_meta.group(0)}`] (submission_meta_leak): "
                    f"Remove internal workflow/EC form code from submission prose — *\"{snip}\"*"
                )
            if INLINE_BACKTICK_RE.search(line) and len(THAI_CHAR_RE.findall(line)) >= 10:
                backtick_lines.append(f"L{lineno}")
            if ASCII_CMP_RE.search(line) and len(THAI_CHAR_RE.findall(line)) >= 10:
                ascii_cmp_lines.append(f"L{lineno}")
            if (
                not stripped.startswith(("|", "-", "*", ">", "1.", "2.", "3.", "4.", "5.", "6."))
                and len(stripped) > 750
                and len(THAI_CHAR_RE.findall(stripped)) >= 80
            ):
                wall_lines.append(f"L{lineno} ({len(stripped)} chars)")
        if backtick_lines:
            must_fix.append(
                f"**{', '.join(backtick_lines[:8])}** (submission_backticks): "
                f"Inline Markdown backticks found on {len(backtick_lines)} Thai submission prose line(s) -> write clean plain text."
            )
        if wall_lines:
            style_polish.append(
                f"Overlong Thai submission paragraphs (>750 chars): {len(wall_lines)} found ({', '.join(wall_lines[:6])}) -> split into breathable 4–6 line blocks."
            )
        if ascii_cmp_lines:
            style_polish.append(
                f"ASCII `>=`/`<=` in Thai submission prose: {len(ascii_cmp_lines)} line(s) ({', '.join(ascii_cmp_lines[:6])}) -> use Unicode `≥`/`≤` or LaTeX."
            )

    # Deductions: Must Fix weighted heavily + Style Polish capped so minor polish cannot mask real errors
    must_fix_deduction = min(40, 8 * len(must_fix))
    style_deduction = min(15, 2 * len(style_polish))
    return must_fix, style_polish, must_fix_deduction + style_deduction


def grade_from_score(score: int, must_fix_count: int) -> Tuple[str, str]:
    """Return (Grade, Gate Status). Any 🔴 Must Fix caps grade at C and marks GATE: BLOCKED."""
    if must_fix_count > 0:
        capped_score = min(score, 79)
        grade = "C" if capped_score >= 70 else "F"
        return grade, f"BLOCKED ({must_fix_count} Must-Fix item(s) require resolution before delivery)"
    if score >= 90:
        return "A", "PASS"
    if score >= 80:
        return "B", "PASS (Minor polish recommended)"
    if score >= 70:
        return "C", "PASS WITH WARNINGS"
    return "F", "BLOCKED (Composite score < 70)"


def main() -> int:
    parser = argparse.ArgumentParser(description="4-Pillar Deliverable Auditor (v2.0)")
    parser.add_argument("doc", help="Markdown draft path")
    parser.add_argument("--sot", help="Optional SOT.md path for cohort & cross-lingual triangulation")
    parser.add_argument("--library", help="Optional Literature_Library PDF directory")
    parser.add_argument(
        "--register",
        default="auto",
        choices=["auto", "clinical_academic", "patient_facing", "clinic_copy", "general_thai"],
        help="Audience register mode (default: auto)",
    )
    parser.add_argument("--lexicon", help="Optional path to antislop_lexicon.json")
    parser.add_argument("--skip-net", action="store_true", help="Skip live PubMed/CrossRef API calls")
    parser.add_argument(
        "--fail-on-blocked",
        action="store_true",
        help="Exit with code 2 when Gate status is BLOCKED",
    )
    parser.add_argument(
        "--submission-ready",
        action="store_true",
        help="Force Layer-2 submission-ready structural Anti-AI checks (auto-enabled on Protocol/Manuscript/PIS/CRF/Pitch)",
    )
    parser.add_argument("--out", help="Output report path")
    args = parser.parse_args()

    doc_path = os.path.abspath(args.doc)
    before_hash = sha256_file(doc_path)
    with open(doc_path, "r", encoding="utf-8") as f:
        text = f.read()

    lexicon, lexicon_src = load_lexicon(args.lexicon)
    resolved_register = detect_register(doc_path, text, args.register)

    prose_for_math = strip_code_blocks(text)
    p1, d1 = check_pillar1_citations(text, doc_path, not args.skip_net, args.library)
    p2, d2 = check_pillar2_stats(prose_for_math, args.sot)
    p3, d3 = check_pillar3_latex_si(prose_for_math)
    submission_mode = is_submission_document(doc_path, args.submission_ready)
    p4_must_fix, p4_style, d4 = check_pillar4_antislop(
        text, resolved_register, lexicon, args.sot, submission_ready=submission_mode
    )

    score = max(0, 100 - (d1 + d2 + d3 + d4))
    grade, gate_status = grade_from_score(score, len(p4_must_fix))

    lines = [
        "# 4-Pillar Deliverable Audit Report (v2.0)",
        "",
        f"- **Target**: `{doc_path}`",
        f"- **Register Mode**: `{resolved_register}` (requested: `{args.register}`)",
        f"- **Lexicon SSOT**: `{lexicon_src}`",
        f"- **SHA-256 (Invariance Proof)**: `{before_hash}`",
        f"- **Composite Score**: **{score}/100 (Grade {grade})**",
        f"- **Gate Status**: **{gate_status}**",
        "",
        "## Pillar 1: Citation & Claim Grounding",
        *(f"- {x}" for x in (p1 or ["PASS — Zero orphan/uncited references."])),
        "",
        "## Pillar 2: Statistical & SOT Triangulation",
        *(f"- {x}" for x in (p2 or ["PASS — No p-value, subgroup arithmetic, percentage, or EPV issues."])),
        "",
        "## Pillar 3: LaTeX & SI Unit Invariance",
        *(f"- {x}" for x in (p3 or ["PASS — Balanced math delimiters and spaced SI units."])),
        "",
        f"## Pillar 4: Anti-Slop & Register Rigor (`{resolved_register}`)",
        "",
        f"### 🔴 Critical / Must Fix ({len(p4_must_fix)})",
        *(f"- {x}" for x in (p4_must_fix or ["PASS — Zero critical calques, over-claims, unexplained patient jargon, or cross-lingual mismatches."])),
        "",
        f"### 🟡 Style Polish ({len(p4_style)})",
        *(f"- {x}" for x in (p4_style or ["PASS — Zero AI filler lexicon, structural translationese, em-dash, or clause-stacking alerts."])),
    ]

    out_path = args.out or os.path.join(os.path.dirname(doc_path), "deliverable_audit_report.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    after_hash = sha256_file(doc_path)
    assert before_hash == after_hash, "Source file hash changed during read-only audit!"
    print(
        f"Audit complete [{resolved_register}]: {score}/100 (Grade {grade} | {gate_status}) "
        f"[MustFix={len(p4_must_fix)}, Style={len(p4_style)}] -> {out_path}"
    )
    if args.fail_on_blocked and gate_status.startswith("BLOCKED"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
