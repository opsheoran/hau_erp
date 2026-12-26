"""
Exact Live Crystal Reports PDF & Word (.docx) Generators for Budget Management (Module 47).
Replicates every uploaded CCS HAU live report format bit-by-bit:
  1. Actual (Income) Report — Portrait A4, 5-col table
  2. Estimated / Revised Income Statement — Landscape A4, 9-col table + 3 signatures
  3. Create Estimated / Revised / Actual Expense Budget Allocation — Landscape A4, 6-col table
  4. Consolidated Estimated, Approved (Expenditure) — Portrait A4, 7-col grouped (In Lacs)
  5. SOE Report (Expenditure / Income) — Portrait A4, 3-col grouped + Page X of Y
  6. BM-2 Report (Annexure-1) — Portrait A4, 8-col table (Rs In Lacs) + Page X of Y
  7. FORM BM-3 Report — Multi-page Portrait A4 (Metadata box + Details of Posts + 6-col SOE table)
  8. AUC / PUC / GFR 19-A Report — Genuine OOXML .docx (with embedded logo) matching all 4 variants
"""
import io
import os
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A3, A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import report_engine as re_eng
from app.db import DB
from app.security import safe_int


def _fonts():
    re_eng._ensure_fonts()
    return re_eng.FONT_VERDANA, re_eng.FONT_VERDANA_B, re_eng.FONT_ARIAL_B


def _logo_img(width=52, height=52):
    p = re_eng._logo_path()
    if p and os.path.isfile(p):
        try:
            return Image(p, width=width, height=height)
        except Exception:
            pass
    return Paragraph('', ParagraphStyle('empty'))


def _parse_fy_years(fin_name):
    txt = str(fin_name or '').strip()
    try:
        y1 = int(txt.split('-')[0].strip()[:4])
    except Exception:
        y1 = datetime.now().year
    return y1


def _fy_span(y):
    return f"{y}-{y + 1}"


def _fy_short(y):
    return f"{y}-{str(y + 1)[-2:]}"


class NumberedFooterCanvas(rl_canvas.Canvas):
    """Canvas that renders 'Note :' (optional) on left and 'Page X of Y' on right."""
    def __init__(self, *args, show_note=False, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._show_note = show_note

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        f_reg, _, _ = _fonts()
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont(f_reg, 8)
            pw = self._pagesize[0]
            if self._show_note:
                self.drawString(26, 20, "Note :")
            self.drawRightString(pw - 26, 20, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def _st(name, font, size, align=TA_LEFT, leading=None):
    return ParagraphStyle(
        name,
        fontName=font,
        fontSize=size,
        leading=leading or (size + 2.5),
        alignment=align,
        textColor=colors.black,
    )


def _now_strs():
    now = datetime.now()
    dt_us = now.strftime('%m/%d/%Y')
    dt_in = now.strftime('%d/%m/%Y')
    tm_sec = now.strftime('%I:%M:%S%p').lstrip('0')
    tm_hm = now.strftime('%I:%M %p').lstrip('0').lower()
    return dt_us, dt_in, tm_sec, tm_hm


# ==============================================================================
# 1. ACTUAL (INCOME) REPORT — Portrait A4, 5-column exact live Crystal format
# ==============================================================================
def build_actual_income_pdf(hdr, inc_data, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    dt_us, _, tm_sec, _ = _now_strs()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20, rightMargin=20, topMargin=18, bottomMargin=20)
    pw = A4[0] - 40

    s_uni = _st('uni', f_arial_b, 12.5, TA_CENTER, 15)
    s_ddo = _st('ddo', f_bold, 10, TA_CENTER, 13)
    s_sub = _st('sub', f_bold, 9.5, TA_CENTER, 12)
    s_meta = _st('meta', f_bold, 7.5, TA_LEFT, 10)
    s_meta_r = _st('metar', f_bold, 7.5, TA_RIGHT, 10)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 8, TA_LEFT, 10)
    s_td_c = _st('tdc', f_reg, 8, TA_CENTER, 10)
    s_td_r = _st('tdr', f_reg, 8, TA_RIGHT, 10)
    s_tot = _st('tot', f_bold, 8.5, TA_LEFT, 11)
    s_tot_r = _st('totr', f_bold, 8.5, TA_RIGHT, 11)

    fy_txt = hdr.get('fin_year') or inc_data['labels']['fy_full']
    ddo_txt = xml_escape(str(hdr.get('ddo_name') or ''))
    btype_lbl = (hdr.get('budget_type') or 'Actual').strip()

    hdr_tbl = Table([
        [
            _logo_img(54, 54),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 3),
                Paragraph(f"<u>{ddo_txt}</u>", s_ddo),
                Spacer(1, 3),
                Paragraph(f"<u>{xml_escape(btype_lbl)} (Income) {xml_escape(str(fy_txt))}</u>", s_sub),
            ],
        ]
    ], colWidths=[60, pw - 60])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    meta_tbl = Table([
        [
            Paragraph(f"Fund Type : {xml_escape(str(hdr.get('fund_type') or ''))}", s_meta),
            Paragraph("", s_meta),
            Paragraph(f"Date : {dt_us}<br/>Time : {tm_sec}", s_meta_r),
        ],
        [
            Paragraph(f"Auto Budget Code : {xml_escape(str(hdr.get('budget_code') or ''))}", s_meta),
            Paragraph(f"Manual Budget Code : {xml_escape(str(hdr.get('manual_code') or ''))}", s_meta),
            Paragraph("In Rs.", s_meta_r),
        ],
    ], colWidths=[pw * 0.42, pw * 0.34, pw * 0.24])
    meta_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("Scheme Name", s_th),
        Paragraph("Scheme Description", s_th),
        Paragraph("Source Of Income", s_th),
        Paragraph("Budget Actual", s_th),
    ]]
    tot = 0.0
    idx = 1
    for ln in inc_data.get('rows', []):
        amt = float(ln.get('anticipated') or 0.0)
        if suppress_zero and amt == 0:
            continue
        tot += amt
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(str(ln.get('scheme_code') or '')), s_td),
            Paragraph(xml_escape(str(ln.get('scheme_desc') or '')), s_td),
            Paragraph(xml_escape(str(ln.get('soi_name') or ln.get('remarks') or '')), s_td),
            Paragraph(f"{amt:.2f}", s_td_r),
        ])
        idx += 1
    if len(tdata) == 1:
        tdata.append([Paragraph('-', s_td_c), Paragraph('-', s_td), Paragraph('No records found', s_td), Paragraph('', s_td), Paragraph('0.00', s_td_r)])
    tdata.append([Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", s_tot), Paragraph(f"{tot:.2f}", s_tot_r)])

    grid = Table(tdata, colWidths=[pw * 0.09, pw * 0.19, pw * 0.22, pw * 0.29, pw * 0.21], repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))

    # Outer frame box wrapping banner + meta + table just like live Crystal PDF
    outer = Table([[hdr_tbl], [meta_tbl], [grid]], colWidths=[pw])
    outer.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    doc.build([outer])
    buf.seek(0)
    return buf


# ==============================================================================
# 2. ESTIMATED / REVISED INCOME STATEMENT — Landscape A4, 9-col + 3 signatures
# ==============================================================================
def build_estimated_income_pdf(hdr, inc_data, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    dt_us, _, tm_sec, _ = _now_strs()
    buf = io.BytesIO()
    pg = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=pg, leftMargin=20, rightMargin=20, topMargin=18, bottomMargin=20)
    pw = pg[0] - 40

    s_uni = _st('uni', f_arial_b, 13.5, TA_CENTER, 16)
    s_sub = _st('sub', f_bold, 10.5, TA_CENTER, 14)
    s_meta_r = _st('mr', f_bold, 8, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 8, TA_LEFT, 10)
    s_td_c = _st('tdc', f_reg, 8, TA_CENTER, 10)
    s_td_r = _st('tdr', f_reg, 8, TA_RIGHT, 10)
    s_tot_r = _st('totr', f_bold, 8.5, TA_RIGHT, 11)
    s_sig = _st('sig', f_bold, 8.5, TA_LEFT, 11)
    s_sig_c = _st('sigc', f_bold, 8.5, TA_CENTER, 11)
    s_sig_r = _st('sigr', f_bold, 8.5, TA_RIGHT, 11)

    lbl = inc_data['labels']
    fy_full = hdr.get('fin_year') or lbl['fy_full']
    btype_lbl = (hdr.get('budget_type') or 'Estimated').strip().upper()
    est_title = f"REVISED BUDGET ESTIMATES FOR {fy_full}" if 'REV' in btype_lbl else f"BUDGET ESTIMATES FOR {fy_full}"

    top_box = Table([
        [
            _logo_img(60, 60),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 4),
                Paragraph(xml_escape(est_title), s_sub),
                Spacer(1, 3),
                Paragraph("INCOME STATEMENT", s_sub),
            ],
            Paragraph(f"Date : &nbsp;{dt_us}<br/>Time : &nbsp;{tm_sec}", s_meta_r),
        ]
    ], colWidths=[72, pw - 212, 140])
    top_box.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('VALIGN', (2, 0), (2, 0), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))

    unit_row = Table([[Paragraph("(Amount in Rs.)", s_meta_r)]], colWidths=[pw])
    unit_row.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))

    tdata = [[
        Paragraph("Sr. No.", s_th),
        Paragraph("Scheme", s_th),
        Paragraph(f"Actual Income<br/>for<br/>{lbl['fy_prev3']}", s_th),
        Paragraph(f"Revised<br/>Income for<br/>{lbl['fy_prev2']}", s_th),
        Paragraph(f"Budgeted<br/>Income for<br/>{lbl['fy_prev1']}", s_th),
        Paragraph(f"Anticipated<br/>Income for<br/>{lbl['fy_curr']}", s_th),
        Paragraph("Variation,if<br/>any", s_th),
        Paragraph("Reason for<br/>variation,<br/>if any", s_th),
        Paragraph("Source of Income<br/>in brief", s_th),
    ]]
    t1 = t2 = t3 = t4 = 0.0
    idx = 1
    for ln in inc_data.get('rows', []):
        a, r, b, an = float(ln.get('actual_prev3') or 0), float(ln.get('revised_prev2') or 0), float(ln.get('budgeted_prev1') or 0), float(ln.get('anticipated') or 0)
        if suppress_zero and a == 0 and r == 0 and b == 0 and an == 0:
            continue
        t1 += a; t2 += r; t3 += b; t4 += an
        sc_txt = f"{ln.get('scheme_code') or ''}/{ln.get('scheme_desc') or ''}".strip('/')
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(sc_txt), s_td),
            Paragraph(f"{a:.2f}", s_td_r),
            Paragraph(f"{r:.2f}", s_td_r),
            Paragraph(f"{b:.2f}", s_td_r),
            Paragraph(f"{an:.2f}", s_td_r),
            Paragraph(f"{float(ln.get('var1') or 0):.2f} , {float(ln.get('var2') or 0):.2f}", s_td),
            Paragraph(xml_escape(str(ln.get('remarks') or '')), s_td),
            Paragraph(xml_escape(str(ln.get('soi_name') or '')), s_td),
        ])
        idx += 1
    tdata.append([
        Paragraph('', s_td), Paragraph("TOTAL", s_tot_r),
        Paragraph(f"{t1:.2f}", s_tot_r), Paragraph(f"{t2:.2f}", s_tot_r),
        Paragraph(f"{t3:.2f}", s_tot_r), Paragraph(f"{t4:.2f}", s_tot_r),
        Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td),
    ])

    cw = [pw * 0.05, pw * 0.17, pw * 0.11, pw * 0.10, pw * 0.11, pw * 0.11, pw * 0.11, pw * 0.12, pw * 0.12]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))

    sigs = Table([[
        Paragraph("Signature of DDO", s_sig),
        Paragraph("Signature of HOD", s_sig_c),
        Paragraph("Signature of C.O", s_sig_r),
    ]], colWidths=[pw / 3.0, pw / 3.0, pw / 3.0])
    sigs.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 22)]))

    doc.build([top_box, unit_row, grid, sigs])
    buf.seek(0)
    return buf


# ==============================================================================
# 3. ESTIMATED / ACTUAL EXPENSE ALLOCATION REPORT — Exact Live 7-Col Landscape A4
#    Matches ExportedReport (25).pdf & ExportedReport (26).pdf bit-for-bit
# ==============================================================================
def build_exp_allocation_pdf(hdr, exp_data, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    buf = io.BytesIO()
    pg = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=pg, leftMargin=16, rightMargin=16, topMargin=16, bottomMargin=18)
    pw = pg[0] - 32

    s_uni = _st('uni', f_bold, 12.5, TA_CENTER, 15.5)
    s_sub = _st('sub', f_bold, 10.5, TA_CENTER, 13.5)
    s_meta = _st('meta', f_bold, 8.2, TA_LEFT, 11.5)
    s_meta_r = _st('metar', f_bold, 8.2, TA_RIGHT, 10.5)
    s_th = _st('th', f_bold, 8.2, TA_CENTER, 10.5)
    s_td = _st('td', f_reg, 8.2, TA_LEFT, 10.5)
    s_td_r = _st('tdr', f_reg, 8.2, TA_RIGHT, 10.5)
    s_tot_r = _st('totr', f_bold, 8.5, TA_RIGHT, 11)

    lbl = exp_data['labels']
    fy_curr = hdr.get('fin_year') or lbl['fy_full']
    fy_p2 = lbl.get('fy_full_prev2') or _fy_span(_parse_fy_years(fy_curr) - 2)
    fy_p1 = lbl.get('fy_full_prev1') or _fy_span(_parse_fy_years(fy_curr) - 1)
    ddo_sub = f"{hdr.get('ddo_name') or ''},Expenditure,{hdr.get('sector_name') or '-'},{fy_curr}"
    sc_txt = (hdr.get('scheme_name') or '').replace(' / ', '/')

    top_tbl = Table([
        [
            _logo_img(68, 68),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 6),
                Paragraph(xml_escape(ddo_sub), s_sub),
            ],
        ],
        [
            Paragraph(
                f"Fund Type : {xml_escape(str(hdr.get('fund_type') or ''))}<br/>"
                f"Scheme : {xml_escape(sc_txt)}",
                s_meta,
            ),
            Paragraph("", s_meta),
        ],
        [
            Paragraph("", s_meta),
            Paragraph("In Rs.", s_meta_r),
        ],
    ], colWidths=[80, pw - 80])
    top_tbl.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 0.5, colors.black),
        ('LINEBEFORE', (0, 0), (0, -1), 0.5, colors.black),
        ('LINEAFTER', (-1, 0), (-1, -1), 0.5, colors.black),
        ('SPAN', (0, 1), (1, 1)),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 4),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 2),
        ('TOPPADDING', (0, 1), (-1, 1), 2),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 2),
        ('TOPPADDING', (0, 2), (-1, 2), 6),
        ('BOTTOMPADDING', (0, 2), (-1, 2), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))

    rows = exp_data.get('rows', [])
    use_app_col = any(float(ln.get('app_amt') or 0) != 0 for ln in rows)
    has_orig_prev1 = any(float(ln.get('orig_prev1') or 0) != 0 for ln in rows)

    btype_lbl = (hdr.get('budget_type') or 'Estimated').strip().upper()
    dem_col_hdr = f"Actual Budget<br/>{fy_curr}" if 'ACT' in btype_lbl else f"Budget Demanded<br/>{fy_curr}"

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("SOE code", s_th),
        Paragraph("Standard object of expenditure", s_th),
        Paragraph(f"Revised Budget<br/>{fy_p2}", s_th),
        Paragraph(f"Original Provision<br/>{fy_p1}", s_th),
        Paragraph(dem_col_hdr, s_th),
        Paragraph(f"Budget Sanction<br/>{fy_curr}", s_th),
    ]]
    t_r = t_o = t_d = t_s = 0.0
    idx = 1
    for ln in rows:
        rv = float(ln.get('rev_prev2') or 0)
        og = float(ln.get('orig_prev1') or 0)
        dm = float(ln.get('app_amt') or 0) if use_app_col else float(ln.get('amount') or 0)
        sn = float(ln.get('sanc_amt') or 0)
        if suppress_zero and rv == 0 and og == 0 and dm == 0 and sn == 0:
            continue
        t_r += rv; t_o += og; t_d += dm; t_s += sn
        soe_grp_code = str(ln.get('group_code') or ln.get('soe_code') or '')
        tdata.append([
            Paragraph(str(idx), s_td_r),
            Paragraph(xml_escape(soe_grp_code), s_td),
            Paragraph(xml_escape(str(ln.get('soe_name') or '')), s_td),
            Paragraph(f"{rv:.2f}", s_td_r),
            Paragraph(f"{og:.2f}" if has_orig_prev1 else "", s_td_r),
            Paragraph(f"{dm:.2f}", s_td_r),
            Paragraph(f"{sn:.2f}", s_td_r),
        ])
        idx += 1

    tdata.append([
        Paragraph('', s_td),
        Paragraph('', s_td),
        Paragraph("Total", s_tot_r),
        Paragraph(f"{t_r:.2f}", s_tot_r),
        Paragraph(f"{t_o:.2f}" if has_orig_prev1 else "", s_tot_r),
        Paragraph(f"{t_d:.2f}", s_tot_r),
        Paragraph(f"{t_s:.2f}", s_tot_r),
    ])

    cw = [pw * 0.065, pw * 0.095, pw * 0.225, pw * 0.165, pw * 0.150, pw * 0.150, pw * 0.150]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('VALIGN', (0, 1), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, 0), 5),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('TOPPADDING', (0, 1), (-1, -2), 5),
        ('BOTTOMPADDING', (0, 1), (-1, -2), 5),
        ('TOPPADDING', (0, -1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))

    doc.build([top_tbl, grid])
    buf.seek(0)
    return buf


# ==============================================================================
# 3C. DEPARTMENT WISE SOE WISE DRAFT REPORT PDF — Landscape A4
# ==============================================================================
def build_dept_soe_draft_pdf(data):
    f_reg, f_bold, _ = _fonts()
    buf = io.BytesIO()
    pg = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=pg, leftMargin=16, rightMargin=16, topMargin=16, bottomMargin=20)
    pw = pg[0] - 32

    s_uni = _st('uni', f_bold, 12.5, TA_CENTER, 15.5)
    s_sub = _st('sub', f_bold, 10, TA_CENTER, 13)
    s_meta = _st('meta', f_bold, 8, TA_LEFT, 11)
    s_meta_r = _st('metar', f_bold, 8, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 8, TA_LEFT, 10)
    s_td_r = _st('tdr', f_reg, 8, TA_RIGHT, 10)
    s_tot_r = _st('totr', f_bold, 8.5, TA_RIGHT, 11)

    fy_txt = str(data.get('fy') or '')
    ctrl_name = str(data.get('ctrl_name') or 'Controlling Office')
    fund_txt = str(data.get('fund') or '')
    sc_txt = str(data.get('scheme') or '')

    top_tbl = Table([
        [
            _logo_img(58, 58),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 4),
                Paragraph(f"Department Wise SOE Wise Draft Report ({xml_escape(ctrl_name)}, {xml_escape(fy_txt)})", s_sub),
            ],
        ],
        [
            Paragraph(f"Fund Type : {xml_escape(fund_txt)} &nbsp;&nbsp;|&nbsp;&nbsp; Scheme : {xml_escape(sc_txt)}", s_meta),
            Paragraph("In Rs.", s_meta_r),
        ],
    ], colWidths=[72, pw - 72])
    top_tbl.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 0.5, colors.black),
        ('LINEBEFORE', (0, 0), (0, -1), 0.5, colors.black),
        ('LINEAFTER', (-1, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("Department", s_th),
        Paragraph("Sub-Department", s_th),
        Paragraph("SOE Code", s_th),
        Paragraph("Standard Object of Expenditure", s_th),
        Paragraph("Demanded", s_th),
        Paragraph("Approved", s_th),
        Paragraph("Sanctioned", s_th),
    ]]
    t_req = t_app = t_sanc = 0.0
    for i, r in enumerate(data.get('rows') or [], 1):
        rq = float(r.get('req_amt') or 0)
        ap = float(r.get('app_amt') or 0)
        sn = float(r.get('sanc_amt') or 0)
        t_req += rq; t_app += ap; t_sanc += sn
        tdata.append([
            Paragraph(str(i), s_td_r),
            Paragraph(xml_escape(str(r.get('ddo_name') or '')), s_td),
            Paragraph(xml_escape(str(r.get('sector_name') or '-')), s_td),
            Paragraph(xml_escape(str(r.get('group_code') or r.get('soe_code') or '')), s_td),
            Paragraph(xml_escape(str(r.get('soe_name') or '')), s_td),
            Paragraph(f"{rq:.2f}", s_td_r),
            Paragraph(f"{ap:.2f}", s_td_r),
            Paragraph(f"{sn:.2f}", s_td_r),
        ])
    if len(tdata) == 1:
        tdata.append([Paragraph('-', s_td_r), Paragraph('-', s_td), Paragraph('No matching draft records found', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('0.00', s_td_r), Paragraph('0.00', s_td_r), Paragraph('0.00', s_td_r)])
    tdata.append([
        Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td),
        Paragraph("Total", s_tot_r),
        Paragraph(f"{t_req:.2f}", s_tot_r), Paragraph(f"{t_app:.2f}", s_tot_r), Paragraph(f"{t_sanc:.2f}", s_tot_r),
    ])

    cw = [pw * 0.05, pw * 0.16, pw * 0.15, pw * 0.09, pw * 0.22, pw * 0.11, pw * 0.11, pw * 0.11]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('VALIGN', (0, 1), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    doc.build([top_tbl, grid])
    buf.seek(0)
    return buf


# ==============================================================================
# 3B. REVISED EXPENDITURE PRINT PDF — Landscape 11-Col exact ExportedReport (24)
# ==============================================================================
def build_revised_exp_pdf(hdr, exp_data, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    dt_us, _, tm_sec, _ = _now_strs()
    buf = io.BytesIO()
    pagesz = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=pagesz, leftMargin=16, rightMargin=16, topMargin=14, bottomMargin=16)
    pw = pagesz[0] - 32

    s_uni = _st('runi', f_arial_b, 13.5, TA_CENTER, 16)
    s_sub = _st('rsub', f_bold, 9.5, TA_CENTER, 12)
    s_meta = _st('rmeta', f_bold, 8.5, TA_LEFT, 11)
    s_meta_r = _st('rmetar', f_bold, 8.5, TA_RIGHT, 11)
    s_th = _st('rth', f_bold, 7.5, TA_CENTER, 9.5)
    s_td = _st('rtd', f_reg, 7.5, TA_LEFT, 9.5)
    s_td_c = _st('rtdc', f_reg, 7.5, TA_CENTER, 9.5)
    s_td_r = _st('rtdr', f_reg, 7.5, TA_RIGHT, 9.5)
    s_tot_r = _st('rtotr', f_bold, 8, TA_RIGHT, 10)
    s_sig = _st('rsig', f_bold, 9, TA_CENTER, 12)

    lbl = exp_data['labels']
    fy_curr = hdr.get('fin_year') or lbl['fy_full']
    y1 = _parse_fy_years(fy_curr)
    y2 = y1 + 1
    ddo_name = str(hdr.get('ddo_name') or '')
    sec_name = str(hdr.get('sector_name') or '-')
    sc_txt = str(hdr.get('scheme_name') or '').replace(' / ', '/')
    ddo_sub = f"{ddo_name},Expenditure,{sec_name},{fy_curr}"

    hdr_tbl = Table([
        [
            _logo_img(58, 58),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 4),
                Paragraph(xml_escape(ddo_sub), s_sub),
            ],
            Paragraph(f"Date : {dt_us}<br/>Time : {tm_sec}", s_meta_r),
        ],
    ], colWidths=[66, pw - 196, 130])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('VALIGN', (2, 0), (2, 0), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    meta_tbl = Table([
        [Paragraph("Part-B:Expenditure", s_meta), Paragraph("", s_meta)],
        [Paragraph(f"Name of Scheme : {xml_escape(sc_txt)}", s_meta), Paragraph("", s_meta)],
        [Paragraph(f"Name of Department : {xml_escape(ddo_name)}", s_meta), Paragraph("In Rs.", s_meta_r)],
    ], colWidths=[pw * 0.80, pw * 0.20])
    meta_tbl.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("Standard Object of<br/>Expenditure", s_th),
        Paragraph(f"Revised Budget<br/>Allotment for<br/>{fy_curr}", s_th),
        Paragraph(f"Actual<br/>Expenditure<br/>upto<br/>30/09/{y1}", s_th),
        Paragraph(f"Anticipated exp.<br/>from<br/>10/{y1} to<br/>3/{y2}", s_th),
        Paragraph(f"Total<br/>Expenditure<br/>{fy_curr}", s_th),
        Paragraph("Excess", s_th),
        Paragraph("Saving", s_th),
        Paragraph("Liability of ADA<br/>to be sanctioned", s_th),
        Paragraph("Actual<br/>Expenditure<br/>of previous<br/>year", s_th),
        Paragraph("Justification for<br/>excess demand,<br/>if any", s_th),
    ]]

    t_allot = t_act = t_ant = t_tot = t_exc = t_sav = t_lia = t_prv = 0.0
    idx = 1
    for ln in exp_data.get('rows', []):
        allot = float(ln.get('rev_allotment') or 0.0)
        act_u = float(ln.get('actual_upto') or 0.0)
        ant_m = float(ln.get('exp_upto_march') or 0.0)
        tot_e = float(ln.get('total_exp') or round(act_u + ant_m, 2))
        exc = float(ln.get('excess') or max(0.0, round(tot_e - allot, 2)))
        sav = float(ln.get('saving') or max(0.0, round(allot - tot_e, 2)))
        lia = float(ln.get('liability') or 0.0)
        prv = float(ln.get('last_actual') or 0.0)
        if suppress_zero and allot == 0 and act_u == 0 and ant_m == 0 and tot_e == 0 and exc == 0 and sav == 0:
            continue
        t_allot += allot; t_act += act_u; t_ant += ant_m; t_tot += tot_e
        t_exc += exc; t_sav += sav; t_lia += lia; t_prv += prv
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(str(ln.get('soe_name') or '')), s_td),
            Paragraph(f"{allot:.2f}", s_td_r),
            Paragraph(f"{act_u:.2f}", s_td_r),
            Paragraph(f"{ant_m:.2f}", s_td_r),
            Paragraph(f"{tot_e:.2f}", s_td_r),
            Paragraph(f"{exc:.2f}", s_td_r),
            Paragraph(f"{sav:.2f}", s_td_r),
            Paragraph(f"{lia:.2f}", s_td_r),
            Paragraph(f"{prv:.2f}", s_td_r),
            Paragraph(xml_escape(str(ln.get('remarks') or '')), s_td),
        ])
        idx += 1

    tdata.append([
        Paragraph("", s_td),
        Paragraph("In Rs.", s_tot_r),
        Paragraph(f"{t_allot:.2f}", s_tot_r),
        Paragraph(f"{t_act:.2f}", s_tot_r),
        Paragraph(f"{t_ant:.2f}", s_tot_r),
        Paragraph(f"{t_tot:.2f}", s_tot_r),
        Paragraph(f"{t_exc:.2f}", s_tot_r),
        Paragraph(f"{t_sav:.2f}", s_tot_r),
        Paragraph(f"{t_lia:.2f}", s_tot_r),
        Paragraph(f"{t_prv:.2f}", s_tot_r),
        Paragraph("", s_td),
    ])

    cw = [
        pw * 0.032, pw * 0.118, pw * 0.095, pw * 0.095, pw * 0.095,
        pw * 0.088, pw * 0.075, pw * 0.088, pw * 0.095, pw * 0.095, pw * 0.124,
    ]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, 0), 'TOP'),
        ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))

    sig_tbl = Table([[
        Paragraph("Signature of DDO", _st('sl', f_bold, 9, TA_LEFT, 12)),
        Paragraph("Signature of HOD", s_sig),
        Paragraph("Signature of C.O", _st('sr', f_bold, 9, TA_RIGHT, 12)),
    ]], colWidths=[pw * 0.34, pw * 0.32, pw * 0.34])
    sig_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 22),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))

    doc.build([hdr_tbl, Spacer(1, 2), meta_tbl, Spacer(1, 4), grid, sig_tbl])
    buf.seek(0)
    return buf


