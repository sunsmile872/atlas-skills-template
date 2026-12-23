#!/usr/bin/env python3
"""Reusable DOCX builder for textbook-study (converts cleanly to native Google Doc).
Provides Sarabun Navy/Teal/Amber styling, recursive inline markdown parser (zero stray backticks),
240-DPI optimized image embedding with 'ดูจุดนี้ในรูป:' cue, compact QR + visible clickable URL strips,
auto-synced Master Links Table, and automated integrity audit."""
import os
import re
from PIL import Image
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

NAVY = RGBColor(0x0F, 0x22, 0x3D)
TEAL = RGBColor(0x0E, 0x77, 0x7C)
AMBER = RGBColor(0x9A, 0x4E, 0x00)
RED_YT = RGBColor(0x8B, 0x1E, 0x1E)
TEXT = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x52, 0x65, 0x7A)
FONT_NAME = "Sarabun"
MONO_FONT = "Courier New"


def _set_run_font(run, font_name=FONT_NAME, size_pt=10.2, bold=False, italic=False, color=TEXT):
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), font_name)


def _add_hyperlink(paragraph, text, url, color_hex="0E777C", bold=True, size_pt=9.2):
    r_id = paragraph.part.relate_to(url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hl = OxmlElement("w:hyperlink")
    hl.set(qn("r:id"), r_id)
    nr = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), FONT_NAME)
    rPr.append(rFonts)
    c = OxmlElement("w:color"); c.set(qn("w:val"), color_hex); rPr.append(c)
    sz = OxmlElement("w:sz"); sz.set(qn("w:val"), str(int(size_pt * 2))); rPr.append(sz)
    szCs = OxmlElement("w:szCs"); szCs.set(qn("w:val"), str(int(size_pt * 2))); rPr.append(szCs)
    if bold:
        rPr.append(OxmlElement("w:b"))
    u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
    nr.append(rPr)
    t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = text
    nr.append(t)
    hl.append(nr)
    paragraph._p.append(hl)


def _add_rich_text(p, md_text: str, size_pt=10.1, default_color=TEXT, force_bold=False, force_italic=False):
    pattern = re.compile(r"(\*\*.*?\*\*|`[^`]+`|\*[^*]+\*)")
    for part in pattern.split(md_text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            _add_rich_text(p, part[2:-2], size_pt, default_color, True, force_italic)
        elif part.startswith("*") and part.endswith("*"):
            _add_rich_text(p, part[1:-1], size_pt, default_color, force_bold, True)
        elif part.startswith("`") and part.endswith("`"):
            r = p.add_run(part[1:-1])
            _set_run_font(r, MONO_FONT, size_pt - 0.5, force_bold, force_italic, TEAL)
        else:
            r = p.add_run(part)
            _set_run_font(r, FONT_NAME, size_pt, force_bold, force_italic, default_color)


def _set_shading(cell, fill_hex: str):
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_borders(table, color="CBD5E1", sz="4", val="single"):
    table._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    ))


def _set_margins(cell, top=65, bottom=65, left=100, right=100):
    cell._tc.get_or_add_tcPr().append(parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/><w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/><w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    ))


def _set_col_widths(table, widths_in):
    table.autofit = False
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
    tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{int(sum(widths_in)*1440)}" w:type="dxa"/>'))
    for row in table.rows:
        for i, w in enumerate(widths_in):
            tcPr = row.cells[i]._tc.get_or_add_tcPr()
            for old in tcPr.findall(qn("w:tcW")):
                tcPr.remove(old)
            tcPr.append(parse_xml(f'<w:tcW {nsdecls("w")} w:w="{int(w*1440)}" w:type="dxa"/>'))


