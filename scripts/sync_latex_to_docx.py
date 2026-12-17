# -*- coding: utf-8 -*-
"""
ĐỒNG BỘ TOÀN BỘ KHÓA LUẬN TỪ LATEX (thesis-latex/) SANG WORD (docs/KHOA_LUAN_TOT_NGHIEP_TOAN_VAN.docx)
- Lấy nguyên văn nội dung từ bia/*.tex, noi-dung/**/*.tex, thong-tin.tex
- Giải mã chuẩn xác số hiệu Chương/Mục/Bảng/Hình/Phương trình/Tài liệu tham khảo từ main.aux, main.toc, main.lot, main.lof, main.bbl
- Tuân thủ quy chuẩn trình bày HUET (1967/HD-ĐHH): A4, lề 3-3-3-2 cm, Times New Roman 13pt, dãn dòng 1.5, thụt dòng 1cm.
"""
import io
import os
import re
import sys
from pathlib import Path
from PIL import Image

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import docx
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml, OxmlElement
from docx.oxml.ns import nsdecls, qn

ROOT_DIR = Path(__file__).resolve().parent.parent
TEX_DIR = ROOT_DIR / "thesis-latex"
OUT_DOCX = ROOT_DIR / "docs" / "KHOA_LUAN_TOT_NGHIEP_TOAN_VAN.docx"

BLACK = RGBColor(0, 0, 0)
TEXT_WIDTH_INCHES = 6.26  # A4 (21cm) - Left(3cm) - Right(2cm) = 16cm ≈ 6.299 in


# =============================================================================
# 1. NẠP DỮ LIỆU THAM CHIẾU TỪ LATEX BUILD (AUX / TOC / LOT / LOF / BBL)
# =============================================================================
def parse_balanced_arg(s: str, pos: int):
    """Đọc 1 cặp ngoặc {...} cân bằng bắt đầu từ s[pos] == '{'."""
    if pos >= len(s) or s[pos] != "{":
        return "", pos
    depth = 0
    start = pos + 1
    i = pos
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in "{}":
            i += 2
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    return s[start:], len(s)


def load_macros():
    macros = {}
    txt = (TEX_DIR / "thong-tin.tex").read_text(encoding="utf-8")
    for m in re.finditer(r"\\newcommand\{\\([a-zA-Z]+)\}\{", txt):
        name = m.group(1)
        val, _ = parse_balanced_arg(txt, m.end() - 1)
        macros[name] = val
    return macros


def load_aux_labels_and_cites():
    labels = {}
    cites = {}
    for aux_path in [TEX_DIR / "main.aux"] + list((TEX_DIR / "bia").glob("*.aux")) + list((TEX_DIR / "noi-dung").rglob("*.aux")):
        if not aux_path.exists():
            continue
        txt = aux_path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}\{([^}]*)\}", txt):
            lbl, num, pg = m.group(1), m.group(2), m.group(3)
            # Clean latex formatting inside label num if any
            num = re.sub(r"\\text\s*\{([^}]*)\}", r"\1", num)
            labels[lbl] = (num.strip(), pg.strip())
        for m in re.finditer(r"\\bibcite\{([^}]+)\}\{([^}]+)\}", txt):
            cites[m.group(1)] = m.group(2).strip()
    return labels, cites


def parse_toc_list(file_path: Path):
    """Phân tích main.toc / main.lot / main.lof -> list[(kind, num, title, page)]."""
    if not file_path.exists():
        return []
    txt = file_path.read_text(encoding="utf-8")
    entries = []
    idx = 0
    while True:
        pos = txt.find(r"\contentsline", idx)
        if pos == -1:
            break
        p = pos + len(r"\contentsline")
        while p < len(txt) and txt[p].isspace():
            p += 1
        kind, p = parse_balanced_arg(txt, p)
        while p < len(txt) and txt[p].isspace():
            p += 1
        raw_title, p = parse_balanced_arg(txt, p)
        while p < len(txt) and txt[p].isspace():
            p += 1
        page, p = parse_balanced_arg(txt, p)
        idx = p

        num = ""
        title = raw_title
        m_num = re.match(r"\\numberline\s*\{([^}]*)\}\s*(.*)", raw_title, re.S)
        if m_num:
            num = m_num.group(1).strip()
            title = m_num.group(2).strip()
        title = re.sub(r"\\ignorespaces\s*", "", title).strip()
        entries.append((kind, num, title, page.strip()))
    return entries


def strip_command_with_args(s: str, cmd_names: list, n_args: int = 1) -> str:
    """Xóa sạch \\cmd{...}{...} kể cả khi có ngoặc lồng nhau, hỗ trợ tiền tố * và tùy chọn [...]."""
    out = s
    for cmd in cmd_names:
        pat = re.compile(rf"\\{cmd}\*?(?:\[[^\]]*\])?(?=\s|\{{|[^a-zA-Z])")
        while True:
            m = pat.search(out)
            if not m:
                break
            pos = m.end()
            for _ in range(n_args):
                while pos < len(out) and out[pos].isspace():
                    pos += 1
                if pos < len(out) and out[pos] == "{":
                    _, pos = parse_balanced_arg(out, pos)
                else:
                    break
            out = out[:m.start()] + out[pos:]
    return out


def strip_latex_comments(tex: str) -> str:
    out_lines = []
    for line in tex.splitlines():
        res = []
        i = 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                res.append(line[i:i+2])
                i += 2
                continue
            if line[i] == "%":
                break
            res.append(line[i])
            i += 1
        out_lines.append("".join(res))
    return "\n".join(out_lines)


def expand_macros(tex: str, macros: dict) -> str:
    for k, v in macros.items():
        # Thay cả \macro\ lẫn \macro (đứng trước ký tự không phải chữ cái)
        tex = re.sub(rf"\\{k}\\\s+", v + " ", tex)
        tex = re.sub(rf"\\{k}(?![a-zA-Z])", lambda _, val=v: val, tex)
    return tex


# =============================================================================
# 2. XỬ LÝ INLINE LATEX & TOÁN HỌC SANG TEXT / RUNS ĐẸP
# =============================================================================
MATH_SYMBOLS = [
    (r"\\mathbb\{R\}", "R"),
    (r"\\mathbf\{([^}]*)\}", r"\1"),
    (r"\\mathcal\{([A-Za-z])\}", r"\1"),
    (r"\\text\s*\{([^}]*)\}", r"\1"),
    (r"\\textbf\s*\{([^}]*)\}", r"\1"),
    (r"\\textit\s*\{([^}]*)\}", r"\1"),
    (r"\\texttt\s*\{([^}]*)\}", r"\1"),
    (r"\\hat\{([^}]*)\}", r"\1̂"),
    (r"\\sqrt\{([^}]*)\}", r"√(\1)"),
    (r"\\arcsin", "arcsin"),
    (r"\\sin", "sin"),
    (r"\\cos", "cos"),
    (r"\\log", "log"),
    (r"\\max", "max"),
    (r"\\min", "min"),
    (r"\\arg", "arg"),
    (r"\\iff", "⟺"),
    (r"\\rightarrow", "→"),
    (r"\\to(?![a-zA-Z])", "→"),
    (r"\\uparrow", "↑"),
    (r"\\downarrow", "↓"),
    (r"\\approx", "≈"),
    (r"\\le(?![a-zA-Z])", "≤"),
    (r"\\ge(?![a-zA-Z])", "≥"),
    (r"\\neq", "≠"),
    (r"\\\|", "‖"),
    (r"\\times", "×"),
    (r"\\cdot", "·"),
    (r"\\in(?![a-zA-Z])", "∈"),
    (r"\\subseteq", "⊆"),
    (r"\\circ", "°"),
    (r"\\phi", "φ"),
    (r"\\lambda", "λ"),
    (r"\\Delta", "Δ"),
    (r"\\kappa", "κ"),
    (r"\\tau", "τ"),
    (r"\\dots", "…"),
    (r"\\qquad", "  "),
    (r"\\quad", " "),
    (r"\\;", " "),
    (r"\\,", ""),
    (r"\\ ", " "),
    (r"\\left\b", ""),
    (r"\\right\b", ""),
]