# ==============================================================================
# 4. CONSOLIDATED ESTIMATED, APPROVED (EXPENDITURE) — Portrait A4, 7-col In Lacs
# ==============================================================================
def build_consolidated_exp_pdf(fin_name, fund_name, scheme_code, rows, report_title=None, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    _, dt_in, _, tm_hm = _now_strs()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=16, bottomMargin=20)
    pw = A4[0] - 36

    y1 = _parse_fy_years(fin_name)
    s_uni = _st('uni', f_arial_b, 12.2, TA_CENTER, 15)
    s_sub = _st('sub', f_bold, 10, TA_CENTER, 13)
    s_meta = _st('meta', f_bold, 8, TA_LEFT, 11)
    s_meta_r = _st('metar', f_bold, 8, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 7.8, TA_LEFT, 9.5)
    s_td_b = _st('tdb', f_bold, 7.8, TA_LEFT, 9.5)
    s_td_c = _st('tdc', f_reg, 7.8, TA_CENTER, 9.5)
    s_td_bc = _st('tdbc', f_bold, 7.8, TA_CENTER, 9.5)
    s_td_r = _st('tdr', f_reg, 7.8, TA_RIGHT, 9.5)
    s_tot_r = _st('totr', f_bold, 8, TA_RIGHT, 10)

    ttl = report_title or f"Consolidated Estimated,Approved (Expenditure) {fin_name}"
    hdr_tbl = Table([
        [
            _logo_img(52, 52),
            [
                Paragraph(f"<u>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</u>", s_uni),
                Spacer(1, 4),
                Paragraph(f"<u>{xml_escape(ttl)}</u>", s_sub),
            ],
        ]
    ], colWidths=[58, pw - 58])
    hdr_tbl.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))

    meta_tbl = Table([
        [
            Paragraph(f"Fund Type : {xml_escape(str(fund_name or 'All'))}<br/>Scheme : [{xml_escape(str(scheme_code or 'ALL'))}]", s_meta),
            Paragraph(f"Date : {dt_in}<br/>Time : {tm_hm}<br/>Rs. In Lacs", s_meta_r),
        ]
    ], colWidths=[pw * 0.65, pw * 0.35])
    meta_tbl.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'BOTTOM'), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("SOE<br/>Code", s_th),
        Paragraph("Standard Object of Expenditure", s_th),
        Paragraph(f"Actual<br/>{_fy_span(y1 - 3)}", s_th),
        Paragraph(f"Actual<br/>{_fy_span(y1 - 2)}", s_th),
        Paragraph(f"Actual<br/>{_fy_span(y1 - 1)}", s_th),
        Paragraph("Budget<br/>Requested", s_th),
    ]]

    # Group by nature -> SOE group
    sno = 1
    g_a3 = g_a2 = g_a1 = g_req = 0.0
    cur_nat = None
    cur_grp = None
    n_a3 = n_a2 = n_a1 = n_req = 0.0

    def _flush_nat():
        nonlocal n_a3, n_a2, n_a1, n_req
        if cur_nat is not None:
            tdata.append([
                Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", s_td_b),
                Paragraph(f"{n_a3:.8f}", s_tot_r), Paragraph(f"{n_a2:.8f}", s_tot_r),
                Paragraph(f"{n_a1:.8f}", s_tot_r), Paragraph(f"{n_req:.8f}", s_tot_r),
            ])
        n_a3 = n_a2 = n_a1 = n_req = 0.0

    for r in rows:
        a3 = float(r.get('act3') or 0) / 100000.0
        a2 = float(r.get('act2') or 0) / 100000.0
        a1 = float(r.get('act1') or 0) / 100000.0
        rq = float(r.get('req_amt') or 0) / 100000.0
        if suppress_zero and a3 == 0 and a2 == 0 and a1 == 0 and rq == 0:
            continue
        nat = r.get('nature_name') or 'Revenue Expenditure (Recurring)'
        if nat != cur_nat:
            _flush_nat()
            cur_nat = nat
            cur_grp = None
            tdata.append([Paragraph('', s_td), Paragraph('', s_td), Paragraph(xml_escape(nat), s_td_b), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td)])
        grp = r.get('group_name') or ''
        grp_code = r.get('group_code') or ''
        if grp and grp != cur_grp:
            cur_grp = grp
            tdata.append([Paragraph(str(sno), s_td_c), Paragraph(xml_escape(grp_code), s_td_bc), Paragraph(xml_escape(grp), s_td_b), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td)])
            sno += 1
        tdata.append([
            Paragraph(str(sno), s_td_c),
            Paragraph(xml_escape(str(r.get('soe_code') or '')), s_td_c),
            Paragraph("&nbsp;&nbsp;" + xml_escape(str(r.get('soe_name') or '')), s_td),
            Paragraph(f"{a3:.8f}", s_td_r), Paragraph(f"{a2:.8f}", s_td_r),
            Paragraph(f"{a1:.8f}", s_td_r), Paragraph(f"{rq:.8f}", s_td_r),
        ])
        sno += 1
        n_a3 += a3; n_a2 += a2; n_a1 += a1; n_req += rq
        g_a3 += a3; g_a2 += a2; g_a1 += a1; g_req += rq

    _flush_nat()
    tdata.append([
        Paragraph('', s_td), Paragraph('', s_td), Paragraph("Grand Total", s_td_b),
        Paragraph(f"{g_a3:.8f}", s_tot_r), Paragraph(f"{g_a2:.8f}", s_tot_r),
        Paragraph(f"{g_a1:.8f}", s_tot_r), Paragraph(f"{g_req:.8f}", s_tot_r),
    ])

    cw = [pw * 0.06, pw * 0.09, pw * 0.37, pw * 0.12, pw * 0.12, pw * 0.12, pw * 0.12]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))

    doc.build([hdr_tbl, meta_tbl, grid])
    buf.seek(0)
    return buf


