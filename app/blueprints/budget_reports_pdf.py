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
from reportlab.lib.pagesizes import A4, landscape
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
# 3. CREATE ESTIMATED / REVISED / ACTUAL EXPENSE ALLOCATION REPORT — Landscape A4
# ==============================================================================
def build_exp_allocation_pdf(hdr, exp_data, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    dt_us, _, tm_sec, _ = _now_strs()
    buf = io.BytesIO()
    pg = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=pg, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=18)
    pw = pg[0] - 36

    s_uni = _st('uni', f_arial_b, 13.5, TA_CENTER, 16)
    s_sub = _st('sub', f_bold, 9, TA_CENTER, 12)
    s_meta = _st('meta', f_bold, 8, TA_LEFT, 11)
    s_meta_r = _st('metar', f_bold, 8, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8.5, TA_CENTER, 10.5)
    s_td = _st('td', f_reg, 8, TA_LEFT, 10)
    s_td_c = _st('tdc', f_reg, 8, TA_CENTER, 10)
    s_td_r = _st('tdr', f_reg, 8, TA_RIGHT, 10)
    s_tot_r = _st('totr', f_bold, 8.5, TA_RIGHT, 11)

    lbl = exp_data['labels']
    fy_curr = hdr.get('fin_year') or lbl['fy_full']
    fy_p2 = lbl.get('fy_full_prev2') or _fy_span(_parse_fy_years(fy_curr) - 2)
    fy_p1 = lbl.get('fy_full_prev1') or _fy_span(_parse_fy_years(fy_curr) - 1)
    ddo_sub = f"{hdr.get('ddo_name') or ''},Expenditure,{hdr.get('sector_name') or '-'},{fy_curr}"
    sc_txt = (hdr.get('scheme_name') or '').replace(' / ', '/')

    top_tbl = Table([
        [
            _logo_img(58, 58),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 5),
                Paragraph(xml_escape(ddo_sub), s_sub),
            ],
            Paragraph(f"Date : &nbsp;{dt_us}<br/>Time &nbsp;&nbsp;{tm_sec}", s_meta_r),
        ],
        [
            Paragraph(f"Fund Type : {xml_escape(str(hdr.get('fund_type') or ''))}<br/>Scheme : {xml_escape(sc_txt)}", s_meta),
            Paragraph("", s_meta),
            Paragraph("", s_meta),
        ],
    ], colWidths=[66, pw - 206, 140])
    top_tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('SPAN', (0, 1), (2, 1)),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('VALIGN', (2, 0), (2, 0), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))

    btype_lbl = (hdr.get('budget_type') or 'Estimated').strip().upper()
    curr_col_hdr = f"Actual Budget<br/>{fy_curr}" if 'ACT' in btype_lbl else (f"Revised Estimates<br/>{fy_curr}" if 'REV' in btype_lbl else f"Budget Estimates<br/>{fy_curr}")

    tdata = [[
        Paragraph("S.No.", s_th),
        Paragraph("SOE Code", s_th),
        Paragraph("Standard Object of Expenditure", s_th),
        Paragraph(f"Revised Budget<br/>{fy_p2}", s_th),
        Paragraph(f"Original Provision<br/>{fy_p1}", s_th),
        Paragraph(curr_col_hdr, s_th),
    ]]
    t_r = t_o = t_e = 0.0
    idx = 1
    for ln in exp_data.get('rows', []):
        rv, og, es = float(ln.get('rev_prev2') or 0), float(ln.get('orig_prev1') or 0), float(ln.get('amount') or 0)
        if suppress_zero and rv == 0 and og == 0 and es == 0:
            continue
        t_r += rv; t_o += og; t_e += es
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(str(ln.get('soe_code') or '')), s_td),
            Paragraph(xml_escape(str(ln.get('soe_name') or '')), s_td),
            Paragraph(f"{rv:.2f}", s_td_r),
            Paragraph(f"{og:.2f}", s_td_r),
            Paragraph(f"{es:.2f}", s_td_r),
        ])
        idx += 1
    tdata.append([
        Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", s_tot_r),
        Paragraph(f"{t_r:.2f}", s_tot_r), Paragraph(f"{t_o:.2f}", s_tot_r), Paragraph(f"{t_e:.2f}", s_tot_r),
    ])

    cw = [pw * 0.08, pw * 0.14, pw * 0.30, pw * 0.16, pw * 0.16, pw * 0.16]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))

    doc.build([top_tbl, grid])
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
# 6. BM-2 REPORT (ANNEXURE-1) — Portrait A4, 8-col (ExportedReport(4).pdf)
# ==============================================================================
def build_bm2_report_pdf(fin_name, fund_name, scheme_code, rows, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    _, dt_in, _, tm_hm = _now_strs()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=16, bottomMargin=32)
    pw = A4[0] - 36

    y1 = _parse_fy_years(fin_name)
    s_uni = _st('uni', f_arial_b, 12, TA_CENTER, 14)
    s_sub = _st('sub', f_bold, 9.5, TA_CENTER, 12)
    s_meta_r = _st('mr', f_bold, 7.8, TA_RIGHT, 10.5)
    s_th = _st('th', f_bold, 7.5, TA_CENTER, 9.5)
    s_td = _st('td', f_reg, 7.6, TA_LEFT, 9.5)
    s_td_c = _st('tdc', f_reg, 7.6, TA_CENTER, 9.5)
    s_td_r = _st('tdr', f_reg, 7.6, TA_RIGHT, 9.5)
    s_tot_r = _st('totr', f_bold, 8, TA_RIGHT, 10)

    hdr_tbl = Table([
        [
            _logo_img(52, 52),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 3),
                Paragraph(f"<u>{xml_escape(str(fund_name or 'Plan'))}, {xml_escape(str(scheme_code or 'ALL'))}</u>", s_sub),
                Paragraph("<u>Annexure-1</u>", s_sub),
                Spacer(1, 2),
                Paragraph("<u>BM-2</u>", s_sub),
            ],
        ],
        [
            Paragraph("", s_td),
            Paragraph(f"Date : {dt_in}<br/>Time : {tm_hm}<br/>Rs In Lacs", s_meta_r),
        ],
    ], colWidths=[58, pw - 58])
    hdr_tbl.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))

    tdata = [[
        Paragraph("S. No.", s_th),
        Paragraph("Major Head<br/>Minor Head<br/>Standard object of<br/>Expenditure", _st('thl', f_bold, 7.5, TA_LEFT, 9.5)),
        Paragraph(f"Budget<br/>{_fy_span(y1)}", s_th),
        Paragraph(f"Accounts<br/>{_fy_span(y1 - 2)}", s_th),
        Paragraph(f"Actuals of<br/>previous year<br/>{_fy_span(y1 - 1)}<br/>last 6 months", s_th),
        Paragraph(f"Actuals of<br/>current year<br/>{_fy_span(y1)}<br/>first 6<br/>months", s_th),
        Paragraph(f"Revised<br/>estimates<br/>{_fy_span(y1)}<br/>Proposed by<br/>Head of Deptt.", s_th),
        Paragraph(f"Budget<br/>Estimates<br/>{_fy_span(y1 + 1)}<br/>proposed by<br/>Head of<br/>Deptt.", s_th),
    ]]
    t_b = t_acc = t_p6 = t_c6 = t_rev = t_be = 0.0
    idx = 1
    for r in rows:
        b = float(r.get('bud_curr') or 0) / 100000.0
        acc = float(r.get('acct_prev2') or 0)
        p6 = float(r.get('act_prev_6m') or 0)
        c6 = float(r.get('act_curr_6m') or 0)
        rv = float(r.get('rev_curr') or 0) / 100000.0
        be = float(r.get('est_next') or 0) / 100000.0
        if suppress_zero and b == 0 and acc == 0 and p6 == 0 and c6 == 0 and rv == 0 and be == 0:
            continue
        t_b += b; t_acc += acc; t_p6 += p6; t_c6 += c6; t_rev += rv; t_be += be
        tdata.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(xml_escape(str(r.get('soe_name') or '')), s_td),
            Paragraph(f"{b:,.2f}", s_td_r),
            Paragraph(f"{acc:,.2f}", s_td_r),
            Paragraph(f"{p6:,.2f}", s_td_r),
            Paragraph(f"{c6:,.4f}", s_td_r),
            Paragraph(f"{rv:,.4f}", s_td_r),
            Paragraph(f"{be:,.2f}", s_td_r),
        ])
        idx += 1
    tdata.append([
        Paragraph('', s_td), Paragraph("Total", s_tot_r),
        Paragraph(f"{t_b:,.2f}", s_tot_r), Paragraph(f"{t_acc:,.2f}", s_tot_r),
        Paragraph(f"{t_p6:,.2f}", s_tot_r), Paragraph(f"{t_c6:,.4f}", s_tot_r),
        Paragraph(f"{t_rev:,.4f}", s_tot_r), Paragraph(f"{t_be:,.2f}", s_tot_r),
    ])

    cw = [pw * 0.06, pw * 0.19, pw * 0.125, pw * 0.125, pw * 0.125, pw * 0.125, pw * 0.125, pw * 0.125]
    grid = Table(tdata, colWidths=cw, repeatRows=1)
    grid.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))

    doc.build([hdr_tbl, grid], canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=False, **kw))
    buf.seek(0)
    return buf