class StudyDoc:
    def __init__(self, crops_dir: str, qr_dir: str = "", opt_dir: str = "", usable_w: float = 6.91):
        self.crops_dir = crops_dir
        self.qr_dir = qr_dir
        self.opt_dir = opt_dir or os.path.join(os.path.dirname(crops_dir), "gdoc_imgs_opt")
        os.makedirs(self.opt_dir, exist_ok=True)
        self.usable_w = usable_w
        self.media_links = []
        self.doc = Document()

        sec = self.doc.sections[0]
        sec.page_width = Inches(8.27)
        sec.page_height = Inches(11.69)
        sec.top_margin = Inches(0.58)
        sec.bottom_margin = Inches(0.58)
        sec.left_margin = Inches(0.68)
        sec.right_margin = Inches(0.68)

        normal = self.doc.styles["Normal"]
        normal.font.name = FONT_NAME
        normal.font.size = Pt(10.2)
        normal.font.color.rgb = TEXT
        normal.paragraph_format.space_after = Pt(3.5)
        normal.paragraph_format.line_spacing = 1.24

        for lvl, sz, col, sb, sa in [
            ("Title", 17.5, NAVY, 0, 5),
            ("Heading 2", 13.5, NAVY, 13, 4),
            ("Heading 3", 10.9, TEAL, 9, 2.5),
        ]:
            st = self.doc.styles[lvl]
            st.font.name = FONT_NAME
            st.font.size = Pt(sz)
            st.font.bold = True
            st.font.color.rgb = col
            st.paragraph_format.space_before = Pt(sb)
            st.paragraph_format.space_after = Pt(sa)
            st.paragraph_format.keep_with_next = True

    def _opt_img(self, src_path: str, max_w: int = 1280) -> str:
        dst = os.path.join(self.opt_dir, os.path.basename(src_path))
        if not os.path.exists(dst) or os.path.getmtime(src_path) > os.path.getmtime(dst):
            im = Image.open(src_path).convert("RGB")
            if im.width > max_w:
                im = im.resize((max_w, int(im.height * (max_w / im.width))), Image.Resampling.LANCZOS)
            im.save(dst, optimize=True)
        return dst

    def title(self, text: str, subtitle_md: str = ""):
        p = self.doc.add_paragraph(style="Title")
        r = p.add_run(text)
        _set_run_font(r, FONT_NAME, 16.5, bold=True, color=NAVY)
        if subtitle_md:
            self.para(subtitle_md, space_after=5, size_pt=9.8, color=MUTED)

    def h2(self, text: str):
        p = self.doc.add_paragraph(style="Heading 2")
        r = p.add_run(text)
        _set_run_font(r, FONT_NAME, 13.5, bold=True, color=NAVY)
        p._p.get_or_add_pPr().append(parse_xml(
            f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="2" w:color="CBD5E1"/></w:pBdr>'
        ))

    def h3(self, text: str):
        p = self.doc.add_paragraph(style="Heading 3")
        r = p.add_run(text)
        _set_run_font(r, FONT_NAME, 10.9, bold=True, color=TEAL)

    def para(self, md_text: str, space_after=3.5, size_pt=10.1, color=TEXT):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.24
        _add_rich_text(p, md_text, size_pt=size_pt, default_color=color)

    def bullet(self, md_text: str, size_pt=9.95):
        p = self.doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2.0)
        p.paragraph_format.line_spacing = 1.22
        _add_rich_text(p, md_text, size_pt=size_pt)

    def callout(self, title: str, md_body: str, bg="EEF7F7", border="0E777C", title_color=TEAL):
        tbl = self.doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = tbl.cell(0, 0)
        _set_shading(c, bg)
        _set_margins(c, top=75, bottom=75, left=145, right=125)
        c._tc.get_or_add_tcPr().append(parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
            f'<w:left w:val="single" w:sz="18" w:space="0" w:color="{border}"/>'
            f'</w:tcBorders>'
        ))
        _set_col_widths(tbl, [self.usable_w])
        p = c.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.22
        rt = p.add_run(title + ": ")
        _set_run_font(rt, FONT_NAME, 9.7, bold=True, color=title_color)
        _add_rich_text(p, md_body, size_pt=9.7)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(3)

    def table_md(self, headers, rows, col_widths=None, font_pt=9.0):
        tbl = self.doc.add_table(rows=1 + len(rows), cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_borders(tbl, color="CBD5E1", sz="4")
        for ci, ht in enumerate(headers):
            cell = tbl.rows[0].cells[ci]
            _set_shading(cell, "ECEFF3")
            _set_margins(cell, top=65, bottom=65, left=90, right=90)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.16
            _set_run_font(p.add_run(ht), FONT_NAME, font_pt, bold=True, color=NAVY)
        for ri, row_data in enumerate(rows):
            for ci, val in enumerate(row_data):
                cell = tbl.rows[ri + 1].cells[ci]
                if ri % 2 == 1:
                    _set_shading(cell, "F8FAFC")
                _set_margins(cell, top=55, bottom=55, left=90, right=90)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
                p = cell.paragraphs[0]; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.19
                _add_rich_text(p, val, size_pt=font_pt)
        if col_widths:
            _set_col_widths(tbl, col_widths)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(3.5)

    def fig(self, fn: str, look_note: str, width_in=5.3, max_h_in=3.8, label_color=TEAL, label_prefix="ดูจุดนี้ในรูป"):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.keep_with_next = True
        img_path = self._opt_img(os.path.join(self.crops_dir, fn))
        im = Image.open(img_path)
        ratio = im.height / im.width
        w = min(width_in, max_h_in / ratio) if ratio > 0 else width_in
        p.add_run().add_picture(img_path, width=Inches(w))

        cp = self.doc.add_paragraph()
        cp.paragraph_format.space_before = Pt(0)
        cp.paragraph_format.space_after = Pt(4)
        cp.paragraph_format.line_spacing = 1.18
        _set_run_font(cp.add_run(f"{label_prefix}: "), FONT_NAME, 8.9, bold=True, color=label_color)
        _add_rich_text(cp, look_note, size_pt=8.9, default_color=MUTED)

    def fig_ext(self, fn: str, source_tag: str, look_note: str, width_in=5.0, max_h_in=3.4):
        self.fig(fn, look_note, width_in=width_in, max_h_in=max_h_in, label_color=AMBER, label_prefix=f"[เสริมนอก · {source_tag}] ดูจุดนี้ในรูป")

    def slim_qr(self, qr_fn: str, url: str, badge: str, title: str, cue: str, kind="drive"):
        src_lbl = "YouTube Teaching" if kind == "yt" else "Google Drive"
        self.media_links.append((badge, title, src_lbl, url, kind))
        bg = "FFF7F7" if kind == "yt" else "F2FAFA"
        bcol = "C97A7A" if kind == "yt" else "7DBCB8"
        tcol = RED_YT if kind == "yt" else TEAL
        lhex = "8B1E1E" if kind == "yt" else "0E777C"
        tbl = self.doc.add_table(rows=1, cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_borders(tbl, color=bcol, sz="4")
        c0, c1 = tbl.rows[0].cells[0], tbl.rows[0].cells[1]
        _set_shading(c0, "FFFFFF"); _set_shading(c1, bg)
        _set_margins(c0, top=30, bottom=30, left=35, right=35)
        _set_margins(c1, top=38, bottom=38, left=95, right=90)
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        pq = c0.paragraphs[0]; pq.alignment = WD_ALIGN_PARAGRAPH.CENTER; pq.paragraph_format.space_after = Pt(0)
        pq.add_run().add_picture(os.path.join(self.qr_dir, qr_fn), width=Inches(0.56))
        pt = c1.paragraphs[0]; pt.paragraph_format.space_after = Pt(1.5); pt.paragraph_format.line_spacing = 1.18
        _set_run_font(pt.add_run(f"{badge}  "), FONT_NAME, 8.5, bold=True, color=tcol)
        _add_hyperlink(pt, title, url, color_hex=lhex, bold=True, size_pt=9.1)
        _set_run_font(pt.add_run(f" — {cue}"), FONT_NAME, 8.4, color=MUTED)
        pu = c1.add_paragraph(); pu.paragraph_format.space_after = Pt(0); pu.paragraph_format.line_spacing = 1.12
        _set_run_font(pu.add_run("ลิงก์: "), FONT_NAME, 7.4, bold=True, color=MUTED)
        _add_hyperlink(pu, url, url, color_hex=lhex, bold=False, size_pt=7.3)
        _set_col_widths(tbl, [0.74, self.usable_w - 0.74])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(3.5)

    def links_table(self, heading_prefix="ตารางรวมลิงก์ไฟล์เสียง & วิดีโอทั้งหมด"):
        if not self.media_links:
            return
        self.h3(f"{heading_prefix} ({len(self.media_links)} รายการ)")
        ltbl = self.doc.add_table(rows=1 + len(self.media_links), cols=4)
        ltbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_borders(ltbl, color="CBD5E1", sz="4")
        for ci, ht in enumerate(["รหัส", "หัวข้อ / คลิป", "แหล่งที่มา", "ลิงก์ URL (คลิกหรือคัดลอกได้)"]):
            cell = ltbl.rows[0].cells[ci]
            _set_shading(cell, "ECEFF3")
            _set_margins(cell, top=55, bottom=55, left=75, right=75)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]; p.paragraph_format.space_after = Pt(0)
            _set_run_font(p.add_run(ht), FONT_NAME, 8.1, bold=True, color=NAVY)
        for ri, (badge, title, src_lbl, url, kind) in enumerate(self.media_links):
            row = ltbl.rows[ri + 1]
            lhex = "8B1E1E" if kind == "yt" else "0E777C"
            for ci in range(4):
                cell = row.cells[ci]
                if ri % 2 == 1:
                    _set_shading(cell, "F8FAFC")
                _set_margins(cell, top=42, bottom=42, left=70, right=70)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p0 = row.cells[0].paragraphs[0]; p0.paragraph_format.space_after = Pt(0)
            _set_run_font(p0.add_run(badge), FONT_NAME, 7.6, bold=True, color=RED_YT if kind == "yt" else TEAL)
            p1 = row.cells[1].paragraphs[0]; p1.paragraph_format.space_after = Pt(0)
            _set_run_font(p1.add_run(title), FONT_NAME, 7.7, bold=True, color=TEXT)
            p2 = row.cells[2].paragraphs[0]; p2.paragraph_format.space_after = Pt(0)
            _set_run_font(p2.add_run(src_lbl), FONT_NAME, 7.4, color=MUTED)
            p3 = row.cells[3].paragraphs[0]; p3.paragraph_format.space_after = Pt(0); p3.paragraph_format.line_spacing = 1.12
            _add_hyperlink(p3, url, url, color_hex=lhex, bold=False, size_pt=6.7)
        _set_col_widths(ltbl, [1.05, 1.98, 0.90, self.usable_w - 3.93])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(4)

    def reference(self, text: str):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        _set_run_font(p.add_run(text), FONT_NAME, 8.5, italic=True, color=MUTED)

    def save_and_audit(self, out_path: str) -> dict:
        self.doc.save(out_path)
        check = Document(out_path)
        texts = [p.text for p in check.paragraphs]
        for t in check.tables:
            for r in t.rows:
                for c in r.cells:
                    texts.append(c.text)
        joined = "\n".join(texts)
        vis_urls = re.findall(r"https://[^\s]+", joined)
        stats = {
            "path": out_path,
            "size_mb": round(os.path.getsize(out_path) / (1024 * 1024), 2),
            "backticks": joined.count("`"),
            "double_stars": joined.count("**"),
            "visible_urls": len(vis_urls),
            "unique_urls": len(set(vis_urls)),
            "inline_shapes": len(check.inline_shapes),
        }
        assert stats["backticks"] == 0, f"Raw backticks found: {stats['backticks']}"
        assert stats["double_stars"] == 0, f"Raw ** found: {stats['double_stars']}"
        return stats