# ==============================================================================
# 5. SOE REPORT — Portrait A4, 3-col grouped (ExportedReport(3).pdf)
# ==============================================================================
def build_soe_report_pdf(cat_label, rows):
    f_reg, f_bold, f_arial_b = _fonts()
    _, dt_in, _, tm_hm = _now_strs()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=24, rightMargin=24, topMargin=18, bottomMargin=34)
    pw = A4[0] - 48

    s_uni = _st('uni', f_arial_b, 12, TA_CENTER, 15)
    s_sub = _st('sub', f_bold, 10, TA_CENTER, 13)
    s_meta_r = _st('mr', f_bold, 8, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8.5, TA_CENTER, 11)
    s_td = _st('td', f_reg, 8.2, TA_LEFT, 10.5)
    s_td_b = _st('tdb', f_bold, 8.2, TA_LEFT, 10.5)
    s_td_c = _st('tdc', f_reg, 8.2, TA_CENTER, 10.5)
    s_td_r = _st('tdr', f_reg, 8.2, TA_RIGHT, 10.5)

    hdr_tbl = Table([
        [
            _logo_img(54, 54),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 5),
                Paragraph(f"SOE Report ( {xml_escape(cat_label)} )", s_sub),
            ],
        ],
        [
            Paragraph("", s_td),
            Paragraph(f"Date : {dt_in}<br/>Time : {tm_hm}", s_meta_r),
        ],
    ], colWidths=[60, pw - 60])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (1, 1), (1, 1), 35),
    ]))

    tdata = [[Paragraph("S.No.", s_th), Paragraph("SOE Code", s_th), Paragraph("SOE Description", s_th)]]
    sno = 1
    cur_grp = None
    for r in rows:
        grp_name = (r.get('grp_name') or '').strip()
        grp_code = (r.get('grp_code') or '').strip()
        if grp_name and grp_name != cur_grp:
            cur_grp = grp_name
            tdata.append([Paragraph(str(sno), s_td_c), Paragraph(xml_escape(grp_code), s_td_r), Paragraph(xml_escape(grp_name), s_td_b)])
            sno += 1
        tdata.append([
            Paragraph(str(sno), s_td_c),
            Paragraph(xml_escape(str(r.get('code') or '')), s_td_r),
            Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;" + xml_escape(str(r.get('name') or '')), s_td),
        ])
        sno += 1

    grid = Table(tdata, colWidths=[pw * 0.07, pw * 0.14, pw * 0.79], repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))

    doc.build([hdr_tbl, grid], canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf


# ==============================================================================
# 6. BM-2 REPORT (ANNEXURE-1) — Portrait A4, 8-col (Single & All Schemes)
# ==============================================================================
_BM2_SOE_ORDER = [
    41, 44, 40, 43, 48, 24, 25, 26, 27, 37, 42,
    1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 13, 14, 15,
    16, 17, 19, 20, 21, 22, 36, 38, 39, 46, 47,
]
_BM2_SOE_RANK = {sid: idx for idx, sid in enumerate(_BM2_SOE_ORDER)}


def build_bm2_report_pdf(fin_name, fund_name, scheme_code, rows_or_blocks, suppress_zero=False):
    """Exact live BM-2 (Annexure-1) Portrait A4 PDF supporting both single-scheme and all-schemes (page-per-scheme, continuous S.No. & cumulative Total)."""
    f_reg, f_bold, f_arial_b = _fonts()
    _, dt_in, _, tm_hm = _now_strs()
    tm_hm_low = tm_hm.lower()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20, rightMargin=18, topMargin=14, bottomMargin=30)
    pw = A4[0] - 38

    y1 = _parse_fy_years(fin_name)
    s_uni = _st('bm2_uni', f_arial_b, 10.6, TA_CENTER, 13)
    s_sub_lg = _st('bm2_subl', f_bold, 9.8, TA_CENTER, 12.5)
    s_sub = _st('bm2_sub', f_bold, 8.8, TA_CENTER, 11.5)
    s_meta_r = _st('bm2_mr', f_bold, 7.6, TA_RIGHT, 10.5)
    s_th = _st('bm2_th', f_bold, 7.4, TA_CENTER, 9.4)
    s_th_l = _st('bm2_thl', f_bold, 7.4, TA_LEFT, 9.4)
    s_td = _st('bm2_td', f_reg, 7.5, TA_LEFT, 9.4)
    s_td_c = _st('bm2_tdc', f_reg, 7.5, TA_CENTER, 9.4)
    s_td_r = _st('bm2_tdr', f_reg, 7.5, TA_RIGHT, 9.4)
    s_tot_r = _st('bm2_totr', f_bold, 7.6, TA_RIGHT, 9.6)
    s_tot_c = _st('bm2_totc', f_bold, 7.8, TA_CENTER, 9.6)

    # Accept either scheme-block list [{'scheme_code': ..., 'rows': [...]}] or legacy flat row list
    if rows_or_blocks and isinstance(rows_or_blocks[0], dict) and 'rows' in rows_or_blocks[0]:
        blocks = rows_or_blocks
    else:
        blocks = [{'scheme_code': scheme_code or 'ALL', 'rows': rows_or_blocks or []}]

    cw = [34.0, 100.0, 68.0, 86.0, 67.0, 66.0, 68.0, pw - 489.0]
    hdr_row = [
        Paragraph("S. No.", s_th),
        Paragraph("Major Head<br/>Minor Head<br/>Standard object of<br/>Expenditure", s_th_l),
        Paragraph(f"Budget<br/>{_fy_span(y1)}", s_th),
        Paragraph(f"Accounts<br/>{_fy_span(y1 - 2)}", s_th),
        Paragraph(f"Actuals of<br/>previous year<br/>{_fy_span(y1 - 1)}<br/>last 6 months", s_th),
        Paragraph(f"Actuals of<br/>current year<br/>{_fy_span(y1)}<br/>first 6<br/>months", s_th),
        Paragraph(f"Revised<br/>estimates<br/>{_fy_span(y1)}<br/>Proposed by<br/>Head of Deptt.", s_th),
        Paragraph(f"Budget<br/>Estimates<br/>{_fy_span(y1 + 1)}<br/>proposed by<br/>Head of<br/>Deptt.", s_th_l),
    ]
    tbl_style = TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.55, colors.black),
        ('VALIGN', (0, 0), (-1, 0), 'TOP'),
        ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 4.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 4.5),
        ('TOPPADDING', (0, 1), (-1, -1), 8.2),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 8.2),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ])

    story = []
    cum_b = cum_acc = cum_p6 = cum_c6 = cum_rev = cum_be = 0.0
    s_no = 1

    for b_idx, blk in enumerate(blocks):
        if b_idx > 0:
            story.append(PageBreak())

        sc_lbl = blk.get('scheme_code') or scheme_code or 'ALL'
        f_lbl = blk.get('fund_name') or fund_name or 'Plan'

        hdr_tbl = Table([
            [
                _logo_img(54, 54),
                [
                    Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                    Spacer(1, 3),
                    Paragraph(f"<u>{xml_escape(str(f_lbl))}, {xml_escape(str(sc_lbl))}</u>", s_sub_lg),
                    Paragraph("<u>Annexure-1</u>", s_sub),
                    Spacer(1, 3),
                    Paragraph("<u>BM-2</u>", s_sub),
                ],
            ],
            [
                Paragraph("", s_td),
                Paragraph(f"Date : {dt_in}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<br/>Time : {tm_hm_low}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<br/>Rs In Lacs", s_meta_r),
            ],
        ], colWidths=[58, pw - 58])
        hdr_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(hdr_tbl)

        tdata = [hdr_row]
        for r in blk.get('rows') or []:
            raw_b = r.get('bud_curr')
            raw_acc = r.get('acct_prev2')
            b_val = None if raw_b is None else (float(raw_b) / 100000.0)
            acc_val = None if raw_acc is None else float(raw_acc)
            p6 = float(r.get('act_prev_6m') or 0)
            c6 = float(r.get('act_curr_6m') or 0)
            rv = float(r.get('rev_curr') or 0) / 100000.0
            be = float(r.get('est_next') or 0) / 100000.0
            if suppress_zero and (b_val or 0) == 0 and (acc_val or 0) == 0 and p6 == 0 and c6 == 0 and rv == 0 and be == 0:
                continue
            cum_b += (b_val or 0.0)
            cum_acc += (acc_val or 0.0)
            cum_p6 += p6
            cum_c6 += c6
            cum_rev += rv
            cum_be += be
            tdata.append([
                Paragraph(f"{s_no:,}", s_td_c),
                Paragraph(xml_escape(str(r.get('soe_name') or '')), s_td),
                Paragraph("" if b_val is None else f"{b_val:,.2f}", s_td_r),
                Paragraph("" if acc_val is None else f"{acc_val:,.2f}", s_td_r),
                Paragraph(f"{p6:,.2f}", s_td_r),
                Paragraph(f"{c6:,.4f}", s_td_r),
                Paragraph(f"{rv:,.4f}", s_td_r),
                Paragraph(f"{be:,.2f}", s_td_r),
            ])
            s_no += 1

        tdata.append([
            Paragraph('', s_td),
            Paragraph("Total", s_tot_c),
            Paragraph(f"{cum_b:,.2f}", s_tot_r),
            Paragraph(f"{cum_acc:,.2f}", s_tot_r),
            Paragraph(f"{cum_p6:,.2f}", s_tot_r),
            Paragraph(f"{cum_c6:,.4f}", s_tot_r),
            Paragraph(f"{cum_rev:,.4f}", s_tot_r),
            Paragraph(f"{cum_be:,.2f}", s_tot_r),
        ])

        grid = Table(tdata, colWidths=cw, repeatRows=0)
        grid.setStyle(tbl_style)
        story.append(grid)

    doc.build(story, canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf


# ==============================================================================
# 7. FORM BM-3 REPORT — Multi-page Portrait US Letter (Exact 11-page live layout)
# ==============================================================================
class _BM3FooterCanvas(rl_canvas.Canvas):
    """Exact live BM-3 Crystal Report footer: 'Note :' left, 'Page X of Y' right."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        f_reg, _, _ = _fonts()
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont(f_reg, 7.5)
            self.drawString(23.2, 52.2, "Note :")
            self.drawRightString(549.0, 55.2, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def _bm3_fmt_int_or_dec(val):
    v = float(val or 0.0)
    if abs(v - round(v)) < 1e-6:
        return f"{int(round(v))}"
    return f"{v:.2f}"


def build_bm3_report_pdf(fin_name, blocks, suppress_zero=False):
    f_reg, f_bold, _ = _fonts()
    f_arial = re_eng.FONT_ARIAL
    buf = io.BytesIO()
    # Exact US Letter Portrait (612 x 792 pt) matching live Crystal Report BM3 Report.pdf
    doc = SimpleDocTemplate(
        buf, pagesize=letter,
        leftMargin=20.2, rightMargin=25.5,
        topMargin=18.0, bottomMargin=78.0,
    )
    pw = letter[0] - 20.2 - 25.5  # 566.3 pt (x = 20.2 .. 586.5)

    y1 = _parse_fy_years(fin_name)
    fy_p2 = _fy_span(y1 - 2)
    fy_p1 = _fy_span(y1 - 1)

    s_uni = _st('bm3_uni', f_bold, 10.0, TA_CENTER, 12.5)
    s_sub = _st('bm3_sub', f_bold, 7.5, TA_CENTER, 10.0)
    s_bar_l = _st('bm3_barl', f_bold, 8.25, TA_LEFT, 10.5)
    s_bar_c = _st('bm3_barc', f_bold, 8.25, TA_CENTER, 10.5)
    s_bar_r = _st('bm3_barr', f_bold, 8.25, TA_RIGHT, 10.5)
    s_ml = _st('bm3_ml', f_bold, 7.5, TA_LEFT, 9.5)
    s_mv = _st('bm3_mv', f_reg, 7.5, TA_LEFT, 9.5)
    s_mv_nm = _st('bm3_mvnm', f_arial, 8.95, TA_LEFT, 10.5)
    s_dp_hdr = ParagraphStyle('bm3_dph', fontName=f_bold, fontSize=8.25, leading=11.0,
                              alignment=TA_LEFT, leftIndent=20.8, textColor=colors.black)
    s_post = ParagraphStyle('bm3_post', fontName=f_reg, fontSize=7.45, leading=16.7,
                            alignment=TA_LEFT, leftIndent=20.8, textColor=colors.black)
    s_th = _st('bm3_th', f_bold, 8.25, TA_CENTER, 11.5)
    s_td = _st('bm3_td', f_reg, 7.45, TA_CENTER, 9.8)
    s_td_l = _st('bm3_tdl', f_reg, 7.45, TA_LEFT, 9.8)
    s_tot_r = _st('bm3_totr', f_bold, 8.25, TA_RIGHT, 10.0)
    s_tot_c = _st('bm3_totc', f_bold, 7.45, TA_CENTER, 10.0)

    story = []
    if not blocks:
        blocks = [{
            'scheme_code': '-', 'scheme_group': '-', 'fund_type': '-', 'scheme_name': 'No records found',
            'year_start': '', 'expiry': '', 'hq_ddo': '-', 'ant_inc': '', 'bud_inc': '',
            'sources': '100.00% Haryana State', 'est_total': 0.0, 'posts': [], 'soes': [],
        }]

    for b_idx, blk in enumerate(blocks):
        if b_idx > 0:
            story.append(PageBreak())

        # Header banner: circular university logo (72 x 67.5) + title + underlined FORM BM-3
        hdr_tbl = Table([[
            _logo_img(70, 66),
            [
                Spacer(1, 4),
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 12),
                Paragraph("<u>FORM BM-3</u>", s_sub),
            ],
        ]], colWidths=[76, pw - 76])
        hdr_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 14))

        # Scheme top bar (Scheme Code - XXXX   |   Agri.(A)-State   |   Plan)
        top_bar = Table([[
            Paragraph(f"Scheme Code - {xml_escape(str(blk['scheme_code']))}", s_bar_l),
            Paragraph(xml_escape(str(blk['scheme_group'] or '')), s_bar_c),
            Paragraph(xml_escape(str(blk['fund_type'] or '')), s_bar_r),
        ]], colWidths=[200.0, 220.0, 138.0])
        top_bar.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (0, 0), 8.0),
            ('LEFTPADDING', (1, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ]))
        story.append(top_bar)

        ant_txt = f"Rs. &nbsp;{xml_escape(str(blk['ant_inc']))}" if str(blk.get('ant_inc') or '').strip() else "Rs."
        bud_txt = f"Rs. &nbsp;{xml_escape(str(blk['bud_inc']))}" if str(blk.get('bud_inc') or '').strip() else "Rs."
        meta_rows = [
            [Paragraph("Name of Scheme", s_ml), Paragraph(xml_escape(str(blk['scheme_name'])), s_mv_nm)],
            [Paragraph("Year of Start", s_ml), Paragraph(xml_escape(str(blk['year_start'] or '')), s_mv)],
            [Paragraph("Probable period of expiry of scheme", s_ml), Paragraph(xml_escape(str(blk['expiry'] or '')), s_mv)],
            [Paragraph("HQ, Name of DDO, Name of HOD &amp; CO", s_ml), Paragraph(xml_escape(str(blk['hq_ddo'] or '')), s_mv)],
            [Paragraph(f"Anticipated Income {fin_name}", s_ml), Paragraph(ant_txt, s_mv)],
            [Paragraph(f"Budget Income {fy_p1}", s_ml), Paragraph(bud_txt, s_mv)],
            [Paragraph("Sources of finances", s_ml), Paragraph(xml_escape(str(blk['sources'] or '100.00% Haryana State')), s_mv)],
            [Paragraph(f"Budget Estimates for {fin_name}", s_ml), Paragraph(f"Rs. &nbsp;{float(blk['est_total'] or 0):.4f}", s_mv)],
        ]
        # Exact live metadata box width = 548.2 pt (split at 246.0 / 302.2), indented 6.8 pt from left table border
        meta_tbl = Table(
            meta_rows,
            colWidths=[246.0, 302.2],
            rowHeights=[14.0, 13.5, 15.0, 15.0, 13.5, 14.5, 15.5, 25.8],
        )
        meta_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -2), 'MIDDLE'),
            ('VALIGN', (0, -1), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -2), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -2), 1.5),
            ('TOPPADDING', (0, -1), (-1, -1), 5.0),
            ('BOTTOMPADDING', (0, -1), (-1, -1), 2.0),
            ('LEFTPADDING', (0, 0), (0, -1), 3.0),
            ('LEFTPADDING', (1, 0), (1, -1), 15.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4.0),
        ]))
        meta_wrap = Table([[meta_tbl]], colWidths=[pw])
        meta_wrap.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (-1, -1), 6.8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(meta_wrap)

        if blk.get('posts'):
            # Crystal Reports Details-of-Posts subreport starts on a fresh page when it exceeds Page 1's remaining space
            if len(blk['posts']) > 26:
                story.append(PageBreak())
                story.append(Paragraph("Details of Posts : -", s_dp_hdr))
            else:
                story.append(Spacer(1, 14))
                story.append(Paragraph("Details of Posts : -", s_dp_hdr))
            story.append(Spacer(1, 4))
            for pline in blk['posts']:
                story.append(Paragraph(xml_escape(pline), s_post))
            story.append(Spacer(1, 34))
        else:
            story.append(Spacer(1, 30))

        # 6-column SOE Table — exact Crystal Reports geometry (repeatRows=0, matching all 11 pages)
        tdata = [[
            Paragraph("Standard Object of Expenditure", s_th), Paragraph("", s_th),
            Paragraph(f"Revised Budget<br/>{fy_p2}", s_th),
            Paragraph(f"Original Provision<br/>{fy_p1} (Rs.)", s_th),
            Paragraph(f"Budget Estimates<br/>{fin_name} (Rs.)", s_th),
            Paragraph("Justification<br/>/Remarks", s_th),
        ]]
        row_heights = [36.5]
        t_r = t_o = t_e = 0.0
        for sr in blk.get('soes', []):
            rv = float(sr.get('rev_prev2') or 0.0)
            og = float(sr.get('orig_prev1') or 0.0)
            es = float(sr.get('amount') or 0.0)
            if suppress_zero and rv == 0 and og == 0 and es == 0:
                continue
            t_r += rv
            t_o += og
            t_e += es
            grp_txt = str(sr.get('group_code') or sr.get('group_name') or '')
            soe_txt = str(sr.get('soe_name') or '')
            rem_txt = str(sr.get('remarks') or '').strip()
            tdata.append([
                Paragraph(xml_escape(grp_txt), s_td),
                Paragraph(xml_escape(soe_txt), s_td),
                Paragraph(_bm3_fmt_int_or_dec(rv), s_td),
                Paragraph(_bm3_fmt_int_or_dec(og), s_td),
                Paragraph(f"{es:.2f}", s_td),
                Paragraph(xml_escape(rem_txt), s_td_l),
            ])
            # Match live 24.5 pt standard row height; allow auto-expand when 3+ lines (e.g. TA/DA or long remarks)
            if rem_txt or len(soe_txt) > 25 or len(grp_txt) > 22:
                row_heights.append(None)
            else:
                row_heights.append(24.5)

        tdata.append([
            Paragraph('', s_td),
            Paragraph("Total", s_tot_r),
            Paragraph(_bm3_fmt_int_or_dec(t_r), s_tot_c),
            Paragraph(_bm3_fmt_int_or_dec(t_o), s_tot_c),
            Paragraph(_bm3_fmt_int_or_dec(t_e), s_tot_c),
            Paragraph('', s_td),
        ])
        row_heights.append(18.0)

        cw = [93.0, 90.6, 95.2, 103.5, 104.5, 79.5]  # sum = 566.3 pt
        grid = Table(tdata, colWidths=cw, rowHeights=row_heights, repeatRows=0)
        grid_style = [
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('SPAN', (0, 0), (1, 0)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 2.0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 2.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2.0),
            ('RIGHTPADDING', (1, -1), (1, -1), 3.0),
        ]
        if len(tdata) >= 2:
            grid_style.append(('NOSPLIT', (0, 0), (-1, 1)))
        grid.setStyle(TableStyle(grid_style))
        story.append(grid)

    doc.build(story, canvasmaker=_BM3FooterCanvas)
    buf.seek(0)
    return buf


# ==============================================================================
# 7B. DDO LEVEL REPORT — Landscape A4, 7-col exact live Crystal Report format
# ==============================================================================
def build_ddo_level_report_pdf(meta, rows, suppress_zero=False):
    """Exact bit-for-bit live DDO Level Report (Landscape A4 842x595, 7-col framed table)."""
    f_reg, f_bold, _ = _fonts()
    buf = io.BytesIO()
    pg = landscape(A4)  # 841.89 x 595.28 pt
    doc = SimpleDocTemplate(
        buf, pagesize=pg,
        leftMargin=15.2, rightMargin=18.1,
        topMargin=18.0, bottomMargin=17.0,
    )
    pw = pg[0] - 15.2 - 18.1  # 808.59 pt

    fin_name = str(meta.get('fin_name') or '')
    y1 = _parse_fy_years(fin_name)
    fy_p2 = _fy_span(y1 - 2)
    fy_p1 = _fy_span(y1 - 1)

    ddo_name = str(meta.get('ddo_name') or '')
    cat_name = str(meta.get('cat_name') or 'Expenditure')
    sec_name = str(meta.get('sec_name') or '-')
    fund_type = str(meta.get('fund_type') or '')
    scheme_code = str(meta.get('scheme_code') or '')
    scheme_desc = str(meta.get('scheme_desc') or '')
    scheme_lbl = f"{scheme_code}/{scheme_desc}" if scheme_code else scheme_desc

    s_uni = _st('ddo_uni', f_bold, 13.15, TA_CENTER, 15.5)
    s_sub = _st('ddo_sub', f_bold, 10.8, TA_CENTER, 13.5)
    s_meta = _st('ddo_meta', f_bold, 8.25, TA_LEFT, 11.5)
    s_inrs = _st('ddo_inrs', f_bold, 8.25, TA_RIGHT, 10.5)
    s_th = _st('ddo_th', f_bold, 8.25, TA_CENTER, 11.5)
    s_sno = _st('ddo_sno', f_reg, 8.25, TA_RIGHT, 10.5)
    s_td = _st('ddo_td', f_reg, 8.25, TA_LEFT, 10.5)
    s_td_r = _st('ddo_tdr', f_reg, 8.25, TA_RIGHT, 10.5)
    s_tot_r = _st('ddo_totr', f_bold, 8.25, TA_RIGHT, 10.5)

    # Top framed banner seamlessly joining the 7-col table below (exact live outer box)
    hdr_block = Table([
        [
            _logo_img(84, 72),
            [
                Spacer(1, 3),
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 9),
                Paragraph(xml_escape(f"{ddo_name},{cat_name},{sec_name},{fin_name}"), s_sub),
            ],
        ],
        [
            Paragraph(
                f"Fund Type : {xml_escape(fund_type)}<br/>"
                f"Scheme : {xml_escape(scheme_lbl)}",
                s_meta,
            ),
            '',
        ],
        [
            Paragraph("In Rs.", s_inrs),
            '',
        ],
    ], colWidths=[94.0, pw - 94.0], rowHeights=[82.0, 34.0, 18.0])
    hdr_block.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 0.6, colors.black),
        ('LINEBEFORE', (0, 0), (0, -1), 0.6, colors.black),
        ('LINEAFTER', (-1, 0), (-1, -1), 0.6, colors.black),
        ('SPAN', (0, 1), (1, 1)),
        ('SPAN', (0, 2), (1, 2)),
        ('VALIGN', (0, 0), (-1, 0), 'TOP'),
        ('VALIGN', (0, 1), (-1, 1), 'TOP'),
        ('VALIGN', (0, 2), (-1, 2), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, 0), 5.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 0.0),
        ('LEFTPADDING', (0, 0), (0, 0), 3.5),
        ('LEFTPADDING', (0, 1), (0, 1), 3.0),
        ('TOPPADDING', (0, 1), (-1, 1), 2.0),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 0.0),
        ('TOPPADDING', (0, 2), (-1, 2), 0.0),
        ('BOTTOMPADDING', (0, 2), (-1, 2), 3.0),
        ('RIGHTPADDING', (0, 2), (-1, 2), 10.0),
    ]))

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("SOE code", s_th),
        Paragraph("Standard object of expenditure", s_th),
        Paragraph(f"Revised Budget<br/>{fy_p2}", s_th),
        Paragraph(f"Original Provision<br/>{fy_p1}", s_th),
        Paragraph(f"Budget Demanded<br/>{fin_name}", s_th),
        Paragraph(f"Budget Sanction<br/>{fin_name}", s_th),
    ]]
    row_heights = [32.5]

    t_rev = t_orig = t_dem = t_sanc = 0.0
    sno = 1
    for r in rows:
        rv = float(r.get('rev_prev2') or 0.0)
        og = float(r.get('orig_prev1') or 0.0)
        dm = float(r.get('demanded') or 0.0)
        sn = float(r.get('sanctioned') or 0.0)
        if suppress_zero and rv == 0 and og == 0 and dm == 0 and sn == 0:
            continue
        t_rev += rv
        t_orig += og
        t_dem += dm
        t_sanc += sn
        gcode = str(r.get('group_code') or '')
        sname = str(r.get('soe_name') or '')
        tdata.append([
            Paragraph(str(sno), s_sno),
            Paragraph(xml_escape(gcode), s_td),
            Paragraph(xml_escape(sname), s_td),
            Paragraph(f"{rv:.2f}", s_td_r),
            Paragraph(f"{og:.2f}", s_td_r),
            Paragraph(f"{dm:.2f}", s_td_r),
            Paragraph(f"{sn:.2f}", s_td_r),
        ])
        # Exact 23.0 pt row height matching live; auto-expand when SOE code wraps (Medical Reimbursement / Pension/Gratuity)
        if len(gcode) > 12 or len(sname) > 36:
            row_heights.append(None)
        else:
            row_heights.append(23.0)
        sno += 1

    tdata.append([
        Paragraph('', s_td),
        Paragraph('', s_td),
        Paragraph("Total", s_tot_r),
        Paragraph(f"{t_rev:.2f}", s_tot_r),
        Paragraph(f"{t_orig:.2f}", s_tot_r),
        Paragraph(f"{t_dem:.2f}", s_tot_r),
        Paragraph(f"{t_sanc:.2f}", s_tot_r),
    ])
    row_heights.append(18.0)

    # Exact live column widths summing to 808.6 pt
    cw = [53.8, 76.5, 181.5, 135.8, 123.7, 118.5, 118.8]
    grid = Table(tdata, colWidths=cw, rowHeights=row_heights, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, 0), 'TOP'),
        ('VALIGN', (0, 1), (-1, -2), 'TOP'),
        ('VALIGN', (0, -1), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 3.0),
        ('TOPPADDING', (0, 1), (-1, -2), 4.5),
        ('BOTTOMPADDING', (0, 1), (-1, -2), 3.0),
        ('TOPPADDING', (0, -1), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 1), (0, -2), 3.0),
    ]))

    doc.build([hdr_block, grid])
    buf.seek(0)
    return buf


# ==============================================================================
# 8. AUC / PUC / GFR 19-A REPORT — Exact Live Crystal Reports RTF (.doc)
# ==============================================================================
def _rtf_esc(text):
    """Escape text for RTF matching Crystal Reports (backslashes, braces, non-breaking hyphen)."""
    s = str(text or '')
    out = []
    for ch in s:
        if ch == '\\':
            out.append('\\\\')
        elif ch == '{':
            out.append('\\{')
        elif ch == '}':
            out.append('\\}')
        elif ch == '-':
            out.append('\\_')
        elif ord(ch) > 127:
            out.append(f"\\'{ord(ch):02x}" if ord(ch) < 256 else f"\\u{ord(ch)}?")
        else:
            out.append(ch)
    return ''.join(out)


def build_auc_docx_bytes(report_type, fin_name, ddo_name, scheme_code, scheme_desc, auc_info):
    """Builds the exact bit-for-bit live Crystal Reports RTF (.doc) matching all 4 AUC/PUC/GFR variants (fonts, margins, boxes, logo)."""
    rt = (report_type or 'AUC').strip().upper()
    is_gfr = 'GFR' in rt
    is_puc = 'PUC' in rt
    y1 = _parse_fy_years(fin_name)
    fy_curr = _fy_span(y1)
    fy_prev = _fy_span(y1 - 1)
    fy_next = _fy_span(y1 + 1)

    cert_prefix = 'PROVISIONAL' if is_puc else 'AUDIT'
    cert_title = f"{cert_prefix} UTILIZATION CERTIFICATE FOR THE YEAR {fy_curr}"
    cert_short = 'PUC' if is_puc else 'AUC'

    op_bal = float(auc_info.get('opening_bal') or 0.0)
    remit = float(auc_info.get('remittance') or 0.0)
    exp_amt = float(auc_info.get('expenditure') or 0.0)
    sanc_amt = float(auc_info.get('sanction_amt') or remit)
    auc_remit = float(auc_info.get('auc_remit') or 0.0)
    close_bal = round(remit - exp_amt, 2)
    letter_txt = str(auc_info.get('letter_no_dt') or ' : ')

    tpl_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', 'static', 'auc_templates'))
    tpl_file = os.path.join(tpl_dir, 'gfr_19a_portrait.rtf' if is_gfr else 'auc_puc_landscape.rtf')
    with open(tpl_file, 'r', encoding='latin-1') as fh:
        rtf = fh.read()

    if not is_gfr:
        reps = {
            '{{CERT_TITLE}}': _rtf_esc(cert_title),
            '{{CERT_SHORT}}': _rtf_esc(cert_short),
            '{{FY_CURR}}': _rtf_esc(fy_curr),
            '{{FY_PREV}}': _rtf_esc(fy_prev),
            '{{SCHEME_CODE}}': _rtf_esc(scheme_code or ''),
            '{{SCHEME_DESC}}': _rtf_esc(scheme_desc or ''),
            '{{OPENING_BAL}}': _rtf_esc(f"{op_bal:,.2f}"),
            '{{REMIT}}': _rtf_esc(f"{remit:.2f}"),
            '{{EXP_AMT}}': _rtf_esc(f"{exp_amt:.2f}"),
            '{{SANC_AMT}}': _rtf_esc(f"{sanc_amt:.2f}"),
            '{{SHARE_EXP}}': _rtf_esc(f"{exp_amt:.2f}"),
            '{{CLOSE_BAL}}': _rtf_esc(f"{close_bal:.2f}"),
            '{{DDO_NAME}}': _rtf_esc(ddo_name or 'Comptroller'),
        }
    else:
        grant_str = f"{auc_remit:,.2f}" if auc_remit > 0 else ""
        extra_frames = ""
        if auc_remit > 0:
            amt_txt = _rtf_esc(f"{auc_remit:,.2f}")
            extra_frames = (
                r'{\pard \pvpg\phpg\posx3720\posy3870\absw2520\absh-221\qr\vertalt\tx360\tx720\tx1080\tx1440\tx1800\tx2160'
                r'{\ltrch\f1 \b0\i0\ul0\strike0\fs19 \cf1 ' + amt_txt + r'\par}}'
                r'{\pard \pvpg\phpg\posx3720\posy7119\absw2520\absh-221\qr\vertalt\tx360\tx720\tx1080\tx1440\tx1800\tx2160'
                r'{\ltrch\f1 \b0\i0\ul0\strike0\fs19 \cf1 ' + amt_txt + r'\par}}'
            )
        close_sign = '-' if close_bal < 0 else '+'
        reps = {
            '{{CERT_TITLE}}': _rtf_esc(cert_title),
            '{{FY_CURR}}': _rtf_esc(fy_curr),
            '{{FY_NEXT}}': _rtf_esc(fy_next),
            '{{SCHEME_CODE}}': _rtf_esc(scheme_code or ''),
            '{{SCHEME_DESC}}': _rtf_esc(scheme_desc or ''),
            '{{GRANT_AMT}}': _rtf_esc(grant_str),
            '{{OPENING_BAL}}': _rtf_esc(f"{op_bal:,.2f}"),
            '{{EXP_AMT}}': _rtf_esc(f"{exp_amt:,.2f}"),
            '{{CLOSE_SIGN}}': _rtf_esc(close_sign),
            '{{CLOSE_BAL_FMT}}': _rtf_esc(f"{abs(close_bal):,.2f}"),
            '{{LETTER_NO_DT}}': _rtf_esc(letter_txt),
            '{{EXTRA_AMOUNT_FRAMES}}': extra_frames,
            '{{DDO_NAME}}': _rtf_esc(ddo_name or 'Comptroller'),
        }

    for k, v in reps.items():
        rtf = rtf.replace(k, v)
    return rtf.encode('latin-1', errors='replace')


# ==============================================================================
# DATA LOADERS FOR EXACT BM-2, BM-3, SOE, CONSOLIDATED, AUC, AND BM-10 EXCEL
# ==============================================================================
def fetch_soe_grouped(bcat=2):
    return DB.fetch_all("""
        SELECT H.BudgetHeadCode AS code, H.Description AS name,
               ISNULL(G.[Order], '') AS grp_code, ISNULL(G.Description, '') AS grp_name,
               ISNULL(N.Description, '') AS nature_name
        FROM BMS_BudgetHead_Mst H
        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
        WHERE ISNULL(G.fk_budgetcatid, 2) = ?
        ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                 G.Description ASC, H.Pk_BudgetHeadId ASC
    """, [safe_int(bcat, 2) or 2])


def fetch_consolidated_exp_rows(fin_id, fund_id='', anc_id=0, btype_id=1, report_type='Approved'):
    y1 = _parse_fy_years(DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or '')
    amt_col = {
        'Sanctioned': 'ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.ApprovReqAmount, D.Amount))',
        'Approved': 'ISNULL(NULLIF(D.ApprovReqAmount, 0), D.Amount)',
    }.get(report_type, 'ISNULL(D.Amount, 0)')

    where, p = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND M.fk_finid = ?", [safe_int(btype_id, 1) or 1, fin_id]
    if fund_id:
        where += " AND M.fk_fundType = ?"; p.append(fund_id)
    if safe_int(anc_id, 0):
        where += " AND SD.fk_anc = ?"; p.append(safe_int(anc_id, 0))

    amt_rows = DB.fetch_all(f"""
        SELECT D.fk_budgetheadid AS soe_id, SUM({amt_col}) AS req_amt
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        LEFT JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        {where}
        GROUP BY D.fk_budgetheadid
    """, p)
    req_map = {r['soe_id']: float(r['req_amt'] or 0) for r in amt_rows}

    soes = DB.fetch_all("""
        SELECT H.Pk_BudgetHeadId AS soe_id,
               ISNULL(N.Description, 'Revenue Expenditure (Recurring)') AS nature_name,
               ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
               ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name
        FROM BMS_BudgetHead_Mst H
        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
        WHERE ISNULL(G.fk_budgetcatid, 2) = 2
        ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                 G.Pk_groupid ASC, H.Pk_BudgetHeadId ASC
    """)
    for s in soes:
        s['act3'] = 0.0; s['act2'] = 0.0; s['act1'] = 0.0
        s['req_amt'] = req_map.get(s['soe_id'], 0.0)
    return soes


def fetch_bm2_rows(fin_id, fund_id='', anc_id=0):
    """Fetch per-scheme BM-2 blocks matching live Crystal Report (35 Plan schemes / 1,198 rows for 2026-2027)."""
    fy_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    ) or ''
    y1 = _parse_fy_years(fy_name)
    anc_int = safe_int(anc_id, 0)

    # 1. Identify schemes for the target FY (IsSanction = 1, ordered by pk_anc ASC)
    sc_where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_finid = ? AND ISNULL(M.IsSanction, 0) = 1"
    sc_params = [fin_id]
    if fund_id:
        sc_where += " AND M.fk_fundType = ?"
        sc_params.append(fund_id)
    if anc_int:
        sc_where += " AND SD.fk_anc = ?"
        sc_params.append(anc_int)

    schemes = DB.fetch_all(f"""
        SELECT DISTINCT H.pk_anc AS anc_id, ISNULL(H.Headcode, '') AS scheme_code,
               ISNULL(F.fundtype, '') AS fund_name
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN Acct_HeadCode H ON H.pk_anc = SD.fk_anc
        LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
        {sc_where}
        ORDER BY H.pk_anc ASC
    """, sc_params)

    # Graceful fallback if selected scheme/FY has no sanctioned row yet
    if not schemes and anc_int:
        sc_one = DB.fetch_one("""
            SELECT H.pk_anc AS anc_id, ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(F.fundtype, '') AS fund_name
            FROM Acct_HeadCode H
            LEFT JOIN fundtype_master F ON H.fk_fundid = F.pk_fundid
            WHERE H.pk_anc = ?
        """, [anc_int])
        if sc_one:
            schemes = [sc_one]
    elif not schemes:
        sc_fb_where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_finid = ?"
        sc_fb_params = [fin_id]
        if fund_id:
            sc_fb_where += " AND M.fk_fundType = ?"
            sc_fb_params.append(fund_id)
        schemes = DB.fetch_all(f"""
            SELECT DISTINCT H.pk_anc AS anc_id, ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(F.fundtype, '') AS fund_name
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN Acct_HeadCode H ON H.pk_anc = SD.fk_anc
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            {sc_fb_where}
            ORDER BY H.pk_anc ASC
        """, sc_fb_params)

    if not schemes:
        return fy_name, []

    # 2. Fetch all SOE metadata
    soe_name_map = {
        int(r['soe_id']): r['soe_name']
        for r in DB.fetch_all("""
            SELECT H.Pk_BudgetHeadId AS soe_id, ISNULL(H.Description, '') AS soe_name
            FROM BMS_BudgetHead_Mst H
        """)
    }

    # 3. Single bulk aggregation across y1-2, y1-1, y1, y1+1 for sanctioned proposals
    w_all = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND ISNULL(M.IsSanction, 0) = 1 AND YEAR(FY.date1) IN (?, ?, ?, ?)"
    p_all = [y1 - 2, y1 - 1, y1, y1 + 1]
    if fund_id:
        w_all += " AND M.fk_fundType = ?"
        p_all.append(fund_id)
    if anc_int:
        w_all += " AND SD.fk_anc = ?"
        p_all.append(anc_int)

    raw = DB.fetch_all(f"""
        SELECT SD.fk_anc AS anc_id, D.fk_budgetheadid AS soe_id,
               YEAR(FY.date1) AS yr, M.fk_budgetType AS bt,
               SUM(D.SanctionAmount) AS sanc_raw,
               ISNULL(SUM(D.ReAppropriateAmount), SUM(D.SanctionAmount)) AS reapp_or_sanc,
               SUM(ISNULL(D.ActualUpto, 0)) AS act_upto,
               SUM(ISNULL(D.ExpenditureUptoMarch, 0)) AS exp_mar,
               SUM(ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))) AS rev_amt
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
        {w_all}
        GROUP BY SD.fk_anc, D.fk_budgetheadid, YEAR(FY.date1), M.fk_budgetType
    """, p_all)

    # Index values by (anc_id, soe_id, yr, bt) and collect SOEs present per scheme in target FY
    by_key = {}
    soes_by_anc = {}
    has_y2_anc = set()
    for r in raw:
        aid = int(r['anc_id'])
        sid = int(r['soe_id'])
        yr = int(r['yr'])
        bt = int(r['bt'])
        by_key[(aid, sid, yr, bt)] = r
        if yr == y1 and bt == 1:
            soes_by_anc.setdefault(aid, set()).add(sid)
        if yr == (y1 - 2) and bt in (1, 7):
            has_y2_anc.add(aid)

    default_soe_ids = list(_BM2_SOE_ORDER)
    blocks = []
    for sc in schemes:
        aid = int(sc['anc_id'])
        soe_set = soes_by_anc.get(aid)
        if not soe_set:
            soe_ids = [sid for sid in default_soe_ids if sid in soe_name_map]
        else:
            soe_ids = sorted(soe_set, key=lambda sid: (_BM2_SOE_RANK.get(sid, 999), sid))

        sc_has_y2 = aid in has_y2_anc
        sc_rows = []
        for sid in soe_ids:
            r_curr = by_key.get((aid, sid, y1, 1))
            r_y2 = by_key.get((aid, sid, y1 - 2, 7)) or by_key.get((aid, sid, y1 - 2, 1))
            r_y1 = by_key.get((aid, sid, y1 - 1, 1))
            r_rev = by_key.get((aid, sid, y1, 3))
            r_next = by_key.get((aid, sid, y1 + 1, 1))

            # Budget (y1): None when SQL SUM(SanctionAmount) is NULL (renders blank like Fellowship / 1011)
            bud_curr = None if (not r_curr or r_curr['sanc_raw'] is None) else float(r_curr['sanc_raw'])

            # Accounts (y1-2): blank when row exists with NULL sanction/reapp (like 1160); 0.00 when absent (like 1007/)
            if r_y2 and r_y2['reapp_or_sanc'] is None:
                acct_prev2 = None
            elif r_y2:
                acct_prev2 = float(r_y2['reapp_or_sanc'])
            else:
                acct_prev2 = 0.0

            sc_rows.append({
                'soe_id': sid,
                'soe_name': soe_name_map.get(sid, ''),
                'bud_curr': bud_curr,
                'acct_prev2': acct_prev2,
                'act_prev_6m': float(r_y1['exp_mar']) if r_y1 and r_y1['exp_mar'] else 0.0,
                'act_curr_6m': float(r_curr['act_upto']) if r_curr and r_curr['act_upto'] else 0.0,
                'rev_curr': float(r_rev['rev_amt']) if r_rev and r_rev['rev_amt'] else 0.0,
                'est_next': float(r_next['sanc_raw']) if r_next and r_next['sanc_raw'] else 0.0,
            })

        blocks.append({
            'anc_id': aid,
            'scheme_code': sc['scheme_code'],
            'fund_name': sc.get('fund_name') or '',
            'rows': sc_rows,
        })
    return fy_name, blocks


def fetch_bm3_blocks(fin_id, ddo_id='', fund_id='', sector_id=0, based_on='Requested', dept_id=''):
    fy_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    ) or ''
    y1 = _parse_fy_years(fy_name)
    bo = (based_on or 'Requested').strip()
    if bo in ('S', 'Sanction', 'Sanctioned'):
        amt_col = 'ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))'
    elif bo in ('A', 'Approved'):
        amt_col = 'ISNULL(NULLIF(D.ApprovReqAmount, 0), ISNULL(D.Amount, 0))'
    else:
        amt_col = 'ISNULL(D.Amount, 0)'

    where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND ISNULL(M.fk_budgetType, 1) = 1 AND ISNULL(M.Status, '') <> 'R' AND M.fk_finid = ?"
    p = [fin_id]
    if ddo_id:
        where += " AND M.fk_ddoID = ?"
        p.append(ddo_id)
    if fund_id:
        where += " AND M.fk_fundType = ?"
        p.append(fund_id)
    sec_int = safe_int(sector_id, 0)
    if sec_int:
        where += " AND ISNULL(M.fk_SectorID, 1) = ?"
        p.append(sec_int)

    proposals = DB.fetch_all(f"""
        SELECT M.pk_budgetID AS id, M.fk_ddoID AS ddo_id, ISNULL(M.fk_SectorID, 1) AS sec_id,
               ISNULL(M.fk_fundType, '') AS fund_id,
               ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
               ISNULL(S.Description, '-') AS sec_name,
               ISNULL(F.fundtype, '') AS fund_type,
               SD.fk_anc AS anc_id,
               ISNULL(H.Headcode, '') AS scheme_code,
               ISNULL(H.HeadDescription, '') AS scheme_desc,
               ISNULL(SG.SchemeGroupName, '') AS scheme_group,
               ISNULL(CAST(H.yearStart AS VARCHAR(20)), '') AS start_yr,
               ISNULL(CAST(H.Expiry_Scheme AS VARCHAR(50)), '') AS expiry
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
        LEFT JOIN BMS_SchemeGroup_Mst SG ON H.fk_SchemeGroupId = SG.Pk_SchemeGroupId
        LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
        LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
        LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
        {where}
        ORDER BY SD.fk_anc ASC,
                 ISNULL(M.IsSanction, 0) DESC,
                 ISNULL(M.IsApprove, 0) DESC,
                 ISNULL(M.IsSubmit, 0) DESC,
                 M.pk_budgetID DESC
    """, p)

    from app.models.budget_management import BudgetManagementModel as _BMM

    seen_key = set()
    blocks = []
    for pr in proposals:
        anc = pr['anc_id']
        key = (anc, pr['ddo_id'], pr['sec_id'])
        if not anc or key in seen_key:
            continue
        seen_key.add(key)

        # SOE rows driven directly by the proposal's BMS_Budget_Dtl in exact live Nature+HeadId order
        dtls = DB.fetch_all(f"""
            SELECT D.fk_budgetheadid AS soe_id,
                   ISNULL(G.[Order], '') AS group_code,
                   ISNULL(G.Description, '') AS group_name,
                   ISNULL(H.Description, '') AS soe_name,
                   {amt_col} AS amt,
                   ISNULL(D.Remarks, '') AS rem
            FROM BMS_Budget_Dtl D
            INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            WHERE D.fk_budgetID = ?
            ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                     H.Pk_BudgetHeadId ASC
        """, [pr['id']])

        # Historical Revised Budget (y1-2) and Original Provision (y1-1) — exact live match:
        # Estimated expenditure (fk_budgetType = 1, Status <> 'R') D.Amount for same DDO, Sector, Scheme
        hrows = DB.fetch_all("""
            SELECT D.fk_budgetheadid AS soe_id, YEAR(FY.date1) AS yr,
                   SUM(ISNULL(D.Amount, 0)) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
            INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2
              AND ISNULL(M.fk_budgetType, 1) = 1
              AND ISNULL(M.Status, '') <> 'R'
              AND M.fk_ddoID = ?
              AND ISNULL(M.fk_SectorID, 1) = ?
              AND SD.fk_anc = ?
              AND YEAR(FY.date1) IN (?, ?)
            GROUP BY D.fk_budgetheadid, YEAR(FY.date1)
        """, [pr['ddo_id'], pr['sec_id'], anc, y1 - 2, y1 - 1])
        hmap = {(h['soe_id'], int(h['yr'])): float(h['amt'] or 0) for h in hrows}

        # Anticipated Income (y1) and Budget Income (y1-1) from fk_budgetcatid = 1 if present
        inc_rows = DB.fetch_all("""
            SELECT YEAR(FY.date1) AS yr, SUM(ISNULL(SD.TotalAmount, 0)) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE M.fk_budgetcatid = 1
              AND ISNULL(M.Status, '') <> 'R'
              AND M.fk_ddoID = ?
              AND ISNULL(M.fk_SectorID, 1) = ?
              AND SD.fk_anc = ?
              AND YEAR(FY.date1) IN (?, ?)
            GROUP BY YEAR(FY.date1)
        """, [pr['ddo_id'], pr['sec_id'], anc, y1, y1 - 1])
        imap = {int(r['yr']): float(r['amt'] or 0) for r in inc_rows}
        ant_inc = f"{imap[y1]:.2f}" if imap.get(y1) else ''
        bud_inc = f"{imap[y1 - 1]:.2f}" if imap.get(y1 - 1) else ''

        # Funding agency source (Acct_HeadCodeSource via get_scheme_sources — key is 'pct')
        srcs = _BMM.get_scheme_sources(anc)
        src_txt = ', '.join(
            f"{float(x.get('pct') or 0):.2f}% {x.get('agency_name') or ''}".strip()
            for x in srcs if x.get('agency_name')
        ) or '100.00% Haryana State'

        # Details of Posts from SAL_DesignationFundType_Map + dbo.BM3NumToWords (exact live format)
        p_rows = DB.fetch_all("""
            SELECT ISNULL(DS.designation, '') AS desig,
                   ISNULL(G.gradedetails, '') AS gdet,
                   ISNULL(M.LType, '') AS ltype,
                   ISNULL(M.LName, '') AS lname,
                   SUM(ISNULL(M.posts, 0)) AS cnt,
                   dbo.BM3NumToWords(CAST(SUM(ISNULL(M.posts, 0)) AS DECIMAL(12, 2))) AS cnt_words
            FROM SAL_DesignationFundType_Map M
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN SAL_Grade_Mst G ON M.fk_gradeid = G.pk_gradeid
            WHERE M.fk_ddoid = ?
              AND M.fk_anc = ?
              AND (? = '' OR M.fk_fundtypeid = ?)
              AND (? = '' OR M.fk_deptid = ?)
              AND ISNULL(M.Transferstatus, 0) = 0
              AND ISNULL(M.NotMapped, 0) = 0
              AND ISNULL(DS.designation, '') <> ''
            GROUP BY DS.designation, G.gradedetails, M.LType, M.LName
            HAVING SUM(ISNULL(M.posts, 0)) > 0
            ORDER BY DS.designation ASC, G.gradedetails ASC, M.LType ASC, M.LName ASC
        """, [pr['ddo_id'], anc, pr['fund_id'] or '', pr['fund_id'] or '', dept_id or '', dept_id or ''])

        posts = []
        for x in p_rows:
            words = (x.get('cnt_words') or '').strip() or str(int(x.get('cnt') or 0))
            desig = (x.get('desig') or '').strip()
            gdet = (x.get('gdet') or '').strip()
            ltype = (x.get('ltype') or '').strip()
            lname = (x.get('lname') or '').strip()
            pay_part = f" in Rs.{gdet}" if gdet else ""
            lvl_part = f" ({ltype} ,{lname})" if (ltype or lname) else ""
            posts.append(f"{words} {desig}{pay_part}{lvl_part}")

        soe_list = []
        est_tot = 0.0
        for s in dtls:
            sid = s['soe_id']
            amt = float(s['amt'] or 0.0)
            est_tot += amt
            soe_list.append({
                'group_code': s['group_code'] or s['group_name'],
                'group_name': s['group_name'],
                'soe_name': s['soe_name'],
                'rev_prev2': hmap.get((sid, y1 - 2), 0.0),
                'orig_prev1': hmap.get((sid, y1 - 1), 0.0),
                'amount': amt,
                'remarks': (s.get('rem') or '').strip(),
            })

        blocks.append({
            'scheme_code': pr['scheme_code'],
            'scheme_group': pr['scheme_group'],
            'fund_type': pr['fund_type'],
            'scheme_name': f"{pr['scheme_desc']},{pr['ddo_name']},{pr['sec_name']}",
            'year_start': pr['start_yr'],
            'expiry': pr['expiry'],
            'hq_ddo': f"{pr['ddo_name']},{pr['sec_name']}",
            'ant_inc': ant_inc,
            'bud_inc': bud_inc,
            'sources': src_txt,
            'est_total': est_tot,
            'posts': posts,
            'soes': soe_list,
        })
    return fy_name, blocks


def fetch_ddo_level_report(fin_id, ddo_id='', fund_id='', sector_id=0, anc_id=0,
                           report_type='Requested', budget_cat_id=2, budget_type_id=1):
    """Exact live DDO Level Report data query (reconciled against live Expenditure & ExportedReport PDFs)."""
    fy_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    ) or ''
    y1 = _parse_fy_years(fy_name)
    sec_int = safe_int(sector_id, 1) or 1
    anc_int = safe_int(anc_id, 0)
    bcat = safe_int(budget_cat_id, 2) or 2
    btype = safe_int(budget_type_id, 1) or 1
    rt = (report_type or 'Requested').strip().upper()

    ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or ddo_id or ''
    sec_name = DB.fetch_scalar("SELECT Description FROM BMS_Sector_Mst WHERE Pk_SectorId = ?", [sec_int]) or '-'
    fund_type = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) or ''
    sc = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [anc_int]) or {}

    meta = {
        'fin_name': fy_name,
        'ddo_name': ddo_name,
        'cat_name': 'Income' if bcat == 1 else 'Expenditure',
        'sec_name': sec_name,
        'fund_type': fund_type,
        'scheme_code': sc.get('Headcode') or '',
        'scheme_desc': sc.get('HeadDescription') or '',
        'report_type': report_type,
        'budget_type_id': btype,
    }

    # Find matching active proposal for current FY + DDO + Fund + Sector + Scheme + BudgetType + BudgetCategory
    where = """WHERE ISNULL(M.fk_budgetcatid, 2) = ?
                 AND ISNULL(M.fk_budgetType, 1) = ?
                 AND ISNULL(M.Status, '') <> 'R'
                 AND M.fk_finid = ?"""
    p = [bcat, btype, fin_id]
    if ddo_id:
        where += " AND M.fk_ddoID = ?"
        p.append(ddo_id)
    if fund_id:
        where += " AND M.fk_fundType = ?"
        p.append(fund_id)
    if sec_int:
        where += " AND ISNULL(M.fk_SectorID, 1) = ?"
        p.append(sec_int)
    if anc_int:
        where += " AND SD.fk_anc = ?"
        p.append(anc_int)

    pr = DB.fetch_one(f"""
        SELECT TOP 1 M.pk_budgetID AS id, M.fk_ddoID AS ddo_id,
               ISNULL(M.fk_SectorID, 1) AS sec_id, SD.fk_anc AS anc_id
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        {where}
        ORDER BY ISNULL(M.IsSanction, 0) DESC,
                 ISNULL(M.IsApprove, 0) DESC,
                 ISNULL(M.IsSubmit, 0) DESC,
                 M.pk_budgetID DESC
    """, p)

    if not pr:
        return meta, []

    eff_ddo = pr['ddo_id']
    eff_sec = pr['sec_id']
    eff_anc = pr['anc_id']

    # Income (bcat == 1) stores lines in BMS_Budget_Scheme_Dtl (not BMS_Budget_Dtl)
    if bcat == 1:
        sd_rows = DB.fetch_all("""
            SELECT SD.Pk_SID, SD.fk_anc AS anc_id,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(H.HeadDescription, '') AS scheme_desc,
                   ISNULL(SI.SOI_Description, '') AS soi_name,
                   SD.TotalAmount, SD.TotalApprovReqAmount, SD.TotalSanctionAmount
            FROM BMS_Budget_Scheme_Dtl SD
            INNER JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            LEFT JOIN BMS_Source_Of_Income_Mst SI ON SD.fk_Soid = SI.Pk_SoiID
            WHERE SD.fk_budgetid = ?
            ORDER BY SD.Pk_SID ASC
        """, [pr['id']])
        h_inc = DB.fetch_all("""
            SELECT SD.fk_anc AS anc_id, YEAR(FY.date1) AS yr, ISNULL(M.fk_budgetType, 1) AS bt,
                   SUM(ISNULL(NULLIF(SD.TotalSanctionAmount, 0), ISNULL(SD.TotalAmount, 0))) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE M.fk_budgetcatid = 1 AND ISNULL(M.Status, '') <> 'R'
              AND M.fk_ddoID = ? AND ISNULL(M.fk_SectorID, 1) = ?
              AND ((YEAR(FY.date1) = ? AND ISNULL(M.fk_budgetType, 1) = 3)
                   OR (YEAR(FY.date1) = ? AND ISNULL(M.fk_budgetType, 1) = 1))
            GROUP BY SD.fk_anc, YEAR(FY.date1), ISNULL(M.fk_budgetType, 1)
        """, [eff_ddo, eff_sec, y1 - 2, y1 - 1])
        rev_inc = {h['anc_id']: float(h['amt'] or 0.0) for h in h_inc if int(h['yr']) == y1 - 2 and int(h['bt']) == 3}
        orig_inc = {h['anc_id']: float(h['amt'] or 0.0) for h in h_inc if int(h['yr']) == y1 - 1 and int(h['bt']) == 1}
        rows = []
        for d in sd_rows:
            aid = d['anc_id']
            req_v = float(d['TotalAmount'] or 0.0)
            app_v = float(d['TotalApprovReqAmount'] or 0.0)
            sanc_v = float(d['TotalSanctionAmount'] or 0.0)
            if rt.startswith('S'):
                dem, sanc = (app_v if app_v else req_v), sanc_v
            elif rt.startswith('A'):
                dem, sanc = app_v, 0.0
            else:
                dem, sanc = req_v, 0.0
            nm = d['scheme_desc'] or d['scheme_code']
            if d['soi_name']:
                nm = f"{nm} ({d['soi_name']})"
            rows.append({
                'soe_id': aid,
                'group_code': d['scheme_code'],
                'soe_name': nm,
                'rev_prev2': rev_inc.get(aid, 0.0),
                'orig_prev1': orig_inc.get(aid, 0.0),
                'demanded': dem,
                'sanctioned': sanc,
            })
        return meta, rows

    # Current FY proposal SOEs in exact live order (Nature DESC, non-null ReAppropriateAmount grouped after NULLs, pk_BudgetDtlID ASC)
    dtls = DB.fetch_all("""
        SELECT D.pk_BudgetDtlID, D.fk_budgetheadid AS soe_id,
               ISNULL(G.[Order], '') AS group_code,
               ISNULL(G.Description, '') AS group_name,
               ISNULL(H.Description, '') AS soe_name,
               D.Amount, D.ApprovReqAmount, D.SanctionAmount, D.ReAppropriateAmount
        FROM BMS_Budget_Dtl D
        INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
        WHERE D.fk_budgetID = ?
        ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                 CASE WHEN D.ReAppropriateAmount IS NULL THEN 0 ELSE 1 END,
                 ISNULL(D.ReAppropriateAmount, 0) ASC,
                 D.pk_BudgetDtlID ASC
    """, [pr['id']])

    # Historical Revised Budget (y1-2, fk_budgetType=3) & Original Provision (y1-1, fk_budgetType=1):
    # Exact live formula: ISNULL(D.ReAppropriateAmount, ISNULL(D.SanctionAmount, 0))
    hrows = DB.fetch_all("""
        SELECT D.fk_budgetheadid AS soe_id, YEAR(FY.date1) AS yr, ISNULL(M.fk_budgetType, 1) AS bt,
               SUM(ISNULL(D.ReAppropriateAmount, ISNULL(D.SanctionAmount, 0))) AS amt
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
        WHERE ISNULL(M.fk_budgetcatid, 2) = ?
          AND ISNULL(M.Status, '') <> 'R'
          AND M.fk_ddoID = ?
          AND ISNULL(M.fk_SectorID, 1) = ?
          AND SD.fk_anc = ?
          AND ((YEAR(FY.date1) = ? AND ISNULL(M.fk_budgetType, 1) = 3)
               OR (YEAR(FY.date1) = ? AND ISNULL(M.fk_budgetType, 1) = 1))
        GROUP BY D.fk_budgetheadid, YEAR(FY.date1), ISNULL(M.fk_budgetType, 1)
    """, [bcat, eff_ddo, eff_sec, eff_anc, y1 - 2, y1 - 1])
    rev_map = {h['soe_id']: float(h['amt'] or 0.0) for h in hrows if int(h['yr']) == y1 - 2 and int(h['bt']) == 3}
    orig_map = {h['soe_id']: float(h['amt'] or 0.0) for h in hrows if int(h['yr']) == y1 - 1 and int(h['bt']) == 1}

    rows = []
    for d in dtls:
        sid = d['soe_id']
        req_v = float(d['Amount'] or 0.0)
        app_v = float(d['ApprovReqAmount'] or 0.0)
        sanc_v = float(d['SanctionAmount'] or 0.0)
        reapp_v = None if d['ReAppropriateAmount'] is None else float(d['ReAppropriateAmount'])

        if rt.startswith('S'):
            # Sanctioned report: Budget Demanded = Approved (or Requested), Budget Sanction = ReApp ?? Sanction
            dem = app_v if app_v else req_v
            sanc = reapp_v if reapp_v is not None else sanc_v
        elif rt.startswith('A'):
            # Approved report (100% verified on live Expenditure & ExportedReport 13/14/15):
            # Budget Demanded = ISNULL(ReAppropriateAmount, ApprovReqAmount), Budget Sanction = 0.00
            dem = reapp_v if reapp_v is not None else app_v
            sanc = 0.0
        else:
            # Requested report: Budget Demanded = Requested Amount, Budget Sanction = 0.00
            dem = req_v
            sanc = 0.0

        rows.append({
            'soe_id': sid,
            'group_code': d['group_code'] or d['group_name'],
            'soe_name': d['soe_name'],
            'rev_prev2': rev_map.get(sid, 0.0),
            'orig_prev1': orig_map.get(sid, 0.0),
            'demanded': dem,
            'sanctioned': sanc,
        })
    return meta, rows


def fetch_auc_summary(fin_id, ddo_id='', fund_id='', anc_id=0, sector_id=0):
    """Exact live AUC / PUC / GFR 19-A figures filtered by FY, DDO, Fund, Sub-Department (Sector), and Scheme."""
    fin_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    ) or fin_id
    y1 = _parse_fy_years(fin_name)
    ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or ddo_id or 'Comptroller'
    anc_int = safe_int(anc_id, 0)
    sec_int = safe_int(sector_id, 0)
    sc = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [anc_int]) or {}
    scheme_code = sc.get('Headcode') or ''
    scheme_desc = sc.get('HeadDescription') or ''

    auc_rows = DB.fetch_all("""
        SELECT ISNULL(letterno, '') AS lno, CONVERT(VARCHAR(10), [Date], 103) AS dt, ISNULL(amount, 0) AS amt
        FROM BMS_AUCDetails
        WHERE fk_finid = ? AND (? = '' OR fk_ddoid = ?)
          AND (? = 0 OR fk_anc = ?)
          AND (? = 0 OR fk_SectorId IS NULL OR fk_SectorId = ?)
    """, [fin_id, ddo_id or '', ddo_id or '', anc_int, anc_int, sec_int, sec_int])
    auc_remit = sum(float(r['amt'] or 0) for r in auc_rows)
    letter_txt = '; '.join(f"{r['lno']} : {r['dt']}" for r in auc_rows if r['lno'] or r['dt']) or ' : '

    # Sanctioned grant for current FY (filtered by DDO, Fund, Sector, Scheme, IsSanction=1)
    sanc_amt = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(D.SanctionAmount, 0)), 0)
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        WHERE M.fk_finid = ? AND ISNULL(M.IsSanction, 0) = 1 AND ISNULL(M.fk_budgetcatid, 2) = 2
          AND (? = '' OR M.fk_ddoID = ?)
          AND (? = '' OR M.fk_fundType = ?)
          AND (? = 0 OR M.fk_SectorID = ?)
          AND (? = 0 OR SD.fk_anc = ?)
    """, [fin_id, ddo_id or '', ddo_id or '', fund_id or '', fund_id or '', sec_int, sec_int, anc_int, anc_int]) or 0.0)

    # Actual expenditure for current FY (exact live formula uses rounded BillAmount, not GrossBillAmount)
    exp_amt = float(DB.fetch_scalar("""
        SELECT ISNULL(ROUND(SUM(ISNULL(BillAmount, 0)), 0), 0)
        FROM Acct_Bill_Master
        WHERE Fk_FinId = ? AND ISNULL(IsReject, 0) = 0
          AND (? = '' OR Fk_ddoId = ?)
          AND (? = 0 OR Fk_SectorId = ?)
          AND (? = 0 OR Fk_Anc = ?)
    """, [fin_id, ddo_id or '', ddo_id or '', sec_int, sec_int, anc_int, anc_int]) or 0.0)

    # Opening balance brought forward from previous FY (y1 - 1): prev_sanc - prev_exp
    prev_fin_id = DB.fetch_scalar(
        "SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE YEAR(date1) = ? ORDER BY date1 DESC",
        [y1 - 1],
    )
    op_bal = 0.0
    if prev_fin_id:
        prev_sanc = float(DB.fetch_scalar("""
            SELECT ISNULL(SUM(ISNULL(D.SanctionAmount, 0)), 0)
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            WHERE M.fk_finid = ? AND ISNULL(M.IsSanction, 0) = 1 AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND (? = '' OR M.fk_ddoID = ?)
              AND (? = '' OR M.fk_fundType = ?)
              AND (? = 0 OR M.fk_SectorID = ?)
              AND (? = 0 OR SD.fk_anc = ?)
        """, [prev_fin_id, ddo_id or '', ddo_id or '', fund_id or '', fund_id or '', sec_int, sec_int, anc_int, anc_int]) or 0.0)
        prev_exp = float(DB.fetch_scalar("""
            SELECT ISNULL(ROUND(SUM(ISNULL(BillAmount, 0)), 0), 0)
            FROM Acct_Bill_Master
            WHERE Fk_FinId = ? AND ISNULL(IsReject, 0) = 0
              AND (? = '' OR Fk_ddoId = ?)
              AND (? = 0 OR Fk_SectorId = ?)
              AND (? = 0 OR Fk_Anc = ?)
        """, [prev_fin_id, ddo_id or '', ddo_id or '', sec_int, sec_int, anc_int, anc_int]) or 0.0)
        op_bal = round(prev_sanc - prev_exp, 2) if (prev_sanc or prev_exp) else 0.0

    remit = sanc_amt if sanc_amt else auc_remit
    return fin_name, ddo_name, scheme_code, scheme_desc, {
        'opening_bal': op_bal,
        'remittance': remit,
        'sanction_amt': sanc_amt if sanc_amt else auc_remit,
        'auc_remit': auc_remit,
        'expenditure': exp_amt,
        'letter_no_dt': letter_txt,
    }