# ==============================================================================
# 7. FORM BM-3 REPORT — Multi-page Portrait A4 (Exact 11-page uploaded layout)
# ==============================================================================
def build_bm3_report_pdf(fin_name, blocks, suppress_zero=False):
    f_reg, f_bold, f_arial_b = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22, rightMargin=22, topMargin=18, bottomMargin=34)
    pw = A4[0] - 44

    y1 = _parse_fy_years(fin_name)
    fy_p2 = _fy_span(y1 - 2)
    fy_p1 = _fy_span(y1 - 1)

    s_uni = _st('uni', f_arial_b, 12, TA_CENTER, 14)
    s_sub = _st('sub', f_bold, 9.5, TA_CENTER, 12)
    s_bar = _st('bar', f_bold, 8.5, TA_LEFT, 11)
    s_bar_c = _st('barc', f_bold, 8.5, TA_CENTER, 11)
    s_bar_r = _st('barr', f_bold, 8.5, TA_RIGHT, 11)
    s_ml = _st('ml', f_bold, 8, TA_LEFT, 10.5)
    s_mv = _st('mv', f_reg, 8, TA_LEFT, 10.5)
    s_post = _st('post', f_reg, 7.8, TA_LEFT, 10.5)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 7.8, TA_CENTER, 9.8)
    s_td_l = _st('tdl', f_reg, 7.8, TA_LEFT, 9.8)
    s_tot_r = _st('totr', f_bold, 8.2, TA_RIGHT, 10.5)
    s_tot_c = _st('totc', f_bold, 8.2, TA_CENTER, 10.5)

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

        hdr_tbl = Table([[
            _logo_img(54, 54),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 5),
                Paragraph("<u>FORM BM-3</u>", s_sub),
            ],
        ]], colWidths=[58, pw - 58])
        hdr_tbl.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 6))

        top_bar = Table([[
            Paragraph(f"Scheme Code - {xml_escape(str(blk['scheme_code']))}", s_bar),
            Paragraph(xml_escape(str(blk['scheme_group'] or '')), s_bar_c),
            Paragraph(xml_escape(str(blk['fund_type'] or '')), s_bar_r),
        ]], colWidths=[pw * 0.34, pw * 0.42, pw * 0.24])
        top_bar.setStyle(TableStyle([('BOTTOMPADDING', (0, 0), (-1, -1), 2), ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
        story.append(top_bar)

        meta_rows = [
            [Paragraph("Name of Scheme", s_ml), Paragraph(xml_escape(str(blk['scheme_name'])), s_mv)],
            [Paragraph("Year of Start", s_ml), Paragraph(xml_escape(str(blk['year_start'] or '')), s_mv)],
            [Paragraph("Probable period of expiry of scheme", s_ml), Paragraph(xml_escape(str(blk['expiry'] or '')), s_mv)],
            [Paragraph("HQ, Name of DDO, Name of HOD &amp; CO", s_ml), Paragraph(xml_escape(str(blk['hq_ddo'] or '')), s_mv)],
            [Paragraph(f"Anticipated Income {fin_name}", s_ml), Paragraph(f"Rs. {blk['ant_inc']}", s_mv)],
            [Paragraph(f"Budget Income {fy_p1}", s_ml), Paragraph(f"Rs. {blk['bud_inc']}", s_mv)],
            [Paragraph("Sources of finances", s_ml), Paragraph(xml_escape(str(blk['sources'] or '100.00% Haryana State')), s_mv)],
            [Paragraph(f"Budget Estimates for {fin_name}", s_ml), Paragraph(f"Rs. &nbsp;{float(blk['est_total'] or 0):.4f}", s_mv)],
        ]
        meta_tbl = Table(meta_rows, colWidths=[pw * 0.45, pw * 0.55])
        meta_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(meta_tbl)
        story.append(Spacer(1, 8))

        if blk.get('posts'):
            story.append(Paragraph("Details of Posts : -", _st('dp', f_bold, 8.5, TA_LEFT, 12)))
            story.append(Spacer(1, 3))
            for pline in blk['posts']:
                story.append(Paragraph(xml_escape(pline), s_post))
            story.append(Spacer(1, 8))

        tdata = [[
            Paragraph("Standard Object of Expenditure", s_th), Paragraph("", s_th),
            Paragraph(f"Revised Budget<br/>{fy_p2}", s_th),
            Paragraph(f"Original Provision<br/>{fy_p1} (Rs.)", s_th),
            Paragraph(f"Budget Estimates<br/>{fin_name} (Rs.)", s_th),
            Paragraph("Justification<br/>/Remarks", s_th),
        ]]
        t_r = t_o = t_e = 0.0
        for sr in blk.get('soes', []):
            rv, og, es = float(sr.get('rev_prev2') or 0), float(sr.get('orig_prev1') or 0), float(sr.get('amount') or 0)
            if suppress_zero and rv == 0 and og == 0 and es == 0:
                continue
            t_r += rv; t_o += og; t_e += es
            tdata.append([
                Paragraph(xml_escape(str(sr.get('group_code') or sr.get('group_name') or '')), s_td),
                Paragraph(xml_escape(str(sr.get('soe_name') or '')), s_td),
                Paragraph(f"{rv:.0f}" if rv == int(rv) else f"{rv:.2f}", s_td),
                Paragraph(f"{og:.0f}" if og == int(og) else f"{og:.2f}", s_td),
                Paragraph(f"{es:.2f}", s_td),
                Paragraph(xml_escape(str(sr.get('remarks') or '')), s_td_l),
            ])
        tdata.append([
            Paragraph('', s_td), Paragraph("Total", s_tot_r),
            Paragraph(f"{t_r:.0f}" if t_r == int(t_r) else f"{t_r:.2f}", s_tot_c),
            Paragraph(f"{t_o:.0f}" if t_o == int(t_o) else f"{t_o:.2f}", s_tot_c),
            Paragraph(f"{t_e:.0f}" if t_e == int(t_e) else f"{t_e:.2f}", s_tot_c),
            Paragraph('', s_td),
        ])

        cw = [pw * 0.16, pw * 0.16, pw * 0.17, pw * 0.17, pw * 0.19, pw * 0.15]
        grid = Table(tdata, colWidths=cw, repeatRows=1)
        grid.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('SPAN', (0, 0), (1, 0)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(grid)

    doc.build(story, canvasmaker=lambda *a, **kw: NumberedFooterCanvas(*a, show_note=True, **kw))
    buf.seek(0)
    return buf


# ==============================================================================
# 8. AUC / PUC / GFR 19-A REPORT — Genuine OOXML .docx (All 4 Live Variants)
# ==============================================================================
def build_auc_docx_bytes(report_type, fin_name, ddo_name, scheme_code, scheme_desc, auc_info):
    """Builds a real Microsoft Word .docx archive with embedded CCS HAU logo matching all 4 live AUC/PUC layouts."""
    rt = (report_type or 'AUC').strip().upper()
    is_gfr = 'GFR' in rt
    is_puc = 'PUC' in rt
    y1 = _parse_fy_years(fin_name)
    prev_fy = _fy_span(y1 - 1)
    next_fy = _fy_span(y1 + 1)
    cert_title = (
        f"PROVISIONAL UTILIZATION CERTIFICATE FOR THE YEAR {fin_name}"
        if is_puc else
        f"AUDIT UTILIZATION CERTIFICATE FOR THE YEAR {fin_name}"
    )

    op_bal = float(auc_info.get('opening_bal') or 0.0)
    remit = float(auc_info.get('remittance') or 0.0)
    exp_amt = float(auc_info.get('expenditure') or 0.0)
    sanc_amt = float(auc_info.get('sanction_amt') or remit)
    close_bal = round(op_bal + remit - exp_amt, 2) if (op_bal or remit or exp_amt) else 0.0
    letter_txt = xml_escape(str(auc_info.get('letter_no_dt') or ' : '))
    ddo_lbl = xml_escape(str(ddo_name or 'Comptroller'))
    sc_code = xml_escape(str(scheme_code or ''))
    sc_desc = xml_escape(str(scheme_desc or ''))

    logo_bytes = b''
    lp = re_eng._logo_path()
    if lp and os.path.isfile(lp):
        with open(lp, 'rb') as fh:
            logo_bytes = fh.read()

    def _p(text, bold=False, align='left', size=20, underline=False, space_after=60):
        b = '<w:b/>' if bold else ''
        u = '<w:u w:val="single"/>' if underline else ''
        jc = f'<w:jc w:val="{align}"/>'
        return (
            f'<w:p><w:pPr>{jc}<w:spacing w:after="{space_after}" w:before="0"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Verdana" w:hAnsi="Verdana"/>{b}{u}<w:sz w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>'
        )

    def _tc(inner_xml, width_dxa, align='left', span=1, border=True):
        gs = f'<w:gridSpan w:val="{span}"/>' if span > 1 else ''
        bdr = (
            '<w:tcBorders><w:top w:val="single" w:sz="4" w:color="000000"/>'
            '<w:left w:val="single" w:sz="4" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="4" w:color="000000"/>'
            '<w:right w:val="single" w:sz="4" w:color="000000"/></w:tcBorders>'
        ) if border else '<w:tcBorders><w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/></w:tcBorders>'
        return f'<w:tc><w:tcPr><w:tcW w:w="{width_dxa}" w:type="dxa"/>{gs}{bdr}<w:tcMar><w:top w:w="60" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tcMar></w:tcPr>{inner_xml}</w:tc>'

    logo_drawing = ''
    if logo_bytes:
        logo_drawing = (
            '<w:p><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            '<wp:extent cx="685800" cy="685800"/><wp:docPr id="1" name="Logo"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:nvPicPr><pic:cNvPr id="0" name="logo.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="rIdLogo"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="685800" cy="685800"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
        )

    if not is_gfr:
        # Landscape AUC / PUC 8-column certificate
        pg_sz = '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/><w:pgMar w:top="540" w:right="540" w:bottom="540" w:left="540"/>'
        hdr_block = (
            '<w:tbl><w:tblPr><w:tblW w:w="15758" w:type="dxa"/></w:tblPr><w:tr>'
            + _tc(logo_drawing or _p(''), 1400, border=False)
            + _tc(
                _p("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", bold=True, align='center', size=26, space_after=80)
                + _p(cert_title, bold=True, align='center', size=21, space_after=40),
                14358, border=False
            ) + '</w:tr></w:tbl>'
        )
        t_rows = (
            '<w:tr>' + _tc(_p(f"Name of Scheme : {scheme_code or '-'}", bold=True, size=18), 5400, span=3)
            + _tc(_p(f'Title , "{scheme_desc or "-"}"', bold=True, align='center', size=18), 10358, span=5) + '</w:tr>'
            + '<w:tr>'
            + _tc(_p("Sr.\nNo.", bold=True, align='center', size=17), 650)
            + _tc(_p(f"Name of Scheme\n\n{scheme_desc or ''}", bold=False, align='left', size=17), 2100)
            + _tc(_p(f"Opening balance (Brought over from the previous year (+) due to Financing Agency (-) due from the Financing Agency for the year {prev_fy})", bold=True, align='center', size=16), 2200)
            + _tc(_p(f"Remittances by the Financing Agency during the year {fin_name}", bold=True, align='center', size=16), 1950)
            + _tc(_p(f"Financing Agency's share of receipt realized for the year {fin_name}", bold=True, align='center', size=16), 1900)
            + _tc(_p(f"Actual Expediture for the year {fin_name}", bold=True, align='center', size=16), 1950)
            + _tc(_p(f"Financing Agency's share of sanction for the grant for the year {fin_name}", bold=True, align='center', size=16), 2100)
            + _tc(_p(f"Financing Agency's share of expenditure actually incurred and audited during the year {fin_name}", bold=True, align='center', size=16), 2100)
            + _tc(_p(f"Closing balance (+) due to financing Agency (-) due from financing Agency at the end of the year {fin_name}", bold=True, align='center', size=16), 2158)
            + '</w:tr>'
            + '<w:tr>'
            + _tc(_p("1", align='center', size=17), 650)
            + _tc(_p(str(scheme_code or '-'), align='left', size=17), 2100)
            + _tc(_p(f"{op_bal:,.2f}", align='right', size=17), 2200)
            + _tc(_p(f"{remit:.2f}", align='right', size=17), 1950)
            + _tc(_p("NIL", align='center', size=17), 1900)
            + _tc(_p(f"{exp_amt:.2f}", align='right', size=17), 1950)
            + _tc(_p(f"{sanc_amt:.2f}", align='right', size=17), 2100)
            + _tc(_p(f"{exp_amt:.2f}", align='right', size=17), 2100)
            + _tc(_p(f"{close_bal:.2f}", align='right', size=17), 2158)
            + '</w:tr>'
        )
        main_tbl = f'<w:tbl><w:tblPr><w:tblW w:w="15758" w:type="dxa"/></w:tblPr>{t_rows}</w:tbl>'
        certs = (
            _p("Remarks :", bold=True, size=18, space_after=30)
            + _p("Certified that :", bold=True, size=18, space_after=60)
            + _p("    i)   The grant has been utilized for the purpose for which it was made by Financing Agency", bold=True, size=17, space_after=50)
            + _p(f"    ii)  No amount of temporary advance remaining untilized during {fin_name} stand included in the expenditure in the AUC", bold=True, size=17, space_after=50)
            + _p("    iii) The Account of the Scheme/Project as summarized above has been audited.", bold=True, size=17, space_after=140)
            + _p("Countersigned", bold=True, align='right', size=18, space_after=240)
        )
        sigs = (
            '<w:tbl><w:tblPr><w:tblW w:w="15758" w:type="dxa"/></w:tblPr><w:tr>'
            + _tc(_p(f"HOD, {ddo_name or 'Comptroller'}", bold=True, align='left', size=18, space_after=20) + _p("CCS_HAU,HISAR", bold=True, align='left', size=18), 5250, border=False)
            + _tc(_p("Comptroller", bold=True, align='center', size=18, space_after=20) + _p("CCS_HAU,HISAR", bold=True, align='center', size=18), 5250, border=False)
            + _tc(_p("Joint Director", bold=True, align='right', size=18, space_after=20) + _p("For Director local Audit", bold=True, align='right', size=17, space_after=20) + _p("Haryana, Chandigarh", bold=True, align='right', size=17), 5258, border=False)
            + '</w:tr></w:tbl>'
        )
        body_xml = hdr_block + main_tbl + certs + sigs
    else:
        # Portrait FORM GFR 19-A (AUC / PUC)
        pg_sz = '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="540" w:right="540" w:bottom="540" w:left="540"/>'
        hdr_block = (
            '<w:tbl><w:tblPr><w:tblW w:w="10826" w:type="dxa"/></w:tblPr><w:tr>'
            + _tc(logo_drawing or _p(''), 1400, border=False)
            + _tc(
                _p("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", bold=True, align='center', size=21, space_after=70)
                + _p(cert_title, bold=True, align='center', size=19, space_after=40),
                9426, border=False
            ) + '</w:tr></w:tbl>'
        )
        sub_hdr = (
            '<w:tbl><w:tblPr><w:tblW w:w="10826" w:type="dxa"/></w:tblPr><w:tr>'
            + _tc(_p("        FORM GFR 19-A", size=18, space_after=15) + _p("(See Govt. of India's decisions (I) below Rule 150)", size=18), 7200, border=False)
            + _tc(_p(f"Year {fin_name}", align='right', size=18), 3626, border=False)
            + '</w:tr></w:tbl>'
            + _p("FORM OF UTILIZATION CERTIFICATE", bold=True, underline=True, size=18, space_after=25)
            + _p(f"Name of the Scheme : {scheme_code or '-'} {scheme_desc or ''}", size=18, space_after=100)
        )
        nar = (
            f"Certified that out of Rs. {sanc_amt:,.2f}/- of Grant-in-aid sanctioned during the year {fin_name} "
            f"in favor of Comptroller, CCS_HAU , Hisar under this Ministry/Deptt. Letter No. Given in the margin "
            f"and brought balance of Rs. {op_bal:,.2f}/- on account of unspent balance of the previous year, "
            f"a sum of Rs. {exp_amt:,.2f}/-  has been utilized for the purpose of meeting expenditure during ({fin_name})  "
            f"and  the balance of Rs. (+) {close_bal:,.2f}/- remaining un-utilized at the end of the year "
            f"will be adjusted towards the Grant-in-aid payable during the year {next_fy}."
        )
        gfr_tbl = (
            '<w:tbl><w:tblPr><w:tblW w:w="10826" w:type="dxa"/></w:tblPr>'
            + '<w:tr>'
            + _tc(_p("Sr.\nNo.", bold=True, align='center', size=18), 750)
            + _tc(_p("Letter No. & Date", bold=True, align='center', size=18), 2350)
            + _tc(_p("Amount\n(Rs.)", bold=True, align='center', size=18), 2550)
            + _tc(_p("Remarks", bold=True, align='left', size=18), 5176)
            + '</w:tr><w:tr>'
            + _tc(_p("1", align='center', size=18), 750)
            + _tc(_p(str(auc_info.get('letter_no_dt') or ' : '), align='left', size=18), 2350)
            + _tc(_p(f"{remit:,.2f}" if remit else "", align='right', size=18), 2550)
            + _tc(_p(nar, align='left', size=17, space_after=40), 5176)
            + '</w:tr></w:tbl>'
        )
        foot_block = (
            _p(f"      Total Amount : {remit:,.2f}", size=17, space_after=100)
            + _p("Certified that I have satisfied myself that the conditions of which the grants-in-aid was sanctioned, have been duly fulfilled/are being fulfilled and that I have exercised the following checks to see that money was actually utilized for the purpose for which it was sanctioned.", size=18, space_after=100)
            + _p("Kinds of checks exercise.", size=18, space_after=50)
            + _p("1. Cash Book", size=18, space_after=20)
            + _p("2. Pay Bill Register", size=18, space_after=20)
            + _p("3. Contigent Register & Voucher etc.", size=18, space_after=260)
            + '<w:tbl><w:tblPr><w:tblW w:w="10826" w:type="dxa"/></w:tblPr><w:tr>'
            + _tc(_p(f"HOD, {ddo_name or 'Comptroller'}", bold=True, align='left', size=18, space_after=20) + _p("CCS_HAU,HISAR", bold=True, align='left', size=18), 5413, border=False)
            + _tc(_p("Joint Director", bold=True, align='right', size=18), 5413, border=False)
            + '</w:tr></w:tbl>'
        )
        body_xml = hdr_block + sub_hdr + gfr_tbl + foot_block

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<w:body>{body_xml}<w:sectPr>{pg_sz}</w:sectPr></w:body></w:document>'
    )
    ct_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + ('<Relationship Id="rIdLogo" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/logo.png"/>' if logo_bytes else '')
        + '</Relationships>'
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', ct_xml)
        zf.writestr('_rels/.rels', root_rels)
        zf.writestr('word/document.xml', doc_xml)
        zf.writestr('word/_rels/document.xml.rels', doc_rels)
        if logo_bytes:
            zf.writestr('word/media/logo.png', logo_bytes)
    out.seek(0)
    return out.getvalue()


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
    fy_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or ''
    y1 = _parse_fy_years(fy_name)
    where, p = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND YEAR(FY.date1) IN (?, ?, ?, ?)", [y1 - 2, y1 - 1, y1, y1 + 1]
    if fund_id:
        where += " AND M.fk_fundType = ?"; p.append(fund_id)
    if safe_int(anc_id, 0):
        where += " AND SD.fk_anc = ?"; p.append(safe_int(anc_id, 0))

    raw = DB.fetch_all(f"""
        SELECT D.fk_budgetheadid AS soe_id, YEAR(FY.date1) AS yr, M.fk_budgetType AS bt,
               SUM(ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))) AS amt
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        LEFT JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
        {where}
        GROUP BY D.fk_budgetheadid, YEAR(FY.date1), M.fk_budgetType
    """, p)
    mp = {}
    for r in raw:
        mp[(r['soe_id'], int(r['yr']), int(r['bt']))] = float(r['amt'] or 0)

    soes = DB.fetch_all("""
        SELECT H.Pk_BudgetHeadId AS soe_id, ISNULL(H.Description, '') AS soe_name
        FROM BMS_BudgetHead_Mst H
        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
        WHERE ISNULL(G.fk_budgetcatid, 2) = 2
        ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                 G.Pk_groupid ASC, H.Pk_BudgetHeadId ASC
    """)
    for s in soes:
        sid = s['soe_id']
        s['bud_curr'] = mp.get((sid, y1, 1), 0.0)
        s['acct_prev2'] = mp.get((sid, y1 - 2, 7), 0.0) or mp.get((sid, y1 - 2, 1), 0.0)
        s['act_prev_6m'] = 0.0
        s['act_curr_6m'] = 0.0
        s['rev_curr'] = mp.get((sid, y1, 3), 0.0)
        s['est_next'] = mp.get((sid, y1 + 1, 1), 0.0)
    return fy_name, soes


def fetch_bm3_blocks(fin_id, ddo_id='', fund_id='', sector_id=0, based_on='Requested'):
    fy_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or ''
    y1 = _parse_fy_years(fy_name)
    amt_col = {
        'Sanction': 'ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))',
        'Approved': 'ISNULL(NULLIF(D.ApprovReqAmount, 0), ISNULL(D.Amount, 0))',
    }.get(based_on, 'ISNULL(D.Amount, 0)')

    where, p = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_finid = ?", [fin_id]
    if ddo_id: where += " AND M.fk_ddoID = ?"; p.append(ddo_id)
    if fund_id: where += " AND M.fk_fundType = ?"; p.append(fund_id)
    if safe_int(sector_id, 0): where += " AND ISNULL(M.fk_SectorID, 1) = ?"; p.append(safe_int(sector_id, 0))

    proposals = DB.fetch_all(f"""
        SELECT M.pk_budgetID AS id, M.fk_ddoID AS ddo_id, M.fk_SectorID AS sec_id,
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
        ORDER BY H.Headcode ASC, M.pk_budgetID DESC
    """, p)

    all_soes = DB.fetch_all("""
        SELECT H.Pk_BudgetHeadId AS soe_id,
               ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
               ISNULL(H.Description, '') AS soe_name
        FROM BMS_BudgetHead_Mst H
        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
        WHERE ISNULL(G.fk_budgetcatid, 2) = 2
        ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                 G.Pk_groupid ASC, H.Pk_BudgetHeadId ASC
    """)

    seen_anc = set()
    blocks = []
    for pr in proposals:
        anc = pr['anc_id']
        if anc in seen_anc:
            continue
        seen_anc.add(anc)
        dtls = DB.fetch_all(f"""
            SELECT D.fk_budgetheadid AS soe_id, {amt_col} AS amt, ISNULL(D.Remarks, '') AS rem
            FROM BMS_Budget_Dtl D WHERE D.fk_budgetID = ?
        """, [pr['id']])
        dmap = {d['soe_id']: (float(d['amt'] or 0), d['rem']) for d in dtls}

        # Historical Revised (FY-2) and Original Provision (FY-1)
        hrows = DB.fetch_all("""
            SELECT D.fk_budgetheadid AS soe_id, YEAR(FY.date1) AS yr, M.fk_budgetType AS bt,
                   SUM(ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
            INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_ddoID = ? AND SD.fk_anc = ? AND YEAR(FY.date1) IN (?, ?)
            GROUP BY D.fk_budgetheadid, YEAR(FY.date1), M.fk_budgetType
        """, [pr['ddo_id'], anc, y1 - 2, y1 - 1])
        hmap = {(h['soe_id'], int(h['yr']), int(h['bt'])): float(h['amt'] or 0) for h in hrows}

        # Funding agency source (via BudgetManagementModel.get_scheme_sources)
        from app.models.budget_management import BudgetManagementModel as _BMM
        srcs = _BMM.get_scheme_sources(anc)
        src_txt = ', '.join(f"{float(x.get('percentage') or 0):.2f}% {x.get('agency_name') or ''}".strip() for x in srcs if x.get('agency_name')) or '100.00% Haryana State'

        # Posts from BM10
        p_rows = DB.fetch_all("""
            SELECT ISNULL(DS.designation, '') AS desig,
                   SUM(ISNULL(DT.SanctionedParmanent, 0) + ISNULL(DT.SanctionedTemporary, 0)) AS cnt,
                   MAX(ISNULL(DT.PBGPNPASP, '')) AS pb
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
            WHERE M.FK_ddoid = ? AND M.Fk_ancid = ? AND ISNULL(DS.designation, '') <> ''
            GROUP BY DS.designation
            ORDER BY DS.designation ASC
        """, [pr['ddo_id'], anc])
        posts = [f"{int(x['cnt'] or 1)} {x['desig']} in {x['pb']}" if x['pb'] else f"{int(x['cnt'] or 1)} {x['desig']}" for x in p_rows]

        soe_list = []
        est_tot = 0.0
        for s in all_soes:
            sid = s['soe_id']
            amt, rem = dmap.get(sid, (0.0, ''))
            est_tot += amt
            soe_list.append({
                'group_code': s['group_code'] or s['group_name'],
                'group_name': s['group_name'],
                'soe_name': s['soe_name'],
                'rev_prev2': hmap.get((sid, y1 - 2, 3), 0.0),
                'orig_prev1': hmap.get((sid, y1 - 1, 1), 0.0),
                'amount': amt,
                'remarks': rem,
            })

        blocks.append({
            'scheme_code': pr['scheme_code'],
            'scheme_group': pr['scheme_group'],
            'fund_type': pr['fund_type'],
            'scheme_name': f"{pr['scheme_desc']},{pr['ddo_name']},{pr['sec_name']}",
            'year_start': pr['start_yr'],
            'expiry': pr['expiry'],
            'hq_ddo': f"{pr['ddo_name']},{pr['sec_name']}",
            'ant_inc': '',
            'bud_inc': '',
            'sources': src_txt,
            'est_total': est_tot,
            'posts': posts,
            'soes': soe_list,
        })
    return fy_name, blocks


def fetch_auc_summary(fin_id, ddo_id='', fund_id='', anc_id=0):
    fin_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or fin_id
    ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or ddo_id or 'Comptroller'
    sc = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(anc_id, 0)]) or {}
    scheme_code = sc.get('Headcode') or ''
    scheme_desc = sc.get('HeadDescription') or ''

    auc_rows = DB.fetch_all("""
        SELECT ISNULL(letterno, '') AS lno, CONVERT(VARCHAR(10), [Date], 103) AS dt, ISNULL(amount, 0) AS amt
        FROM BMS_AUCDetails
        WHERE fk_finid = ? AND (? = '' OR fk_ddoid = ?) AND (? = 0 OR fk_anc = ?)
    """, [fin_id, ddo_id or '', ddo_id or '', safe_int(anc_id, 0), safe_int(anc_id, 0)])
    remit = sum(float(r['amt'] or 0) for r in auc_rows)
    letter_txt = '; '.join(f"{r['lno']} : {r['dt']}" for r in auc_rows if r['lno'] or r['dt']) or ' : '

    sanc_amt = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(D.SanctionAmount, 0)), 0)
        FROM BMS_Budget_Mst M
        INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
        LEFT JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
        WHERE M.fk_finid = ? AND (? = '' OR M.fk_ddoID = ?) AND (? = 0 OR SD.fk_anc = ?)
    """, [fin_id, ddo_id or '', ddo_id or '', safe_int(anc_id, 0), safe_int(anc_id, 0)]) or 0.0)

    exp_amt = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(GrossBillAmount, BillAmount)), 0)
        FROM Acct_Bill_Master
        WHERE Fk_FinId = ? AND (? = '' OR Fk_ddoId = ?) AND (? = 0 OR Fk_Anc = ?) AND ISNULL(IsReject, 0) = 0
    """, [fin_id, ddo_id or '', ddo_id or '', safe_int(anc_id, 0), safe_int(anc_id, 0)]) or 0.0)

    op_bal = float(DB.fetch_scalar("""
        SELECT ISNULL(SUM(ISNULL(opbaldr, 0) - ISNULL(opbalcr, 0)), 0)
        FROM Acct_Opening_balance
        WHERE fk_finid = ? AND (? = 0 OR fk_anc = ?)
    """, [fin_id, safe_int(anc_id, 0), safe_int(anc_id, 0)]) or 0.0)

    return fin_name, ddo_name, scheme_code, scheme_desc, {
        'opening_bal': abs(op_bal),
        'remittance': remit or sanc_amt,
        'sanction_amt': sanc_amt or remit,
        'expenditure': exp_amt,
        'letter_no_dt': letter_txt,
    }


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
        tot = [0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        for idx, r in enumerate(bm10_ws.get('rows', []), 1):
            sp, st = int(r.get('sanc_perm') or 0), int(r.get('sanc_temp') or 0)
            fp, vp, vt = int(r.get('fill_perm') or 0), int(r.get('vac_perm') or 0), int(r.get('vac_temp') or 0)
            vals = [
                float(r.get('basic_gp_sp') or 0), float(r.get('prov_pay_12m') or 0),
                float(r.get('inc_amt') or 0), float(r.get('hra') or 0),
                float(r.get('fma') or 0), float(r.get('honorarium') or 0),
                float(r.get('edu_allow') or 0), float(r.get('total_prov') or 0),
                float(r.get('da') or 0), float(r.get('cpf_gpf_nps') or 0),
                float(r.get('grand_total') or 0),
            ]
            tot[0] += sp; tot[1] += st; tot[2] += fp; tot[3] += vp; tot[4] += vt
            for k, v in enumerate(vals):
                tot[5 + k] += v
            rows.append([
                idx, r.get('post_name', ''), r.get('official_name', ''),
                sp, st, fp, vp, vt, r.get('pay_band', ''),
                *[f"{v:.2f}" for v in vals],
                r.get('retire_dt', ''), r.get('remarks', ''), r.get('ddo_dept_scheme', ''),
            ])
        rows.append([
            len(rows) + 1, 'Grand Total', '',
            tot[0], tot[1], tot[2], tot[3], tot[4], '',
            *[f"{v:.2f}" for v in tot[5:]], '', '', '',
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
            r.get('post_name', ''), r.get('official_name', ''),
            r.get('sanc_perm', 0), r.get('sanc_temp', 0),
            r.get('fill_perm', 0), r.get('fill_temp', 0),
            r.get('vac_perm', 0), r.get('vac_temp', 0),
            r.get('pay_band', ''), f"{float(r.get('basic_gp_sp') or 0):.2f}",
            f"{float(r.get('prov_pay_12m') or 0):.2f}", f"{float(r.get('inc_amt') or 0):.2f}",
            f"{float(r.get('hra') or 0):.2f}", f"{float(r.get('fma') or 0):.2f}",
            f"{float(r.get('honorarium') or 0):.2f}", f"{float(r.get('edu_allow') or 0):.2f}",
            f"{float(r.get('total_prov') or 0):.2f}", f"{float(r.get('da') or 0):.2f}",
            f"{float(r.get('cpf_gpf_nps') or 0):.2f}", f"{float(r.get('grand_total') or 0):.2f}",
            r.get('retire_dt', ''), r.get('remarks', ''), 0,
        ])
    return headers, rows


# ==============================================================================
# 9. SNE REPORTS & SNE REPORT CONSOLIDATED — ALL 6 EXACT LIVE PDF FORMATS
#    (Total Post, Fixed Medical Allowance, Vacant Post, Gratuity, LTC, Leave Encashment)
# ==============================================================================
def _count_to_words(n):
    n = int(n or 0)
    if n <= 0:
        return "Zero"
    words = re_eng._number_to_words(n).replace(" ONLY", "").strip()
    return words.title()


def fetch_sne_data(report_type, fin_id='', ddo_id='', dept_id='', anc_id=0):
    where, p = "WHERE 1=1", []
    if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
    if ddo_id: where += " AND M.FK_ddoid = ?"; p.append(ddo_id)
    if dept_id: where += " AND M.fk_deptid = ?"; p.append(dept_id)
    if safe_int(anc_id, 0): where += " AND M.Fk_ancid = ?"; p.append(safe_int(anc_id, 0))

    fin_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else ''
    if not fin_name:
        fin_name = DB.fetch_scalar("SELECT TOP 1 CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE active IN ('Y','1') ORDER BY date1 DESC") or '2026-2027'
    y1 = _parse_fy_years(fin_name)

    rt = (report_type or 'Vacant Post').strip()
    if rt == 'Total Post':
        rows = DB.fetch_all(f"""
            SELECT ISNULL(DS.designation, '') AS desig,
                   ISNULL(DT.PBGPNPASP, '') AS pay_band,
                   SUM(ISNULL(DT.SanctionedParmanent, 0) + ISNULL(DT.SanctionedTemporary, 0)) AS posts,
                   MAX(ISNULL(DT.remarks, '')) AS remarks
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
            {where} AND ISNULL(DS.designation, '') <> ''
            GROUP BY DS.designation, DT.PBGPNPASP
            ORDER BY MAX(ISNULL(DT.gradedetails, 0)) DESC, DS.designation ASC
        """, p)
        return fin_name, rows

    if rt == 'Fixed Medical Allowance':
        tot_fma = float(DB.fetch_scalar(f"""
            SELECT ISNULL(SUM(ISNULL(DT.FMA, 0)), 0)
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            {where}
        """, p) or 0.0)
        return fin_name, [{'name': 'Medical Re-imbursement', 'amount': tot_fma, 'remarks': 'Mentioned in the performa BM-3'}]

    if rt == 'Vacant Post':
        rows = DB.fetch_all(f"""
            SELECT ISNULL(DS.designation, '') AS desig,
                   SUM(ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0)) AS vac_cnt,
                   SUM(ISNULL(DT.ProvisionAmount, 0)) AS pay_npa,
                   SUM(ISNULL(DT.DA, 0)) AS ada,
                   SUM(ISNULL(DT.GPFNPS, 0)) AS gpf,
                   SUM(ISNULL(DT.GrandTotal, ISNULL(DT.ProvisionAmount,0) + ISNULL(DT.DA,0) + ISNULL(DT.GPFNPS,0))) AS total_amt,
                   MIN(DT.pk_GADetail) AS bm10_sr,
                   MAX(ISNULL(DT.remarks, '')) AS remarks
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
            {where} AND (ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0) > 0 OR LOWER(ISNULL(DT.remarks,'')) LIKE '%vacant%')
            GROUP BY DS.designation
            ORDER BY total_amt DESC, DS.designation ASC
        """, p)
        return fin_name, rows

    if rt in ('Gratuity', 'Leave Encashment'):
        rows = DB.fetch_all(f"""
            SELECT TOP 200 ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DS.designation, '') AS desig,
                   CONVERT(VARCHAR(10), DT.Retirement, 103) AS ret_dt,
                   ISNULL(DT.gradedetails, 0) AS pay_amt,
                   ISNULL(DT.DA, 0) AS da_yr,
                   DT.pk_GADetail AS bm10_sr
            FROM BMS_Bm10_Mst M
            INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
            LEFT JOIN SAL_Employee_Mst E ON DT.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
            {where} AND DT.Retirement IS NOT NULL
              AND DT.Retirement >= ? AND DT.Retirement <= ?
            ORDER BY DT.Retirement ASC, E.empname ASC
        """, p + [f"{y1}-04-01", f"{y1 + 1}-03-31"])
        return fin_name, rows

    # LTC
    rows = DB.fetch_all(f"""
        SELECT TOP 300 ISNULL(DS.designation, '') AS desig,
               CASE WHEN ISNULL(E.empname, '') <> '' THEN E.empname ELSE 'Vacant' END AS emp_name,
               ISNULL(DT.gradedetails, 0) AS pay_amt,
               ISNULL(DT.remarks, '') AS remarks
        FROM BMS_Bm10_Mst M
        INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
        LEFT JOIN SAL_Employee_Mst E ON DT.fk_empid = E.pk_empid
        LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
        {where} AND ISNULL(DS.designation, '') <> ''
        ORDER BY DS.designation ASC, DT.pk_GADetail ASC
    """, p)
    return fin_name, rows


def build_sne_report_pdf(report_type, fin_name, rows):
    f_reg, f_bold, f_arial_b = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20, rightMargin=20, topMargin=18, bottomMargin=24)
    pw = A4[0] - 40

    s_uni = _st('uni', f_arial_b, 12.2, TA_CENTER, 15)
    s_sub = _st('sub', f_bold, 9.5, TA_CENTER, 12.5)
    s_yr = _st('yr', f_bold, 8.5, TA_RIGHT, 11)
    s_th = _st('th', f_bold, 8, TA_CENTER, 10)
    s_td = _st('td', f_reg, 8, TA_LEFT, 10)
    s_td_c = _st('tdc', f_reg, 8, TA_CENTER, 10)
    s_td_r = _st('tdr', f_reg, 8, TA_RIGHT, 10)
    s_tot_r = _st('totr', f_bold, 8.2, TA_RIGHT, 10.5)
    s_tot_c = _st('totc', f_bold, 8.2, TA_CENTER, 10.5)
    s_sig_l = _st('sigl', f_reg, 8.5, TA_LEFT, 11)
    s_sig_r = _st('sigr', f_reg, 8.5, TA_RIGHT, 11)

    rt = (report_type or 'Vacant Post').strip()
    title_map = {
        'Total Post': f"Details of posts budget for the year {fin_name}",
        'Fixed Medical Allowance': "<u>DEMAND OF FUNDS UNDER FIXED MEDICAL REIMBURSEMENT &amp;<br/>FIXED MEDICAL ALLOWANCE</u>",
        'Vacant Post': "DEMAND OF FUNDS UNDER VACANT POSTS",
        'Gratuity': "<u>DEMAND OF FUNDS UNDER GRATUITY</u>",
        'LTC': "<u>DEMAND OF FUNDS UNDER LTC</u>",
        'Leave Encashment': "<u>DEMAND OF FUNDS UNDER LEAVE ENCASHMENT</u>",
    }
    sub_title = title_map.get(rt, f"<u>DEMAND OF FUNDS UNDER {xml_escape(rt.upper())}</u>")

    hdr = Table([[
        _logo_img(58, 58),
        [
            Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR", s_uni),
            Spacer(1, 8),
            Paragraph(sub_title, s_sub),
        ],
    ]], colWidths=[68, pw - 68])
    hdr.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))

    story = [hdr, Spacer(1, 6)]

    sigs = Table([[
        Paragraph("Signature of DDO", s_sig_l),
        Paragraph("Signature of Controlling Officer", s_sig_r),
    ]], colWidths=[pw * 0.5, pw * 0.5])
    sigs.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 36), ('LEFTPADDING', (0, 0), (0, 0), 30), ('RIGHTPADDING', (1, 0), (1, 0), 30)]))

    if rt == 'Total Post':
        rule = Table([['']], colWidths=[pw])
        rule.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.7, colors.black)]))
        story.append(rule)
        story.append(Spacer(1, 8))
        p_style = _st('tp', f_reg, 8.2, TA_LEFT, 11.5)
        for r in rows:
            cnt_w = _count_to_words(r.get('posts') or 1)
            pb = (r.get('pay_band') or '').strip()
            line = f"{cnt_w} {r.get('desig') or ''}" + (f" in Rs.{pb}" if pb else "")
            story.append(Paragraph(xml_escape(line), p_style))
            story.append(Spacer(1, 6))
        if not rows:
            story.append(Paragraph("No post records found for selected criteria.", p_style))
        story.append(sigs)
        doc.build(story)
        buf.seek(0)
        return buf

    story.append(Paragraph(f"Year-{xml_escape(str(fin_name))}", s_yr))
    story.append(Spacer(1, 4))

    if rt == 'Fixed Medical Allowance':
        tdata = [[Paragraph("Name of Official &amp; Designation", _st('thl', f_bold, 8, TA_LEFT, 10)), Paragraph("Amount (in Rs.)", s_th), Paragraph("Remarks", s_th)]]
        tot = 0.0
        for r in rows:
            amt = float(r.get('amount') or 0)
            tot += amt
            tdata.append([Paragraph(xml_escape(str(r.get('name') or '')), s_td), Paragraph(f"{amt:,.2f}", s_td_r), Paragraph(xml_escape(str(r.get('remarks') or '')), s_td_c)])
        tdata.append([Paragraph("Total", s_tot_r), Paragraph(f"{tot:,.2f}", s_tot_r), Paragraph("", s_td)])
        grid = Table(tdata, colWidths=[pw * 0.62, pw * 0.20, pw * 0.18], repeatRows=1)
    elif rt == 'Vacant Post':
        tdata = [
            [Paragraph("S.No.", s_th), Paragraph("Complete Nomenclature<br/>of post with pay scale", _st('thl', f_bold, 8, TA_LEFT, 10)),
             Paragraph(f"Funds demanded in SNE for &nbsp;{xml_escape(str(fin_name))}", s_th), '', '', '', '', ''],
            ['', '', Paragraph("Pay + NPA", s_th), Paragraph("ADA", s_th), Paragraph("GPF", s_th), Paragraph("Total", s_th),
             Paragraph("Sr. No.<br/>in Form<br/>BM 10", s_th), Paragraph("Remarks", s_th)],
        ]
        tp = ta = tg = tt = 0.0
        for i, r in enumerate(rows, 1):
            pv, av, gv, tv = float(r.get('pay_npa') or 0), float(r.get('ada') or 0), float(r.get('gpf') or 0), float(r.get('total_amt') or 0)
            tp += pv; ta += av; tg += gv; tt += tv
            nm = f"{r.get('desig') or ''} ({int(r.get('vac_cnt') or 1)})"
            tdata.append([
                Paragraph(str(i), s_td_c), Paragraph(xml_escape(nm), s_td),
                Paragraph(f"{pv:,.2f}", s_td_r), Paragraph(f"{av:,.2f}", s_td_r),
                Paragraph(f"{gv:,.2f}", s_td_r), Paragraph(f"{tv:,.2f}", s_tot_r),
                Paragraph(str(i), s_td_c), Paragraph(xml_escape(str(r.get('remarks') or '')), s_td),
            ])
        tdata.append([
            Paragraph('', s_td), Paragraph("Total", _st('totl', f_bold, 8.2, TA_LEFT, 10.5)),
            Paragraph(f"{tp:,.2f}", s_tot_r), Paragraph(f"{ta:,.2f}", s_tot_r),
            Paragraph(f"{tg:,.2f}", s_tot_r), Paragraph(f"{tt:,.2f}", s_tot_r),
            Paragraph('', s_td), Paragraph('', s_td),
        ])
        grid = Table(tdata, colWidths=[pw*0.06, pw*0.26, pw*0.14, pw*0.13, pw*0.12, pw*0.13, pw*0.08, pw*0.08], repeatRows=2)
    elif rt == 'Gratuity':
        tdata = [[
            Paragraph("S.No.", s_th), Paragraph("Name of Official &amp;<br/>Designation", s_th),
            Paragraph("Date of<br/>retirement", s_th), Paragraph("Pay", s_th), Paragraph("ADA", s_th),
            Paragraph("Exact Amount<br/>(in Rs.) @ ADA<br/>%", s_th), Paragraph("Sr. No.<br/>in Form<br/>BM 10", s_th), Paragraph("Remarks", s_th),
        ]]
        tot = 0.0
        for i, r in enumerate(rows, 1):
            pay = float(r.get('pay_amt') or 0)
            ada = round(pay * 0.65, 2)
            grat = min(2000000.0, round((pay + ada) * 16.5, 2))
            tot += grat
            nm = f"{r.get('emp_name') or ''}, {r.get('desig') or ''}".strip(', ')
            tdata.append([
                Paragraph(str(i), s_td_c), Paragraph(xml_escape(nm), s_td),
                Paragraph(xml_escape(str(r.get('ret_dt') or '')), s_td_c),
                Paragraph(f"{pay:,.2f}", s_td_r), Paragraph(f"{ada:,.2f}", s_td_r),
                Paragraph(f"{grat:,.2f}", s_td_r), Paragraph(str(r.get('bm10_sr') or i), s_td_c),
                Paragraph("As Mention<br/>BM-3", s_td_c),
            ])
        tdata.append([Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", s_tot_c), Paragraph(f"{tot:,.2f}", s_tot_r), Paragraph('', s_td), Paragraph('', s_td)])
        grid = Table(tdata, colWidths=[pw*0.06, pw*0.25, pw*0.12, pw*0.11, pw*0.10, pw*0.16, pw*0.09, pw*0.11], repeatRows=1)
    elif rt == 'Leave Encashment':
        tdata = [[
            Paragraph("S.No.", s_th), Paragraph("Name of Official &amp;<br/>Designation", s_th),
            Paragraph("Date of<br/>retirement", s_th), Paragraph("Pay", s_th), Paragraph("ADA", s_th),
            Paragraph("Amount in Rs.", s_th), Paragraph("Sr. No. in<br/>Form BM 10", s_th),
        ]]
        tot = 0.0
        for i, r in enumerate(rows, 1):
            pay = float(r.get('pay_amt') or 0)
            ada = round(pay * 0.75, 2)
            enc = round((pay + ada) * 10.0, 2)
            tot += enc
            nm = f"{r.get('emp_name') or ''}, {r.get('desig') or ''}".strip(', ')
            tdata.append([
                Paragraph(str(i), s_td_c), Paragraph(xml_escape(nm), s_td),
                Paragraph(xml_escape(str(r.get('ret_dt') or '')), s_td_c),
                Paragraph(f"{pay:,.2f}", s_td_r), Paragraph(f"{ada:,.2f}", s_td_r),
                Paragraph(f"{enc:,.2f}", s_td_r), Paragraph(str(r.get('bm10_sr') or i), s_td_c),
            ])
        tdata.append([Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", s_tot_c), Paragraph(f"{tot:,.2f}", s_tot_r), Paragraph('', s_td)])
        grid = Table(tdata, colWidths=[pw*0.07, pw*0.30, pw*0.13, pw*0.12, pw*0.11, pw*0.15, pw*0.12], repeatRows=1)
    else:  # LTC
        tdata = [[
            Paragraph("Sr.<br/>No", s_th), Paragraph("Designation", s_th), Paragraph("Name", s_th),
            Paragraph("Pay", s_th), Paragraph("ADA", s_th), Paragraph("Total", s_th), Paragraph("Remarks", s_th),
        ]]
        tp = ta = tt = 0.0
        for i, r in enumerate(rows, 1):
            nm = r.get('emp_name') or 'Vacant'
            is_vac = nm.lower() == 'vacant'
            pay = 0.0 if is_vac else float(r.get('pay_amt') or 0)
            ada = 0.0 if is_vac else round(pay * 0.17, 2)
            tot_v = round(pay + ada, 2)
            tp += pay; ta += ada; tt += tot_v
            rem = '-' if is_vac else (r.get('remarks') or '')
            tdata.append([
                Paragraph(str(i), s_td_c), Paragraph(xml_escape(str(r.get('desig') or '')), s_td),
                Paragraph(xml_escape(nm), s_td), Paragraph(f"{pay:,.2f}", s_td_r),
                Paragraph(f"{ada:,.2f}", s_td_r), Paragraph(f"{tot_v:,.2f}", s_td_r),
                Paragraph(xml_escape(rem), s_td_c),
            ])
        tdata.append([Paragraph('', s_td), Paragraph('', s_td), Paragraph("Total", _st('totl', f_bold, 8.2, TA_LEFT, 10.5)), Paragraph(f"{tp:,.2f}", s_tot_r), Paragraph(f"{ta:,.2f}", s_tot_r), Paragraph(f"{tt:,.2f}", s_tot_r), Paragraph('', s_td)])
        grid = Table(tdata, colWidths=[pw*0.06, pw*0.24, pw*0.18, pw*0.13, pw*0.12, pw*0.14, pw*0.13], repeatRows=1)

    tstyle = [
        ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]
    if rt == 'Vacant Post':
        tstyle.extend([('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)), ('SPAN', (2, 0), (7, 0))])
    grid.setStyle(TableStyle(tstyle))

    story.append(grid)
    story.append(sigs)
    doc.build(story)
    buf.seek(0)
    return buf

