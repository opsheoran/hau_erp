"""
Official CCS HAU Self-Assessment Report (SAR) PDF Generator.
Matches the exact 5-page official CCS HAU SAR submission/download format bit-by-bit:
  - Page 1: University emblem + title + running Name/Designation/Year block + Section 1(a)-(e)
            with all 4 leave sub-tables (i-iv) + Note1 & Note2.
  - Page 2+: Running top-right Name/Designation/Year block on every page +
             Section 2 (2.1 NAAS >= 6.0, 2.2 NAAS < 6.0, bold publication note, 2(a)-(c)),
             Section 3(a) Teaching (Independent & Shared grouped by semester, ii-iv),
             Section 3(b) Research (narrative + 6-col schemes table),
             Section 3(c) Extension,
             Section 3(d) Capacity Building / CMERIB,
             Section 4 Plan of Work (next 12 months),
             Section 5(i) NISSW & 5(ii) Awards and Honours received,
             Section 6 Any other work undertaken + Dated / Signature / Name footer.
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


_FONTS_REGISTERED = False
_SANS = "Helvetica"
_SANS_B = "Helvetica-Bold"
_SERIF = "Times-Roman"
_SERIF_B = "Times-Bold"


def _ensure_fonts():
    global _FONTS_REGISTERED, _SANS, _SANS_B, _SERIF, _SERIF_B
    if _FONTS_REGISTERED:
        return
    _FONTS_REGISTERED = True
    font_dir = r"C:\Windows\Fonts"
    candidates = [
        ("HAU_Arial", os.path.join(font_dir, "arial.ttf")),
        ("HAU_ArialB", os.path.join(font_dir, "arialbd.ttf")),
        ("HAU_Times", os.path.join(font_dir, "times.ttf")),
        ("HAU_TimesB", os.path.join(font_dir, "timesbd.ttf")),
    ]
    ok = {}
    for name, path in candidates:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                ok[name] = True
            except Exception:
                ok[name] = False
    if ok.get("HAU_Arial") and ok.get("HAU_ArialB"):
        _SANS = "HAU_Arial"
        _SANS_B = "HAU_ArialB"
    if ok.get("HAU_Times") and ok.get("HAU_TimesB"):
        _SERIF = "HAU_Times"
        _SERIF_B = "HAU_TimesB"


def _logo_path():
    return os.path.join(os.path.dirname(__file__), "static", "images", "logo.png")


def _fmt_long_date(val):
    if not val:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%d %b %Y")
    s = str(val).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt).strftime("%d %b %Y")
        except Exception:
            pass
    return s


def _fmt_fin_short(fin_year):
    """Convert '2025-2026' -> ('2025 -26', '2025 - 26', '2025-2026')."""
    fy = (fin_year or "").strip()
    parts = [p.strip() for p in fy.split("-") if p.strip()]
    if len(parts) == 2 and len(parts[0]) == 4 and len(parts[1]) >= 2:
        y1, y2 = parts[0], parts[1]
        y2_short = y2[-2:]
        return f"{y1} -{y2_short}", f"{y1} - {y2_short}", f"{y1}-{y2}"
    return fy or "-", fy or "-", fy or "-"


def _nl_to_br(text):
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    return escape(s).replace("\n", "<br/>")


def _clean_rows(rows, key):
    out = []
    for r in rows or []:
        val = (r.get(key) or "").strip()
        if val:
            out.append(val)
    return out


def _boxed_table(data, col_widths, header_rows=1, extra_styles=None):
    t = Table(data, colWidths=col_widths, repeatRows=header_rows)
    styles = [
        ("BOX", (0, 0), (-1, -1), 1.0, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("ALIGN", (0, 0), (-1, header_rows - 1), "CENTER"),
        ("VALIGN", (0, 0), (-1, header_rows - 1), "MIDDLE"),
    ]
    if extra_styles:
        styles.extend(extra_styles)
    t.setStyle(TableStyle(styles))
    return t


def generate_official_sar_pdf(dossier):
    """Build the exact official 5-page CCS HAU Self-Assessment Report PDF."""
    _ensure_fonts()

    mst = dossier.get("mst") or {}
    emp_name = (mst.get("empname") or "").strip()
    desig = (mst.get("designation") or "").strip()
    dept = (mst.get("department") or "").strip()
    fin_year = (mst.get("fin_year") or "").strip()
    fy_title, fy_running, fy_full = _fmt_fin_short(fin_year)

    doj_hau = mst.get("doj_long_fmt") or _fmt_long_date(mst.get("doj_fmt"))
    doj_post = mst.get("joining_post_long_fmt") or _fmt_long_date(mst.get("JoiningPostDate"))
    dated_val = mst.get("dated")
    if hasattr(dated_val, "strftime"):
        dated_str = dated_val.strftime("%B %d, %Y")
    else:
        dated_str = datetime.now().strftime("%B %d, %Y")

    page_w, page_h = A4  # 595.27 x 841.89 pt
    left_m = 64
    right_m = 44
    content_w = page_w - left_m - right_m  # ~487 pt

    def _draw_running_identity(canvas, top_y):
        lbl_x = page_w - right_m - 196
        val_x = lbl_x + 70
        rows_id = [
            ("Name :", emp_name),
            ("Designation:", desig),
            ("Year of SAR :", fy_running),
        ]
        y = top_y
        for lbl, val in rows_id:
            canvas.setFont(_SANS_B, 9.2)
            canvas.drawString(lbl_x, y, lbl)
            canvas.setFont(_SANS, 9.2)
            canvas.drawString(val_x, y, val)
            y -= 18

    def _on_first_page(canvas, doc):
        canvas.saveState()
        logo = _logo_path()
        if os.path.exists(logo):
            try:
                canvas.drawImage(
                    logo, 28, page_h - 106, width=82, height=82,
                    preserveAspectRatio=True, mask="auto"
                )
            except Exception:
                pass
        cx = page_w / 2 + 38
        canvas.setFont(_SANS_B, 11.8)
        canvas.drawCentredString(cx, page_h - 38, "Chaudhary Charan Singh Haryana Agricultural University,")
        canvas.setFont(_SANS_B, 11.0)
        canvas.drawCentredString(cx, page_h - 54, "HISAR")
        canvas.setFont(_SANS_B, 11.0)
        canvas.drawCentredString(cx, page_h - 74, "SELF-ASSESSMENT REPORT")
        canvas.setFont(_SANS_B, 10.6)
        canvas.drawCentredString(cx, page_h - 94, f"Self-Assessment Report for the period {fy_title}")
        _draw_running_identity(canvas, page_h - 130)
        canvas.restoreState()

    def _on_later_pages(canvas, doc):
        canvas.saveState()
        _draw_running_identity(canvas, page_h - 34)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, title=f"Self-Assessment Report {fy_full} - {emp_name}")
    frame_p1 = Frame(left_m, 42, content_w, page_h - 220, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="p1")
    frame_later = Frame(left_m, 42, content_w, page_h - 124, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="later")
    doc.addPageTemplates([
        PageTemplate(id="First", frames=[frame_p1], onPage=_on_first_page, autoNextPageTemplate="Later"),
        PageTemplate(id="Later", frames=[frame_later], onPage=_on_later_pages),
    ])

    # Paragraph Styles
    st_sans = ParagraphStyle("Sans", fontName=_SANS, fontSize=9.2, leading=13, textColor=colors.black)
    st_sans_b = ParagraphStyle("SansB", fontName=_SANS_B, fontSize=9.3, leading=13, textColor=colors.black)
    st_sec = ParagraphStyle("SecH", fontName=_SANS_B, fontSize=9.5, leading=13.5, spaceBefore=7, spaceAfter=4, textColor=colors.black)
    st_sub = ParagraphStyle("SubH", fontName=_SANS_B, fontSize=9.3, leading=13, spaceBefore=6, spaceAfter=3, textColor=colors.black, keepWithNext=True)
    st_th = ParagraphStyle("TH", fontName=_SANS_B, fontSize=8.8, leading=11.5, alignment=TA_CENTER, textColor=colors.black)
    st_td = ParagraphStyle("TD", fontName=_SANS, fontSize=8.7, leading=11.8, textColor=colors.black)
    st_td_c = ParagraphStyle("TDC", fontName=_SANS, fontSize=8.7, leading=11.8, alignment=TA_CENTER, textColor=colors.black)
    st_td_r = ParagraphStyle("TDR", fontName=_SANS, fontSize=8.7, leading=11.8, alignment=TA_RIGHT, textColor=colors.black)
    st_sem = ParagraphStyle("SemH", fontName=_SANS_B, fontSize=8.8, leading=11.5, textColor=colors.black)
    st_serif = ParagraphStyle("Serif", fontName=_SERIF, fontSize=10.0, leading=13.8, textColor=colors.black)
    st_serif_b = ParagraphStyle("SerifB", fontName=_SERIF_B, fontSize=10.0, leading=13.8, textColor=colors.black)
    st_note = ParagraphStyle("Note", fontName=_SANS_B, fontSize=8.7, leading=12.0, textColor=colors.black, alignment=TA_LEFT)

    story = []

    # =========================================================================
    # PAGE 1: SECTION 1(a)-(e) + Note1 & Note2
    # =========================================================================
    bio_rows = [
        [Paragraph("<b>1.</b>", st_sans_b), Paragraph("(a) Name (in Block Letters", st_sans), Paragraph(escape(emp_name), st_sans)],
        ["", Paragraph("(b) Designation:", st_sans), Paragraph(escape(desig), st_sans)],
        ["", Paragraph("(c) Department:", st_sans), Paragraph(escape(dept), st_sans)],
        ["", Paragraph("(d) Joining date:", st_sans), ""],
        ["", Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;i)&nbsp;&nbsp;&nbsp;In HAU", st_sans), Paragraph(escape(doj_hau), st_sans)],
        ["", Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;ii)&nbsp;&nbsp;On the present post:", st_sans), Paragraph(escape(doj_post), st_sans)],
    ]
    bio_tbl = Table(bio_rows, colWidths=[24, 185, content_w - 209])
    bio_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(bio_tbl)
    story.append(Spacer(1, 8))

    story.append(Paragraph(
        "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;(e) Period of absence from duty during the year in case<br/>"
        "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;the absence is more than a month (details to be specified):",
        st_sans
    ))
    story.append(Spacer(1, 6))

    # Group leaves by leaveid (1, 2, 3, 4)
    leaves_by_cat = {1: [], 2: [], 3: [], 4: []}
    for lv in dossier.get("leaves") or []:
        cid = int(lv.get("leaveid") or 1)
        if cid not in leaves_by_cat:
            cid = 1
        leaves_by_cat[cid].append(lv)

    leave_sections = [
        (1, "i) &nbsp; On leave of the kind due for personal work:", "S.No", "To Date"),
        (2, "ii) &nbsp; On leave of the kind due for study purpose:", "S.No.", "To Date"),
        (3, "iii) &nbsp; Study leave for doing Ph.D.:", "S.No.", "To Date"),
        (4, "iv) &nbsp; On leave for undergoing training etc:", "S.No.", "To Date"),
    ]
    leave_col_w = [40, 120, 120, 80]
    for cat_id, heading, sno_lbl, to_lbl in leave_sections:
        story.append(Paragraph(f"&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<b>{heading}</b>", st_sub))
        l_rows = [[
            Paragraph(sno_lbl, st_td_c),
            Paragraph("From Date", st_td_c),
            Paragraph(to_lbl, st_td_c),
            Paragraph("Total Days", st_td_c),
        ]]
        items = leaves_by_cat.get(cat_id) or []
        if items:
            for idx, item in enumerate(items, 1):
                l_rows.append([
                    Paragraph(str(idx), st_td_c),
                    Paragraph(escape(item.get("from_fmt") or ""), st_td_c),
                    Paragraph(escape(item.get("to_fmt") or ""), st_td_c),
                    Paragraph(escape(str(item.get("nodays") or "")), st_td_c),
                ])
        else:
            l_rows.append([Paragraph("1", st_td_c), "", "", ""])
        tbl = _boxed_table(l_rows, leave_col_w)
        # Indent slightly to match official PDF
        wrap = Table([["", tbl]], colWidths=[38, sum(leave_col_w)])
        wrap.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        story.append(wrap)
        story.append(Spacer(1, 5))

    story.append(Spacer(1, 10))
    notes_tbl = Table([
        [Paragraph("<b>Note1:</b>", st_note), Paragraph(
            "<b>The purpose of this Self-Assessment report and review is to summarize and evaluate the faculty member's "
            "achievements over the past 12 months and to assist him/her in making further improvement.</b>",
            st_note
        )],
        [Paragraph("<b>Note2:</b>", st_note), Paragraph(
            "<b>The Self-Assessment Reports are written for the period from 1st July to 30th June. The teachers shall initiate "
            "their own SARs on time and ensure that these reach the reviewing authority by the end of July. The onus for "
            "not initiating the report on time will lie on the teacher himself. In the cases of failure to initiate SAR, "
            "disciplinary action shall be initiated by the competent authority. However, if the teacher concerned repeatedly "
            "fails to do so then his annual increment(s) may be withheld by the competent authority.</b>",
            st_note
        )],
    ], colWidths=[42, content_w - 42])
    notes_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(notes_tbl)

    # =========================================================================
    # PAGE 2+: SECTION 2 (PUBLICATIONS & PATENTS/TECH)
    # =========================================================================
    story.append(PageBreak())

    sec2_hdr = Table([[
        Paragraph("<b>2.</b>", st_sans_b),
        Paragraph(
            "<b>List of publications in relevant disciplines /specialization/allotted field during the year, with details "
            "i.e. name of authors, year, volume, number and name(s) of the journals and NAAS rating/Impact factor*.</b>",
            st_sans_b
        ),
    ]], colWidths=[20, content_w - 20])
    sec2_hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(sec2_hdr)
    story.append(Spacer(1, 5))

    gte_sym = "≥" if _SANS == "HAU_Arial" else ">="
    story.append(Paragraph(f"<b>2.1. List of publications with NAAS rating {gte_sym} 6.0</b>", st_sub))
    pub_hi = _clean_rows(dossier.get("pubs"), "description")
    p21_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Description</b>", st_th)]]
    if pub_hi:
        for i, desc in enumerate(pub_hi, 1):
            p21_rows.append([Paragraph(str(i), st_td_r), Paragraph(_nl_to_br(desc), st_td)])
    else:
        p21_rows.append([Paragraph("1", st_td_r), ""])
    story.append(_boxed_table(p21_rows, [40, content_w - 40]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>2.2. List of publications with NAAS rating &lt;6.0</b>", st_sub))
    pub_lo = _clean_rows(dossier.get("pubs_naas"), "description")
    p22_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Description</b>", st_th)]]
    if pub_lo:
        for i, desc in enumerate(pub_lo, 1):
            p22_rows.append([Paragraph(str(i), st_td_r), Paragraph(_nl_to_br(desc), st_td)])
    else:
        p22_rows.append([Paragraph("1", st_td_r), ""])
    story.append(_boxed_table(p22_rows, [40, content_w - 40]))
    story.append(Spacer(1, 7))

    story.append(Paragraph(
        "<b>Publications include research paper in referred journals,popular articles in leading Farm Magazines, "
        "practical manuals, research bulletins and monographs, book(s) and chapter(s) actually published during the year.</b>",
        st_sans_b
    ))
    story.append(Spacer(1, 6))

    # 2(a), 2(b), 2(c)
    pat_txt = (mst.get("PatentCopyright") or "").strip()
    var_txt = (mst.get("VarietiesReleased") or "").strip()
    tech_txt = (mst.get("TechnologyDeveloped") or "").strip()

    story.append(Paragraph("2 (a) Patent/copyright submitted/published/granted :", st_serif))
    if pat_txt:
        story.append(Paragraph(_nl_to_br(pat_txt), ParagraphStyle("Ind1", parent=st_serif, leftIndent=22, spaceBefore=2, spaceAfter=5)))
    else:
        story.append(Spacer(1, 10))

    story.append(Paragraph("&nbsp;&nbsp;&nbsp;(b) Varieties released-status thereof i.e., State or Central, submitted/identified/notified:", st_serif))
    if var_txt:
        story.append(Paragraph(_nl_to_br(var_txt), ParagraphStyle("Ind2", parent=st_serif, leftIndent=22, spaceBefore=2, spaceAfter=5)))
    else:
        story.append(Spacer(1, 10))

    story.append(Paragraph("&nbsp;&nbsp;&nbsp;(c) Technology developed/Discovery/Invention/New Traits/Gene identified and submitted to Genbank :", st_serif))
    if tech_txt:
        story.append(Paragraph(_nl_to_br(tech_txt), ParagraphStyle("Ind3", parent=st_serif, leftIndent=22, spaceBefore=2, spaceAfter=8)))
    else:
        story.append(Spacer(1, 10))

    # =========================================================================
    # SECTION 3(a): FOR TEACHING (Independent + Shared grouped by semester)
    # =========================================================================
    story.append(Paragraph("<b>3(a) For Teaching</b>", st_serif_b))
    story.append(Paragraph("i) Semester wise courses taught/Credit hours/ independent /shared with name", st_serif))
    story.append(Spacer(1, 4))

    ind_courses = []
    sh_courses = []
    for c in dossier.get("courses") or []:
        mode_c = (c.get("SharedIndependent") or "Independent").strip().lower()
        if mode_c == "shared":
            sh_courses.append(c)
        else:
            ind_courses.append(c)

    def _sem_label(sem_val):
        s = str(sem_val or "1").strip()
        if s == "1":
            return f"1st Semester {fy_full}"
        if s == "2":
            return f"2nd Semester {fy_full}"
        return f"Semester {s} {fy_full}"

    # 3(a)(i) a) Independent
    story.append(Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;<b>a) Independent</b>", st_sub))
    ind_data = [[
        Paragraph("<b>S.No.</b>", st_th),
        Paragraph("<b>Name of Course</b>", st_th),
        Paragraph("<b>Title</b>", st_th),
        Paragraph("<b>Cr Hrs.</b>", st_th),
        Paragraph("<b>No. of Student</b>", st_th),
    ]]
    ind_extra = []
    if ind_courses:
        by_sem = {}
        for c in ind_courses:
            sk = str(c.get("Semester") or "1").strip()
            by_sem.setdefault(sk, []).append(c)
        sno = 0
        for sk in sorted(by_sem.keys()):
            r_idx = len(ind_data)
            ind_data.append([Paragraph(f"<b>{escape(_sem_label(sk))}</b>", st_sem), "", "", "", ""])
            ind_extra.append(("SPAN", (0, r_idx), (4, r_idx)))
            for c in by_sem[sk]:
                sno += 1
                ind_data.append([
                    Paragraph(str(sno), st_td_c),
                    Paragraph(escape(c.get("course") or ""), st_td),
                    Paragraph(escape(c.get("title") or ""), st_td),
                    Paragraph(escape(str(c.get("creditHours") or "")), st_td_c),
                    Paragraph(escape(str(c.get("totStu") or "")), st_td_c),
                ])
    else:
        ind_data.append([Paragraph(f"<b>1st Semester {escape(fy_full)}</b>", st_sem), "", "", "", ""])
        ind_extra.append(("SPAN", (0, 1), (4, 1)))
        ind_data.append([Paragraph("1", st_td_c), "", "", "", ""])
    story.append(_boxed_table(ind_data, [34, 112, 211, 50, 80], extra_styles=ind_extra))
    story.append(Spacer(1, 8))

    # 3(a)(i) b) Shared
    story.append(Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;<b>b) Shared</b>", st_sub))
    sh_data = [[
        Paragraph("<b>Sr.No.</b>", st_th),
        Paragraph("<b>Name of Course</b>", st_th),
        Paragraph("<b>Title</b>", st_th),
        Paragraph("<b>Cr Hrs.</b>", st_th),
        Paragraph("<b>No. of Student</b>", st_th),
        Paragraph("<b>Shared With</b>", st_th),
    ]]
    sh_extra = []
    if sh_courses:
        by_sem = {}
        for c in sh_courses:
            sk = str(c.get("Semester") or "1").strip()
            by_sem.setdefault(sk, []).append(c)
        sno = 0
        for sk in sorted(by_sem.keys()):
            r_idx = len(sh_data)
            sh_data.append([Paragraph(f"<b>{escape(_sem_label(sk))}</b>", st_sem), "", "", "", "", ""])
            sh_extra.append(("SPAN", (0, r_idx), (5, r_idx)))
            for c in by_sem[sk]:
                sno += 1
                sh_data.append([
                    Paragraph(str(sno), st_td_c),
                    Paragraph(escape(c.get("course") or ""), st_td),
                    Paragraph(escape(c.get("title") or ""), st_td),
                    Paragraph(escape(str(c.get("creditHours") or "")), st_td_c),
                    Paragraph(escape(str(c.get("totStu") or "")), st_td_c),
                    Paragraph(escape(str(c.get("totLecture") or "")), st_td),
                ])
    else:
        sh_data.append([Paragraph(f"<b>1st Semester {escape(fy_full)}</b>", st_sem), "", "", "", "", ""])
        sh_extra.append(("SPAN", (0, 1), (5, 1)))
        sh_data.append([Paragraph("1", st_td_c), "", "", "", "", ""])
    story.append(_boxed_table(sh_data, [40, 92, 159, 44, 56, 96], extra_styles=sh_extra))
    story.append(Spacer(1, 8))

    # 3(a) ii, iii, iv
    teach_meta = [
        [Paragraph("ii) No. of students guided/Under Guidance (M. Sc. &amp; Ph. D) :", st_serif),
         Paragraph(_nl_to_br(mst.get("majorAdvisor") or ""), st_serif)],
        [Paragraph("iii) No. of departmental seminars delivered (with dates) :", st_serif),
         Paragraph(_nl_to_br(mst.get("seminarsdelivered") or ""), st_serif)],
        [Paragraph("iv) No. of instructional material developed :", st_serif),
         Paragraph(_nl_to_br(mst.get("materialdeveloped") or ""), st_serif)],
    ]
    tm_tbl = Table(teach_meta, colWidths=[250, content_w - 250])
    tm_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(tm_tbl)
    story.append(Spacer(1, 6))

    # =========================================================================
    # SECTION 3(b): FOR RESEARCH
    # =========================================================================
    story.append(Paragraph("<b>3(b). For Research :-</b>", st_serif_b))
    story.append(Paragraph(
        "<b>Details of projects/schemes in which associated as PI/Co-PI, work done and the progress achieved during the year "
        "(brief progress report attached as annexure)</b>",
        st_sans_b
    ))
    story.append(Spacer(1, 4))

    res_nar = Table([[
        Paragraph("<b>No. of schemes/projects submitted/sanctioned/on-going :</b>", st_sans_b),
        Paragraph(_nl_to_br(mst.get("SchemeSubmitted") or ""), st_serif),
    ]], colWidths=[270, content_w - 270])
    res_nar.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(res_nar)

    res_rows = [[
        Paragraph("<b>S.No</b>", st_th),
        Paragraph("<b>Name of the scheme</b>", st_th),
        Paragraph("<b>Name of the Scientist<br/>initiating the Prject</b>", st_th),
        Paragraph("<b>PC/PI/C-PI</b>", st_th),
        Paragraph("<b>Funding agency</b>", st_th),
        Paragraph("<b>Present<br/>Position</b>", st_th),
    ]]
    research_list = dossier.get("research") or []
    if research_list:
        for i, r in enumerate(research_list, 1):
            res_rows.append([
                Paragraph(str(i), st_td_c),
                Paragraph(_nl_to_br(r.get("SchemeName") or ""), st_td),
                Paragraph(_nl_to_br(r.get("Scientistname") or ""), st_td),
                Paragraph(escape(str(r.get("PC") or "")), st_td_c),
                Paragraph(escape(str(r.get("FundingAgency") or "")), st_td),
                Paragraph(escape(str(r.get("PresentPosition") or "")), st_td),
            ])
    else:
        res_rows.append([Paragraph("1", st_td_c), "", "", "", "", ""])
    story.append(_boxed_table(res_rows, [32, 138, 122, 56, 82, 57]))
    story.append(Spacer(1, 8))

    # =========================================================================
    # SECTION 3(c): EXTENSION
    # =========================================================================
    story.append(Paragraph("<b>3(c). Extension :-</b>", st_serif_b))
    ext_items = _clean_rows(dossier.get("extensions"), "Extension")
    ext_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Description</b>", st_th)]]
    if ext_items:
        for i, desc in enumerate(ext_items, 1):
            ext_rows.append([Paragraph(str(i), st_td_c), Paragraph(_nl_to_br(desc), st_td)])
    else:
        ext_rows.append([Paragraph("1", st_td_c), ""])
    story.append(_boxed_table(ext_rows, [36, content_w - 36]))
    story.append(Spacer(1, 8))

    # =========================================================================
    # SECTION 3(d): CAPACITY BUILDING / MONITORING / EVALUATION / REPORTING / INSTITUTION BUILDING
    # =========================================================================
    story.append(Paragraph("<b>3(d). For capacity building/monitoring/evaluation/reporting and institution building:-</b>", st_serif_b))
    cmerib_items = _clean_rows(dossier.get("cmerib"), "Description")
    cm_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Description</b>", st_th)]]
    if cmerib_items:
        for i, desc in enumerate(cmerib_items, 1):
            cm_rows.append([Paragraph(str(i), st_td_c), Paragraph(_nl_to_br(desc), st_td)])
    else:
        cm_rows.append([Paragraph("1", st_td_c), ""])
    story.append(_boxed_table(cm_rows, [36, content_w - 36]))
    story.append(Spacer(1, 8))

    # =========================================================================
    # SECTION 4: PLAN OF WORK FOR NEXT 12 MONTHS
    # =========================================================================
    sec4_hdr = Table([[
        Paragraph("<b>4.</b>", st_serif_b),
        Paragraph(
            "<b>Indicate plan of work for the next 12 months, based on previous experience, in consultation with "
            "the Head of the Department/Scheme Incharge/Technical Programme approved.</b>",
            st_serif_b
        ),
    ]], colWidths=[20, content_w - 20])
    sec4_hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(sec4_hdr)
    plan_txt = (mst.get("IndicatePlan") or "").strip()
    if plan_txt:
        story.append(Paragraph(_nl_to_br(plan_txt), ParagraphStyle("PlanB", parent=st_serif, leftIndent=18, spaceBefore=4, spaceAfter=8)))
    else:
        story.append(Spacer(1, 14))

    # =========================================================================
    # SECTION 5(i) NISSW & 5(ii) AWARDS AND HONOURS
    # =========================================================================
    sec5_hdr = Table([[
        Paragraph("<b>5 (i)</b>", st_serif_b),
        Paragraph(
            "<b>National/International Symposia /Seminar Workshop/Trainings/ Conference attended and "
            "paper(s) presented.</b>",
            st_serif_b
        ),
    ]], colWidths=[30, content_w - 30])
    sec5_hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    nissw_items = _clean_rows(dossier.get("nissw"), "Description")
    n_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Description</b>", st_th)]]
    if nissw_items:
        for i, desc in enumerate(nissw_items, 1):
            n_rows.append([Paragraph(str(i), st_td_c), Paragraph(_nl_to_br(desc), st_td)])
    else:
        n_rows.append([Paragraph("1", st_td_c), ""])
    story.append(KeepTogether([sec5_hdr, Spacer(1, 4), _boxed_table(n_rows, [36, content_w - 36])]))
    story.append(Spacer(1, 7))

    ahr_txt = (mst.get("AHR") or "").strip()
    ahr_tbl = Table([[
        Paragraph("<b>(ii)</b>", st_serif_b),
        Paragraph("Awards and Honours received:", st_serif),
        Paragraph(_nl_to_br(ahr_txt), st_serif),
    ]], colWidths=[26, 155, content_w - 181])
    ahr_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    story.append(ahr_tbl)
    story.append(Spacer(1, 8))

    # =========================================================================
    # SECTION 6: ANY OTHER WORK UNDERTAKEN + SIGNATURE FOOTER
    # =========================================================================
    sec6_hdr = Table([[
        Paragraph("<b>6.</b>", st_serif_b),
        Paragraph(
            "<b>Any other work undertaken:</b><br/>"
            "<b>(The faculty member may also show his participation/ assignment, if any, in "
            "corporate life, committees, hostel/sports/NCC/NSS/cultural or administrative activities of the University)</b>",
            st_serif_b
        ),
    ]], colWidths=[20, content_w - 20])
    sec6_hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(sec6_hdr)
    story.append(Spacer(1, 4))

    act_items = []
    for a in dossier.get("activities") or []:
        txt = (a.get("description1") or a.get("description") or "").strip()
        if txt:
            act_items.append(txt)
    a_rows = [[Paragraph("<b>S.No</b>", st_th), Paragraph("<b>Any other work undertaken</b>", st_th)]]
    if act_items:
        for i, desc in enumerate(act_items, 1):
            a_rows.append([Paragraph(str(i), st_td_c), Paragraph(_nl_to_br(desc), st_td)])
    else:
        a_rows.append([Paragraph("1", st_td_c), ""])
    story.append(_boxed_table(a_rows, [40, content_w - 40]))
    story.append(Spacer(1, 48))

    # Footer: Dated left, Signature + Name right
    sig_tbl = Table([
        [
            Paragraph(f"Dated:&nbsp;&nbsp;&nbsp;{escape(dated_str)}", st_serif),
            Paragraph("Signature", ParagraphStyle("SigC", parent=st_serif, alignment=TA_CENTER)),
        ],
        [
            "",
            Paragraph(f"<b>Name:</b>&nbsp;&nbsp;{escape(emp_name)}", ParagraphStyle("SigN", parent=st_serif, alignment=TA_CENTER)),
        ],
    ], colWidths=[content_w * 0.55, content_w * 0.45])
    sig_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether([sig_tbl]))

    doc.build(story)
    buf.seek(0)
    return buf


def generate_sar_confidential_cert_pdf(dossier):
    """
    Official 1-page CCS HAU SAR Confidential Certificate PDF.
    Matches the exact live Emp_Confidential_Certificate.aspx Crystal Report output bit-by-bit:
      - Top-left CCS HAU emblem + centered bold university & SAR period header
      - 'To' block (Name, SAR-year Designation, Department, CCSHAU, Hisar, Dated : Acceptance Date)
      - Bold 'Subject : Communication of entry Recorded in SAR for the year YYYY-YY'
      - Indented body communicating the Accepting Authority's overall grading
      - Footer Note ('HAU e Governance system generated...') + Date of Submission,
        Date of Acceptance, and 'Downloaded on DD/MM/YYYY'.
    """
    _ensure_fonts()
    from reportlab.pdfgen import canvas as pdf_canvas

    mst = dossier["mst"]
    trns = dossier.get("trns") or []

    # Financial year short form e.g. '2019-2020' -> '2019-20'
    fy_raw = (mst.get("fin_year") or "").strip()
    fy_parts = [p.strip() for p in fy_raw.split("-") if p.strip()]
    if len(fy_parts) == 2 and len(fy_parts[0]) == 4 and len(fy_parts[1]) >= 2:
        fy_short = f"{fy_parts[0]}-{fy_parts[1][-2:]}"
    else:
        fy_short = fy_raw or "-"

    emp_name = (mst.get("empname") or "").strip()
    sar_desig = (mst.get("sar_designation") or mst.get("designation") or "").strip()
    dept = (mst.get("department") or "").strip()

    # Submission date (DD/MM/YYYY) from SAR_Employee_Mst.dated
    submit_dt = (mst.get("submit_date_fmt") or "").strip()
    if not submit_dt and mst.get("dated"):
        try:
            submit_dt = mst["dated"].strftime("%d/%m/%Y")
        except Exception:
            submit_dt = str(mst["dated"])[:10]

    # Accepting authority grade & date of acceptance from final 'Success' transaction
    accepted_rows = [
        t for t in trns
        if (t.get("Status") or "").strip().lower() in ("success", "approved", "accepted")
        and ((t.get("grade_desc") or "").strip() or (t.get("dated_fmt") or "").strip())
    ]
    final_trn = accepted_rows[-1] if accepted_rows else (trns[-1] if trns else None)

    accept_dt = ((final_trn.get("dated_fmt") or "").strip() if final_trn else "") or submit_dt or "-"
    final_grade = ""
    if final_trn and (final_trn.get("grade_desc") or "").strip():
        final_grade = final_trn["grade_desc"].strip()
    else:
        final_grade = (
            (mst.get("grade_accepting") or "").strip()
            or (mst.get("grade_reviewing") or "").strip()
            or (mst.get("grade_reporting") or "").strip()
            or "Recorded"
        )

    downloaded_on = datetime.now().strftime("%d/%m/%Y")

    page_w, page_h = A4
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Confidential Certificate {fy_short} - {emp_name}")
    c.setAuthor("CCS HAU e-Governance ERP")

    # 1. Top-left University Emblem
    logo = _logo_path()
    if os.path.exists(logo):
        try:
            c.drawImage(
                logo, 28, page_h - 106, width=82, height=82,
                preserveAspectRatio=True, mask="auto",
            )
        except Exception:
            pass

    # 2. Centered Header Block (exact live font sizes & spacing)
    cx = page_w / 2 + 34
    c.setFillColor(colors.black)
    c.setFont(_SANS_B, 11.8)
    c.drawCentredString(cx, page_h - 40, "Chaudhary Charan Singh Haryana Agricultural University,")
    c.setFont(_SANS_B, 11.0)
    c.drawCentredString(cx, page_h - 56, "HISAR")
    c.setFont(_SANS_B, 10.6)
    c.drawCentredString(cx, page_h - 72, "SELF-ASSESSMENT REPORT")
    c.setFont(_SANS_B, 10.2)
    c.drawCentredString(cx, page_h - 94, f"Self-Assessment Report for the period {fy_short}")

    # 3. 'To' Addressee Block
    c.setFont(_SANS, 9.6)
    c.drawString(52, page_h - 144, "To")

    addr_x = 110
    y = page_h - 162
    for line in (emp_name, sar_desig, dept, "CCSHAU, Hisar"):
        if line:
            c.drawString(addr_x, y, line)
            y -= 13.5

    y -= 13
    c.drawString(addr_x, y, f"Dated :  {accept_dt}")

    # 4. Bold Subject Line
    subj_y = page_h - 284
    c.setFont(_SANS_B, 10.0)
    c.drawString(46, subj_y, "Subject :")
    c.drawString(104, subj_y, f"Communication of entry Recorded in SAR for the year {fy_short}")

    # 5. Indented Body Paragraph (using ReportLab Paragraph for exact wrapping)
    body_style = ParagraphStyle(
        "CertBody",
        fontName=_SANS,
        fontSize=9.6,
        leading=19.5,
        firstLineIndent=36,
        alignment=TA_LEFT,
        textColor=colors.black,
    )
    body_html = (
        f"In response to Self Appraisal Report submitted by you for the period {escape(fy_short)} , the "
        f"accepting authority, CCS Haryana Agriculture University, Hisar has rated you overall grading as "
        f"&quot;{escape(final_grade)}&quot; ."
    )
    body_p = Paragraph(body_html, body_style)
    body_w = page_w - 70 - 80
    _, body_h = body_p.wrap(body_w, 200)
    body_p.drawOn(c, 70, subj_y - 26 - body_h)

    # 6. Lower Note & Official Dates Block
    note_x = 75
    ny = page_h - 492
    c.setFont(_SANS, 9.4)
    c.drawString(note_x, ny, "Note:")
    ny -= 19.5
    c.drawString(note_x, ny, "This letter is HAU e Governance system generated and therefore does not require any signature.")
    ny -= 25
    c.drawString(note_x, ny, f"Date of Submission : {submit_dt or '-'}")
    ny -= 19.5
    c.drawString(note_x, ny, f"Date of Acceptance : {accept_dt or '-'}")
    ny -= 19.5
    c.drawString(note_x, ny, f"Downloaded on {downloaded_on}")

    c.showPage()
    c.save()
    buf.seek(0)
    return buf