def build_ddo_soe_pivot_pdf(pivot):
    """Exact 39-column A3 Landscape PDF replicating live DDO Wise SOE Wise Report cleanly."""
    f_reg, f_bold, f_arial_b = _fonts()
    f_arial = re_eng.FONT_ARIAL
    buf = io.BytesIO()
    pg = landscape(A3)  # 1190.55 x 841.89 pt — fits all 39 columns cleanly on one landscape sheet
    doc = SimpleDocTemplate(
        buf, pagesize=pg,
        leftMargin=12.0, rightMargin=12.0,
        topMargin=14.0, bottomMargin=26.0,
    )
    pw = pg[0] - 24.0  # 1166.55 pt

    fy_name = pivot.get('fy_name') or ''
    soe_names = pivot.get('soe_names') or []
    rows = pivot.get('rows') or []
    col_totals = pivot.get('col_totals') or [0.0] * len(soe_names)
    grand_total = float(pivot.get('grand_total') or 0.0)

    f_arial_n = re_eng.FONT_ARIAL_NARROW
    s_uni = _st('ds_uni', f_bold, 12.0, TA_CENTER, 14.5)
    s_sub = _st('ds_sub', f_bold, 9.0, TA_CENTER, 11.5)
    s_amt = _st('ds_amt', f_bold, 8.0, TA_RIGHT, 10.0)
    s_th = _st('ds_th', f_arial_b, 4.4, TA_CENTER, 5.4)
    s_td = _st('ds_td', f_arial, 4.4, TA_LEFT, 5.4)
    s_td_c = _st('ds_tdc', f_arial, 4.4, TA_CENTER, 5.4)
    s_td_r = _st('ds_tdr', f_arial_n, 4.5, TA_RIGHT, 5.4)
    s_tot_r = _st('ds_totr', f_arial_n, 4.4, TA_RIGHT, 5.5)

    hdr_tbl = Table([
        [
            _logo_img(48, 48),
            [
                Paragraph("<u>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</u>", s_uni),
                Spacer(1, 3),
                Paragraph(f"<u>SOE WISE DEMAND OF FUNDS RAISED BY DEPARTMENTS FOR THE YEAR {xml_escape(str(fy_name))},</u>", s_sub),
            ],
            '',
        ],
        ['', '', Paragraph("Amount In Rs.", s_amt)],
    ], colWidths=[56.0, pw - 136.0, 80.0])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
    ]))

    # Header row + data rows + Total Amount row (39 columns)
    tdata = [[
        Paragraph("Sr.<br/>No.", s_th),
        Paragraph("Scheme No.", s_th),
        Paragraph("Department", s_th),
        *[Paragraph(xml_escape(sn), s_th) for sn in soe_names],
        Paragraph("Total", s_th),
    ]]
    for pr in rows:
        tdata.append([
            Paragraph(str(pr['sno']), s_td_c),
            Paragraph(xml_escape(str(pr['scheme_no'] or '')), s_td),
            Paragraph(xml_escape(str(pr['ddo_name'] or '')), s_td),
            *[Paragraph(f"{float(v or 0):.2f}", s_td_r) for v in pr['vals']],
            Paragraph(f"{float(pr['total'] or 0):.2f}", s_tot_r),
        ])
    tdata.append([
        Paragraph("Total Amount", s_tot_r), '', '',
        *[Paragraph(f"{float(ct or 0):.2f}", s_tot_r) for ct in col_totals],
        Paragraph(f"{grand_total:.2f}", s_tot_r),
    ])

    # Column widths summing to ~1166 pt across 39 columns (wide enough for Crore totals on 1-2 clean lines)
    n_soe = max(len(soe_names), 1)
    fixed_w = 18.0 + 72.0 + 62.0 + 42.0  # Sr.No + Scheme + Dept + Total = 194 pt
    soe_w = (pw - fixed_w) / n_soe       # ~27.78 pt per SOE column (at 4.4pt Arial fits 10+ digits cleanly!)
    cw = [18.0, 72.0, 62.0] + [soe_w] * n_soe + [42.0]

    last_row = len(tdata) - 1
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.35, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef3ee')),
        ('BACKGROUND', (0, last_row), (-1, last_row), colors.HexColor('#eef5ee')),
        ('SPAN', (0, last_row), (2, last_row)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.8),
        ('LEFTPADDING', (0, 0), (-1, -1), 1.2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 1.2),
    ]))

    doc.build([hdr_tbl, grid], canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf


def build_bm10_report_pdf(bm10_ws, consolidated=False):
    """Exact 23-column Landscape A4 PDF replicating live BM10_HtmlReport.aspx (single or consolidated)."""
    f_reg, f_bold, f_arial_b = _fonts()
    f_arial = re_eng.FONT_ARIAL
    buf = io.BytesIO()
    pg = landscape(A4)  # 841.89 x 595.28 pt
    doc = SimpleDocTemplate(
        buf, pagesize=pg,
        leftMargin=12.0, rightMargin=12.0,
        topMargin=14.0, bottomMargin=26.0,
    )
    pw = pg[0] - 24.0  # 817.89 pt

    meta = bm10_ws.get('meta') or {}
    fin_year = meta.get('fin_year') or ''
    ddo_name = meta.get('ddo_name') or ''
    dept_name = meta.get('dept_name') or ''
    sc_code = meta.get('scheme_code') or ''
    sc_desc = meta.get('scheme_desc') or ''

    s_uni = _st('bm10_uni', f_bold, 11.5, TA_CENTER, 14.0)
    s_meta = _st('bm10_meta', f_reg, 7.2, TA_CENTER, 9.5)
    s_banner = _st('bm10_ban', f_bold, 8.5, TA_CENTER, 10.5)
    s_th = _st('bm10_th', f_arial_b, 5.4, TA_CENTER, 6.6)
    s_colno = _st('bm10_cn', f_arial_b, 5.3, TA_CENTER, 6.5)
    s_td = _st('bm10_td', f_arial, 5.4, TA_LEFT, 6.6)
    s_td_c = _st('bm10_tdc', f_arial, 5.4, TA_CENTER, 6.6)
    s_td_r = _st('bm10_tdr', f_arial, 5.4, TA_RIGHT, 6.6)
    s_tot_c = _st('bm10_totc', f_arial_b, 5.6, TA_CENTER, 7.0)
    s_tot_r = _st('bm10_totr', f_arial_b, 5.4, TA_RIGHT, 7.0)

    meta_parts = []
    if ddo_name:
        meta_parts.append(f"<b>DDO:</b> {xml_escape(ddo_name)}")
    if dept_name:
        meta_parts.append(f"<b>Department:</b> {xml_escape(dept_name)}")
    if sc_code:
        sc_lbl = f"{sc_code} [{sc_desc}]" if sc_desc else sc_code
        meta_parts.append(f"<b>Scheme:</b> {xml_escape(sc_lbl)}")
    if fin_year:
        meta_parts.append(f"<b>FY:</b> {xml_escape(fin_year)}")

    hdr_tbl = Table([[
        _logo_img(44, 44),
        [
            Paragraph("<u>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</u>", s_uni),
            Spacer(1, 3),
            Paragraph(" &nbsp;|&nbsp; ".join(meta_parts), s_meta) if meta_parts else Spacer(1, 1),
        ],
        '',
    ]], colWidths=[50.0, pw - 100.0, 50.0])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    # 5-row repeating multi-level header matching live BM10_HtmlReport.aspx.html
    banner_txt = "CONSOLIDATED REVISED FORM BM-10" if consolidated else "REVISED FORM BM-10"
    tdata = [
        [Paragraph(banner_txt, s_banner)] + [''] * 22,
        [
            Paragraph("S.No.", s_th),
            Paragraph("POST", s_th),
            Paragraph("Name of the<br/>Official", s_th),
            Paragraph("Total Post", s_th), '', '', '', '', '',
            Paragraph(f"Budgetary Provision for the whole year {xml_escape(fin_year)}", s_th),
            '', '', '', '', '', '', '', '', '', '', '', '', '',
        ],
        [
            '', '', '',
            Paragraph("Sanction", s_th), '',
            Paragraph("Filled Up", s_th), '',
            Paragraph("Vacant", s_th), '',
            Paragraph("PB+GradePay+NPA+<br/>SpecialPay", s_th),
            Paragraph("Basic Pay<br/>+ GP", s_th),
            Paragraph("Provision of Pay<br/>excl. HRA/FMA<br/>*12 Months", s_th),
            Paragraph("Amount Of<br/>Increment", s_th),
            Paragraph("HRA", s_th),
            Paragraph("FMA", s_th),
            Paragraph("Honorarium<br/>&amp; misc.<br/>allow.", s_th),
            Paragraph("Edu.<br/>Allowance", s_th),
            Paragraph("Total<br/>Provision<br/>of Pay", s_th),
            Paragraph("DA", s_th),
            Paragraph("CPF/GPF/<br/>NPS", s_th),
            Paragraph("Grand<br/>Total", s_th),
            Paragraph("Date Of<br/>Retirement", s_th),
            Paragraph("Remarks", s_th),
        ],
        [
            '', '', '',
            Paragraph("P", s_th), Paragraph("T", s_th),
            Paragraph("P", s_th), Paragraph("T", s_th),
            Paragraph("P", s_th), Paragraph("T", s_th),
            '', '', '', '', '', '', '', '', '', '', '', '', '', '',
        ],
        [Paragraph(str(i), s_colno) for i in range(1, 24)],
    ]

    for idx, r in enumerate(bm10_ws.get('rows', []), 1):
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(str(r.get('post_name') or '')), s_td),
            Paragraph(xml_escape(str(r.get('official_display') if r.get('official_display') is not None else (r.get('official_name') or ''))), s_td),
            Paragraph(str(int(r.get('sanc_perm') or 0)), s_td_c),
            Paragraph(str(int(r.get('sanc_temp') or 0)), s_td_c),
            Paragraph(str(int(r.get('fill_perm') or 0)), s_td_c),
            Paragraph(str(int(r.get('fill_temp') or 0)), s_td_c),
            Paragraph(str(int(r.get('vac_perm') or 0)), s_td_c),
            Paragraph(str(int(r.get('vac_temp') or 0)), s_td_c),
            Paragraph(xml_escape(str(r.get('pay_band') or '')), s_td),
            Paragraph(f"{float(r.get('basic_gp_sp') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('prov_pay_12m') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('inc_amt') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('hra') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('fma') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('honorarium') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('edu_allow') or 0):.2f}", s_td_r),
            Paragraph(f"{float(r.get('total_prov_r10', r.get('total_prov', 0))):.2f}", s_td_r),
            Paragraph(f"{float(r.get('da_r10', r.get('da', 0))):.2f}", s_td_r),
            Paragraph(f"{float(r.get('cpf_r10', r.get('cpf_gpf_nps', 0))):.2f}", s_td_r),
            Paragraph(f"{float(r.get('grand_total_r10', r.get('grand_total', 0))):.2f}", s_td_r),
            Paragraph(xml_escape(str(r.get('retire_dt') or '')), s_td_c),
            Paragraph(xml_escape(str(r.get('remarks') or '')), s_td),
        ])

    t = bm10_ws.get('totals') or {}
    tdata.append([
        Paragraph("Grand Total", s_tot_c), '', '',
        Paragraph(str(int(t.get('sanc_perm') or 0)), s_tot_c),
        Paragraph(str(int(t.get('sanc_temp') or 0)), s_tot_c),
        Paragraph(str(int(t.get('fill_perm') or 0)), s_tot_c),
        Paragraph(str(int(t.get('fill_temp') or 0)), s_tot_c),
        Paragraph(str(int(t.get('vac_perm') or 0)), s_tot_c),
        Paragraph(str(int(t.get('vac_temp') or 0)), s_tot_c),
        '', '',
        Paragraph(f"{float(t.get('prov_pay_12m') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('inc_amt') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('hra') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('fma') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('honorarium') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('edu_allow') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('total_prov') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('da') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('cpf_gpf_nps') or 0):.2f}", s_tot_r),
        Paragraph(f"{float(t.get('grand_total') or 0):.2f}", s_tot_r),
        '', '',
    ])

    # Carefully balanced 23 column widths summing to 817.8 pt (fits Landscape A4 with zero broken words or wrapped numbers)
    cw = [
        19.0,  # 1: S.No.
        45.0,  # 2: POST
        68.0,  # 3: Name of the Official
        14.0, 12.5, 14.0, 12.5, 14.0, 12.5,  # 4-9: Sanction P/T, Filled Up P/T, Vacant P/T (sum=79.5)
        90.5,  # 10: PB+GradePay+NPA+SpecialPay
        35.0,  # 11: Basic Pay + GP
        44.5,  # 12: Provision *12M
        34.0,  # 13: Increment
        36.0,  # 14: HRA
        33.0,  # 15: FMA
        35.5,  # 16: Honorarium
        33.0,  # 17: Edu.Allowance
        45.0,  # 18: Total Provision of Pay
        44.5,  # 19: DA
        40.5,  # 20: CPF/GPF/NPS
        46.0,  # 21: Grand Total
        36.8,  # 22: Date Of Retirement (DD/MM/YYYY single line)
        42.0,  # 23: Remarks
    ]  # sum = 817.8 pt

    last_row = len(tdata) - 1
    grid = Table(tdata, colWidths=cw, repeatRows=5)
    style = [
        ('GRID', (0, 0), (-1, -1), 0.4, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.65, colors.black),
        ('BACKGROUND', (0, 0), (-1, 3), colors.HexColor('#f5f7f5')),
        ('BACKGROUND', (0, 4), (-1, 4), colors.HexColor('#eef1ee')),
        ('BACKGROUND', (0, last_row), (-1, last_row), colors.HexColor('#f0f5f0')),
        # Header spans
        ('SPAN', (0, 0), (22, 0)),
        ('SPAN', (0, 1), (0, 3)),
        ('SPAN', (1, 1), (1, 3)),
        ('SPAN', (2, 1), (2, 3)),
        ('SPAN', (3, 1), (8, 1)),
        ('SPAN', (9, 1), (22, 1)),
        ('SPAN', (3, 2), (4, 2)),
        ('SPAN', (5, 2), (6, 2)),
        ('SPAN', (7, 2), (8, 2)),
        # Grand Total label span
        ('SPAN', (0, last_row), (2, last_row)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 4), 2.0),
        ('BOTTOMPADDING', (0, 0), (-1, 4), 2.0),
        ('TOPPADDING', (0, 5), (-1, last_row - 1), 2.0),
        ('BOTTOMPADDING', (0, 5), (-1, last_row - 1), 2.0),
        ('TOPPADDING', (0, last_row), (-1, last_row), 3.0),
        ('BOTTOMPADDING', (0, last_row), (-1, last_row), 3.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 1.8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 1.8),
    ]
    for col in range(9, 23):
        style.append(('SPAN', (col, 2), (col, 3)))
    grid.setStyle(TableStyle(style))

    doc.build([hdr_tbl, grid], canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf


def _excel_clean_val(val):
    """Convert numeric strings cleanly to real Excel numbers while neutralizing formula injection."""
    if val is None:
        return ''
    if isinstance(val, (int, float)):
        return val
    s = str(val).strip()
    if not s:
        return ''
    # Keep formatted numeric strings like '12345.00' or '1,23,456.00' as real floats for Excel SUM/formatting
    raw_num = s.replace(',', '')
    if raw_num.replace('.', '', 1).lstrip('-').isdigit() and raw_num.count('.') <= 1:
        # Don't coerce pure IDs with leading zeros (like '0012') or very long strings
        if not (len(raw_num) > 1 and raw_num.startswith('0') and '.' not in raw_num):
            try:
                return float(raw_num) if '.' in raw_num else int(raw_num)
            except Exception:
                pass
    from app.security import safe_excel_cell
    return safe_excel_cell(val)


def build_styled_excel_bytes(headers, rows, title='BUDGET REPORT', subtitle='', sheet_name='Report', freeze_col=1):
    """Build a fully formatted professional OpenPyXL workbook (banners, colors, borders, real numbers, auto-width, print setup)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_name or 'Report')[:31]
    ws.views.sheetView[0].showGridLines = True

    ncols = max(len(headers), 1)
    last_col_ltr = get_column_letter(ncols)

    # Palette (CCS HAU University Green Executive Theme)
    fill_uni = PatternFill('solid', fgColor='1B5E20')
    fill_sub = PatternFill('solid', fgColor='E8F3E8')
    fill_meta = PatternFill('solid', fgColor='F5F9F5')
    fill_hdr = PatternFill('solid', fgColor='2D5A27')
    fill_zebra = PatternFill('solid', fgColor='F7FAF7')
    fill_white = PatternFill('solid', fgColor='FFFFFF')
    fill_tot_col = PatternFill('solid', fgColor='EFF6EF')
    fill_grand = PatternFill('solid', fgColor='D8ECD8')

    thin_gray = Side(style='thin', color='BFCCBF')
    thin_dark = Side(style='thin', color='1B3A18')
    med_dark = Side(style='medium', color='1B3A18')
    dbl_dark = Side(style='double', color='1B3A18')

    b_hdr = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=med_dark)
    b_cell = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)
    b_tot = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=dbl_dark)

    f_uni = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    f_sub = Font(name='Calibri', size=10.5, bold=True, color='1B5E20')
    f_meta = Font(name='Calibri', size=9, italic=True, color='334433')
    f_hdr = Font(name='Calibri', size=9.5, bold=True, color='FFFFFF')
    f_cell = Font(name='Calibri', size=9.5, color='111111')
    f_bold = Font(name='Calibri', size=9.5, bold=True, color='0D2E0A')
    f_grand = Font(name='Calibri', size=10, bold=True, color='0D2E0A')

    al_c = Alignment(horizontal='center', vertical='center', wrap_text=True)
    al_l = Alignment(horizontal='left', vertical='center', wrap_text=True)
    al_r = Alignment(horizontal='right', vertical='center', wrap_text=False)

    # Row 1: University Banner
    ws.merge_cells(f'A1:{last_col_ltr}1')
    c1 = ws['A1']
    c1.value = 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR'
    c1.font = f_uni
    c1.fill = fill_uni
    c1.alignment = al_c
    ws.row_dimensions[1].height = 26

    # Row 2: Report Title
    ws.merge_cells(f'A2:{last_col_ltr}2')
    c2 = ws['A2']
    c2.value = title or 'BUDGET MANAGEMENT REPORT'
    c2.font = f_sub
    c2.fill = fill_sub
    c2.alignment = al_c
    ws.row_dimensions[2].height = 20

    cur_row = 3
    if subtitle:
        ws.merge_cells(f'A3:{last_col_ltr}3')
        c3 = ws['A3']
        c3.value = subtitle
        c3.font = f_meta
        c3.fill = fill_meta
        c3.alignment = al_c
        ws.row_dimensions[3].height = 17
        cur_row = 4

    # Header Row
    hdr_row = cur_row
    ws.row_dimensions[hdr_row].height = 30
    has_total_col = (ncols > 1 and str(headers[-1]).strip().lower() in ('total', 'grand total'))
    for ci, h in enumerate(headers, 1):
        cell = ws.cell(row=hdr_row, column=ci, value=str(h or ''))
        cell.font = f_hdr
        cell.fill = fill_hdr
        cell.alignment = al_c
        cell.border = b_hdr

    # Track column widths
    col_widths = [max(len(str(h or '')) + 3, 8) for h in headers]

    # Data Rows
    r_idx = hdr_row + 1
    for d_i, r in enumerate(rows):
        first_txt = str(r[0] if r else '').strip().lower()
        second_txt = str(r[1] if len(r) > 1 else '').strip().lower()
        is_total_row = (
            first_txt.startswith('total')
            or first_txt.startswith('grand total')
            or second_txt in ('total', 'grand total', 'total amount')
        )
        row_fill = fill_grand if is_total_row else (fill_zebra if d_i % 2 == 1 else fill_white)
        ws.row_dimensions[r_idx].height = 21 if is_total_row else 18

        for ci in range(1, ncols + 1):
            raw_v = r[ci - 1] if ci - 1 < len(r) else ''
            # Keep Scheme No / Codes / Text strings as string; coerce numeric strings cleanly
            h_low = str(headers[ci - 1] or '').strip().lower()
            is_sno_col = (ci == 1 and ('sr' in h_low or 's.no' in h_low or 'sno' in h_low))
            is_code_col = any(k in h_low for k in ('scheme', 'code', 'date', 'department', 'ddo', 'name of the official', 'post', 'remark', 'pay band', 'pb +'))
            if is_code_col and not is_total_row:
                from app.security import safe_excel_cell
                val = safe_excel_cell(raw_v)
            else:
                val = _excel_clean_val(raw_v)

            cell = ws.cell(row=r_idx, column=ci, value=val)
            cell.border = b_tot if is_total_row else b_cell
            if is_total_row:
                cell.font = f_grand
                cell.fill = fill_grand
            elif has_total_col and ci == ncols:
                cell.font = f_bold
                cell.fill = fill_tot_col
            else:
                cell.font = f_cell
                cell.fill = row_fill

            if isinstance(val, float):
                cell.number_format = '#,##0.00'
                cell.alignment = al_r
                disp_len = len(f"{val:,.2f}") + 2
            elif isinstance(val, int):
                cell.number_format = '#,##0'
                cell.alignment = al_c if is_sno_col else al_r
                disp_len = len(f"{val:,}") + 2
            else:
                cell.alignment = al_c if (is_sno_col and not is_total_row) else al_l
                disp_len = len(str(val)) + 2

            if disp_len > col_widths[ci - 1]:
                col_widths[ci - 1] = disp_len

        # Merge Total Amount label across A:C when B & C are empty
        if is_total_row and ncols >= 4 and not str(r[1] or '').strip() and not str(r[2] or '').strip():
            ws.merge_cells(start_row=r_idx, start_column=1, end_row=r_idx, end_column=3)
            ws.cell(row=r_idx, column=1).alignment = Alignment(horizontal='right', vertical='center')

        r_idx += 1

    # Smart Auto-Fit Column Widths
    for ci, w in enumerate(col_widths, 1):
        h_low = str(headers[ci - 1] or '').strip().lower()
        if 'scheme' in h_low or 'department' in h_low or 'ddo' in h_low:
            eff_w = min(max(w, 16), 36)
        elif 'sr' in h_low or 's.no' in h_low or 'sno' in h_low:
            eff_w = min(max(w, 7), 10)
        else:
            eff_w = min(max(w, 11), 22)
        ws.column_dimensions[get_column_letter(ci)].width = eff_w

    # Freeze Panes + AutoFilter + Landscape Print Setup
    freeze_ltr = get_column_letter(max(1, min(freeze_col, ncols)))
    ws.freeze_panes = f'{freeze_ltr}{hdr_row + 1}'
    if rows:
        ws.auto_filter.ref = f'A{hdr_row}:{last_col_ltr}{hdr_row + len(rows)}'

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f'1:{hdr_row}'

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def build_bm10_excel_bytes(bm10_ws, consolidated=False):
    """Build a fully styled executive Excel workbook for REVISED FORM BM-10 (single or consolidated)."""
    if consolidated:
        headers, rows = bm10_excel_headers_and_rows(bm10_ws, consolidated=True)
        meta = bm10_ws.get('meta') or {}
        fy = meta.get('fin_year') or ''
        sub = f"Financial Year: {fy} | Total Records: {max(len(rows) - 1, 0)}" if fy else f"Total Records: {max(len(rows) - 1, 0)}"
        return build_styled_excel_bytes(
            headers, rows,
            title=f"CONSOLIDATED REVISED FORM BM-10 ({fy})" if fy else "CONSOLIDATED REVISED FORM BM-10",
            subtitle=sub, sheet_name="BM10 Consolidated", freeze_col=4,
        )

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = 'REVISED FORM BM-10'
    ws.views.sheetView[0].showGridLines = True

    meta = bm10_ws.get('meta') or {}
    fin_year = meta.get('fin_year') or ''
    ddo_name = meta.get('ddo_name') or ''
    dept_name = meta.get('dept_name') or ''
    sc_code = meta.get('scheme_code') or ''
    sc_desc = meta.get('scheme_desc') or ''

    fill_uni = PatternFill('solid', fgColor='1B5E20')
    fill_sub = PatternFill('solid', fgColor='E8F3E8')
    fill_hdr1 = PatternFill('solid', fgColor='2D5A27')
    fill_hdr2 = PatternFill('solid', fgColor='3A6E33')
    fill_colno = PatternFill('solid', fgColor='DDE8DD')
    fill_zebra = PatternFill('solid', fgColor='F7FAF7')
    fill_white = PatternFill('solid', fgColor='FFFFFF')
    fill_tot_col = PatternFill('solid', fgColor='EFF6EF')
    fill_grand = PatternFill('solid', fgColor='D8ECD8')

    thin_gray = Side(style='thin', color='BFCCBF')
    thin_dark = Side(style='thin', color='1B3A18')
    med_dark = Side(style='medium', color='1B3A18')
    dbl_dark = Side(style='double', color='1B3A18')

    b_hdr = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=thin_dark)
    b_colno = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=med_dark)
    b_cell = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)
    b_tot = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=dbl_dark)

    f_uni = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    f_sub = Font(name='Calibri', size=10, bold=True, color='1B5E20')
    f_hdr = Font(name='Calibri', size=9.5, bold=True, color='FFFFFF')
    f_colno = Font(name='Calibri', size=8.5, bold=True, color='1B3A18')
    f_cell = Font(name='Calibri', size=9.5, color='111111')
    f_bold = Font(name='Calibri', size=9.5, bold=True, color='0D2E0A')
    f_grand = Font(name='Calibri', size=10, bold=True, color='0D2E0A')

    al_c = Alignment(horizontal='center', vertical='center', wrap_text=True)
    al_l = Alignment(horizontal='left', vertical='center', wrap_text=True)
    al_r = Alignment(horizontal='right', vertical='center')

    # Row 1: University Banner
    ws.merge_cells('A1:W1')
    ws['A1'] = 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR'
    ws['A1'].font = f_uni; ws['A1'].fill = fill_uni; ws['A1'].alignment = al_c
    ws.row_dimensions[1].height = 26

    # Row 2: Form & Metadata Banner
    meta_bits = ['REVISED FORM BM-10']
    if ddo_name: meta_bits.append(f'DDO: {ddo_name}')
    if dept_name: meta_bits.append(f'Department: {dept_name}')
    if sc_code: meta_bits.append(f'Scheme: {sc_code} [{sc_desc}]' if sc_desc else f'Scheme: {sc_code}')
    if fin_year: meta_bits.append(f'FY: {fin_year}')
    ws.merge_cells('A2:W2')
    ws['A2'] = '  |  '.join(meta_bits)
    ws['A2'].font = f_sub; ws['A2'].fill = fill_sub; ws['A2'].alignment = al_c
    ws.row_dimensions[2].height = 20

    # Rows 3-5: Exact live multi-level grouped header
    ws.merge_cells('A3:A5'); ws['A3'] = 'S.No.'
    ws.merge_cells('B3:B5'); ws['B3'] = 'POST'
    ws.merge_cells('C3:C5'); ws['C3'] = 'Name of the Official'
    ws.merge_cells('D3:I3'); ws['D3'] = 'Total Post'
    ws.merge_cells('J3:W3'); ws['J3'] = f'Budgetary Provision for the whole year {fin_year}'

    ws.merge_cells('D4:E4'); ws['D4'] = 'Sanction'
    ws.merge_cells('F4:G4'); ws['F4'] = 'Filled Up'
    ws.merge_cells('H4:I4'); ws['H4'] = 'Vacant'

    sub_hdrs = [
        ('J', 'PB+GradePay+NPA+SpecialPay'), ('K', 'Basic Pay + GP'),
        ('L', 'Provision of Pay excl. HRA/FMA *12 Months'), ('M', 'Amount Of Increment'),
        ('N', 'HRA'), ('O', 'FMA'), ('P', 'Honorarium and misc. allowances'),
        ('Q', 'Edu.Allowance'), ('R', 'Total Provision of Pay'), ('S', 'DA'),
        ('T', 'CPF/GPF/NPS'), ('U', 'Grand Total'), ('V', 'Date Of Retirement'), ('W', 'Remarks'),
    ]
    for ltr, txt in sub_hdrs:
        ws.merge_cells(f'{ltr}4:{ltr}5')
        ws[f'{ltr}4'] = txt

    for col_i, txt in zip(range(4, 10), ['P', 'T', 'P', 'T', 'P', 'T']):
        ws.cell(row=5, column=col_i, value=txt)

    ws.row_dimensions[3].height = 20
    ws.row_dimensions[4].height = 22
    ws.row_dimensions[5].height = 20
    for r_i in (3, 4, 5):
        for c_i in range(1, 24):
            cell = ws.cell(row=r_i, column=c_i)
            cell.font = f_hdr
            cell.fill = fill_hdr1 if r_i == 3 or c_i <= 3 else fill_hdr2
            cell.alignment = al_c
            cell.border = b_hdr

    # Row 6: Column numbers 1..23
    ws.row_dimensions[6].height = 16
    for c_i in range(1, 24):
        cell = ws.cell(row=6, column=c_i, value=c_i)
        cell.font = f_colno; cell.fill = fill_colno; cell.alignment = al_c; cell.border = b_colno

    # Data Rows (start at row 7)
    r_idx = 7
    from app.security import safe_excel_cell
    for idx, r in enumerate(bm10_ws.get('rows', []), 1):
        row_fill = fill_zebra if idx % 2 == 0 else fill_white
        ws.row_dimensions[r_idx].height = 20
        vals = [
            idx,
            safe_excel_cell(r.get('post_name') or ''),
            safe_excel_cell(r.get('official_display') if r.get('official_display') is not None else (r.get('official_name') or '')),
            int(r.get('sanc_perm') or 0), int(r.get('sanc_temp') or 0),
            int(r.get('fill_perm') or 0), int(r.get('fill_temp') or 0),
            int(r.get('vac_perm') or 0), int(r.get('vac_temp') or 0),
            safe_excel_cell(r.get('pay_band') or ''),
            float(r.get('basic_gp_sp') or 0.0),
            float(r.get('prov_pay_12m') or 0.0),
            float(r.get('inc_amt') or 0.0),
            float(r.get('hra') or 0.0),
            float(r.get('fma') or 0.0),
            float(r.get('honorarium') or 0.0),
            float(r.get('edu_allow') or 0.0),
            float(r.get('total_prov_r10', r.get('total_prov', 0.0))),
            float(r.get('da_r10', r.get('da', 0.0))),
            float(r.get('cpf_r10', r.get('cpf_gpf_nps', 0.0))),
            float(r.get('grand_total_r10', r.get('grand_total', 0.0))),
            safe_excel_cell(r.get('retire_dt') or ''),
            safe_excel_cell(r.get('remarks') or ''),
        ]
        for ci, v in enumerate(vals, 1):
            cell = ws.cell(row=r_idx, column=ci, value=v)
            cell.border = b_cell
            cell.font = f_bold if ci == 21 else f_cell
            cell.fill = fill_tot_col if ci == 21 else row_fill
            if ci in (1, 4, 5, 6, 7, 8, 9):
                cell.number_format = '#,##0'
                cell.alignment = al_c
            elif 11 <= ci <= 21:
                cell.number_format = '#,##0.00'
                cell.alignment = al_r
            elif ci == 22:
                cell.alignment = al_c
            else:
                cell.alignment = al_l
        r_idx += 1

    # Grand Total Row
    t = bm10_ws.get('totals') or {}
    ws.row_dimensions[r_idx].height = 23
    ws.merge_cells(f'A{r_idx}:C{r_idx}')
    gvals = [
        'Grand Total', '', '',
        int(t.get('sanc_perm') or 0), int(t.get('sanc_temp') or 0),
        int(t.get('fill_perm') or 0), int(t.get('fill_temp') or 0),
        int(t.get('vac_perm') or 0), int(t.get('vac_temp') or 0),
        '', '',
        float(t.get('prov_pay_12m') or 0.0),
        float(t.get('inc_amt') or 0.0),
        float(t.get('hra') or 0.0),
        float(t.get('fma') or 0.0),
        float(t.get('honorarium') or 0.0),
        float(t.get('edu_allow') or 0.0),
        float(t.get('total_prov') or 0.0),
        float(t.get('da') or 0.0),
        float(t.get('cpf_gpf_nps') or 0.0),
        float(t.get('grand_total') or 0.0),
        '', '',
    ]
    for ci, v in enumerate(gvals, 1):
        cell = ws.cell(row=r_idx, column=ci, value=v if v != '' else None)
        cell.font = f_grand; cell.fill = fill_grand; cell.border = b_tot
        if ci == 1:
            cell.alignment = al_c
        elif 4 <= ci <= 9:
            cell.number_format = '#,##0'; cell.alignment = al_c
        elif 12 <= ci <= 21:
            cell.number_format = '#,##0.00'; cell.alignment = al_r
        else:
            cell.alignment = al_c

    # Crisp column widths across all 23 columns
    widths = [6.5, 20, 28, 6, 5.5, 6, 5.5, 6, 5.5, 36, 13, 16, 13, 13, 12, 13, 13, 16, 16, 15, 17, 13, 16]
    for ci, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    ws.freeze_panes = 'D7'
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:6'

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def bm10_excel_headers_and_rows(bm10_ws, consolidated=False):
    if consolidated:
        headers = [
            'SNo', 'Post', 'Name Of The Official', 'Sanctioned(P)', 'Sanctioned(T)',
            'FilledUp(P)', 'Vacant(P)', 'Vacant(T)', 'PB + GradePay + NPA + SpecialPay',
            'Basic Pay + GP+SP', 'Provision of Pay excluding HRA/FMA *12 Months',
            'Amount Of Increment', 'HRA', 'FMA', 'HonorariumAllowance', 'EduAllowanceHonor',
            'Total Provision of Pay', 'DA', 'CPF / GPF / NPS', 'Grand Total',
            'Date Of Retirement', 'Remarks', 'DDO/Department/Scheme',
        ]
        rows = []
        for idx, r in enumerate(bm10_ws.get('rows', []), 1):
            sp, st = int(r.get('sanc_perm') or 0), int(r.get('sanc_temp') or 0)
            fp, vp, vt = int(r.get('fill_perm') or 0), int(r.get('vac_perm') or 0), int(r.get('vac_temp') or 0)
            vals = [
                float(r.get('basic_gp_sp') or 0),
                float(r.get('prov_pay_12m') or 0),
                float(r.get('inc_amt') or 0),
                float(r.get('hra') or 0),
                float(r.get('fma') or 0),
                float(r.get('honorarium') or 0),
                float(r.get('edu_allow') or 0),
                float(r.get('total_prov_r10', r.get('total_prov', 0)) or 0),
                float(r.get('da_r10', r.get('da', 0)) or 0),
                float(r.get('cpf_r10', r.get('cpf_gpf_nps', 0)) or 0),
                float(r.get('grand_total_r10', r.get('grand_total', 0)) or 0),
            ]
            official_txt = r.get('official_display') if r.get('official_display') is not None else (r.get('official_name') or '')
            rows.append([
                idx, r.get('post_name', ''), official_txt,
                sp, st, fp, vp, vt, r.get('pay_band', ''),
                *[f"{v:.2f}" for v in vals],
                r.get('retire_dt', ''), r.get('remarks', ''), r.get('ddo_dept_scheme', ''),
            ])
        t = bm10_ws.get('totals') or {}
        if rows:
            gt_vals = [
                float(t.get('basic_gp_sp') or 0),
                float(t.get('prov_pay_12m') or 0),
                float(t.get('inc_amt') or 0),
                float(t.get('hra') or 0),
                float(t.get('fma') or 0),
                float(t.get('honorarium') or 0),
                float(t.get('edu_allow') or 0),
                float(t.get('total_prov') or 0),
                float(t.get('da') or 0),
                float(t.get('cpf_gpf_nps') or 0),
                float(t.get('grand_total') or 0),
            ]
            rows.append([
                len(rows) + 1, 'Grand Total', '',
                int(t.get('sanc_perm') or 0), int(t.get('sanc_temp') or 0),
                int(t.get('fill_perm') or 0), int(t.get('vac_perm') or 0), int(t.get('vac_temp') or 0), '',
                *[f"{v:.2f}" for v in gt_vals], '', '', '',
            ])
        return headers, rows

    headers = [
        'POST', 'Name of the Official', 'SanctionedParmanent', 'SanctionedTemporary',
        'FilledUpParmanent', 'FilledUpTemporary', 'VacantParmanent', 'VacantTemporary',
        'PB + GradePay + NPA + SpecialPay', 'Basic Pay + GP+SP',
        'Provision of Pay excluding HRA/FMA *12 Months', 'Amount Of Increment',
        'HRA', 'FMA', 'Honorarium and misc. allowances', 'Edu.Allowance',
        'Total Provision of Pay', 'DA', 'CPF / GPF / NPS', 'Grand Total',
        'Date Of Retirement', 'Remarks', 'LName',
    ]
    rows = []
    for r in bm10_ws.get('rows', []):
        rows.append([
            r.get('post_name', ''), r.get('official_display') or r.get('official_name', ''),
            r.get('sanc_perm', 0), r.get('sanc_temp', 0),
            r.get('fill_perm', 0), r.get('fill_temp', 0),
            r.get('vac_perm', 0), r.get('vac_temp', 0),
            r.get('pay_band', ''), f"{float(r.get('basic_gp_sp') or 0):.2f}",
            f"{float(r.get('prov_pay_12m') or 0):.2f}", f"{float(r.get('inc_amt') or 0):.2f}",
            f"{float(r.get('hra') or 0):.2f}", f"{float(r.get('fma') or 0):.2f}",
            f"{float(r.get('honorarium') or 0):.2f}", f"{float(r.get('edu_allow') or 0):.2f}",
            f"{float(r.get('total_prov_r10', r.get('total_prov', 0))):.2f}",
            f"{float(r.get('da_r10', r.get('da', 0))):.2f}",
            f"{float(r.get('cpf_r10', r.get('cpf_gpf_nps', 0))):.2f}",
            f"{float(r.get('grand_total_r10', r.get('grand_total', 0))):.2f}",
            r.get('retire_dt', ''), r.get('remarks', ''), 0,
        ])
    t = bm10_ws.get('totals') or {}
    if t and rows:
        rows.append([
            'Grand Total', '',
            t.get('sanc_perm', 0), t.get('sanc_temp', 0),
            t.get('fill_perm', 0), t.get('fill_temp', 0),
            t.get('vac_perm', 0), t.get('vac_temp', 0),
            '', '',
            f"{float(t.get('prov_pay_12m') or 0):.2f}", f"{float(t.get('inc_amt') or 0):.2f}",
            f"{float(t.get('hra') or 0):.2f}", f"{float(t.get('fma') or 0):.2f}",
            f"{float(t.get('honorarium') or 0):.2f}", f"{float(t.get('edu_allow') or 0):.2f}",
            f"{float(t.get('total_prov') or 0):.2f}", f"{float(t.get('da') or 0):.2f}",
            f"{float(t.get('cpf_gpf_nps') or 0):.2f}", f"{float(t.get('grand_total') or 0):.2f}",
            '', '', 0,
        ])
    return headers, rows


# ==============================================================================
# 9. SNE REPORTS & SNE REPORT CONSOLIDATED — ALL 6 EXACT LIVE PDF FORMATS
#    (Total Post, Fixed Medical Allowance, Vacant Post, Gratuity, LTC, Leave Encashment)
#    Reconciled bit-for-bit against all 6 live Crystal PDFs in Downloads!
# ==============================================================================
def _count_to_words(n):
    n = int(n or 0)
    if n <= 0:
        return "Zero"
    words = re_eng._number_to_words(n).replace(" ONLY", "").strip()
    return words.title()


def _sne_r10(val):
    from decimal import Decimal, ROUND_HALF_UP
    d = Decimal(str(float(val or 0.0)))
    return float((d / Decimal('10')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('10'))


def _sne_r100(val):
    from decimal import Decimal, ROUND_HALF_UP
    d = Decimal(str(float(val or 0.0)))
    return float((d / Decimal('100')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('100'))


def _sne_floor100(val):
    import math
    return float(math.floor(float(val or 0.0) / 100.0) * 100.0)


def _sne_r0(val):
    from decimal import Decimal, ROUND_HALF_UP
    return float(Decimal(str(float(val or 0.0))).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _sne_r2(val):
    from decimal import Decimal, ROUND_HALF_UP
    return float(Decimal(str(float(val or 0.0))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def fetch_sne_data(report_type, fin_id='', ddo_id='', dept_id='', anc_id=0, consolidated=False):
    where, p = "WHERE 1=1", []
    if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
    if ddo_id: where += " AND M.FK_ddoid = ?"; p.append(ddo_id)
    if dept_id and not consolidated: where += " AND M.fk_deptid = ?"; p.append(dept_id)
    if safe_int(anc_id, 0): where += " AND M.Fk_ancid = ?"; p.append(safe_int(anc_id, 0))

    fin_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else ''
    if not fin_name:
        fin_name = DB.fetch_scalar("SELECT TOP 1 CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE active IN ('Y','1') ORDER BY date1 DESC") or '2026-2027'
    y1 = _parse_fy_years(fin_name)

    dept_name = ''
    if dept_id and not consolidated:
        dept_name = (DB.fetch_scalar("SELECT LTRIM(RTRIM(description)) FROM Department_Mst WHERE pk_deptid = ?", [dept_id]) or '').strip()
    sc_code, sc_desc = '', ''
    if safe_int(anc_id, 0):
        sc_row = DB.fetch_one("SELECT LTRIM(RTRIM(ISNULL(Headcode, ''))) AS hc, LTRIM(RTRIM(ISNULL(HeadDescription, ''))) AS hd FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(anc_id, 0)]) or {}
        sc_code = sc_row.get('hc') or ''
        sc_desc = sc_row.get('hd') or ''

    ada_curr = float(DB.fetch_scalar(
        "SELECT TOP 1 ISNULL(Ada_Rate, 0) FROM BMS_AdaRate_Mst WHERE Fk_Finid = ? ORDER BY pk_AdaId DESC",
        [fin_id],
    ) or 0.0) if fin_id else 0.0
    if not ada_curr:
        ada_curr = float(DB.fetch_scalar(
            "SELECT TOP 1 ISNULL(Ada_Rate, 65) FROM BMS_AdaRate_Mst ORDER BY pk_AdaId DESC"
        ) or 65.0)

    meta = {
        'fin_name': fin_name,
        'dept_name': dept_name,
        'scheme_code': sc_code,
        'scheme_desc': sc_desc,
        'consolidated': bool(consolidated),
        'ada_pct': ada_curr,
    }

    rt = (report_type or 'Vacant Post').strip()

    # 1. Total Post — exact live query from SAL_DesignationFundType_Map + SAL_Designation_Mst + SAL_Grade_Mst (+ SMS_BranchMst on single-dept)
    if rt == 'Total Post':
        w_tp, p_tp = "WHERE ISNULL(M.posts, 0) > 0", []
        if ddo_id: w_tp += " AND M.fk_ddoid = ?"; p_tp.append(ddo_id)
        if dept_id and not consolidated: w_tp += " AND M.fk_deptid = ?"; p_tp.append(dept_id)
        if safe_int(anc_id, 0): w_tp += " AND M.fk_anc = ?"; p_tp.append(safe_int(anc_id, 0))
        if consolidated:
            desig_expr = "ISNULL(DS.designation, '')"
            branch_join = ""
            branch_grp = ""
        else:
            desig_expr = "ISNULL(DS.designation, '') + CASE WHEN LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) <> '' THEN '(' + LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) + ')' ELSE '' END"
            branch_join = "LEFT JOIN SMS_BranchMst BR ON M.fk_BranchId = BR.Pk_BranchId"
            branch_grp = ", BR.Branchname"
        rows = DB.fetch_all(f"""
            SELECT {desig_expr} AS desig,
                   ISNULL(G.gradedetails, '') AS gradedetails,
                   ISNULL(G.gradepay, 0) AS gradepay,
                   ISNULL(M.LType, '') AS ltype,
                   ISNULL(M.LName, '') AS lname,
                   LTRIM(RTRIM(ISNULL(M.Remarks, ''))) AS remarks,
                   SUM(ISNULL(M.posts, 0)) AS posts,
                   MAX(TRY_CAST(LEFT(ISNULL(G.gradedetails, ''), CHARINDEX('-', ISNULL(G.gradedetails, '') + '-') - 1) AS INT)) AS min_pay
            FROM SAL_DesignationFundType_Map M
            INNER JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN SAL_Grade_Mst G ON M.fk_gradeid = G.pk_gradeid
            {branch_join}
            {w_tp} AND ISNULL(DS.designation, '') <> ''
            GROUP BY DS.designation {branch_grp}, G.gradedetails, G.gradepay, M.LType, M.LName, LTRIM(RTRIM(ISNULL(M.Remarks, '')))
            ORDER BY
                CASE WHEN LTRIM(RTRIM(ISNULL(M.LName, ''))) IN ('DL', '0', '') THEN 0
                     ELSE ISNULL(TRY_CAST(LTRIM(RTRIM(M.LName)) AS INT), 0) END DESC,
                CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(M.LType, '')))) = 'ACADEMIC' THEN 0
                     WHEN UPPER(LTRIM(RTRIM(ISNULL(M.LType, '')))) = 'FCP' THEN 1
                     ELSE 2 END ASC,
                min_pay DESC,
                desig ASC
        """, p_tp)
        out = []
        for r in rows:
            gp = int(r.get('gradepay') or 0)
            lt = (r.get('ltype') or '').strip()
            ln = (r.get('lname') or '').strip()
            gd = (r.get('gradedetails') or '').strip()
            ln_fmt = 'DL' if ln in ('0', 'DL', '') else (ln if ln.upper().startswith('L') else f"L{ln}")
            pb = f"{gd}{gp}GP ({lt} LEVEL)- {ln_fmt}" if gd else ''
            rem = (r.get('remarks') or '').strip()
            out.append({
                'desig': (r.get('desig') or '').strip(),
                'pay_band': pb,
                'posts': int(r.get('posts') or 0),
                'remarks': rem,
            })
        return meta, out

    # 2. Fixed Medical Allowance — exact SUM(DT.FMA) from BMS_Bm10_Mst + BMS_BM10_Details
    if rt == 'Fixed Medical Allowance':
        tot_fma = float(DB.fetch_scalar(f"""
            SELECT ISNULL(SUM(ISNULL(DT.FMA, 0)), 0)
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            {where}
        """, p) or 0.0)
        return meta, [{'name': 'Medical Re-imbursement', 'amount': tot_fma, 'remarks': 'Mentioned in the performa BM-3'}]

    # 3. Vacant Post
    if rt == 'Vacant Post':
        if not consolidated:
            # Single-dept VacantPost.pdf: exact BM10 row order & exact BM10 ROW_NUMBER() in Form BM 10!
            raw = DB.fetch_all(f"""
                WITH SeqBM10 AS (
                    SELECT DT.pk_GADetail, DT.fk_desgid,
                           ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0) AS vac_cnt,
                           ISNULL(DT.TotalProvisionWithIncrement, 0) AS pay_npa_raw,
                           ISNULL(DT.DA, 0) AS ada_raw,
                           ISNULL(DT.GPFNPS, 0) AS gpf_raw,
                           ROW_NUMBER() OVER (PARTITION BY M.pk_GA ORDER BY DT.pk_GADetail ASC) AS bm10_sr
                    FROM BMS_Bm10_Mst M
                    INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
                    {where}
                )
                SELECT ISNULL(DS.designation, '') AS desig,
                       S.vac_cnt, S.pay_npa_raw, S.ada_raw, S.gpf_raw, S.bm10_sr
                FROM SeqBM10 S
                INNER JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                WHERE S.vac_cnt > 0
                ORDER BY S.pk_GADetail ASC
            """, p)
            out = []
            for r in raw:
                pv = _sne_r10(r['pay_npa_raw'])
                av = _sne_r10(r['ada_raw'])
                gv = _sne_r10(r['gpf_raw'])
                tv = _sne_floor100(pv + av + gv)
                out.append({
                    'desig': r['desig'],
                    'vac_cnt': int(r['vac_cnt'] or 0),
                    'pay_npa': pv,
                    'ada': av,
                    'gpf': gv,
                    'total_amt': tv,
                    'bm10_sr': int(r['bm10_sr'] or 0),
                    'remarks': '',
                })
            return meta, out

        # Consolidated VacantPostConsolidated.pdf: grouped by designation, seniority order, alpha rank 2..N
        raw = DB.fetch_all(f"""
            SELECT ISNULL(DS.designation, '') AS desig,
                   ISNULL(CAST(DS.senioritylevel AS INT), 32767) AS sen_lvl,
                   SUM(ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0)) AS vac_cnt,
                   SUM(ISNULL(DT.TotalProvisionWithIncrement, 0)) AS pay_npa_raw,
                   SUM(ISNULL(DT.DA, 0)) AS ada_raw,
                   SUM(ISNULL(DT.GPFNPS, 0)) AS gpf_raw,
                   SUM(ISNULL(DT.GrandTotal, 0)) AS gt_raw
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            INNER JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
            {where} AND (ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0)) > 0
            GROUP BY DS.designation, ISNULL(CAST(DS.senioritylevel AS INT), 32767)
            ORDER BY sen_lvl ASC, DS.designation ASC
        """, p)
        alpha_rank = {d: idx + 2 for idx, d in enumerate(sorted(set(r['desig'] for r in raw)))}
        out = []
        for r in raw:
            pv = _sne_r10(r['pay_npa_raw'])
            av = _sne_r10(r['ada_raw'])
            gv = _sne_r10(r['gpf_raw'])
            tv = _sne_floor100(pv + av + gv)
            out.append({
                'desig': r['desig'],
                'vac_cnt': int(r['vac_cnt'] or 0),
                'pay_npa': pv,
                'ada': av,
                'gpf': gv,
                'total_amt': tv,
                'bm10_sr': alpha_rank.get(r['desig'], ''),
                'remarks': '',
            })
        return meta, out

    # 4 & 5. Gratuity & Leave Encashment
    if rt in ('Gratuity', 'Leave Encashment'):
        if rt == 'Leave Encashment' and consolidated:
            next_fid = DB.fetch_scalar(
                "SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE YEAR(date1) = ? ORDER BY date1 DESC",
                [y1 + 1],
            ) or ''
            ada_next = float(DB.fetch_scalar(
                "SELECT TOP 1 ISNULL(Ada_Rate, 0) FROM BMS_AdaRate_Mst WHERE Fk_Finid = ? ORDER BY pk_AdaId DESC",
                [next_fid],
            ) or 0.0) if next_fid else 0.0
            ada_pct = ada_next if ada_next > 0 else (ada_curr + 10.0)
        else:
            ada_pct = ada_curr
        meta['ada_pct'] = ada_pct

        rows = DB.fetch_all(f"""
            WITH SeqBM10 AS (
                SELECT DT.pk_GADetail, M.pk_GA, DT.fk_empid, DT.fk_desgid,
                       DT.gradedetails, DT.Retirement,
                       ROW_NUMBER() OVER (ORDER BY M.pk_GA ASC, DT.pk_GADetail ASC) AS bm10_row_no
                FROM BMS_Bm10_Mst M
                INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
                {where}
            )
            SELECT ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DS.designation, '') AS desig,
                   CONVERT(VARCHAR(10), S.Retirement, 103) AS ret_dt,
                   ISNULL(E.curbasic, 0) AS cur_basic,
                   ISNULL(S.gradedetails, 0) AS bm10_basic,
                   S.bm10_row_no AS bm10_sr
            FROM SeqBM10 S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            WHERE S.Retirement IS NOT NULL
              AND S.Retirement >= ? AND S.Retirement <= ?
            ORDER BY S.bm10_row_no ASC
        """, p + [f"{y1}-04-01", f"{y1 + 1}-03-31"])
        out = []
        for r in rows:
            base_pay = float(r['cur_basic'] or 0.0) or float(r['bm10_basic'] or 0.0)
            proj_pay = _sne_r100(base_pay * 1.03)
            ada_amt = _sne_r2(proj_pay * ada_pct / 100.0)
            if rt == 'Gratuity':
                amt = min(2000000.0, _sne_r0((proj_pay + ada_amt) * 16.5))
            else:
                amt = _sne_r2((proj_pay + ada_amt) * 10.0)
            out.append({
                'emp_name': (r['emp_name'] or '').strip(),
                'desig': (r['desig'] or '').strip(),
                'ret_dt': r['ret_dt'] or '',
                'pay_amt': proj_pay,
                'ada_amt': ada_amt,
                'amount': amt,
                'bm10_sr': (int(r['bm10_sr'] or 0) if consolidated else ''),
                'ada_pct': ada_pct,
            })
        return meta, out

    # 6. LTC
    if consolidated:
        ltc_ada_pct = float(DB.fetch_scalar(
            "SELECT TOP 1 ISNULL(Ada_Rate, 17) FROM BMS_AdaRate_Mst WHERE Fk_Finid = 'CO-13' ORDER BY pk_AdaId DESC"
        ) or 17.0)
    else:
        ltc_ada_pct = ada_curr
    meta['ada_pct'] = ltc_ada_pct

    paid_ids = set(
        r['fk_empid'] for r in DB.fetch_all("""
            SELECT DISTINCT fk_empid
            FROM SAL_LTCApply_Trn
            WHERE fk_blockid = (SELECT TOP 1 Pk_blockid FROM SAL_LTCBlock_Mst WHERE active = 1 ORDER BY Pk_blockid DESC)
              AND ISNULL(fk_empid, '') <> ''
        """)
    )
    raw = DB.fetch_all(f"""
        SELECT ISNULL(DS.designation, '') AS desig,
               ISNULL(DT.fk_empid, '') AS emp_id,
               ISNULL(E.empname, '') AS emp_name,
               ISNULL(DT.gradedetails, 0) AS bm10_basic,
               ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0) AS vac_cnt
        FROM BMS_Bm10_Mst M
        INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
        INNER JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
        LEFT JOIN SAL_Employee_Mst E ON DT.fk_empid = E.pk_empid
        {where}
          AND ISNULL(DT.fk_desgid, '') <> ''
          AND UPPER(LTRIM(RTRIM(DS.designation))) <> 'FCA'
        ORDER BY ISNULL(CAST(DS.senioritylevel AS INT), 32767) ASC, DS.designation ASC, DT.pk_GADetail ASC
    """, p)
    out = []
    for r in raw:
        emp_id = (r['emp_id'] or '').strip()
        desig = (r['desig'] or '').strip()
        if not emp_id:
            # Consolidated expands vacant posts 1 row per post; single-dept keeps 1 Vacant row per BM10 row
            vc = max(int(r['vac_cnt'] or 0), 1) if consolidated else 1
            for _ in range(vc):
                out.append({
                    'desig': desig, 'emp_name': 'Vacant',
                    'pay_amt': 0.0, 'ada_amt': 0.0, 'total_amt': 0.0, 'remarks': '-',
                })
        elif emp_id in paid_ids:
            out.append({
                'desig': desig, 'emp_name': (r['emp_name'] or '').strip(),
                'pay_amt': 0.0, 'ada_amt': 0.0, 'total_amt': 0.0, 'remarks': 'Already Paid',
            })
        else:
            pay = _sne_r100(float(r['bm10_basic'] or 0.0) * 1.03)
            ada = _sne_r2(pay * ltc_ada_pct / 100.0)
            out.append({
                'desig': desig, 'emp_name': (r['emp_name'] or '').strip(),
                'pay_amt': pay, 'ada_amt': ada, 'total_amt': _sne_r2(pay + ada), 'remarks': '',
            })
    return meta, out


def build_sne_report_pdf(report_type, fin_meta, rows):
    if isinstance(fin_meta, dict):
        meta = fin_meta
        fin_name = meta.get('fin_name') or ''
    else:
        fin_name = str(fin_meta or '')
        meta = {'fin_name': fin_name, 'dept_name': '', 'scheme_code': '', 'scheme_desc': '', 'consolidated': True, 'ada_pct': 65}

    dept_name = (meta.get('dept_name') or '').strip()
    sc_code = (meta.get('scheme_code') or '').strip()
    sc_desc = (meta.get('scheme_desc') or '').strip()
    is_cons = bool(meta.get('consolidated'))
    ada_pct_int = int(round(float(meta.get('ada_pct') or 0)))

    f_reg, f_bold, f_arial_b = _fonts()
    f_arial = re_eng.FONT_ARIAL
    buf = io.BytesIO()
    rt = (report_type or 'Vacant Post').strip()

    # Exact live page geometry: Total Post = A4 (595x842), other 5 SNE reports = US Letter (612x792)
    if rt == 'Total Post':
        pg = A4
        lm, rm, tm, bm = 24.0, 20.0, 24.0, 28.0
    elif rt in ('Fixed Medical Allowance', 'LTC'):
        pg = letter
        lm, rm, tm, bm = 24.5, 24.2, 24.0, 24.0
    elif rt == 'Vacant Post':
        pg = letter
        lm, rm, tm, bm = 22.2, 24.2, 24.0, 24.0
    else:  # Gratuity, Leave Encashment
        pg = letter
        lm, rm, tm, bm = 21.5, 24.2, 24.0, 24.0

    doc = SimpleDocTemplate(buf, pagesize=pg, leftMargin=lm, rightMargin=rm, topMargin=tm, bottomMargin=bm)
    pw = pg[0] - lm - rm

    s_uni = _st('sne_uni', f_bold, 11.4 if rt == 'Total Post' else 9.9, TA_CENTER, 14.5)
    s_sub = _st('sne_sub', f_bold if rt == 'Total Post' else f_arial_b, 9.1 if rt == 'Total Post' else 9.6, TA_CENTER, 13.0)
    s_yr = _st('sne_yr', f_bold, 8.2, TA_RIGHT, 11.0)
    s_sc_l = _st('sne_scl', f_bold, 8.2, TA_LEFT, 11.0)
    s_th = _st('sne_th', f_bold, 8.2, TA_CENTER, 10.5)
    s_th_l = _st('sne_thl', f_bold, 8.2, TA_LEFT, 10.5)
    s_th_reg = _st('sne_thr', f_reg, 8.2, TA_CENTER, 10.5)
    s_th_ar = _st('sne_tha', f_arial, 8.9, TA_CENTER, 10.5)

    body_font = f_reg if rt in ('Fixed Medical Allowance', 'LTC', 'Total Post') else f_arial
    body_bold = f_bold if rt in ('Fixed Medical Allowance', 'LTC', 'Total Post') else f_arial_b
    body_sz = 8.2 if rt in ('Fixed Medical Allowance', 'LTC', 'Total Post') else 8.8
    s_td = _st('sne_td', body_font, body_sz, TA_LEFT, 10.8)
    s_td_c = _st('sne_tdc', body_font, body_sz, TA_CENTER, 10.8)
    s_td_r = _st('sne_tdr', body_font, body_sz, TA_RIGHT, 10.8)
    s_tot_l = _st('sne_totl', f_bold, 8.2, TA_LEFT, 11.0)
    s_tot_c = _st('sne_totc', f_arial_b, 8.8, TA_CENTER, 11.0)
    s_tot_r = _st('sne_totr', body_bold, body_sz, TA_RIGHT, 11.0)
    s_sig_l = _st('sne_sigl', f_reg, 8.2, TA_LEFT, 11.0)
    s_sig_r = _st('sne_sigr', f_reg, 8.2, TA_RIGHT, 11.0)

    if dept_name and not is_cons:
        uni_html = f"{xml_escape(dept_name.upper())}, CHAUDHARY CHARAN SINGH<br/>HARYANA AGRICULTURAL UNIVERSITY, HISAR"
    else:
        uni_html = "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR"

    tp_sub = f"Details of posts budget for the year {xml_escape(str(fin_name))}"
    if not is_cons and (sc_desc or sc_code):
        sc_line = f"{sc_desc} - {sc_code}" if (sc_desc and sc_code) else (sc_desc or sc_code)
        tp_sub += f"<br/>{xml_escape(sc_line)}"

    title_map = {
        'Total Post': tp_sub,
        'Fixed Medical Allowance': "<u>DEMAND OF FUNDS UNDER FIXED MEDICAL REIMBURSEMENT &amp;<br/>FIXED MEDICAL ALLOWANCE</u>",
        'Vacant Post': "DEMAND OF FUNDS UNDER VACANT POSTS",
        'Gratuity': "<u>DEMAND OF FUNDS UNDER GRATUITY</u>",
        'LTC': "<u>DEMAND OF FUNDS UNDER LTC</u>",
        'Leave Encashment': "<u>DEMAND OF FUNDS UNDER LEAVE ENCASHMENT</u>",
    }
    sub_title = title_map.get(rt, f"<u>DEMAND OF FUNDS UNDER {xml_escape(rt.upper())}</u>")

    hdr = Table([[
        _logo_img(82, 80),
        [
            Paragraph(uni_html, s_uni),
            Spacer(1, 14 if rt != 'Total Post' else 10),
            Paragraph(sub_title, s_sub),
        ],
    ]], colWidths=[96.0, pw - 96.0])
    hdr.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    story = [hdr, Spacer(1, 10)]

    sigs = Table([[
        Paragraph("Signature of DDO", s_sig_l),
        Paragraph("Signature of Controlling Officer", s_sig_r),
    ]], colWidths=[pw * 0.5, pw * 0.5])
    sigs.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 54),
        ('LEFTPADDING', (0, 0), (0, 0), 36),
        ('RIGHTPADDING', (1, 0), (1, 0), 36),
    ]))

    if rt == 'Total Post':
        rule = Table([['']], colWidths=[pw])
        rule.setStyle(TableStyle([
            ('LINEBELOW', (0, 0), (-1, -1), 0.75, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(rule)
        story.append(Spacer(1, 10))
        p_style = _st('sne_tp', f_reg, 8.2, TA_LEFT, 12.0)
        for r in rows:
            cnt_w = _count_to_words(r.get('posts') or 1)
            pb = (r.get('pay_band') or '').strip()
            rem = (r.get('remarks') or '').strip()
            line = f"{cnt_w} {r.get('desig') or ''}"
            if pb:
                line += f" in Rs.{pb}"
            if rem:
                line += f" With {rem}"
            story.append(Paragraph(xml_escape(line), p_style))
            story.append(Spacer(1, 10))
        if not rows:
            story.append(Paragraph("No post records found for selected criteria.", p_style))
        story.append(sigs)
        doc.build(story)
        buf.seek(0)
        return buf

    # Scheme (left, on single-dept) + Year (right) strip matching exact live PDFs
    if not is_cons and (sc_desc or sc_code):
        sc_lbl = f"Scheme-{sc_desc or sc_code}"
        meta_bar = Table([[
            Paragraph(xml_escape(sc_lbl), s_sc_l),
            Paragraph(f"Year-{xml_escape(str(fin_name))}", s_yr),
        ]], colWidths=[pw * 0.65, pw * 0.35])
        meta_bar.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(meta_bar)
    else:
        story.append(Paragraph(f"Year-{xml_escape(str(fin_name))}", s_yr))
    story.append(Spacer(1, 8))

    if rt == 'Fixed Medical Allowance':
        tdata = [[
            Paragraph("Name of Official &amp; Designation", s_th_l),
            Paragraph("Amount (in Rs.)", s_th),
            Paragraph("Remarks", s_th),
        ]]
        tot = 0.0
        for r in rows:
            amt = float(r.get('amount') or 0)
            tot += amt
            rem_html = xml_escape(str(r.get('remarks') or '')).replace('performa', '<br/>performa')
            tdata.append([
                Paragraph(xml_escape(str(r.get('name') or '')), s_td),
                Paragraph(f"{amt:,.2f}", s_td_r),
                Paragraph(rem_html, s_td_c),
            ])
        tdata.append([
            Paragraph("Total", _st('fma_tot', f_arial_b, 8.8, TA_CENTER, 11.0)),
            Paragraph(f"{tot:,.2f}", _st('fma_totr', f_bold, 8.2, TA_RIGHT, 11.0)),
            Paragraph("", s_td),
        ])
        grid = Table(tdata, colWidths=[351.7, 112.6, 99.0], repeatRows=1)

    elif rt == 'Vacant Post':
        if not is_cons:
            # Exact live 7-column VacantPost.pdf (NO Remarks column!)
            tdata = [
                [
                    Paragraph("S.No.", s_th),
                    Paragraph("Complete Nomenclature<br/>of post with pay scale", s_th_l),
                    Paragraph(f"Funds demanded in SNE for {xml_escape(str(fin_name))}", s_th),
                    '', '', '', '',
                ],
                [
                    '', '',
                    Paragraph("Pay + NPA", s_th_reg),
                    Paragraph("ADA", s_th_reg),
                    Paragraph("GPF", s_th_reg),
                    Paragraph("Total", s_th_reg),
                    Paragraph("Sr. No.<br/>in Form<br/>BM 10", s_th_ar),
                ],
            ]
            tp = ta = tg = tt = 0.0
            for i, r in enumerate(rows, 1):
                pv = float(r.get('pay_npa') or 0)
                av = float(r.get('ada') or 0)
                gv = float(r.get('gpf') or 0)
                tv = float(r.get('total_amt') or 0)
                tp += _sne_floor100(pv)
                ta += _sne_floor100(av)
                tg += _sne_floor100(gv)
                tt += tv
                nm = f"{r.get('desig') or ''} ({int(r.get('vac_cnt') or 1)})"
                tdata.append([
                    Paragraph(str(i), s_td_c),
                    Paragraph(xml_escape(nm), s_td),
                    Paragraph(f"{pv:,.2f}", s_td_r),
                    Paragraph(f"{av:,.2f}", s_td_r),
                    Paragraph(f"{gv:,.2f}", s_td_r),
                    Paragraph(f"{tv:,.2f}", s_td_r),
                    Paragraph(str(r.get('bm10_sr') or ''), s_td_c),
                ])
            tdata.append([
                Paragraph('', s_td),
                Paragraph("Total", s_tot_l),
                Paragraph(f"{tp:,.2f}", s_tot_r),
                Paragraph(f"{ta:,.2f}", s_tot_r),
                Paragraph(f"{tg:,.2f}", s_tot_r),
                Paragraph(f"{tt:,.2f}", s_tot_r),
                Paragraph('', s_td),
            ])
            grid = Table(tdata, colWidths=[38.3, 150.0, 87.0, 90.7, 75.8, 78.8, 45.0], repeatRows=2)
        else:
            # Exact live 8-column VacantPostConsolidated.pdf (with Remarks column)
            tdata = [
                [
                    Paragraph("S.No.", s_th),
                    Paragraph("Complete Nomenclature<br/>of post with pay scale", s_th_l),
                    Paragraph(f"Funds demanded in SNE for &nbsp;{xml_escape(str(fin_name))}", s_th),
                    '', '', '', '', '',
                ],
                [
                    '', '',
                    Paragraph("Pay + NPA", s_th_reg),
                    Paragraph("ADA", s_th_reg),
                    Paragraph("GPF", s_th_reg),
                    Paragraph("Total", s_th_reg),
                    Paragraph("Sr. No.<br/>in Form<br/>BM 10", s_th_ar),
                    Paragraph("Remarks", s_th_ar),
                ],
            ]
            tp = ta = tg = tt = 0.0
            for i, r in enumerate(rows, 1):
                pv = float(r.get('pay_npa') or 0)
                av = float(r.get('ada') or 0)
                gv = float(r.get('gpf') or 0)
                tv = float(r.get('total_amt') or 0)
                tp += _sne_floor100(pv)
                ta += _sne_floor100(av)
                tg += _sne_floor100(gv)
                tt += tv
                nm = f"{r.get('desig') or ''} ({int(r.get('vac_cnt') or 1)})"
                tdata.append([
                    Paragraph(str(i), s_td_c),
                    Paragraph(xml_escape(nm), s_td),
                    Paragraph(f"{pv:,.2f}", s_td_r),
                    Paragraph(f"{av:,.2f}", s_td_r),
                    Paragraph(f"{gv:,.2f}", s_td_r),
                    Paragraph(f"{tv:,.2f}", s_tot_r),
                    Paragraph(str(r.get('bm10_sr') or i), s_td_c),
                    Paragraph(xml_escape(str(r.get('remarks') or '')), s_td),
                ])
            tdata.append([
                Paragraph('', s_td),
                Paragraph("Total", s_tot_l),
                Paragraph(f"{tp:,.2f}", s_tot_r),
                Paragraph(f"{ta:,.2f}", s_tot_r),
                Paragraph(f"{tg:,.2f}", s_tot_r),
                Paragraph(f"{tt:,.2f}", s_tot_r),
                Paragraph('', s_td),
                Paragraph('', s_td),
            ])
            grid = Table(tdata, colWidths=[38.3, 144.0, 73.5, 78.8, 66.0, 78.7, 42.0, 44.3], repeatRows=2)

    elif rt == 'Gratuity':
        ada_hdr = f"{ada_pct_int}%" if (not is_cons and ada_pct_int) else "%"
        tdata = [[
            Paragraph("S.No.", s_th),
            Paragraph("Name of Official &amp;<br/>Designation", s_th),
            Paragraph("Date of<br/>retirement", s_th),
            Paragraph("Pay", s_th),
            Paragraph("ADA", s_th),
            Paragraph(f"Exact Amount<br/>(in Rs.) @ ADA<br/>{ada_hdr}", s_th),
            Paragraph("Sr. No.<br/>in Form<br/>BM 10", s_th),
            Paragraph("Remarks", s_th),
        ]]
        tot = 0.0
        for i, r in enumerate(rows, 1):
            pay = float(r.get('pay_amt') or 0)
            ada = float(r.get('ada_amt') or 0)
            grat = float(r.get('amount') or 0)
            tot += grat
            nm = f"{r.get('emp_name') or ''}, {r.get('desig') or ''}".strip(', ')
            sr_bm10 = str(r.get('bm10_sr')) if r.get('bm10_sr') not in (None, '', 0) else ''
            tdata.append([
                Paragraph(str(i), s_td_c),
                Paragraph(xml_escape(nm), s_td),
                Paragraph(xml_escape(str(r.get('ret_dt') or '')), s_td_c),
                Paragraph(f"{pay:,.2f}", s_td_r),
                Paragraph(f"{ada:,.2f}", s_td_r),
                Paragraph(f"{grat:,.2f}", s_td_r),
                Paragraph(sr_bm10, s_td_c),
                Paragraph("As Mention<br/>BM-3", s_td_c),
            ])
        tdata.append([
            Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td),
            Paragraph("Total", s_tot_c),
            Paragraph(f"{tot:,.2f}", s_tot_r),
            Paragraph('', s_td), Paragraph('', s_td),
        ])
        grid = Table(tdata, colWidths=[31.5, 141.0, 66.0, 58.5, 57.7, 94.6, 54.7, 62.3], repeatRows=1)

    elif rt == 'Leave Encashment':
        tdata = [[
            Paragraph("S.No.", s_th),
            Paragraph("Name of Official &amp;<br/>Designation", s_th),
            Paragraph("Date of<br/>retirement", s_th),
            Paragraph("Pay", s_th),
            Paragraph("ADA", s_th),
            Paragraph("Amount in Rs.", s_th),
            Paragraph("Sr. No. in<br/>Form BM 10", s_th),
        ]]
        tot = 0.0
        for i, r in enumerate(rows, 1):
            pay = float(r.get('pay_amt') or 0)
            ada = float(r.get('ada_amt') or 0)
            enc = float(r.get('amount') or 0)
            tot += enc
            nm = f"{r.get('emp_name') or ''}, {r.get('desig') or ''}".strip(', ')
            sr_bm10 = str(r.get('bm10_sr')) if r.get('bm10_sr') not in (None, '', 0) else ''
            tdata.append([
                Paragraph(str(i), s_td_c),
                Paragraph(xml_escape(nm), s_td),
                Paragraph(xml_escape(str(r.get('ret_dt') or '')), s_td_c),
                Paragraph(f"{pay:,.2f}", s_td_r),
                Paragraph(f"{ada:,.2f}", s_td_r),
                Paragraph(f"{enc:,.2f}", s_td_r),
                Paragraph(sr_bm10, s_td_c),
            ])
        tdata.append([
            Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td),
            Paragraph("Total", s_tot_c),
            Paragraph(f"{tot:,.2f}", s_tot_r),
            Paragraph('', s_td),
        ])
        grid = Table(tdata, colWidths=[39.0, 175.0, 73.3, 50.2, 53.2, 100.6, 75.0], repeatRows=1)

    else:  # LTC
        tdata = [[
            Paragraph("Sr.<br/>No", s_th),
            Paragraph("Designation", s_th),
            Paragraph("Name", s_th),
            Paragraph("Pay", s_th),
            Paragraph("ADA", s_th),
            Paragraph("Total", s_th),
            Paragraph("Remarks", s_th),
        ]]
        tp = ta = tt = 0.0
        for i, r in enumerate(rows, 1):
            pay = float(r.get('pay_amt') or 0)
            ada = float(r.get('ada_amt') or 0)
            tot_v = float(r.get('total_amt') or 0)
            tp += pay; ta += ada; tt += tot_v
            tdata.append([
                Paragraph(str(i), s_td_c),
                Paragraph(xml_escape(str(r.get('desig') or '')), s_td),
                Paragraph(xml_escape(str(r.get('emp_name') or '')), s_td),
                Paragraph(f"{pay:,.2f}", s_td_r),
                Paragraph(f"{ada:,.2f}", s_td_r),
                Paragraph(f"{tot_v:,.2f}", s_td_r),
                Paragraph(xml_escape(str(r.get('remarks') or '')), s_td_c),
            ])
        tdata.append([
            Paragraph('', s_td), Paragraph('', s_td),
            Paragraph("Total", s_tot_l),
            Paragraph(f"{tp:,.2f}", _st('ltc_tp', f_bold, 8.2, TA_RIGHT, 11.0)),
            Paragraph(f"{ta:,.2f}", _st('ltc_ta', f_bold, 8.2, TA_RIGHT, 11.0)),
            Paragraph(f"{tt:,.2f}", _st('ltc_tt', f_arial_b, 8.8, TA_RIGHT, 11.0)),
            Paragraph('', s_td),
        ])
        grid = Table(tdata, colWidths=[21.0, 141.6, 96.0, 78.7, 78.7, 83.3, 64.0], repeatRows=1)

    tstyle = [
        ('GRID', (0, 0), (-1, -1), 0.55, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ]
    if rt == 'Vacant Post':
        last_col = 7 if is_cons else 6
        tstyle.extend([
            ('SPAN', (0, 0), (0, 1)),
            ('SPAN', (1, 0), (1, 1)),
            ('SPAN', (2, 0), (last_col, 0)),
        ])
    grid.setStyle(TableStyle(tstyle))

    story.append(grid)
    story.append(sigs)
    doc.build(story)
    buf.seek(0)
    return buf


# ==============================================================================
# 11. SCHEME WISE BUDGET REPORT (EXPENSE) — Exact Crystal Report Portrait Letter
#     Matches live BMS_SchemeWiseBudget_Expense_Report.aspx (ExportedReport 16-20)
# ==============================================================================
def _round_half_up_str(val, decimals=2):
    """Exact Crystal Reports half-up decimal formatting with NO thousand commas."""
    from decimal import Decimal, ROUND_HALF_UP
    if val is None:
        return ''
    d = val if isinstance(val, Decimal) else Decimal(str(val))
    q = Decimal('1.' + ('0' * decimals)) if decimals > 0 else Decimal('1')
    return str(d.quantize(q, rounding=ROUND_HALF_UP))


def fetch_scheme_wise_expense(fin_id, fund_cat_id='', fund_id='', suppress_zero=False):
    """
    Exact replica of live BMS_SchemeWiseBudget_Expense_Report.aspx SQL logic:
      - Schemes: all distinct schemes (Acct_HeadCode) present in BMS_Budget_Mst + BMS_Budget_Scheme_Dtl
        for the selected fundType and budgetcatid = 2, ordered by H.pk_anc ASC.
      - Col 1 (Actual FY-1): prev_fin_id, fk_budgetType = 7 (Actual), IsSubmit = 1 -> SUM(DT.Amount) / 100000.
      - Col 2 (Budget Provision FY): fin_id, fk_budgetType = 1 (Estimated), IsSanction = 1 ->
        ISNULL(SUM(DT.ReAppropriateAmount), SUM(DT.SanctionAmount) / 100000); NULL (blank) if sanctioned
        row exists with NULL SanctionAmount & NULL ReAppropriateAmount; 0.00 if no sanctioned row exists.
      - Col 3 (Revised Estimates FY): fin_id, fk_budgetType = 3 (Revised), IsSanction = 1 -> same formula.
      - Col 4 (Budget Estimates FY+1): next_fin_id, fk_budgetType = 1 (Estimated), IsSanction = 1 -> same formula.
    """
    from decimal import Decimal

    fy_row = DB.fetch_one(
        "SELECT pk_finid, YEAR(date1) AS y1, YEAR(date2) AS y2 FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    )
    if fy_row and fy_row.get('y1'):
        y1 = int(fy_row['y1'])
        y2 = int(fy_row['y2'])
    else:
        y1 = datetime.now().year
        y2 = y1 + 1
    curr_fy = f"{y1}-{y2}"
    prev_fy = f"{y1 - 1}-{y1}"
    next_fy = f"{y2}-{y2 + 1}"

    prev_fin_id = DB.fetch_scalar("SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE YEAR(date1) = ?", [y1 - 1]) or ''
    next_fin_id = DB.fetch_scalar("SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE YEAR(date1) = ?", [y1 + 1]) or ''

    eff_fund_id = (fund_id or '').strip()
    if not eff_fund_id and fund_cat_id:
        eff_fund_id = DB.fetch_scalar(
            "SELECT TOP 1 pk_fundid FROM fundtype_master WHERE fk_fundcatid = ?",
            [safe_int(fund_cat_id, 0)],
        ) or ''

    fund_name = DB.fetch_scalar(
        "SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?",
        [eff_fund_id],
    ) if eff_fund_id else ''

    if not eff_fund_id:
        meta = {
            'curr_fy': curr_fy, 'prev_fy': prev_fy, 'next_fy': next_fy,
            'fund_id': '', 'fund_name': '',
        }
        return meta, [], {'actual': Decimal('0'), 'bp': Decimal('0'), 're': Decimal('0'), 'be': Decimal('0')}

    schemes = DB.fetch_all("""
        SELECT DISTINCT H.pk_anc,
               LTRIM(RTRIM(ISNULL(H.Headcode, ''))) + '/' + LTRIM(RTRIM(ISNULL(H.HeadDescription, ''))) AS scheme_name
        FROM Acct_HeadCode H
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_anc = H.pk_anc
        INNER JOIN BMS_Budget_Mst M ON SD.fk_budgetid = M.pk_budgetID
        WHERE M.fk_fundType = ? AND ISNULL(M.fk_budgetcatid, 2) = 2
        ORDER BY H.pk_anc ASC
    """, [eff_fund_id])

    # Col 1: Actual (FY-1), fk_budgetType = 7, IsSubmit = 1
    act_map = {}
    if prev_fin_id:
        for r in DB.fetch_all("""
            SELECT SD.fk_anc, SUM(DT.Amount) AS amt_sum
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            WHERE M.fk_finid = ? AND M.fk_fundType = ? AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND M.fk_budgetType = 7 AND ISNULL(M.IsSubmit, 0) = 1
            GROUP BY SD.fk_anc
        """, [prev_fin_id, eff_fund_id]):
            if r['amt_sum'] is not None:
                act_map[r['fk_anc']] = Decimal(str(r['amt_sum'])) / Decimal('100000')
            else:
                act_map[r['fk_anc']] = None

    def _fetch_sanc_map(target_fin, btype):
        out = {}
        if not target_fin:
            return out
        for r in DB.fetch_all("""
            SELECT SD.fk_anc,
                   SUM(DT.ReAppropriateAmount) AS reapp_sum,
                   SUM(DT.SanctionAmount) AS sanc_sum
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            WHERE M.fk_finid = ? AND M.fk_fundType = ? AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND M.fk_budgetType = ? AND ISNULL(M.IsSanction, 0) = 1
            GROUP BY SD.fk_anc
        """, [target_fin, eff_fund_id, btype]):
            if r['reapp_sum'] is not None:
                out[r['fk_anc']] = Decimal(str(r['reapp_sum']))
            elif r['sanc_sum'] is not None:
                out[r['fk_anc']] = Decimal(str(r['sanc_sum'])) / Decimal('100000')
            else:
                out[r['fk_anc']] = None  # Matches live blank cell when IsSanction=1 & NULL amounts
        return out

    bp_map = _fetch_sanc_map(fin_id, 1)
    re_map = _fetch_sanc_map(fin_id, 3)
    be_map = _fetch_sanc_map(next_fin_id, 1)

    rows = []
    tot_act = Decimal('0')
    tot_bp = Decimal('0')
    tot_re = Decimal('0')
    tot_be = Decimal('0')
    sno = 1
    for sc in schemes:
        anc = sc['pk_anc']
        a = act_map[anc] if anc in act_map else Decimal('0')
        b = bp_map[anc] if anc in bp_map else Decimal('0')
        rv = re_map[anc] if anc in re_map else Decimal('0')
        be = be_map[anc] if anc in be_map else Decimal('0')
        if suppress_zero and (a or Decimal('0')) == 0 and (b or Decimal('0')) == 0 and (rv or Decimal('0')) == 0 and (be or Decimal('0')) == 0:
            continue
        tot_act += (a or Decimal('0'))
        tot_bp += (b or Decimal('0'))
        tot_re += (rv or Decimal('0'))
        tot_be += (be or Decimal('0'))
        rows.append({
            'sno': sno,
            'pk_anc': anc,
            'scheme': sc['scheme_name'],
            'actual': a,
            'bp': b,
            're': rv,
            'be': be,
        })
        sno += 1

    meta = {
        'curr_fy': curr_fy,
        'prev_fy': prev_fy,
        'next_fy': next_fy,
        'fund_id': eff_fund_id,
        'fund_name': fund_name or '',
    }
    totals = {'actual': tot_act, 'bp': tot_bp, 're': tot_re, 'be': tot_be}
    return meta, rows, totals


def build_scheme_wise_expense_pdf(meta, rows, totals):
    """
    Bit-for-bit Crystal Reports PDF replica of ExportedReport (16)-(20).pdf:
      - US Letter Portrait (612 x 792 pt)
      - Unified outer frame box: x = 21.0 .. 581.25 (560.25 pt wide)
      - Column dividers: 66.75, 233.0, 308.0, 391.25, 479.25
      - Page 1: Logo + University Banner + Underlined Summary Title + Date/Time + Rs. In Lacs inside top of box
      - Page 2+: Repeating 6-column table header at top of box
      - Exact row heights (23.5 pt single-line -> 25 rows on Page 1, 28 rows on Page 2+), wrapped schemes auto-expand
      - Total row: 'Total' in Verdana-Bold 7.45pt, amounts in Arial-Bold 8.75pt (2 / 4 / 2 / 4 decimals)
      - Footer: 'Page X of Y' in Verdana-Italic 7.45pt right-aligned at bottom right
    """
    re_eng._ensure_fonts()
    f_reg = re_eng.FONT_VERDANA
    f_bold = re_eng.FONT_VERDANA_B
    f_ital = re_eng.FONT_VERDANA_I
    f_ab = re_eng.FONT_ARIAL_B

    buf = io.BytesIO()
    pw, ph = letter  # 612.0 x 792.0 pt
    c = rl_canvas.Canvas(buf, pagesize=(pw, ph))

    x_left = 21.0
    x_right = 581.25
    col_xs = [21.0, 66.75, 233.0, 308.0, 391.25, 479.25, 581.25]
    scheme_col_w = (233.0 - 66.75) - 10.0  # 156.25 pt usable text width inside Scheme column

    scheme_style = ParagraphStyle(
        'sw_scheme', fontName=f_reg, fontSize=8.25, leading=11.5,
        alignment=TA_LEFT, textColor=colors.black, wordWrap='CJK',
    )

    now = datetime.now()
    dt_str = now.strftime('%d/%m/%Y')
    hr12 = now.strftime('%I').lstrip('0') or '12'
    tm_str = f"{hr12}:{now.strftime('%M')} {now.strftime('%p').lower()}"

    logo_path = re_eng._logo_path()
    curr_fy = meta.get('curr_fy') or ''
    prev_fy = meta.get('prev_fy') or ''
    next_fy = meta.get('next_fy') or ''
    fund_name = meta.get('fund_name') or ''

    # Pre-measure all rows so we know exact pagination & total page count before drawing
    row_items = []
    for r in rows:
        p = Paragraph(xml_escape(str(r.get('scheme') or '')), scheme_style)
        _, h_txt = p.wrap(scheme_col_w, 200)
        row_h = 23.5 if h_txt <= 14.0 else max(32.5, h_txt + 10.0)
        row_items.append((r, p, h_txt, row_h))

    hdr_h = 41.0
    tot_h = 21.0
    y_max_body = 744.0  # bottom of outer box on full pages (matches live y1 = 744.0)

    # Paginate rows cleanly
    pages = []
    idx = 0
    page_no = 1
    while True:
        y_box_top = 19.5 if page_no == 1 else 18.0
        y_tbl_top = 103.55 if page_no == 1 else 18.0
        y_cur = y_tbl_top + hdr_h
        page_rows = []
        while idx < len(row_items):
            r_h = row_items[idx][3]
            if y_cur + r_h <= y_max_body - 0.5:
                page_rows.append(row_items[idx])
                y_cur += r_h
                idx += 1
            else:
                if not page_rows:
                    page_rows.append(row_items[idx])
                    y_cur += r_h
                    idx += 1
                break
        is_last_data = (idx >= len(row_items))
        has_total = False
        if is_last_data:
            if y_cur + tot_h <= y_max_body + 2.0:
                has_total = True
                y_cur += tot_h
        pages.append((page_no, y_box_top, y_tbl_top, page_rows, has_total, y_cur))
        if is_last_data and has_total:
            break
        if is_last_data and not has_total:
            # Overflow total row cleanly onto one final page
            page_no += 1
            pages.append((page_no, 18.0, 18.0, [], True, 18.0 + hdr_h + tot_h))
            break
        page_no += 1

    total_pages = len(pages)

    def _y(top_y):
        return ph - top_y

    for pno, y_box_top, y_tbl_top, page_rows, has_total, y_end in pages:
        # On non-last pages, outer box extends cleanly to 744.0 (matching Crystal); on last page, wraps tightly to Total row
        y_box_bot = y_end if (pno == total_pages and has_total) else max(y_end, y_max_body)

        c.setStrokeColor(colors.black)
        c.setFillColor(colors.black)

        # Page 1 University Header inside outer frame
        if pno == 1:
            if logo_path and os.path.isfile(logo_path):
                try:
                    c.drawImage(logo_path, 25.5, _y(91.5), width=74.25, height=67.5, preserveAspectRatio=True, mask='auto')
                except Exception:
                    pass
            c.setFont(f_bold, 9.95)
            c.drawCentredString(341.5, _y(34.5), "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR")

            sub_txt = f"SUMMARY OF BUDGET ALLOCATION FOR {curr_fy} IN RESPECT OF {fund_name}"
            sub_size = 8.25
            c.setFont(f_bold, sub_size)
            sub_w = c.stringWidth(sub_txt, f_bold, sub_size)
            max_sub_w = (x_right - 10.0) - 108.2
            if sub_w > max_sub_w:
                sub_size = round(sub_size * (max_sub_w / sub_w), 2)
                c.setFont(f_bold, sub_size)
                sub_w = c.stringWidth(sub_txt, f_bold, sub_size)
            c.drawString(108.2, _y(50.0), sub_txt)
            c.setLineWidth(0.75)
            c.line(108.2, _y(51.8), 108.2 + sub_w, _y(51.8))

            c.setFont(f_bold, 7.45)
            c.drawString(443.5, _y(70.5), f"Date : {dt_str}")
            c.drawString(443.5, _y(84.0), f"Time : {tm_str}")

            c.setFont(f_bold, 6.6)
            c.drawRightString(570.3, _y(99.8), "Rs. In Lacs")

            c.setLineWidth(0.6)
            c.line(x_left, _y(y_tbl_top), x_right, _y(y_tbl_top))

        # Outer box rectangle
        c.setLineWidth(0.6)
        c.rect(x_left, _y(y_box_bot), x_right - x_left, y_box_bot - y_box_top, stroke=1, fill=0)

        # Vertical column lines from table top to box bottom
        for vx in col_xs[1:-1]:
            c.line(vx, _y(y_tbl_top), vx, _y(y_box_bot))

        # Table Column Header text
        c.setFont(f_bold, 7.45)
        y_h1 = y_tbl_top + 13.0
        y_h2 = y_tbl_top + 23.9
        y_h3 = y_tbl_top + 34.8
        c.drawCentredString((col_xs[0] + col_xs[1]) / 2.0, _y(y_h1), "Sr. No.")
        c.drawCentredString((col_xs[1] + col_xs[2]) / 2.0, _y(y_h1), "Scheme")

        c.drawCentredString((col_xs[2] + col_xs[3]) / 2.0, _y(y_h1), "Actual")
        c.drawCentredString((col_xs[2] + col_xs[3]) / 2.0, _y(y_h2), prev_fy)

        c.drawCentredString((col_xs[3] + col_xs[4]) / 2.0, _y(y_h1), "Budget")
        c.drawCentredString((col_xs[3] + col_xs[4]) / 2.0, _y(y_h2), "Provision")
        c.drawCentredString((col_xs[3] + col_xs[4]) / 2.0, _y(y_h3), curr_fy)

        c.drawCentredString((col_xs[4] + col_xs[5]) / 2.0, _y(y_h1), "Revised")
        c.drawCentredString((col_xs[4] + col_xs[5]) / 2.0, _y(y_h2), "Estimates")
        c.drawCentredString((col_xs[4] + col_xs[5]) / 2.0, _y(y_h3), curr_fy)

        c.drawCentredString((col_xs[5] + col_xs[6]) / 2.0, _y(y_h1), "Budget Estimates")
        c.drawCentredString((col_xs[5] + col_xs[6]) / 2.0, _y(y_h2), next_fy)

        y_row_top = y_tbl_top + hdr_h
        c.setLineWidth(0.6)
        c.line(x_left, _y(y_row_top), x_right, _y(y_row_top))

        # Data rows
        c.setLineWidth(0.5)
        for r, p_scheme, h_txt, r_h in page_rows:
            y_row_bot = y_row_top + r_h
            # Draw Scheme Paragraph vertically centered (or slight top-offset for single line matching Crystal)
            if h_txt <= 14.0:
                p_draw_y = _y(y_row_top + 6.0 + h_txt)
                num_base_y = _y(y_row_top + 14.3)
            else:
                p_draw_y = _y(y_row_top + 4.5 + h_txt)
                num_base_y = _y(y_row_top + 13.0)

            p_scheme.drawOn(c, col_xs[1] + 5.8, p_draw_y)

            c.setFont(f_reg, 7.45)
            c.drawCentredString((col_xs[0] + col_xs[1]) / 2.0, num_base_y, str(r['sno']))
            c.drawRightString(col_xs[3] - 2.0, num_base_y, _round_half_up_str(r['actual'], 2))
            c.drawRightString(col_xs[4] - 2.0, num_base_y, _round_half_up_str(r['bp'], 2))
            c.drawRightString(col_xs[5] - 2.0, num_base_y, _round_half_up_str(r['re'], 2))
            c.drawRightString(col_xs[6] - 4.5, num_base_y, _round_half_up_str(r['be'], 2))

            c.line(x_left, _y(y_row_bot), x_right, _y(y_row_bot))
            y_row_top = y_row_bot

        # Total row on last page
        if has_total:
            y_tot_base = _y(y_row_top + 13.8)
            c.setFont(f_bold, 7.45)
            c.drawRightString(col_xs[2] - 18.5, y_tot_base, "Total")
            c.setFont(f_ab, 8.75)
            c.drawRightString(col_xs[3] - 2.0, y_tot_base, _round_half_up_str(totals['actual'], 2))
            c.drawRightString(col_xs[4] - 2.0, y_tot_base, _round_half_up_str(totals['bp'], 4))
            c.drawRightString(col_xs[5] - 2.0, y_tot_base, _round_half_up_str(totals['re'], 2))
            c.drawRightString(col_xs[6] - 4.5, y_tot_base, _round_half_up_str(totals['be'], 4))

        # Page X of Y footer (Verdana-Italic 7.45pt)
        c.setFont(f_ital, 7.45)
        c.drawRightString(560.0, _y(756.5), f"Page {pno} of {total_pages}")
        c.showPage()

    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 12. BUDGET CONTROL REGISTER — Exact Live BMS_BudgetControl_Register_Report.aspx
#     Matches live ExportedReport (21)=SU, (22)=SE, (23)=PO bit-for-bit
#     (US Letter Portrait 612x792 pt, exact 10 columns, exact cheques & scroll_no)
# ==============================================================================
def fetch_budget_control_register(fin_id, ddo_id, fund_id, sector_id, anc_id, soe_id, criteria='SU', as_on_date=''):
    from app.security import safe_date_iso
    sec = safe_int(sector_id, 0)
    anc = safe_int(anc_id, 0)
    soe = safe_int(soe_id, 0)
    crit = (criteria or 'SU').strip().upper()
    if crit == 'SUB':
        crit = 'SU'
    elif crit == 'ACC':
        crit = 'SE'
    elif crit == 'POST':
        crit = 'PO'
    as_on_iso = safe_date_iso(as_on_date) or datetime.now().strftime('%Y-%m-%d')
    as_on_dmy = datetime.strptime(as_on_iso, '%Y-%m-%d').strftime('%d/%m/%Y')

    fy_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [fin_id],
    ) or fin_id
    ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or ddo_id
    sec_name = DB.fetch_scalar("SELECT Description FROM BMS_Sector_Mst WHERE Pk_SectorId = ?", [sec]) or '-'
    fund_name = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) or fund_id
    sc_row = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [anc]) or {}
    scheme_name = f"{(sc_row.get('Headcode') or '').strip()} - [{(sc_row.get('HeadDescription') or '').strip()}]" if sc_row else ''
    soe_row = DB.fetch_one(
        "SELECT LTRIM(RTRIM(ISNULL(Description, ''))) AS name, LTRIM(RTRIM(ISNULL(BudgetHeadCode, Description))) AS code "
        "FROM BMS_BudgetHead_Mst WHERE Pk_BudgetHeadId = ?",
        [soe],
    ) or {}
    soe_name = soe_row.get('name') or ''
    soe_code = soe_row.get('code') or soe_name

    # Exact Original Budget (fk_budgetType=1), Revised Budget (fk_budgetType=3), and Net Re-Appropriation
    orig_budget = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(DT.SanctionAmount, 0)), 0)
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
        WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
          AND ISNULL(M.fk_SectorID, 1) = ? AND SD.fk_anc = ? AND DT.fk_budgetheadid = ?
          AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = 1 AND ISNULL(M.IsSanction, 0) = 1
    """, [fin_id, ddo_id, fund_id, sec or 1, anc, soe]) or 0.0)

    rev_budget = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(DT.SanctionAmount, 0)), 0)
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
        WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
          AND ISNULL(M.fk_SectorID, 1) = ? AND SD.fk_anc = ? AND DT.fk_budgetheadid = ?
          AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = 3 AND ISNULL(M.IsSanction, 0) = 1
    """, [fin_id, ddo_id, fund_id, sec or 1, anc, soe]) or 0.0)

    reapp_in = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(T.Amount, 0)), 0)
        FROM BMS_BudgetReAppropriation_Mst M
        INNER JOIN BMS_BudgetReAppropriation_Trn T ON T.Fk_ReAppID = M.Pk_ReAppID
        WHERE M.fk_finid = ? AND M.fk_toddoid = ?
          AND ISNULL(M.fk_Tofundid, M.fk_fundid) = ?
          AND ISNULL(M.fk_Tosectorid, M.fk_sectorid) = ?
          AND ISNULL(M.To_Fk_anc, M.fk_anc) = ?
          AND T.fk_tobudgetheadid = ?
          AND CAST(M.CreationDate AS DATE) <= ?
    """, [fin_id, ddo_id, fund_id, sec or 1, anc, soe, as_on_iso]) or 0.0)

    reapp_out = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(T.Amount, 0)), 0)
        FROM BMS_BudgetReAppropriation_Mst M
        INNER JOIN BMS_BudgetReAppropriation_Trn T ON T.Fk_ReAppID = M.Pk_ReAppID
        WHERE M.fk_finid = ? AND M.fk_fromddoid = ? AND M.fk_fundid = ?
          AND M.fk_sectorid = ? AND M.fk_anc = ? AND T.fk_frombudgetheadid = ?
          AND CAST(M.CreationDate AS DATE) <= ?
    """, [fin_id, ddo_id, fund_id, sec or 1, anc, soe, as_on_iso]) or 0.0)
    reapp_net = round(reapp_in - reapp_out, 2)

    try:
        allotted = float(DB.fetch_scalar(
            "SELECT ISNULL(dbo.GetBudgetOfBudgetHead(?, ?, ?, ?, ?, '2', ?, ?), 0)",
            [fin_id, ddo_id, fund_id, str(sec or 1), str(anc), str(soe), as_on_iso],
        ) or 0.0)
    except Exception:
        allotted = round((rev_budget if rev_budget > 0 else orig_budget) + reapp_net, 2)

    crit_labels = {'SU': 'On Bill Submission', 'SE': 'Send To Account', 'PO': 'Posted Bill'}
    where = """
        WHERE B.Fk_FinId = ? AND B.Fk_ddoId = ? AND ISNULL(B.Fk_SectorId, 1) = ?
          AND B.Fk_FundId = ? AND B.Fk_Anc = ? AND T.Fk_BudgetHeadId = ?
          AND ISNULL(B.IsReject, 0) <> 1 AND ISNULL(B.IsBillTransfer, 0) = 0
          AND CAST(B.BillDate AS DATE) <= ?
    """
    params = [fin_id, ddo_id, sec or 1, fund_id, anc, soe, as_on_iso]

    if crit == 'SE':
        where += " AND ISNULL(B.IsSenttoAcc, 0) = 1"
    elif crit == 'PO':
        where += """ AND EXISTS (
            SELECT 1 FROM Acct_Voucher_BillDetail VB
            INNER JOIN Acct_Voucher_Master VM ON VM.pk_voucherid = VB.fk_voucherid
            WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(VM.IsCancel, 0) = 0
        )"""
    else:
        where += " AND ISNULL(B.IsBillSubmit, 0) = 1"

    order_by = """
        ORDER BY CASE WHEN LTRIM(RTRIM(ISNULL(B.scroll_no, ''))) = '' THEN 0 ELSE 1 END ASC,
                 LTRIM(RTRIM(ISNULL(B.scroll_no, ''))) ASC,
                 B.BillDate ASC,
                 TRY_CAST(SUBSTRING(B.Pk_BillId, CHARINDEX('-', B.Pk_BillId) + 1, 20) AS INT) ASC,
                 B.Pk_BillId ASC
    """

    raw = DB.fetch_all(f"""
        SELECT B.Pk_BillId,
               ISNULL(NULLIF(LTRIM(RTRIM(B.ManualBillNo)), ''), ISNULL(B.AutogenerateBillNo, B.Pk_BillId)) AS bill_no,
               CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
               ISNULL(dbo.Acct_GetActual_BillAmount(B.Pk_BillId, T.Fk_BudgetHeadId), ISNULL(T.Amount, 0)) AS bill_amt,
               LTRIM(RTRIM(ISNULL(B.scroll_no, ''))) AS treasury_no,
               ISNULL(dbo.ComaSaparatedChequeNo(B.Pk_BillId, 'chqno'), '') AS cheque_no,
               ISNULL(dbo.ComaSaparatedChequeNo(B.Pk_BillId, 'chqdate'), '') AS cheque_date
        FROM Acct_Bill_Master B
        INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
        {where}
        {order_by}
    """, params)

    rows = []
    prog = 0.0
    for idx, r in enumerate(raw, 1):
        amt = float(r.get('bill_amt') or 0.0)
        prog = round(prog + amt, 2)
        bal = round(allotted - prog, 2)
        rows.append({
            'sno': idx,
            'bill_no': (r.get('bill_no') or '').strip(),
            'bill_date': r.get('bill_date') or '',
            'amount': amt,
            'progressive': prog,
            'balance': bal,
            'treasury_no': (r.get('treasury_no') or '').strip(),
            'treasury_date': '',
            'cheque_no': (r.get('cheque_no') or '').strip(),
            'cheque_date': (r.get('cheque_date') or '').strip(),
        })

    meta = {
        'fin_year': fy_name,
        'ddo_name': ddo_name,
        'sector_name': sec_name,
        'fund_name': fund_name,
        'scheme_name': scheme_name,
        'soe_name': soe_name,
        'soe_code': soe_code,
        'orig_budget': round(orig_budget, 2),
        'rev_budget': round(rev_budget, 2),
        'reapp_budget': reapp_net,
        'criteria_code': crit,
        'criteria_label': crit_labels.get(crit, 'On Bill Submission'),
        'as_on_date': as_on_dmy,
        'allotted': round(allotted, 2),
        'total_exp': round(prog, 2),
        'closing_bal': round(allotted - prog, 2),
    }
    return meta, rows


def _bcr_wrap_text(text, font_name, font_size, max_w):
    """Exact Crystal Reports character/token wrapping for narrow BCR cells (BILL No., Cheque No./Date)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    s = str(text or '').strip()
    if not s:
        return []
    # For comma-separated cheque lists, place each cheque/date on its own line matching live Crystal PDFs
    if ', ' in s:
        parts = s.split(', ')
        return [pt + (',' if idx < len(parts) - 1 else '') for idx, pt in enumerate(parts)]

    if stringWidth(s, font_name, font_size) <= max_w:
        return [s]

    # Break naturally at hyphens/brackets/slashes or character boundary when longer than max_w
    lines = []
    cur = ''
    for ch in s:
        cand = cur + ch
        if stringWidth(cand, font_name, font_size) <= max_w:
            cur = cand
        else:
            # Prefer breaking right after '-', '/', ']' if near end of current buffer
            brk = max(cur.rfind('-'), cur.rfind('/'), cur.rfind(']'))
            if brk >= 3 and brk < len(cur) - 1:
                lines.append(cur[:brk + 1])
                cur = cur[brk + 1:] + ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def build_budget_control_register_pdf(meta, rows):
    """Exact live Crystal Reports US Letter Portrait (612x792 pt) Budget Control Register (ExportedReport 21-23)."""
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.pdfbase.pdfmetrics import stringWidth

    f_reg, f_bold, f_ab = _fonts()
    _, dt_str, _, tm_str = _now_strs()
    buf = io.BytesIO()
    W, H = letter  # 612.0 x 792.0 pt
    c = rl_canvas.Canvas(buf, pagesize=(W, H))

    def _y(top_pt):
        return H - top_pt

    # Exact live column edges matching ExportedReport (21)-(23).pdf
    col_xs = [18.0, 48.8, 104.2, 162.0, 234.0, 301.5, 362.2, 408.5, 462.8, 524.2, 588.0]
    x_left, x_right = col_xs[0], col_xs[-1]
    grid_gray = colors.Color(0.75, 0.75, 0.75)

    logo_path = re_eng._logo_path()
    has_logo = bool(logo_path and os.path.isfile(logo_path))

    # Pre-measure every row's wrapped lines and exact height
    prepared = []
    for r in rows:
        bno_lines = _bcr_wrap_text(r['bill_no'], f_reg, 6.6, (col_xs[2] - col_xs[1]) - 5.0)
        chq_lines = _bcr_wrap_text(r['cheque_no'], f_reg, 6.6, (col_xs[9] - col_xs[8]) - 6.0)
        cdt_lines = _bcr_wrap_text(r['cheque_date'], f_reg, 6.6, (col_xs[10] - col_xs[9]) - 6.0)
        max_ln = max(1, len(bno_lines), len(chq_lines), len(cdt_lines))
        row_h = max(36.0, max_ln * 9.6 + 8.5)
        prepared.append((r, bno_lines, chq_lines, cdt_lines, row_h))

    # Paginate cleanly: Page 1 header ends at y=271.5; Page 2+ header starts at y=20.0, ends at y=66.5
    HDR_H = 46.5
    TAIL_PAD = 14.0
    MAX_Y = 766.0

    pages = []
    idx = 0
    page_no = 1
    while idx < len(prepared) or (not prepared and page_no == 1):
        y_tbl_top = 225.0 if page_no == 1 else 20.0
        y_cur = y_tbl_top + HDR_H
        pg_rows = []
        while idx < len(prepared):
            rh = prepared[idx][4]
            if pg_rows and (y_cur + rh + TAIL_PAD) > MAX_Y:
                break
            pg_rows.append(prepared[idx])
            y_cur += rh
            idx += 1
        pages.append((page_no, y_tbl_top, y_cur + TAIL_PAD, pg_rows))
        page_no += 1
        if not prepared:
            break

    def _draw_underlined_center(cx, y_base, text, font_name, font_size, lw=0.75):
        c.setFont(font_name, font_size)
        tw = stringWidth(text, font_name, font_size)
        c.drawCentredString(cx, _y(y_base), text)
        c.setLineWidth(lw)
        c.setStrokeColor(colors.black)
        c.line(cx - tw / 2.0, _y(y_base + 2.0), cx + tw / 2.0, _y(y_base + 2.0))

    for pno, y_tbl_top, y_tbl_bot, pg_rows in pages:
        if pno == 1:
            if has_logo:
                try:
                    c.drawImage(logo_path, 24.0, _y(84.0), width=66.0, height=60.0, preserveAspectRatio=True, mask='auto')
                except Exception:
                    pass

            _draw_underlined_center(336.0, 38.5, "CHAUDHARY CHARAN SINGH HARYANA", f_bold, 13.0, 1.0)
            _draw_underlined_center(336.0, 57.8, "AGRICULTURAL UNIVERSITY, HISAR", f_bold, 13.0, 1.0)
            _draw_underlined_center(315.0, 80.5, "BUDGET CONTROL REGISTER", f_bold, 8.2, 0.7)
            _draw_underlined_center(315.0, 98.5, f"YEAR {meta['fin_year']}", f_bold, 8.2, 0.7)
            _draw_underlined_center(315.0, 110.2, f"As On : {meta['as_on_date']}", f_bold, 7.4, 0.65)

            c.setFont(f_bold, 7.4)
            c.drawString(456.0, _y(104.2), f"Date : {dt_str}")
            c.drawString(456.0, _y(116.2), f"Time :{tm_str}")

            # Metadata block matching exact live labels & positions
            c.setFont(f_reg, 7.4)
            c.drawString(24.0, _y(140.0), "DRWAING & DISBURSING OFFICER")
            c.drawString(204.0, _y(140.0), str(meta['ddo_name'] or '')[:32])
            c.drawString(354.0, _y(140.0), "ORIGINAL BUDGET")
            c.drawString(474.0, _y(140.0), f"Rs. {meta['orig_budget']:.2f}")

            c.drawString(24.0, _y(158.0), "REVISED BUDGET")
            c.drawString(204.0, _y(158.0), f"Rs. {meta['rev_budget']:.2f}")
            c.drawString(354.0, _y(158.0), "RE - APPROPRIATION")
            c.drawString(474.0, _y(158.0), f"Rs. {meta['reapp_budget']:.2f}")

            c.drawString(24.0, _y(176.0), "OBJECT HEAD OF EXPENDITURE")
            c.drawString(204.0, _y(176.0), str(meta['soe_name'] or '')[:42])

            c.drawString(24.0, _y(206.0), "OBJECT CODE OF EXPENDITURE")
            c.drawString(204.0, _y(206.0), str(meta['soe_code'] or '')[:42])

            c.setFont(f_ab, 8.8)
            for cy in (140.0, 158.0, 176.0, 206.0):
                c.drawString(192.0, _y(cy), ":")
            for cy in (140.0, 158.0):
                c.drawString(462.0, _y(cy), ":")

        # Draw Table Outer Box + Column Lines (light gray grid, crisp dark divider at col_xs[7]=408.5)
        y_hdr_bot = y_tbl_top + HDR_H
        c.setStrokeColor(grid_gray)
        c.setLineWidth(0.55)
        c.rect(x_left, _y(y_tbl_bot), x_right - x_left, y_tbl_bot - y_tbl_top, stroke=1, fill=0)

        # Sub-header horizontal lines under BILL FOR PAYMENT and TREASURY
        y_sub_bill = y_tbl_top + 21.0
        y_sub_tr = y_tbl_top + 24.8
        c.line(col_xs[1], _y(y_sub_bill), col_xs[4], _y(y_sub_bill))
        c.line(col_xs[6], _y(y_sub_tr), col_xs[8], _y(y_sub_tr))
        c.line(x_left, _y(y_hdr_bot), x_right, _y(y_hdr_bot))

        # Full vertical lines (skip sub-column internal dividers above their span line)
        for ci in range(1, len(col_xs) - 1):
            vx = col_xs[ci]
            if ci in (2, 3):
                c.setStrokeColor(grid_gray)
                c.setLineWidth(0.55)
                c.line(vx, _y(y_sub_bill), vx, _y(y_tbl_bot))
            elif ci == 7:
                # Exact thick black vertical divider between TREASURY No. and DATE as in live Crystal report
                c.setStrokeColor(colors.black)
                c.setLineWidth(1.0)
                c.line(vx, _y(y_sub_tr), vx, _y(y_tbl_bot))
            else:
                c.setStrokeColor(grid_gray)
                c.setLineWidth(0.55)
                c.line(vx, _y(y_tbl_top), vx, _y(y_tbl_bot))

        # Draw Column Header Labels (Verdana-Bold 6.6pt)
        c.setFillColor(colors.black)
        c.setFont(f_bold, 6.6)
        c.drawCentredString((col_xs[0] + col_xs[1]) / 2.0, _y(y_tbl_top + 18.5), "SR.")
        c.drawCentredString((col_xs[0] + col_xs[1]) / 2.0, _y(y_tbl_top + 28.0), "No.")

        c.drawCentredString((col_xs[1] + col_xs[4]) / 2.0, _y(y_tbl_top + 12.5), "BILL FOR PAYMENT")
        c.drawCentredString((col_xs[1] + col_xs[2]) / 2.0, _y(y_tbl_top + 30.5), "BILL No.")
        c.drawCentredString((col_xs[2] + col_xs[3]) / 2.0, _y(y_tbl_top + 30.5), "DATE")
        c.drawCentredString((col_xs[3] + col_xs[4]) / 2.0, _y(y_tbl_top + 30.5), "AMOUNT (Rs.)")

        c.drawCentredString((col_xs[4] + col_xs[5]) / 2.0, _y(y_tbl_top + 12.5), "PROGRESSIVE")
        c.drawCentredString((col_xs[4] + col_xs[5]) / 2.0, _y(y_tbl_top + 22.0), "AMOUNT")

        c.drawCentredString((col_xs[5] + col_xs[6]) / 2.0, _y(y_tbl_top + 12.5), "BALANCE")
        c.drawCentredString((col_xs[5] + col_xs[6]) / 2.0, _y(y_tbl_top + 22.0), "AMOUNT")

        c.drawCentredString((col_xs[6] + col_xs[8]) / 2.0, _y(y_tbl_top + 12.5), "TREASURY")
        c.drawCentredString((col_xs[6] + col_xs[7]) / 2.0, _y(y_tbl_top + 36.5), "No.")
        c.drawCentredString((col_xs[7] + col_xs[8]) / 2.0, _y(y_tbl_top + 36.5), "DATE")

        c.drawCentredString((col_xs[8] + col_xs[9]) / 2.0, _y(y_tbl_top + 12.5), "Cheque No.")
        c.drawCentredString((col_xs[9] + col_xs[10]) / 2.0, _y(y_tbl_top + 12.5), "Cheque Date")

        # Draw Data Rows
        y_cur = y_hdr_bot
        c.setFont(f_reg, 6.6)
        c.setStrokeColor(grid_gray)
        c.setLineWidth(0.5)
        for r, bno_lines, chq_lines, cdt_lines, rh in pg_rows:
            y_txt0 = y_cur + 9.5
            c.drawString(col_xs[0] + 10.0, _y(y_txt0), str(r['sno']))

            for li, ln in enumerate(bno_lines):
                c.drawString(col_xs[1] + 2.0, _y(y_txt0 + li * 9.6), ln)

            c.drawCentredString((col_xs[2] + col_xs[3]) / 2.0, _y(y_txt0), r['bill_date'])
            c.drawRightString(col_xs[4] - 2.5, _y(y_txt0), f"{r['amount']:.2f}")
            c.drawRightString(col_xs[5] - 2.2, _y(y_txt0), f"{r['progressive']:.2f}")
            c.drawRightString(col_xs[6] - 2.2, _y(y_txt0), f"{r['balance']:.2f}")

            if r['treasury_no']:
                c.drawString(col_xs[6] + 3.0, _y(y_txt0), r['treasury_no'][:12])
            if r['treasury_date']:
                c.drawCentredString((col_xs[7] + col_xs[8]) / 2.0, _y(y_txt0), r['treasury_date'])

            for li, ln in enumerate(chq_lines):
                c.drawString(col_xs[8] + 4.5, _y(y_txt0 + li * 9.6), ln)
            for li, ln in enumerate(cdt_lines):
                c.drawString(col_xs[9] + 3.8, _y(y_txt0 + li * 9.6), ln)

            y_cur += rh
            c.line(x_left, _y(y_cur), x_right, _y(y_cur))

        c.showPage()

    c.save()
    buf.seek(0)
    return buf