def clean_math_expr(expr: str) -> str:
    s = expr.strip()
    # Xử lý \frac{a}{b} (lặp tối đa 3 lần cho biểu thức lồng)
    for _ in range(3):
        idx = s.find(r"\frac")
        if idx == -1:
            break
        p = idx + 5
        while p < len(s) and s[p].isspace():
            p += 1
        num, p = parse_balanced_arg(s, p)
        while p < len(s) and s[p].isspace():
            p += 1
        den, p = parse_balanced_arg(s, p)
        s = s[:idx] + f"({num}) / ({den})" + s[p:]

    # Xử lý các ký hiệu toán
    for pat, rep in MATH_SYMBOLS:
        s = re.sub(pat, rep, s)
    s = s.replace(r"\_", "_").replace(r"\%", "%").replace(r"\&", "&")
    # Xóa dấu {} bọc phần thập phân như 1{,}5 -> 1,5
    s = re.sub(r"\{,\}", ",", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def latex_to_plain_text(s: str, labels: dict, cites: dict) -> str:
    """Chuyển đoạn text LaTeX (ngoài inline style runs) thành văn bản sạch để đo hoặc dùng cho caption/TOC."""
    s = s.replace(r"\allowbreak", "").replace(r"\-", "")
    s = re.sub(r"~", " ", s)
    s = re.sub(r"\\ref\{([^}]+)\}", lambda m: labels.get(m.group(1), (m.group(1), ""))[0], s)
    def _cite_rep(m):
        keys = [k.strip() for k in m.group(1).split(",")]
        nums = [cites.get(k, k) for k in keys]
        return "[" + ", ".join(nums) + "]"
    s = re.sub(r"\\cite\{([^}]+)\}", _cite_rep, s)
    s = re.sub(r"\\url\{([^}]+)\}", r"\1", s)
    s = s.replace("``", '"').replace("''", '"')
    s = s.replace("---", "—").replace("--", "–")
    s = s.replace(r"\%", "%").replace(r"\&", "&").replace(r"\_", "_").replace(r"\$", "$")
    s = re.sub(r"\\dots", "…", s)
    s = re.sub(r"\\times", "×", s)
    s = re.sub(r"\\approx", "≈", s)
    s = re.sub(r"\\le(?![a-zA-Z])", "≤", s)
    s = re.sub(r"\\ge(?![a-zA-Z])", "≥", s)
    s = re.sub(r"\\uparrow", "↑", s)
    s = re.sub(r"\\downarrow", "↓", s)
    # Rút trích nội dung của \textbf, \textit, \emph, \texttt, \itshape
    for _ in range(4):
        s_new = re.sub(r"\\(?:textbf|textit|emph|texttt|text|ignorespaces|underline)\s*\{([^{}]*)\}", r"\1", s)
        s_new = re.sub(r"\{\\itshape\s+([^{}]*)\}", r"\1", s_new)
        s_new = re.sub(r"\{\\em\s+([^{}]*)\}", r"\1", s_new)
        if s_new == s:
            break
        s = s_new
    # Clean inline math $...$
    s = re.sub(r"\$([^$]+)\$", lambda m: clean_math_expr(m.group(1)), s)
    s = re.sub(r"[{}]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def add_formatted_runs(p, raw_text: str, labels: dict, cites: dict, base_size=13, base_bold=False, base_italic=False):
    """Phân tích text có chứa \textbf, \textit, \texttt, $...$ để thêm các run giữ đúng đậm/nghiêng/chỉ số trên-dưới."""
    s = raw_text.replace(r"\allowbreak", "").replace("~", " ").replace(r"\newline", "\n").replace(r"\quad", "    ")
    s = re.sub(r"\\ref\{([^}]+)\}", lambda m: labels.get(m.group(1), (m.group(1), ""))[0], s)
    def _cite_rep(m):
        keys = [k.strip() for k in m.group(1).split(",")]
        return "[" + ", ".join(cites.get(k, k) for k in keys) + "]"
    s = re.sub(r"\\cite\{([^}]+)\}", _cite_rep, s)
    s = re.sub(r"\\url\{([^}]+)\}", r"\1", s)
    s = re.sub(r"\\(?:footnotesize|small|normalsize|singlespacing|noindent|ignorespaces)\b\s*", "", s)
    s = s.replace("``", '"').replace("''", '"').replace("---", "—").replace("--", "–")
    s = s.replace(r"\%", "%").replace(r"\&", "&").replace(r"\_", "_").replace(r"\$", "$")
    s = s.replace(r"\{", "{").replace(r"\}", "}")
    s = s.replace("{,}", ",")
    s = re.sub(r"\\dots", "…", s)

    def emit(txt, bold=False, italic=False, sup=False, sub=False, font_name="Times New Roman"):
        if not txt:
            return
        r = p.add_run(txt)
        r.font.name = font_name
        r.font.size = Pt(base_size)
        r.font.color.rgb = BLACK
        r.font.bold = base_bold or bold
        r.font.italic = base_italic or italic
        if sup:
            r.font.superscript = True
        if sub:
            r.font.subscript = True

    def emit_math(math_str):
        cleaned = clean_math_expr(math_str)
        # Tách chỉ số trên ^{...} / ^x và chỉ số dưới _{...} / _x (tránh tách _ trong tên cạnh như NEAR_BY)
        pos = 0
        # Chỉ chuyển sub/sup khi không nằm trong tên chữ hoa kiểu NEAR_BY
        token_re = re.compile(r"(\^\{[^}]+\}|\^[A-Za-z0-9\+\-\*]|_\{[^}]+\}|(?<![A-Z])_[a-z0-9A-Z])")
        for m in token_re.finditer(cleaned):
            if m.start() > pos:
                emit(cleaned[pos:m.start()].replace("{", "").replace("}", ""), italic=False)
            tok = m.group(0)
            is_sup = tok.startswith("^")
            val = tok[1:].strip("{}")
            emit(val, sup=is_sup, sub=not is_sup)
            pos = m.end()
        if pos < len(cleaned):
            emit(cleaned[pos:].replace("{", "").replace("}", ""))

    def walk(seg, bold=False, italic=False):
        i = 0
        n = len(seg)
        buf = []

        def flush_buf():
            if buf:
                emit("".join(buf), bold=bold, italic=italic)
                buf.clear()

        while i < n:
            if seg[i] == "$":
                j = seg.find("$", i + 1)
                if j != -1:
                    flush_buf()
                    emit_math(seg[i + 1:j])
                    i = j + 1
                    continue
            m_cmd = re.match(r"\\(textbf|textit|emph|texttt)\s*\{", seg[i:])
            if m_cmd:
                flush_buf()
                cmd = m_cmd.group(1)
                inner, next_pos = parse_balanced_arg(seg, i + m_cmd.end() - 1)
                walk(
                    inner,
                    bold=bold or (cmd == "textbf"),
                    italic=italic or (cmd in ("textit", "emph")),
                )
                i = next_pos
                continue
            buf.append(seg[i])
            i += 1
        flush_buf()

    walk(s)


# =============================================================================
# 3. HELPER ĐỊNH DẠNG WORD CHUẨN HUET (1967/HD-ĐHH)
# =============================================================================
def set_huet_margins(sec, top_cm=3.0, bot_cm=3.0, left_cm=3.0, right_cm=2.0):
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(top_cm)
    sec.bottom_margin = Cm(bot_cm)
    sec.left_margin = Cm(left_cm)
    sec.right_margin = Cm(right_cm)


def add_page_border(sec, sz="12"):
    sectPr = sec._sectPr
    pgBorders = parse_xml(
        f'<w:pgBorders {nsdecls("w")} w:offsetFrom="page">'
        f'  <w:top w:val="single" w:sz="{sz}" w:space="24" w:color="000000"/>'
        f'  <w:left w:val="single" w:sz="{sz}" w:space="24" w:color="000000"/>'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="24" w:color="000000"/>'
        f'  <w:right w:val="single" w:sz="{sz}" w:space="24" w:color="000000"/>'
        f'</w:pgBorders>'
    )
    sectPr.append(pgBorders)


def set_section_page_numbering(sec, fmt="decimal", start=None):
    """Đặt định dạng số trang ('lowerRoman' hoặc 'decimal') và chân trang căn giữa."""
    sectPr = sec._sectPr
    # Xóa pgNumType cũ nếu có
    for old in sectPr.xpath("w:pgNumType"):
        sectPr.remove(old)
    start_attr = f' w:start="{start}"' if start is not None else ""
    pgNum = parse_xml(f'<w:pgNumType {nsdecls("w")} w:fmt="{fmt}"{start_attr}/>')
    sectPr.append(pgNum)

    sec.footer.is_linked_to_previous = False
    fp = sec.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = fp.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(12)
    fld1 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="begin"/>')
    instr = parse_xml(f'<w:instrText {nsdecls("w")} xml:space="preserve"> PAGE </w:instrText>')
    fld2 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="separate"/>')
    fld3 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="end"/>')
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    run._r.append(fld3)


def clear_footer(sec):
    sec.footer.is_linked_to_previous = False
    for p in sec.footer.paragraphs:
        p.text = ""


def set_booktabs_borders(table):
    tblPr = table._element.xpath("w:tblPr")
    if tblPr:
        borders = parse_xml(f'''
            <w:tblBorders {nsdecls("w")}>
                <w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>
                <w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>
                <w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>
                <w:insideV w:val="none"/>
                <w:left w:val="none"/>
                <w:right w:val="none"/>
            </w:tblBorders>
        ''')
        tblPr[0].append(borders)


def set_borderless_table(table):
    tblPr = table._element.xpath("w:tblPr")
    if tblPr:
        borders = parse_xml(f'''
            <w:tblBorders {nsdecls("w")}>
                <w:top w:val="none"/>
                <w:bottom w:val="none"/>
                <w:insideH w:val="none"/>
                <w:insideV w:val="none"/>
                <w:left w:val="none"/>
                <w:right w:val="none"/>
            </w:tblBorders>
        ''')
        tblPr[0].append(borders)


def get_image_stream(path: Path):
    with Image.open(path) as img:
        if img.mode in ("RGBA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return buf, img.size


def add_body_p(doc, text, labels, cites, indent_cm=1.0, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_before=0, space_after=6, size=13, line_spacing=1.5):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = line_spacing
    if indent_cm > 0:
        p.paragraph_format.first_line_indent = Cm(indent_cm)
    add_formatted_runs(p, text, labels, cites, base_size=size)
    return p


def add_level1_heading(doc, text, space_before=12, space_after=10, page_break=True):
    if page_break:
        doc.add_page_break()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.3
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(16)
    r.font.bold = True
    r.font.color.rgb = BLACK
    return p


def add_sec_heading(doc, text, level=2):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.line_spacing = 1.3
    if level == 2:
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        size, bold, italic = 14, True, True
    elif level == 3:
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(3)
        size, bold, italic = 13, True, True
    else:
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        size, bold, italic = 13, False, True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = BLACK
    return p


def add_dot_leader_row(doc, prefix: str, title: str, page: str, indent_cm=0.0, bold=False, italic=False, size=12):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.3
    if indent_cm > 0:
        p.paragraph_format.left_indent = Cm(indent_cm)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_WIDTH_INCHES), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    label_txt = f"{prefix}   {title}" if prefix else title
    r1 = p.add_run(label_txt)
    r1.font.name = "Times New Roman"
    r1.font.size = Pt(size)
    r1.font.bold = bold
    r1.font.italic = italic
    r1.font.color.rgb = BLACK

    r_tab = p.add_run(f"\t{page}")
    r_tab.font.name = "Times New Roman"
    r_tab.font.size = Pt(size)
    r_tab.font.bold = bold
    r_tab.font.color.rgb = BLACK
    return p


# =============================================================================
# 4. PARSER CÁC BLOCK LATEX TRONG THÂN BÀI & BẢNG / HÌNH / PHƯƠNG TRÌNH
# =============================================================================
def parse_table_rows(body_str: str):
    """Tách các hàng và ô trong tabular / tabularx / longtable."""
    lines = []
    # Xóa các directive cấu trúc bảng trước khi tách \\
    cleaned = body_str
    for pat in [
        r"\\endfirsthead", r"\\endhead", r"\\endfoot", r"\\endlastfoot",
        r"\\hline", r"\\toprule", r"\\midrule", r"\\bottomrule",
    ]:
        cleaned = re.sub(pat, "", cleaned)

    # Tách theo \\ (lưu ý bỏ dòng \\multicolumn{...}{c}{... (Tiếp theo)} của longtable header lặp)
    raw_rows = re.split(r"\\\\(?:\[[^\]]*\])?", cleaned)
    for row in raw_rows:
        r_trim = row.strip()
        if not r_trim:
            continue
        if "Tiếp theo" in r_trim and r"\multicolumn" in r_trim:
            continue
        # Tách ô theo & không bị escape
        cells = []
        cur = []
        i = 0
        depth = 0
        while i < len(r_trim):
            ch = r_trim[i]
            if ch == "\\" and i + 1 < len(r_trim) and r_trim[i + 1] in "{}&":
                cur.append(r_trim[i:i+2])
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif ch == "&" and depth == 0:
                cells.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            cur.append(ch)
            i += 1
        cells.append("".join(cur).strip())
        if any(c for c in cells):
            lines.append(cells)
    return lines


def render_table_block(doc, raw_block: str, labels: dict, cites: dict, table_counter_ref: list, prefix_str: str):
    """Render môi trường table hoặc longtable sang Word table."""
    m_cap = re.search(r"\\caption(?:\[[^\]]*\])?\{", raw_block)
    cap_txt = ""
    if m_cap:
        cap_raw, _ = parse_balanced_arg(raw_block, m_cap.end() - 1)
        m_lbl = re.search(r"\\label\{([^}]+)\}", raw_block)
        if m_lbl and m_lbl.group(1) in labels:
            t_num = labels[m_lbl.group(1)][0]
        else:
            table_counter_ref[0] += 1
            t_num = f"{prefix_str}{table_counter_ref[0]}"
        cap_txt = f"Bảng {t_num}: {latex_to_plain_text(cap_raw, labels, cites)}"

    if cap_txt:
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(8)
        p_cap.paragraph_format.space_after = Pt(4)
        p_cap.paragraph_format.keep_with_next = True
        r_cap = p_cap.add_run(cap_txt)
        r_cap.font.name = "Times New Roman"
        r_cap.font.size = Pt(12)
        r_cap.font.bold = True
        r_cap.font.color.rgb = BLACK

    # Tìm thân bảng trong tabularx / tabular / longtable
    body_str = ""
    col_spec = ""
    for env in ("tabularx", "tabular", "longtable"):
        m_env = re.search(rf"\\begin\{{{env}\}}", raw_block)
        if m_env:
            pos = m_env.end()
            if env == "tabularx":
                _, pos = parse_balanced_arg(raw_block, pos)  # bỏ {\textwidth}
            while pos < len(raw_block) and raw_block[pos].isspace():
                pos += 1
            col_spec, pos = parse_balanced_arg(raw_block, pos)
            end_pos = raw_block.rfind(rf"\end{{{env}}}")
            body_str = raw_block[pos:end_pos]
            break

    rows = parse_table_rows(body_str)
    if not rows:
        return

    # Xác định tổng số cột tối đa (tính cả multicolumn)
    def row_col_span(cells):
        total = 0
        for c in cells:
            mm = re.match(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{", c)
            total += int(mm.group(1)) if mm else 1
        return total

    max_cols = max(row_col_span(r) for r in rows)
    tbl = doc.add_table(rows=len(rows), cols=max_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True
    set_booktabs_borders(tbl)

    for r_idx, cells in enumerate(rows):
        c_idx = 0
        for cell_raw in cells:
            if c_idx >= max_cols:
                break
            span = 1
            cell_content = cell_raw
            mm = re.match(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{", cell_raw)
            if mm:
                span = int(mm.group(1))
                cell_content, _ = parse_balanced_arg(cell_raw, mm.end() - 1)
            cell = tbl.rows[r_idx].cells[c_idx]
            if span > 1 and c_idx + span - 1 < max_cols:
                cell.merge(tbl.rows[r_idx].cells[c_idx + span - 1])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1.15
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if (r_idx == 0 or span > 1) else WD_ALIGN_PARAGRAPH.LEFT
            is_hdr = (r_idx == 0)
            if is_hdr:
                tcPr = cell._element.get_or_add_tcPr()
                tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="F1F5F9"/>'))
            add_formatted_runs(p, cell_content, labels, cites, base_size=10.5, base_bold=is_hdr)
            c_idx += span

    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(0)
    p_sp.paragraph_format.space_after = Pt(4)


def render_figure_block(doc, raw_block: str, labels: dict, cites: dict, fig_counter_ref: list, prefix_str: str):
    """Render figure (1 ảnh hoặc 2 subfigure) sang Word."""
    # Kiểm tra có subfigure không
    subs = []
    for m_sub in re.finditer(r"\\begin\{subfigure\}(?:\[[^\]]*\])?\{[^}]*\}(.*?)\\end\{subfigure\}", raw_block, re.S):
        sub_body = m_sub.group(1)
        m_img = re.search(r"\\includegraphics(?:\[([^\]]*)\])?\{([^}]+)\}", sub_body)
        m_scap = re.search(r"\\caption\{", sub_body)
        scap = ""
        if m_scap:
            scap_raw, _ = parse_balanced_arg(sub_body, m_scap.end() - 1)
            scap = latex_to_plain_text(scap_raw, labels, cites)
        if m_img:
            subs.append((m_img.group(1) or "", m_img.group(2).strip(), scap))

    # Lấy caption chính (sau subfigure nếu có)
    tail = raw_block
    if subs:
        last_sub = raw_block.rfind(r"\end{subfigure}")
        tail = raw_block[last_sub:]

    m_cap = re.search(r"\\caption(?:\[[^\]]*\])?\{", tail)
    main_cap = ""
    if m_cap:
        cap_raw, _ = parse_balanced_arg(tail, m_cap.end() - 1)
        m_lbl = re.search(r"\\label\{([^}]+)\}", tail)
        if m_lbl and m_lbl.group(1) in labels:
            f_num = labels[m_lbl.group(1)][0]
        else:
            fig_counter_ref[0] += 1
            f_num = f"{prefix_str}{fig_counter_ref[0]}"
        main_cap = f"Hình {f_num}: {latex_to_plain_text(cap_raw, labels, cites)}"

    if len(subs) == 2:
        tbl = doc.add_table(rows=2, cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        set_borderless_table(tbl)
        for idx, (opt, img_rel, scap) in enumerate(subs):
            img_path = TEX_DIR / img_rel
            w_in = 2.75
            m_w = re.search(r"width=([\d.]+)\\textwidth", opt)
            if m_w:
                w_in = min(3.0, max(2.2, float(m_w.group(1)) * TEXT_WIDTH_INCHES))
            cell_img = tbl.rows[0].cells[idx]
            p_img = cell_img.paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if img_path.exists():
                stream, _ = get_image_stream(img_path)
                p_img.add_run().add_picture(stream, width=Inches(w_in))

            cell_cap = tbl.rows[1].cells[idx]
            p_c = cell_cap.paragraphs[0]
            p_c.alignment = WD_ALIGN_PARAGRAPH.CENTER
            lbl_char = "(a)" if idx == 0 else "(b)"
            r_c = p_c.add_run(f"{lbl_char} {scap}")
            r_c.font.name = "Times New Roman"
            r_c.font.size = Pt(10.5)
            r_c.font.italic = True
    else:
        m_img = re.search(r"\\includegraphics(?:\[([^\]]*)\])?\{([^}]+)\}", raw_block)
        if m_img:
            opt, img_rel = m_img.group(1) or "", m_img.group(2).strip()
            img_path = TEX_DIR / img_rel
            w_in = 5.8
            m_w = re.search(r"width=([\d.]+)\\textwidth", opt)
            if m_w:
                w_in = min(6.1, float(m_w.group(1)) * TEXT_WIDTH_INCHES)
            elif "width=\\textwidth" in opt:
                w_in = 6.0
            if img_path.exists():
                stream, (pw, ph) = get_image_stream(img_path)
                # Giới hạn chiều cao tránh vượt khung trang A4 (tối đa ~7.6 inches)
                max_h_in = 7.4
                aspect = ph / max(1, pw)
                if w_in * aspect > max_h_in:
                    w_in = max_h_in / aspect
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_before = Pt(6)
                p_img.paragraph_format.space_after = Pt(2)
                p_img.paragraph_format.keep_with_next = True
                p_img.add_run().add_picture(stream, width=Inches(w_in))

    if main_cap:
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(2)
        p_cap.paragraph_format.space_after = Pt(8)
        r_cap = p_cap.add_run(main_cap)
        r_cap.font.name = "Times New Roman"
        r_cap.font.size = Pt(12)
        r_cap.font.italic = True
        r_cap.font.color.rgb = BLACK


def render_equation_block(doc, raw_block: str, labels: dict, eq_counter_ref: list):
    m_lbl = re.search(r"\\label\{([^}]+)\}", raw_block)
    eq_num = ""
    if m_lbl and m_lbl.group(1) in labels:
        eq_num = labels[m_lbl.group(1)][0]
    else:
        eq_counter_ref[0] += 1
        eq_num = str(eq_counter_ref[0])

    body = re.sub(r"\\begin\{equation\}|\\end\{equation\}|\\label\{[^}]+\}", "", raw_block).strip()
    # Xử lý \begin{cases}...\end{cases}
    m_cases = re.search(r"\\begin\{cases\}(.*?)\\end\{cases\}", body, re.S)
    if m_cases:
        before = clean_math_expr(body[:m_cases.start()])
        cases_rows = [clean_math_expr(r.replace("&", " ")) for r in m_cases.group(1).split(r"\\") if r.strip()]
        eq_display = f"{before}  {{ " + " ;  ".join(cases_rows) + " }}"
    else:
        eq_display = clean_math_expr(body)

    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_borderless_table(tbl)
    c_eq, c_num = tbl.rows[0].cells[0], tbl.rows[0].cells[1]
    c_eq.width = Inches(5.3)
    c_num.width = Inches(0.95)
    p_eq = c_eq.paragraphs[0]
    p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_eq.paragraph_format.space_before = Pt(4)
    p_eq.paragraph_format.space_after = Pt(4)
    add_formatted_runs(p_eq, f"${eq_display}$", labels, {}, base_size=12.5, base_italic=False)

    p_n = c_num.paragraphs[0]
    p_n.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_n.paragraph_format.space_before = Pt(4)
    p_n.paragraph_format.space_after = Pt(4)
    rn = p_n.add_run(f"({eq_num})")
    rn.font.name = "Times New Roman"
    rn.font.size = Pt(12.5)
    rn.font.color.rgb = BLACK


def render_list_block(doc, raw_block: str, labels: dict, cites: dict, ordered=False, eq_counter_ref=None):
    if eq_counter_ref is None:
        eq_counter_ref = [0]
    inner = re.sub(r"^\\begin\{(?:enumerate|itemize)\}|\\end\{(?:enumerate|itemize)\}$", "", raw_block.strip())
    items = re.split(r"\\item\b", inner)
    idx = 0
    for item in items:
        t = item.strip()
        if not t:
            continue
        idx += 1
        prefix = f"{idx}. " if ordered else "• "
        eq_parts = re.split(r"(\\begin\{equation\}.*?\\end\{equation\})", t, flags=re.S)
        first_para = True
        for part in eq_parts:
            p_trim = part.strip()
            if not p_trim:
                continue
            if p_trim.startswith(r"\begin{equation}"):
                render_equation_block(doc, p_trim, labels, eq_counter_ref)
            else:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p.paragraph_format.left_indent = Cm(1.0)
                p.paragraph_format.first_line_indent = Cm(-0.4 if first_para else 0.0)
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(3)
                p.paragraph_format.line_spacing = 1.45
                if first_para:
                    r_pre = p.add_run(prefix)
                    r_pre.font.name = "Times New Roman"
                    r_pre.font.size = Pt(13)
                    r_pre.font.bold = ordered
                    first_para = False
                add_formatted_runs(p, p_trim, labels, cites, base_size=13)


def process_content_tex(doc, tex_path: Path, macros: dict, labels: dict, cites: dict, counters: dict, sec_prefix="", is_first_chapter=False):
    raw = tex_path.read_text(encoding="utf-8")
    raw = expand_macros(strip_latex_comments(raw), macros)

    # Xóa sạch các directive cấu trúc (hỗ trợ ngoặc lồng)
    raw = strip_command_with_args(raw, ["addcontentsline"], n_args=3)
    raw = strip_command_with_args(raw, ["addtocontents", "renewcommand", "setcounter", "setlength"], n_args=2)
    raw = strip_command_with_args(raw, ["setstretch", "vspace", "enlargethispage", "fontsize"], n_args=1)
    raw = re.sub(r"\\(?:begingroup|endgroup|let\\clearpage\\relax|phantomsection|clearpage|singlespacing|footnotesize|small|normalsize|noindent|selectfont)\b\s*", "", raw)

    # Trích xuất lần lượt các block đặc biệt và đoạn văn bản giữa chúng
    block_re = re.compile(
        r"(\\phan\{[^}]+\}"
        r"|\\chapter\*?\{[^}]+\}"
        r"|\\section\*?\{[^}]+\}"
        r"|\\subsection\*?\{[^}]+\}"
        r"|\\subsubsection\*?\{[^}]+\}"
        r"|\\begin\{figure\}.*?\\end\{figure\}"
        r"|\\begin\{table\}.*?\\end\{table\}"
        r"|\\begin\{longtable\}.*?\\end\{longtable\}"
        r"|\\begin\{tabularx\}.*?\\end\{tabularx\}"
        r"|\\begin\{equation\}.*?\\end\{equation\}"
        r"|\\begin\{enumerate\}.*?\\end\{enumerate\}"
        r"|\\begin\{itemize\}.*?\\end\{itemize\})",
        re.S
    )

    sec_n = [0, 0, 0]  # section, subsection, subsubsection
    chap_num = 1 if "chuong-1" in tex_path.name else (2 if "chuong-2" in tex_path.name else 0)

    def emit_paragraphs(chunk_txt):
        # Xóa \label{...} lẻ bên ngoài môi trường
        chunk_txt = re.sub(r"\\label\{[^}]+\}", "", chunk_txt).strip()
        if not chunk_txt:
            return
        for para in re.split(r"\n\s*\n+", chunk_txt):
            p_str = re.sub(r"\s+", " ", para).strip()
            if not p_str:
                continue
            add_body_p(doc, p_str, labels, cites)

    pos = 0
    for m in block_re.finditer(raw):
        if m.start() > pos:
            emit_paragraphs(raw[pos:m.start()])
        blk = m.group(0)
        pos = m.end()

        if blk.startswith(r"\phan{"):
            title, _ = parse_balanced_arg(blk, len(r"\phan"))
            add_level1_heading(doc, latex_to_plain_text(title, labels, cites), page_break=True)
        elif blk.startswith(r"\chapter"):
            idx_b = blk.find("{")
            title, _ = parse_balanced_arg(blk, idx_b)
            clean_t = latex_to_plain_text(title, labels, cites)
            if not blk.startswith(r"\chapter*") and chap_num > 0:
                clean_t = f"Chương {chap_num}. {clean_t}"
            add_level1_heading(doc, clean_t, page_break=not is_first_chapter)
            is_first_chapter = False
            sec_n = [0, 0, 0]
        elif blk.startswith(r"\section"):
            idx_b = blk.find("{")
            title, _ = parse_balanced_arg(blk, idx_b)
            clean_t = latex_to_plain_text(title, labels, cites)
            if not blk.startswith(r"\section*") and chap_num > 0:
                sec_n[0] += 1
                sec_n[1] = 0
                sec_n[2] = 0
                clean_t = f"{chap_num}.{sec_n[0]}. {clean_t}"
            add_sec_heading(doc, clean_t, level=2)
        elif blk.startswith(r"\subsection"):
            idx_b = blk.find("{")
            title, _ = parse_balanced_arg(blk, idx_b)
            clean_t = latex_to_plain_text(title, labels, cites)
            if not blk.startswith(r"\subsection*") and chap_num > 0:
                sec_n[1] += 1
                sec_n[2] = 0
                clean_t = f"{chap_num}.{sec_n[0]}.{sec_n[1]}. {clean_t}"
            add_sec_heading(doc, clean_t, level=3)
        elif blk.startswith(r"\subsubsection"):
            idx_b = blk.find("{")
            title, _ = parse_balanced_arg(blk, idx_b)
            clean_t = latex_to_plain_text(title, labels, cites)
            if not blk.startswith(r"\subsubsection*") and chap_num > 0:
                sec_n[2] += 1
                clean_t = f"{chap_num}.{sec_n[0]}.{sec_n[1]}.{sec_n[2]}. {clean_t}"
            add_sec_heading(doc, clean_t, level=4)
        elif blk.startswith(r"\begin{figure}"):
            render_figure_block(doc, blk, labels, cites, counters["fig"], sec_prefix)
        elif blk.startswith(r"\begin{table}") or blk.startswith(r"\begin{longtable}") or blk.startswith(r"\begin{tabularx}"):
            render_table_block(doc, blk, labels, cites, counters["tab"], sec_prefix)
        elif blk.startswith(r"\begin{equation}"):
            render_equation_block(doc, blk, labels, counters["eq"])
        elif blk.startswith(r"\begin{enumerate}"):
            render_list_block(doc, blk, labels, cites, ordered=True, eq_counter_ref=counters["eq"])
        elif blk.startswith(r"\begin{itemize}"):
            render_list_block(doc, blk, labels, cites, ordered=False, eq_counter_ref=counters["eq"])

    if pos < len(raw):
        emit_paragraphs(raw[pos:])


# =============================================================================
# 5. DỰNG TOÀN VĂN DOCX ĐỒNG BỘ 100% VỚI THESIS-LATEX
# =============================================================================
def build_front_covers(doc, macros: dict):
    # --- TRANG BÌA NGOÀI (SECTION 0) ---
    sec0 = doc.sections[0]
    set_huet_margins(sec0, 2.0, 2.0, 2.7, 1.6)
    add_page_border(sec0, sz="12")
    clear_footer(sec0)

    def c_para(txt, size=13, bold=False, sb=0, sa=3):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(sb)
        p.paragraph_format.space_after = Pt(sa)
        p.paragraph_format.line_spacing = 1.2
        r = p.add_run(txt)
        r.font.name = "Times New Roman"
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = BLACK
        return p

    c_para(macros["tentruong"], 13, False, 0, 2)
    c_para(macros["tenkhoa"], 13, True, 0, 2)
    c_para(macros["tenbomon"], 13, True, 0, 6)
    c_para("────────────", 11, True, 0, 14)

    logo = TEX_DIR / "img" / "logo-huet-300x300.png"
    if logo.exists():
        p_lg = doc.add_paragraph()
        p_lg.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_lg.paragraph_format.space_after = Pt(18)
        stream, _ = get_image_stream(logo)
        p_lg.add_run().add_picture(stream, width=Inches(1.42))

    c_para(macros["sinhvien"], 13, True, 6, 14)
    c_para(macros["tendetaiInHoa"], 18, True, 8, 20)
    c_para(macros["loaihinhdoan"], 16, True, 10, 4)
    c_para(macros["tenchuyennganh"].replace(" VÀ ", "\nVÀ "), 16, True, 0, 60)
    c_para(macros["diadiemnam"], 13, True, 30, 0)

    # --- TRANG BÌA PHỤ (SECTION 1) ---
    sec1 = doc.add_section()
    set_huet_margins(sec1, 2.0, 2.0, 3.0, 2.0)
    add_page_border(sec1, sz="12")
    clear_footer(sec1)

    c_para(macros["tentruong"], 13, False, 0, 2)
    c_para(macros["tenkhoa"], 13, True, 0, 2)
    c_para(macros["tenbomon"], 13, True, 0, 6)
    c_para("────────────", 11, True, 0, 12)

    if logo.exists():
        p_lg2 = doc.add_paragraph()
        p_lg2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_lg2.paragraph_format.space_after = Pt(14)
        stream, _ = get_image_stream(logo)
        p_lg2.add_run().add_picture(stream, width=Inches(1.26))

    c_para(f"{macros['sinhvien']} – {macros['mssv']}", 13, True, 4, 12)
    c_para(macros["tendetaiInHoa"], 18, True, 6, 16)
    c_para(macros["loaihinhdoan"], 15, True, 6, 4)
    c_para(macros["tenchuyennganh"].replace(" VÀ ", "\nVÀ "), 15, True, 0, 28)
    c_para("Người hướng dẫn:", 13, False, 10, 2)
    c_para(macros["nguoihuongdan"], 13, True, 0, 36)
    c_para(macros["diadiemnam"], 13, True, 18, 0)


def build_front_matter(doc, macros: dict, labels: dict, cites: dict):
    sec_fm = doc.add_section()
    set_huet_margins(sec_fm, 3.0, 3.0, 3.0, 2.0)
    set_section_page_numbering(sec_fm, fmt="lowerRoman", start=1)

    # 1. LỜI CAM ĐOAN
    add_level1_heading(doc, "LỜI CAM ĐOAN", space_before=0, space_after=10, page_break=False)
    for para in [
        f"Tôi xin cam đoan đây là công trình nghiên cứu của riêng tôi và được sự hướng dẫn khoa học của {macros['nguoihuongdan']}.",
        "Các nội dung nghiên cứu, kết quả trong đề tài này là trung thực và chưa công bố dưới bất kỳ hình thức nào trước đây. Những số liệu trong các bảng biểu phục vụ cho việc phân tích, nhận xét, đánh giá được chính tác giả thu thập từ các nguồn khác nhau có ghi rõ trong phần tài liệu tham khảo.",
        f"Ngoài ra, trong {macros['loaihinhdoan']} còn sử dụng một số nhận xét, đánh giá cũng như số liệu của các tác giả khác, cơ quan tổ chức khác đều có trích dẫn và chú thích nguồn gốc.",
        f"Nếu phát hiện có bất kỳ sự gian lận nào tôi xin hoàn toàn chịu trách nhiệm về nội dung {macros['loaihinhdoan']} của mình. Trường Kỹ thuật và Công nghệ - Đại học Huế không liên quan đến những vi phạm tác quyền, bản quyền do tôi gây ra trong quá trình thực hiện (nếu có)."
    ]:
        add_body_p(doc, para, labels, cites)

    p_sig = doc.add_paragraph()
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.paragraph_format.space_before = Pt(24)
    r1 = p_sig.add_run(f"{macros['thanhpho']}, ngày 21 tháng 12 năm {macros['namtotnghiep']}\n")
    r1.font.name, r1.font.size = "Times New Roman", Pt(13)
    r2 = p_sig.add_run("SINH VIÊN\n")
    r2.font.name, r2.font.size, r2.font.bold = "Times New Roman", Pt(13), True
    r3 = p_sig.add_run("(Ký, ghi rõ họ tên)\n\n\n\n")
    r3.font.name, r3.font.size, r3.font.italic = "Times New Roman", Pt(13), True
    r4 = p_sig.add_run(macros["sinhvien"])
    r4.font.name, r4.font.size, r4.font.bold = "Times New Roman", Pt(13), True

    # 2. LỜI CẢM ƠN
    add_level1_heading(doc, "LỜI CẢM ƠN", page_break=True)
    for para in [
        f"Trước tiên, tôi xin bày tỏ lòng biết ơn sâu sắc nhất tới **{macros['nguoihuongdan']}**, người đã luôn tận tình hướng dẫn, định hướng khoa học và động viên tôi trong suốt quá trình nghiên cứu và hoàn thành khóa luận tốt nghiệp này.",
        "Tôi cũng xin gửi lời cảm ơn chân thành đến quý Thầy, Cô giáo tại Trường Kỹ thuật và Công nghệ - Đại học Huế đã truyền đạt những kiến thức quý báu và tạo điều kiện học tập tốt nhất cho tôi trong suốt thời gian học tập tại trường.",
        "Cuối cùng, tôi xin gửi lời cảm ơn tới gia đình và bạn bè đã luôn đồng hành, chia sẻ và tiếp thêm động lực cho tôi trong suốt thời gian học tập và nghiên cứu."
    ]:
        para_tex = para.replace(f"**{macros['nguoihuongdan']}**", rf"\textbf{{{macros['nguoihuongdan']}}}")
        add_body_p(doc, para_tex, labels, cites)

    p_sig2 = doc.add_paragraph()
    p_sig2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig2.paragraph_format.space_before = Pt(24)
    for txt, b, it in [
        (f"{macros['thanhpho']}, ngày 15 tháng 11 năm {macros['namtotnghiep']}\n", False, False),
        ("SINH VIÊN\n", True, False),
        ("(Ký, ghi rõ họ tên)\n\n\n\n", False, True),
        (macros["sinhvien"], True, False),
    ]:
        rn = p_sig2.add_run(txt)
        rn.font.name, rn.font.size, rn.font.bold, rn.font.italic = "Times New Roman", Pt(13), b, it

    # 3. PHIẾU GIAO NHIỆM VỤ
    doc.add_page_break()
    hdr_tbl = doc.add_table(rows=1, cols=2)
    hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_borderless_table(hdr_tbl)
    c_l, c_r = hdr_tbl.rows[0].cells[0], hdr_tbl.rows[0].cells[1]
    pl = c_l.paragraphs[0]
    pl.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for t, b in [(macros["tentruong"] + "\n", True), (macros["tenkhoa"] + "\n", True), ("────────", False)]:
        rl = pl.add_run(t)
        rl.font.name, rl.font.size, rl.font.bold = "Times New Roman", Pt(10.5), b

    pr = c_r.paragraphs[0]
    pr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for t, b in [("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n", True), ("Độc lập - Tự do - Hạnh phúc\n", True), ("────────", False)]:
        rr = pr.add_run(t)
        rr.font.name, rr.font.size, rr.font.bold = "Times New Roman", Pt(10.5), b

    p_dt = doc.add_paragraph()
    p_dt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_dt.paragraph_format.space_before = Pt(4)
    rd = p_dt.add_run(f"{macros['thanhpho']}, ngày …… tháng …… năm 202…")
    rd.font.name, rd.font.size, rd.font.italic = "Times New Roman", Pt(10.5), True

    for t, sz in [("PHIẾU GIAO NHIỆM VỤ", 13), (macros["loaihinhdoan"], 11), (f"CHUYÊN NGÀNH: {macros['tenchuyennganh']}", 10.5)]:
        pt = doc.add_paragraph()
        pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pt.paragraph_format.space_before = Pt(3)
        pt.paragraph_format.space_after = Pt(2)
        rt = pt.add_run(t)
        rt.font.name, rt.font.size, rt.font.bold = "Times New Roman", Pt(sz), True

    for line_tex in [
        r"\textbf{1. Thông tin sinh viên thực hiện:}",
        rf"Họ và tên: \textbf{{{macros['sinhvien']}}} \quad MSSV: \textbf{{{macros['mssv']}}} \quad Lớp: \textbf{{{macros['lop']}}}",
        r"\textbf{2. Tên đề tài tốt nghiệp:}",
        rf"\textbf{{{macros['tendetai']}}}",
        r"\textbf{3. Thời gian thực hiện:} Từ ngày ……/……/202… đến ngày ……/……/202…",
        r"\textbf{4. Giảng viên hướng dẫn và các nhiệm vụ cụ thể của đề tài:}",
        rf"Giảng viên hướng dẫn: \textbf{{{macros['nguoihuongdan']}}}",
        "Các nhiệm vụ cụ thể:"
    ]:
        add_body_p(doc, line_tex, labels, cites, indent_cm=0, space_before=2, space_after=2, size=11, line_spacing=1.3)

    for k in range(4):
        p_dash = doc.add_paragraph()
        p_dash.paragraph_format.space_before = Pt(2)
        p_dash.paragraph_format.space_after = Pt(2)
        p_dash.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_WIDTH_INCHES), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r_dash = p_dash.add_run("– \t ")
        r_dash.font.name, r_dash.font.size = "Times New Roman", Pt(11)
        p_blank = doc.add_paragraph()
        p_blank.paragraph_format.space_before = Pt(2)
        p_blank.paragraph_format.space_after = Pt(2)
        p_blank.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_WIDTH_INCHES), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r_b = p_blank.add_run("   \t ")
        r_b.font.name, r_b.font.size = "Times New Roman", Pt(11)

    sig_tbl = doc.add_table(rows=1, cols=2)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_borderless_table(sig_tbl)
    for ci, (t1, t2) in enumerate([
        ("TRƯỜNG KỸ THUẬT VÀ CÔNG NGHỆ\n", "(Ký và ghi rõ họ tên)"),
        ("GIẢNG VIÊN HƯỚNG DẪN\n", f"(Ký và ghi rõ họ tên)\n\n\n\n{macros['nguoihuongdan']}"),
    ]):
        ps = sig_tbl.rows[0].cells[ci].paragraphs[0]
        ps.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ps.paragraph_format.space_before = Pt(12)
        rs1 = ps.add_run(t1)
        rs1.font.name, rs1.font.size, rs1.font.bold = "Times New Roman", Pt(11), True
        rs2 = ps.add_run(t2)
        rs2.font.name, rs2.font.size, rs2.font.italic = "Times New Roman", Pt(11), True

    # 4. TÓM TẮT
    doc.add_page_break()
    p_tt_t = doc.add_paragraph()
    p_tt_t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_tt_t.paragraph_format.space_after = Pt(4)
    rt1 = p_tt_t.add_run(macros["tendetaiInHoa"])
    rt1.font.name, rt1.font.size, rt1.font.bold = "Times New Roman", Pt(12), True
    add_level1_heading(doc, "TÓM TẮT", space_before=4, space_after=6, page_break=False)

    tom_tat_raw = expand_macros(strip_latex_comments((TEX_DIR / "bia" / "tom-tat.tex").read_text(encoding="utf-8")), macros)
    # Lấy các đoạn văn sau \setlength{\parskip}{2pt}
    m_tt = re.search(r"\\setlength\{\\parskip\}\{2pt\}(.*?)\\endgroup", tom_tat_raw, re.S)
    if m_tt:
        for para in re.split(r"\n\s*\n+", m_tt.group(1).strip()):
            p_s = re.sub(r"\s+", " ", para).strip()
            if p_s:
                add_body_p(doc, p_s, labels, cites, size=11.5, line_spacing=1.35)

    # 5. MỤC LỤC (Từ main.toc)
    add_level1_heading(doc, "MỤC LỤC", page_break=True)
    for kind, num, title, pg in parse_toc_list(TEX_DIR / "main.toc"):
        clean_t = latex_to_plain_text(title, labels, cites)
        if kind == "chapter":
            is_ch = bool(num)
            prefix = f"Chương {num}." if is_ch else ""
            indent = 0.45 if is_ch else 0.0
            add_dot_leader_row(doc, prefix, clean_t, pg, indent_cm=indent, bold=True, italic=False, size=12)
        elif kind == "section":
            prefix = f"{num}." if num else ""
            add_dot_leader_row(doc, prefix, clean_t, pg, indent_cm=0.8, bold=False, italic=True, size=12)
        elif kind == "subsection":
            prefix = f"{num}." if num else ""
            add_dot_leader_row(doc, prefix, clean_t, pg, indent_cm=1.4, bold=False, italic=True, size=12)
        elif kind == "subsubsection":
            prefix = f"{num}." if num else ""
            add_dot_leader_row(doc, prefix, clean_t, pg, indent_cm=2.0, bold=False, italic=True, size=11.5)

    # 6. DANH MỤC CÁC CHỮ VIẾT TẮT VÀ KÝ HIỆU (Từ bia/ky-hieu.tex)
    add_level1_heading(doc, "DANH MỤC CÁC CHỮ VIẾT TẮT VÀ KÝ HIỆU", page_break=True)
    ky_raw = strip_latex_comments((TEX_DIR / "bia" / "ky-hieu.tex").read_text(encoding="utf-8"))
    render_table_block(doc, ky_raw, labels, cites, [0], "")

    # 7. DANH MỤC CÁC BẢNG, BIỂU (Từ main.lot)
    add_level1_heading(doc, "DANH MỤC CÁC BẢNG, BIỂU", page_break=True)
    for kind, num, title, pg in parse_toc_list(TEX_DIR / "main.lot"):
        add_dot_leader_row(doc, f"Bảng {num}", latex_to_plain_text(title, labels, cites), pg, size=12)

    # 8. DANH MỤC CÁC SƠ ĐỒ, ĐỒ THỊ, HÌNH VẼ (Từ main.lof)
    add_level1_heading(doc, "DANH MỤC CÁC SƠ ĐỒ, ĐỒ THỊ, HÌNH VẼ", page_break=True)
    for kind, num, title, pg in parse_toc_list(TEX_DIR / "main.lof"):
        add_dot_leader_row(doc, f"Hình {num}", latex_to_plain_text(title, labels, cites), pg, size=12)


def build_bibliography(doc, labels: dict, cites: dict):
    add_level1_heading(doc, "TÀI LIỆU THAM KHẢO", page_break=True)
    bbl = (TEX_DIR / "main.bbl").read_text(encoding="utf-8")
    items = re.split(r"\\bibitem\{([^}]+)\}", bbl)
    for i in range(1, len(items), 2):
        key = items[i].strip()
        body = items[i + 1] if i + 1 < len(items) else ""
        body = body.replace(r"\end{thebibliography}", "")
        body = re.sub(r"\\newblock\s*", " ", body)
        body = re.sub(r"\\url\{([^}]+)\}", r"\1", body)
        body = re.sub(r'\\"\s*\{?([A-Za-z])\}?', lambda m: {"u": "ü", "o": "ö", "a": "ä", "e": "ë"}.get(m.group(1), m.group(1)), body)
        body = body.replace(r"\L{}", "Ł").replace(r"\L", "Ł")
        # Chuyển {\itshape ...} hoặc {\em ...} (hỗ trợ ngoặc lồng bên trong bằng parse_balanced_arg)
        for style_kw in (r"\itshape", r"\em"):
            while True:
                idx_s = body.find("{" + style_kw)
                if idx_s == -1:
                    break
                inner, end_pos = parse_balanced_arg(body, idx_s)
                inner_clean = inner[len(style_kw):].strip()
                body = body[:idx_s] + rf"\textit{{{inner_clean}}}" + body[end_pos:]
        # Bỏ ngoặc nhọn đơn bảo vệ chữ hoa trong BibTeX (trừ \textit{...})
        parts = re.split(r"(\\textit\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})", body)
        clean_parts = []
        for pt in parts:
            if pt.startswith(r"\textit{"):
                inner_it, _ = parse_balanced_arg(pt, len(r"\textit"))
                clean_parts.append(r"\textit{" + inner_it.replace("{", "").replace("}", "") + "}")
            else:
                clean_parts.append(pt.replace("{", "").replace("}", ""))
        body = re.sub(r"\s+", " ", "".join(clean_parts)).strip()
        ref_num = cites.get(key, str((i + 1) // 2))
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Cm(1.0)
        p.paragraph_format.first_line_indent = Cm(-1.0)
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.35
        r_num = p.add_run(f"[{ref_num}]   ")
        r_num.font.name, r_num.font.size = "Times New Roman", Pt(12)
        add_formatted_runs(p, body, labels, cites, base_size=12)


def main():
    macros = load_macros()
    labels, cites = load_aux_labels_and_cites()
    print(f"Loaded {len(macros)} macros, {len(labels)} labels, {len(cites)} citations.")

    doc = docx.Document()
    # Mặc định font Normal = Times New Roman 13pt
    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Times New Roman"
    style_normal.font.size = Pt(13)

    # 1. Trang bìa ngoài & bìa phụ
    build_front_covers(doc, macros)

    # 2. Phần đầu (i, ii, iii...)
    build_front_matter(doc, macros, labels, cites)

    # 3. Phần nội dung chính + Tài liệu tham khảo + Phụ lục (1, 2, 3...)
    sec_body = doc.add_section()
    set_huet_margins(sec_body, 3.0, 3.0, 3.0, 2.0)
    set_section_page_numbering(sec_body, fmt="decimal", start=1)

    counters = {"fig": [0], "tab": [0], "eq": [0]}

    # Phần I
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-1-mo-dau" / "mo-dau.tex", macros, labels, cites, counters, sec_prefix="I.", is_first_chapter=True)
    # Phần II
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-2-tong-quan" / "tong-quan.tex", macros, labels, cites, counters, sec_prefix="II.")
    # Phần III
    counters["fig"] = [0]
    counters["tab"] = [0]
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-3-phuong-phap" / "phuong-phap.tex", macros, labels, cites, counters, sec_prefix="III.")

    # Phần IV
    add_level1_heading(doc, "PHẦN IV. NỘI DUNG VÀ KẾT QUẢ NGHIÊN CỨU", page_break=True)
    counters["fig"] = [0]
    counters["tab"] = [0]
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-4-thuc-nghiem" / "chuong-1-kien-truc.tex", macros, labels, cites, counters, sec_prefix="1.", is_first_chapter=True)
    counters["fig"] = [0]
    counters["tab"] = [0]
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-4-thuc-nghiem" / "chuong-2-ket-qua.tex", macros, labels, cites, counters, sec_prefix="2.")

    # Phần V
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phan-5-ket-luan" / "ket-luan.tex", macros, labels, cites, counters, sec_prefix="V.")

    # Tài liệu tham khảo (chuẩn IEEE từ main.bbl)
    build_bibliography(doc, labels, cites)

    # Phụ lục A, B, C
    counters["fig"] = [0]
    process_content_tex(doc, TEX_DIR / "noi-dung" / "phu-luc" / "phu-luc.tex", macros, labels, cites, counters, sec_prefix="C.")

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_DOCX))
    print(f"SUCCESS: Synced LaTeX thesis -> {OUT_DOCX} ({OUT_DOCX.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