def build_consolidated_all_controlling_pdf(fin_name, fund_name, co_name, headers, rows):
    """Dedicated Landscape A4 PDF for Consolidated_Scheme_AllControllingReport."""
    f_reg, f_bold, f_arial_b = _fonts()
    f_arial = re_eng.FONT_ARIAL
    buf = io.BytesIO()
    pg = landscape(A4)
    doc = SimpleDocTemplate(
        buf, pagesize=pg,
        leftMargin=20.0, rightMargin=20.0,
        topMargin=18.0, bottomMargin=28.0,
    )
    pw = pg[0] - 40.0

    s_uni = _st('cac_uni', f_bold, 12.0, TA_CENTER, 14.5)
    s_title = _st('cac_ttl', f_bold, 9.5, TA_CENTER, 12.0)
    s_meta = _st('cac_meta', f_reg, 8.0, TA_CENTER, 10.0)
    s_th = _st('cac_th', f_arial_b, 7.2, TA_CENTER, 8.8)
    s_td = _st('cac_td', f_arial, 7.0, TA_LEFT, 8.6)
    s_td_c = _st('cac_tdc', f_arial, 7.0, TA_CENTER, 8.6)
    s_td_r = _st('cac_tdr', f_arial, 7.0, TA_RIGHT, 8.6)
    s_tot = _st('cac_tot', f_arial_b, 7.2, TA_RIGHT, 8.8)
    s_tot_l = _st('cac_totl', f_arial_b, 7.2, TA_LEFT, 8.8)

    meta_parts = [f"<b>Financial Year:</b> {xml_escape(fin_name or 'All')}"]
    if fund_name and fund_name != 'All':
        meta_parts.append(f"<b>Fund Type:</b> {xml_escape(fund_name)}")
    if co_name:
        meta_parts.append(f"<b>Controlling Officer:</b> {xml_escape(co_name)}")

    hdr_tbl = Table([[
        _logo_img(44, 44),
        [
            Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
            Spacer(1, 2),
            Paragraph("CONSOLIDATED SCHEME REPORT (ALL CONTROLLING OFFICERS)", s_title),
            Spacer(1, 2),
            Paragraph(" &nbsp;|&nbsp; ".join(meta_parts), s_meta),
        ],
        '',
    ]], colWidths=[50.0, pw - 100.0, 50.0])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))

    tdata = [[Paragraph(xml_escape(str(h)), s_th) for h in headers]]
    row_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2d5a27')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]
    if not rows:
        tdata.append([Paragraph("No Record Found.", s_td_c)] + [''] * (len(headers) - 1))
        row_styles.append(('SPAN', (0, 1), (-1, 1)))
    else:
        for ri, r in enumerate(rows, 1):
            is_tot = (len(r) > 1 and str(r[1]).strip().lower() == 'grand total')
            prow = []
            for ci, cell in enumerate(r):
                txt = xml_escape(str(cell if cell is not None else ''))
                if is_tot:
                    prow.append(Paragraph(txt, s_tot if ci >= 4 else s_tot_l))
                elif ci in (0, 4):
                    prow.append(Paragraph(txt, s_td_c))
                elif ci >= 5:
                    prow.append(Paragraph(txt, s_td_r))
                else:
                    prow.append(Paragraph(txt, s_td))
            tdata.append(prow)
            if is_tot:
                row_styles.append(('BACKGROUND', (0, ri), (-1, ri), colors.HexColor('#e6efe6')))
                row_styles.append(('LINEABOVE', (0, ri), (-1, ri), 0.9, colors.black))
            elif ri % 2 == 0:
                row_styles.append(('BACKGROUND', (0, ri), (-1, ri), colors.HexColor('#f8fbf8')))

    col_w = [pw * p for p in (0.045, 0.175, 0.085, 0.255, 0.050, 0.0975, 0.0975, 0.0975, 0.0975)]
    tbl = Table(tdata, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle(row_styles))
    doc.build([hdr_tbl, Spacer(1, 4), tbl], canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf



