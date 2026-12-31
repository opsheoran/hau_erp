"""
CCS HAU ERP — Exact Live Payroll Report Generators (PDF & Excel).
Matches bit-by-bit all 24 live downloaded reports from https://hauiums.in/:
  1. Monthly Salary Status Report & Monthly Arrear Status Report (Letter Portrait, clean rules, no logo)
  2. Post Details Report (A4 Portrait, logo, 10-col bordered grid)
  3. Gross Salary Class Wise Excel (ClassWiseSalary.xls exact structure)
  4. Bank Scroll PDF (7-col Salary & 6-col Arrear, per-bank page breaks, Certified/Verified/DDO footer)
     + Bank Transfer List Excel (BankFile.xls exact structure)
  5. Arrear Reports: Consolidated Other Arrear (A3 Landscape 2-tier grouped table),
     GPF Deduction Voucher (Arrear), Income Tax Arrear Voucher
  6. Deduction Vouchers & Schedules (all 11 live formats):
     GPF, NPS, CPF, Income Tax (with TAN), LIC (grouped multi-policy + emp subtotals),
     GSLIS, Licence Fee (with House No.), Loan/Advance Schedules (GPF Adv, Marriage Loan),
     Other Deduction Vouchers (Faculty Club, Community Centre, EWF, etc.)
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A3, A4, LETTER, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    Image,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.pdfgen import canvas as rl_canvas

from app.report_engine import _ensure_fonts, _logo_path, _number_to_words
import app.report_engine as re_mod


def _fonts():
    _ensure_fonts()
    return (
        re_mod.FONT_ARIAL,
        re_mod.FONT_ARIAL_B,
        re_mod.FONT_VERDANA,
        re_mod.FONT_VERDANA_B,
        re_mod.FONT_VERDANA_I,
    )


def _now_date_time():
    now = datetime.now()
    return f"{now.day}/{now.month}/{now.year}", now.strftime('%I:%M:%S%p').lstrip('0')


def _fmt_int(val):
    try:
        return str(int(round(float(val or 0))))
    except (TypeError, ValueError):
        return '0'


def _fmt_comma_int(val):
    try:
        return f"{int(round(float(val or 0))):,}"
    except (TypeError, ValueError):
        return '0'


def _fmt_dec(val, commas=False):
    try:
        v = float(val or 0)
        return f"{v:,.2f}" if commas else f"{v:.2f}"
    except (TypeError, ValueError):
        return '0.00'


def _draw_bottom_center_page_num(canvas, doc):
    f_ar, _, _, _, _ = _fonts()
    canvas.saveState()
    canvas.setFont(f_ar, 8.5)
    canvas.setFillColor(colors.black)
    canvas.drawCentredString(doc.pagesize[0] / 2.0, 18, str(doc.page))
    canvas.restoreState()


class _NumberedCanvas(rl_canvas.Canvas):
    """Draws 'Page X of Y' bottom-right (matching IT Arrear Report)."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        f_ar, _, _, _, _ = _fonts()
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.saveState()
            self.setFont(f_ar, 8.0)
            self.setFillColor(colors.black)
            w = self._pagesize[0]
            self.drawRightString(w - 24, 18, f"Page {self._pageNumber} of {num_pages}")
            self.restoreState()
            super().showPage()
        super().save()


class _CenteredPageOfCanvas(rl_canvas.Canvas):
    """Draws 'Page X of Y' bottom-center (matching Arrear BankStatement (1).pdf)."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        f_ar, _, _, _, _ = _fonts()
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.saveState()
            self.setFont(f_ar, 8.0)
            self.setFillColor(colors.black)
            w = self._pagesize[0]
            self.drawCentredString(w / 2.0, 18, f"Page {self._pageNumber} of {num_pages}")
            self.restoreState()
            super().showPage()
        super().save()


def _make_dt_table(st_dt_lbl, st_dt_val):
    d_str, t_str = _now_date_time()
    tbl = Table(
        [
            [Paragraph('Date', st_dt_lbl), Paragraph(d_str, st_dt_val)],
            [Paragraph('Time:', st_dt_lbl), Paragraph(t_str, st_dt_val)],
        ],
        colWidths=[28, 56],
    )
    tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 0.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 1),
        ('RIGHTPADDING', (0, 0), (-1, -1), 1),
    ]))
    return tbl


def _make_logo_header(usable_w, title_lines, show_datetime=True, logo_size=50, univ_fs=10.5):
    """Exact live A4/Letter portrait header: circular logo left, bold University + subtitles center, Date/Time right."""
    f_ar, f_arb, f_vd, f_vdb, f_vdi = _fonts()
    styles = getSampleStyleSheet()
    st_univ = ParagraphStyle('LVUniv', parent=styles['Normal'], fontName=f_vdb, fontSize=univ_fs, leading=univ_fs + 3.0, alignment=TA_CENTER, textColor=colors.black)
    st_t1 = ParagraphStyle('LVT1', parent=styles['Normal'], fontName=f_vdb, fontSize=9.2, leading=12.0, alignment=TA_CENTER, textColor=colors.black)
    st_t2 = ParagraphStyle('LVT2', parent=styles['Normal'], fontName=f_vd, fontSize=8.8, leading=11.5, alignment=TA_CENTER, textColor=colors.black)
    st_dt_l = ParagraphStyle('LVDtL', parent=styles['Normal'], fontName=f_vdb, fontSize=7.0, leading=9.0, alignment=TA_RIGHT, textColor=colors.black)
    st_dt_v = ParagraphStyle('LVDtV', parent=styles['Normal'], fontName=f_vdi, fontSize=7.0, leading=9.0, alignment=TA_LEFT, textColor=colors.black)

    lp = _logo_path()
    logo_cell = Image(lp, width=logo_size, height=logo_size) if os.path.isfile(lp) else ''
    mid = [Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ)]
    for idx, item in enumerate(title_lines):
        if isinstance(item, tuple):
            txt, is_bold = item
        else:
            txt, is_bold = item, (idx == 0)
        if txt:
            mid.append(Spacer(1, 2.5))
            mid.append(Paragraph(txt, st_t1 if is_bold else st_t2))

    dt_cell = _make_dt_table(st_dt_l, st_dt_v) if show_datetime else ''
    left_w = logo_size + 10
    right_w = 88 if show_datetime else 56
    mid_w = usable_w - left_w - right_w
    hdr = Table([[logo_cell, mid, dt_cell]], colWidths=[left_w, mid_w, right_w])
    hdr.setStyle(TableStyle([
        ('VALIGN', (0, 0), (0, 0), 'TOP'),
        ('VALIGN', (1, 0), (1, 0), 'MIDDLE'),
        ('VALIGN', (2, 0), (2, 0), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    return hdr


def _make_ctrl_scheme_bar(usable_w, controlling_office, scheme_name, extra_left=''):
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    styles = getSampleStyleSheet()
    st_l = ParagraphStyle('LVCSL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_LEFT, textColor=colors.black)
    st_r = ParagraphStyle('LVCSR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_RIGHT, textColor=colors.black)
    left_txt = f"<b>Controlling Office :</b> &nbsp;{xml_escape(str(controlling_office or ''))}"
    if extra_left:
        left_txt = extra_left + '<br/>' + left_txt
    right_txt = f"<b>Scheme :</b> {xml_escape(str(scheme_name or ''))}"
    t = Table([[Paragraph(left_txt, st_l), Paragraph(right_txt, st_r)]], colWidths=[usable_w * 0.56, usable_w * 0.44])
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    return t


# ==============================================================================
# 1. MONTHLY SALARY STATUS REPORT & MONTHLY ARREAR STATUS REPORT
# ==============================================================================
def build_monthly_status_pdf(rows, month_label, year, is_arrear=False):
    f_ar, f_arb, f_vd, f_vdb, f_vdi = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=18, rightMargin=18, topMargin=14, bottomMargin=14)
    usable_w = LETTER[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_univ = ParagraphStyle('MSUniv', parent=styles['Normal'], fontName=f_vdb, fontSize=10.0, leading=12.2, alignment=TA_CENTER)
    st_sub = ParagraphStyle('MSSub', parent=styles['Normal'], fontName=f_vdb, fontSize=8.6, leading=10.8, alignment=TA_CENTER)
    st_dt_l = ParagraphStyle('MSDtL', parent=styles['Normal'], fontName=f_vdb, fontSize=7.0, leading=9.0, alignment=TA_RIGHT)
    st_dt_v = ParagraphStyle('MSDtV', parent=styles['Normal'], fontName=f_vdi, fontSize=7.0, leading=9.0, alignment=TA_LEFT)

    st_th_l = ParagraphStyle('MSTHL', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.6, alignment=TA_LEFT)
    st_th_c = ParagraphStyle('MSTHC', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.6, alignment=TA_CENTER)
    st_th_r = ParagraphStyle('MSTHR', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.6, alignment=TA_RIGHT)
    st_td_l = ParagraphStyle('MSTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.2, leading=8.8, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('MSTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.2, leading=8.8, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('MSTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.2, leading=8.8, alignment=TA_RIGHT)
    st_gt_r = ParagraphStyle('MSGTR', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.8, alignment=TA_RIGHT)

    rpt_title = f"Monthly {'Arrear' if is_arrear else 'Salary'} Status Report of {month_label}-{year}"
    mid = [
        Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ),
        Spacer(1, 3),
        Paragraph(xml_escape(rpt_title), st_sub),
    ]
    dt_tbl = _make_dt_table(st_dt_l, st_dt_v)
    hdr = Table([['', mid, dt_tbl]], colWidths=[64, usable_w - 152, 88])
    hdr.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    elements = [hdr, Spacer(1, 8)]

    proc_lbl = 'Arrear Processed' if is_arrear else 'Salary Processed'
    col_w = [34, 38, 198, 76, 86, 88, usable_w - 520]
    data = [[
        Paragraph('S.No.', st_th_c),
        Paragraph('Code', st_th_l),
        Paragraph('DDO', st_th_l),
        Paragraph('Total Employee', st_th_r),
        Paragraph(proc_lbl, st_th_r),
        Paragraph('Amount Paid', st_th_r),
        Paragraph('Pending', st_th_r),
    ]]

    t_emp = t_proc = t_pend = 0
    t_amt = 0.0
    for idx, r in enumerate(rows, 1):
        te = int(r.get('total_emp') or 0)
        pr = int(r.get('processed') or 0)
        ap = float(r.get('amount_paid') or 0)
        pe = int(r.get('pending') if r.get('pending') is not None else max(0, te - pr))
        t_emp += te
        t_proc += pr
        t_amt += ap
        t_pend += pe
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('code') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('ddo') or '')), st_td_l),
            Paragraph(str(te), st_td_r),
            Paragraph(str(pr), st_td_r),
            Paragraph(f"{ap:.2f}", st_td_r),
            Paragraph(str(pe), st_td_r),
        ])

    data.append([
        '', '', Paragraph('<b>Grand Total:</b>', st_gt_r),
        Paragraph(f"<b>{t_emp}</b>", st_gt_r),
        Paragraph(f"<b>{t_proc}</b>", st_gt_r),
        Paragraph(f"<b>{t_amt:.2f}</b>", st_gt_r),
        Paragraph(f"<b>{t_pend}</b>", st_gt_r),
    ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    last_i = len(data) - 1
    tbl.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 1.0, colors.black),
        ('LINEBELOW', (0, 0), (-1, 0), 1.0, colors.black),
        ('LINEABOVE', (0, last_i), (-1, last_i), 1.0, colors.black),
        ('LINEBELOW', (0, last_i), (-1, last_i), 1.0, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 3.0),
        ('TOPPADDING', (0, 1), (-1, last_i - 1), 1.1),
        ('BOTTOMPADDING', (0, 1), (-1, last_i - 1), 1.1),
        ('TOPPADDING', (0, last_i), (-1, last_i), 3.5),
        ('BOTTOMPADDING', (0, last_i), (-1, last_i), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)
    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 2. POST DETAILS REPORT (Post Detail.pdf — A4 Portrait, 10-col bordered grid)
# ==============================================================================
def build_post_details_pdf(rows):
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=24)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('PDTH', parent=styles['Normal'], fontName=f_arb, fontSize=7.6, leading=9.2, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('PDTDL', parent=styles['Normal'], fontName=f_ar, fontSize=7.4, leading=9.0, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('PDTDC', parent=styles['Normal'], fontName=f_ar, fontSize=7.4, leading=9.0, alignment=TA_CENTER)
    st_tot_r = ParagraphStyle('PDTR', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=9.5, alignment=TA_RIGHT)
    st_tot_c = ParagraphStyle('PDTC', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=9.5, alignment=TA_CENTER)

    elements = [
        _make_logo_header(usable_w, [('Post Details', True)], show_datetime=True, logo_size=48, univ_fs=9.8),
        Spacer(1, 6),
    ]

    # 10 exact live columns: Sr.No | Controlling Officer | Department | Designation | Section | Specialization | Remarks | Total Post | Vacent | Temp
    col_w = [26, 84, 72, 68, 48, 58, 86, 42, 40, usable_w - 524]
    headers = ['Sr.No', 'Controlling Officer', 'Department', 'Designation', 'Section',
               'Specialization', 'Remarks', 'Total Post', 'Vacent', 'Temp']
    data = [[Paragraph(h, st_th) for h in headers]]

    tot_p = tot_v = tot_t = 0
    for idx, r in enumerate(rows, 1):
        tp = int(r.get('total_post') or 0)
        tv = int(r.get('vacent') or 0)
        tt = int(r.get('temp') or 0)
        tot_p += tp
        tot_v += tv
        tot_t += tt
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('controlling_officer') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('department') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('designation') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('section') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('specialization') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('remarks') or '')), st_td_l),
            Paragraph(str(tp), st_td_c),
            Paragraph(str(tv), st_td_c),
            Paragraph(str(tt), st_td_c),
        ])

    data.append([
        '', '', '', '', '', '', Paragraph('<b>Total :</b>', st_tot_r),
        Paragraph(f"<b>{tot_p:,.2f}</b>", st_tot_c),
        Paragraph(f"<b>{tot_v:,.2f}</b>", st_tot_c),
        Paragraph(f"<b>{tot_t:,.2f}</b>", st_tot_c),
    ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    last_i = len(data) - 1
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, last_i - 1), 0.5, colors.black),
        ('BOX', (0, 0), (-1, last_i), 0.7, colors.black),
        ('LINEABOVE', (0, last_i), (-1, last_i), 0.7, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
    ]))
    elements.append(tbl)
    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 3. GROSS SALARY CLASS WISE EXCEL (ClassWiseSalary.xls exact layout)
# ==============================================================================
def build_gross_classwise_excel(rows, from_m, from_y, to_m, to_y):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    f_title = Font(name='Arial', size=11, bold=True)
    f_hdr = Font(name='Arial', size=10, bold=True)
    f_val = Font(name='Arial', size=10)
    thin = Side(border_style='thin', color='000000')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws['A1'] = 'Haryana Agriculture University'
    ws['A1'].font = f_title
    ws['A3'] = f"Class Wise Gross Salary From {from_m} - {from_y} To {to_m} - {to_y}"
    ws['A3'].font = f_hdr

    headers = ['Class Name', 'No. Of Employees', 'Month', 'Year', 'Basic', 'DA', 'Gross Total']
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row=5, column=ci, value=h)
        c.font = f_hdr
        c.border = bdr
        c.alignment = Alignment(horizontal='center')

    r_idx = 6
    for r in rows:
        vals = [
            r.get('class_name') or '',
            int(r.get('emp_count') or 0),
            int(r.get('fk_monthId') or from_m or 0),
            int(r.get('fk_yearId') or from_y or 0),
            round(float(r.get('total_basic') or 0), 2),
            round(float(r.get('total_da') or 0), 2),
            round(float(r.get('total_gross') or 0), 2),
        ]
        for ci, v in enumerate(vals, 1):
            c = ws.cell(row=r_idx, column=ci, value=v)
            c.font = f_val
            c.border = bdr
            if ci >= 5:
                c.number_format = '0.00'
                c.alignment = Alignment(horizontal='right')
            elif ci in (2, 3, 4):
                c.alignment = Alignment(horizontal='center')
        r_idx += 1

    widths = [18, 18, 10, 10, 16, 16, 18]
    for ci, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = w

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


# ==============================================================================
# 4. BANK SCROLL PDF (Salary 7-col & Arrear 6-col) + BANK FILE EXCEL (BankFile.xls)
# ==============================================================================
def build_bank_scroll_pdf(rows, month_label, year, controlling_office='', scheme_name='', is_arrear=False):
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_bk = ParagraphStyle('BSBk', parent=styles['Normal'], fontName=f_vd, fontSize=8.5, leading=11.0, alignment=TA_LEFT)
    st_th = ParagraphStyle('BSTH', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.8, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('BSTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.8, leading=9.8, alignment=TA_LEFT)
    st_td_b = ParagraphStyle('BSTDB', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.8, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('BSTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.8, leading=9.8, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('BSTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.8, leading=9.8, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('BSTR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.2, alignment=TA_RIGHT)
    st_cert = ParagraphStyle('BSCert', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.5, alignment=TA_LEFT)
    st_ddo = ParagraphStyle('BSDDO', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)

    grouped = {}
    for r in rows:
        bname = r.get('bankname') or 'Cash / Cheque'
        grouped.setdefault(bname, []).append(r)

    if not grouped:
        grouped[''] = []

    elements = []
    bank_items = list(grouped.items())
    for bi, (bname, grp) in enumerate(bank_items):
        if bi > 0:
            elements.append(PageBreak())

        eff_ctrl = controlling_office or (grp[0].get('controlling_office') if grp else '')
        eff_sch = scheme_name or (grp[0].get('scheme_label') if grp else '')

        elements.append(_make_logo_header(
            usable_w,
            [
                (f"Bank List For The Month Of {month_label} - {year}", True),
                ('Bank Scroll', True),
            ],
            show_datetime=(not is_arrear),
            logo_size=50,
            univ_fs=9.8,
        ))
        elements.append(Spacer(1, 8))
        if is_arrear:
            st_ar_meta_l = ParagraphStyle('BSAML', parent=styles['Normal'], fontName=f_vd, fontSize=8.2, leading=10.5, alignment=TA_LEFT)
            st_ar_meta_r = ParagraphStyle('BSAMR', parent=styles['Normal'], fontName=f_vd, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)
            elements.append(Paragraph(f'<font name="{f_vdb}">Bank Name :</font> &nbsp;&nbsp;&nbsp;{xml_escape(str(bname))}', st_ar_meta_l))
            elements.append(Spacer(1, 4))
            cs_tbl = Table([[
                Paragraph(f'<font name="{f_vdb}">Controlling Office :</font> &nbsp;&nbsp;&nbsp;{xml_escape(str(eff_ctrl or ""))}', st_ar_meta_l),
                Paragraph(f'<font name="{f_vdb}">Scheme :</font> &nbsp;&nbsp;{xml_escape(str(eff_sch or ""))}', st_ar_meta_r),
            ]], colWidths=[usable_w * 0.58, usable_w * 0.42])
            cs_tbl.setStyle(TableStyle([
                ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            elements.append(cs_tbl)
        else:
            elements.append(Paragraph(f"Bank Name : &nbsp;&nbsp;{xml_escape(str(bname))}", st_bk))
            elements.append(Spacer(1, 4))
            elements.append(_make_ctrl_scheme_bar(usable_w, eff_ctrl, eff_sch))
        elements.append(Spacer(1, 2))

        bank_tot = 0.0
        if is_arrear:
            col_w = [34, 68, 174, 112, 86, usable_w - 474]
            data = [[
                Paragraph('Sr.No.', st_th),
                Paragraph('Emp Code', st_th),
                Paragraph('Name of the Employee', st_th),
                Paragraph('Bank A/C No.', st_th),
                Paragraph('IFSC Code', st_th),
                Paragraph('Amount', st_th),
            ]]
            for idx, r in enumerate(grp, 1):
                amt = float(r.get('net_pay') or 0)
                bank_tot += amt
                data.append([
                    Paragraph(str(idx), st_td_c),
                    Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
                    Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
                    Paragraph(xml_escape(str(r.get('bankacno') or '')), st_td_c),
                    Paragraph(xml_escape(str(r.get('ifsc_code') or '')), st_td_c),
                    Paragraph(f"{amt:,.2f}", st_td_r),
                ])
        else:
            col_w = [32, 62, 134, 88, 94, 72, usable_w - 482]
            data = [[
                Paragraph('S.No.', st_th),
                Paragraph('Emp Code', st_th),
                Paragraph('Name', st_th),
                Paragraph('GPF/CPF/NPS', st_th),
                Paragraph('Bank A/C No.', st_th),
                Paragraph('IFSC Code', st_th),
                Paragraph('Amount', st_th),
            ]]
            for idx, r in enumerate(grp, 1):
                amt = float(r.get('net_pay') or 0)
                bank_tot += amt
                data.append([
                    Paragraph(str(idx), st_td_c),
                    Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
                    Paragraph(xml_escape(str(r.get('empname') or '')), st_td_b),
                    Paragraph(xml_escape(str(r.get('pf_no') or '')), st_td_c),
                    Paragraph(xml_escape(str(r.get('bankacno') or '')), st_td_c),
                    Paragraph(xml_escape(str(r.get('ifsc_code') or '')), st_td_c),
                    Paragraph(f"{amt:.2f}", st_td_r),
                ])
            data.append(['', '', '', '', '', Paragraph('<b>Total :</b>', st_tot_r), Paragraph(f"<b>{bank_tot:,.2f}</b>", st_tot_r)])

        tbl = Table(data, colWidths=col_w, repeatRows=1)
        tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, 0), 4.0),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4.0),
            ('TOPPADDING', (0, 1), (-1, -1), 3.0),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
        ]))
        elements.append(tbl)
        elements.append(Spacer(1, 6 if is_arrear else 10))

        if is_arrear:
            # Exact Arrear BankStatement (1).pdf footer: unboxed Total aligned with Certified line, Verified For Rs. : Rs. on next line
            ft1 = Table([[
                Paragraph('Certified that all the Account No. are checked and found correct.', st_cert),
                Paragraph('<b>Total</b>', st_tot_r),
                Paragraph(f"<b>{bank_tot:,.2f}</b>", st_tot_r),
            ]], colWidths=[usable_w - 170, 84, 86])
            ft1.setStyle(TableStyle([
                ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            ft2 = Table([[
                '',
                Paragraph('<b>Verified For Rs. : Rs.</b>', st_tot_r),
                Paragraph(f"<b>{bank_tot:,.2f}</b>", st_tot_r),
            ]], colWidths=[usable_w - 220, 134, 86])
            ft2.setStyle(TableStyle([
                ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            elements.append(ft1)
            elements.append(ft2)
            elements.append(Spacer(1, 36))
            elements.append(Table([['', Paragraph('<b>DDO</b>', st_ddo)]], colWidths=[usable_w * 0.72, usable_w * 0.28]))
        else:
            ver_txt = f"<b>Verified For Rs. :</b> &nbsp;&nbsp;<b>{bank_tot:,.2f}</b>"
            ft = Table(
                [[Paragraph('Certified that all the Account No. are checked and found correct.', st_cert),
                  Paragraph(ver_txt, st_tot_r)]],
                colWidths=[usable_w * 0.62, usable_w * 0.38],
            )
            ft.setStyle(TableStyle([
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ]))
            elements.append(ft)
            elements.append(Spacer(1, 40))
            elements.append(Table([['', Paragraph('<b>DDO</b>', st_ddo)]], colWidths=[usable_w * 0.72, usable_w * 0.28]))

    if is_arrear:
        doc.build(elements, canvasmaker=_CenteredPageOfCanvas)
    else:
        doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


def build_bank_file_excel(rows, month_label, year):
    """Exact match to live BankFile.xls."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    f_title = Font(name='Arial', size=11, bold=True)
    f_hdr = Font(name='Arial', size=10, bold=True)
    f_val = Font(name='Arial', size=10)
    thin = Side(border_style='thin', color='000000')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws['D2'] = 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR'
    ws['D2'].font = f_title
    ws['D3'] = f"Bank Transfer List For The Month of  {month_label} -{year}"
    ws['D3'].font = f_hdr

    headers = ['S.No.', 'Emp Code', 'Name', 'GPF/CPF/NPS', 'Account No.', 'IFSC Code', 'Amount']
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row=6, column=ci, value=h)
        c.font = f_hdr
        c.border = bdr
        c.alignment = Alignment(horizontal='center')

    grouped = {}
    for r in rows:
        grouped.setdefault(r.get('bankname') or 'Cash / Cheque', []).append(r)

    r_idx = 7
    for bname, grp in grouped.items():
        c1 = ws.cell(row=r_idx, column=1, value='Bank Name : ')
        c2 = ws.cell(row=r_idx, column=2, value=bname)
        c1.font = f_hdr
        c2.font = f_hdr
        r_idx += 1
        for sno, r in enumerate(grp, 1):
            vals = [
                sno,
                str(r.get('empcode') or ''),
                str(r.get('empname') or ''),
                str(r.get('pf_no') or ''),
                str(r.get('bankacno') or ''),
                str(r.get('ifsc_code') or ''),
                int(round(float(r.get('net_pay') or 0))),
            ]
            for ci, v in enumerate(vals, 1):
                c = ws.cell(row=r_idx, column=ci, value=v)
                c.font = f_val
                c.border = bdr
                if ci == 7:
                    c.alignment = Alignment(horizontal='right')
                elif ci in (1, 2, 4, 5, 6):
                    c.alignment = Alignment(horizontal='center')
            r_idx += 1

    widths = [14, 14, 24, 18, 20, 16, 14]
    for ci, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = w

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


# ==============================================================================
# 5. ARREAR REPORTS (Consolidated_Arrear_Report.pdf, GPF_Report.pdf, IT_Arrear_Report.pdf)
# ==============================================================================
def build_arrear_consolidated_pdf(rows, meta):
    """Exact match to Consolidated_Arrear_Report.pdf (A3 Landscape 1190x842, 23 columns, 2-tier header)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    ps = landscape(A3)
    doc = SimpleDocTemplate(buf, pagesize=ps, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=24)
    usable_w = ps[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('ACTH', parent=styles['Normal'], fontName=f_arb, fontSize=7.4, leading=8.8, alignment=TA_CENTER)
    st_td_c = ParagraphStyle('ACTDC', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('ACTDL', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('ACTDR', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('ACTR', parent=styles['Normal'], fontName=f_arb, fontSize=7.4, leading=9.0, alignment=TA_RIGHT)
    st_tot_l = ParagraphStyle('ACTL', parent=styles['Normal'], fontName=f_arb, fontSize=7.4, leading=9.0, alignment=TA_LEFT)

    arrear_type_lbl = meta.get('arrear_type_label') or 'Other Arrear'
    reason_lbl = meta.get('arrear_reason') or ''
    sub_title = f"Consolidated {arrear_type_lbl}" + (f" - {reason_lbl}" if reason_lbl else '')

    elements = [
        _make_logo_header(usable_w, [(sub_title, True)], show_datetime=False, logo_size=48, univ_fs=11.0),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 4),
    ]

    # 23 exact columns
    col_w = [
        26, 76, 54,                  # SNo, Emp Name, Period
        46, 36, 48,                  # To be paid: Pay, ADA, Total
        46, 36, 48,                  # Already Paid: Pay, ADA, Total
        44, 34, 34, 46,              # Difference: Pay, ADA, Rec, Total
        42, 34, 34,                  # To Be Deduct: GPF, CPF, NPS
        42, 34, 34,                  # Already: GPF, CPF, NPS
        42, 34, 34,                  # Difference: GPF, CPF, NPS
        44, 44, 48, usable_w - 1060  # IT, Recovery, Total Ded, NetPay
    ]
    # Note: 26 columns total! Let's verify exact count:
    # 3 (SNo, EmpName, Period) + 3 (To be paid) + 3 (Already Paid) + 4 (Diff: Pay,ADA,Rec,Total)
    # + 3 (ToBeDed) + 3 (AlreadyDed) + 3 (DiffDed) + 4 (IT, Recovery, TotDed, NetPay) = 26 cols!
    total_fixed = sum(col_w[:-1])
    col_w[-1] = usable_w - total_fixed

    row0 = [
        Paragraph('SNo.', st_th),
        Paragraph('Employee<br/>Name', st_th),
        Paragraph('Period', st_th),
        Paragraph('To be paid', st_th), '', '',
        Paragraph('Already Paid', st_th), '', '',
        Paragraph('Difference', st_th), '', '', '',
        Paragraph('To Be Deduct', st_th), '', '',
        Paragraph('Already', st_th), '', '',
        Paragraph('Difference', st_th), '', '',
        Paragraph('Income<br/>Tax', st_th),
        Paragraph('Recovery', st_th),
        Paragraph('Total<br/>Deduction', st_th),
        Paragraph('NetPay', st_th),
    ]
    row1 = [
        '', '', '',
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Total', st_th),
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Total', st_th),
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Rec', st_th), Paragraph('Total', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        '', '', '', '',
    ]

    data = [row0, row1]
    tstyle = [
        ('GRID', (0, 0), (-1, 1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('SPAN', (0, 0), (0, 1)),
        ('SPAN', (1, 0), (1, 1)),
        ('SPAN', (2, 0), (2, 1)),
        ('SPAN', (3, 0), (5, 0)),
        ('SPAN', (6, 0), (8, 0)),
        ('SPAN', (9, 0), (12, 0)),
        ('SPAN', (13, 0), (15, 0)),
        ('SPAN', (16, 0), (18, 0)),
        ('SPAN', (19, 0), (21, 0)),
        ('SPAN', (22, 0), (22, 1)),
        ('SPAN', (23, 0), (23, 1)),
        ('SPAN', (24, 0), (24, 1)),
        ('SPAN', (25, 0), (25, 1)),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
    ]

    gt = [0.0] * 23
    for idx, r in enumerate(rows, 1):
        vals = [
            float(r.get('due_pay') or 0), float(r.get('due_ada') or 0), float(r.get('due_tot') or 0),
            float(r.get('drawn_pay') or 0), float(r.get('drawn_ada') or 0), float(r.get('drawn_tot') or 0),
            float(r.get('diff_pay') or 0), float(r.get('diff_ada') or 0), float(r.get('diff_rec') or 0), float(r.get('diff_tot') or 0),
            float(r.get('due_gpf') or 0), float(r.get('due_cpf') or 0), float(r.get('due_nps') or 0),
            float(r.get('drawn_gpf') or 0), float(r.get('drawn_cpf') or 0), float(r.get('drawn_nps') or 0),
            float(r.get('diff_gpf') or 0), float(r.get('diff_cpf') or 0), float(r.get('diff_nps') or 0),
            float(r.get('it_amt') or 0), float(r.get('recovery_amt') or 0), float(r.get('total_ded') or 0), float(r.get('net_pay') or 0),
        ]
        for vi, v in enumerate(vals):
            gt[vi] += v
        ri = len(data)
        data.append(
            [
                Paragraph(str(idx), st_td_c),
                Paragraph(f"{xml_escape(str(r.get('empcode') or ''))} ,<br/>{xml_escape(str(r.get('empname') or ''))}", st_td_l),
                Paragraph(xml_escape(str(r.get('period_str') or '')), st_td_c),
            ]
            + [Paragraph(_fmt_comma_int(v), st_td_r) for v in vals[:-1]]
            + [Paragraph(_fmt_int(vals[-1]), st_td_r)]
        )
        tstyle.append(('GRID', (0, ri), (-1, ri), 0.5, colors.black))
        # Per-employee Total row (matches live!)
        tri = len(data)
        data.append(
            ['', '', Paragraph('<b>Total</b>', st_tot_l)]
            + [Paragraph(_fmt_int(v), st_td_r) for v in vals]
        )
        tstyle.append(('GRID', (0, tri), (-1, tri), 0.5, colors.black))

    gt_ri = len(data)
    data.append(
        ['', '', Paragraph('<b>Grand Total</b>', st_tot_l)]
        + [Paragraph(f"<b>{_fmt_int(v)}</b>", st_tot_r) for v in gt]
    )
    tstyle.append(('LINEABOVE', (0, gt_ri), (-1, gt_ri), 0.8, colors.black))
    tstyle.append(('LINEBELOW', (0, gt_ri), (-1, gt_ri), 0.8, colors.black))

    tbl = Table(data, colWidths=col_w, repeatRows=2)
    tbl.setStyle(TableStyle(tstyle))
    elements.append(tbl)
    elements.append(Spacer(1, 8))

    net_total = gt[-1]
    st_pass = ParagraphStyle('ACPass', parent=styles['Normal'], fontName=f_vdb, fontSize=8.5, leading=11.0, alignment=TA_RIGHT)
    elements.append(Paragraph(f"Passed for payment of : &nbsp;&nbsp;&nbsp;&nbsp; {net_total:,.2f}", st_pass))
    elements.append(Spacer(1, 4))
    elements.append(Paragraph(xml_escape(_number_to_words(net_total)), st_pass))

    doc.build(elements)
    buf.seek(0)
    return buf


def build_arrear_it_pdf(rows, meta):
    """Exact match to IT_Arrear_Report.pdf (A4 Portrait, 6 cols, Page X of Y)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('AITH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('AITDL', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('AITDC', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('AITDR', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('AITR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)

    m_title = str(meta.get('month_label') or '').title()
    yr = str(meta.get('year') or '')
    bill_id_txt = meta.get('account_bill_id') or ''

    elements = [
        _make_logo_header(
            usable_w,
            [
                (f"Income Tax Arrear for the month of {m_title},{yr}", True),
                (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id_txt)}", False),
            ],
            show_datetime=False,
            logo_size=48,
            univ_fs=9.8,
        ),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 4),
    ]

    col_w = [36, 78, 146, 126, 94, usable_w - 480]
    data = [[
        Paragraph('S.No.', st_th),
        Paragraph('Employee Code', st_th),
        Paragraph('Employee Name', st_th),
        Paragraph('Designation', st_th),
        Paragraph('PAN', st_th),
        Paragraph('Amount', st_th),
    ]]
    tot = 0.0
    for idx, r in enumerate(rows, 1):
        amt = float(r.get('it_amt') or 0)
        tot += amt
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('designation') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('panno') or '')), st_td_c),
            Paragraph(f"{amt:,.2f}", st_td_r),
        ])
    data.append(['', '', '', '', Paragraph('<b>TOTAL</b>', st_tot_r), Paragraph(f"<b>{tot:,.2f}</b>", st_tot_r)])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)
    elements.append(Spacer(1, 14))
    elements.append(Paragraph(f"<b>Passed For Rs. {tot:,.2f}.</b>", st_tot_r))
    elements.append(Spacer(1, 36))
    elements.append(Paragraph('<b>DDO</b>', st_tot_r))

    doc.build(elements, canvasmaker=_NumberedCanvas)
    buf.seek(0)
    return buf


# ==============================================================================
# 6. ALL 11 DEDUCTION VOUCHERS & SCHEDULES (GPF, NPS, CPF, IT, LIC, GSLIS,
#    LICENCE FEE, LOAN/ADVANCE SCHEDULES, OTHER DEDUCTION VOUCHERS)
# ==============================================================================
def build_gpf_voucher_pdf(rows, meta, pf_label='GPF'):
    """Matches GPF DEDUCTION VOUCHER.pdf, ExportedReport (6).pdf, and GPF_Report.pdf (Arrear)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('GPFTH', parent=styles['Normal'], fontName=f_vdb, fontSize=7.6, leading=9.4, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('GPFTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('GPFTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('GPFTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('GPFTR', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.8, alignment=TA_RIGHT)
    st_bud_l = ParagraphStyle('GPFBL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=11.0, alignment=TA_RIGHT)
    st_bud_v = ParagraphStyle('GPFBV', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=11.0, alignment=TA_LEFT)

    m_lbl = meta.get('month_label') or ''
    yr = meta.get('year') or ''
    bill_id = meta.get('account_bill_id') or ''
    is_arr = bool(meta.get('is_arrear'))

    elements = [
        _make_logo_header(
            usable_w,
            [
                (f"{pf_label} DEDUCTION VOUCHER", True),
                (f"{pf_label} Deduction Voucher For {m_lbl} - {yr}", False),
                (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
            ],
            show_datetime=(not is_arr),
            logo_size=50,
            univ_fs=9.6,
        ),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 2),
    ]

    col_w = [28, 56, 126, 48, 48, 48, 48, 52, 50, usable_w - 504]
    h_adv = 'ADV' if is_arr else f'{pf_label} Adv.'
    h_sub = 'SUB' if is_arr else f'{pf_label} Sub.'
    h_opt = 'OPT.' if is_arr else f'{pf_label} Opt.'
    h_pen = 'Pension' if pf_label == 'GPF' else 'Contrib.'
    data = [[
        Paragraph('S.No.', st_th),
        Paragraph('Employee<br/>Code' if is_arr else 'Emp Code', st_th),
        Paragraph('Name', st_th),
        Paragraph(f'{pf_label} No.', st_th),
        Paragraph(h_adv, st_th),
        Paragraph(h_sub, st_th),
        Paragraph(h_opt, st_th),
        Paragraph('Total', st_th),
        Paragraph(h_pen, st_th),
        Paragraph('Total', st_th),
    ]]

    s_adv = s_sub = s_opt = s_t1 = s_pen = s_t2 = 0.0
    for idx, r in enumerate(rows, 1):
        adv = float(r.get('pf_adv') or 0)
        sub = float(r.get('pf_sub') or 0)
        opt = float(r.get('pf_opt') or 0)
        t1 = adv + sub + opt
        pen = float(r.get('pf_contrib') or 0)
        t2 = t1 + pen
        s_adv += adv; s_sub += sub; s_opt += opt; s_t1 += t1; s_pen += pen; s_t2 += t2
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('pf_no') or '')), st_td_c),
            Paragraph(_fmt_int(adv), st_td_r),
            Paragraph(_fmt_int(sub), st_td_r),
            Paragraph(_fmt_int(opt), st_td_r),
            Paragraph(_fmt_int(t1), st_td_r),
            Paragraph(_fmt_int(pen), st_td_r),
            Paragraph(_fmt_int(t2), st_td_r),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 4.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 4.0),
        ('TOPPADDING', (0, 1), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
    ]))
    elements.append(tbl)

    # Grand Total row directly below grid (matching live GPF DEDUCTION VOUCHER.pdf p.2)
    gt_tbl = Table(
        [[
            '', '', Paragraph('<b>Grand Total :</b>', st_tot_r), '',
            Paragraph(f"<b>{_fmt_int(s_adv)}</b>", st_tot_r),
            Paragraph(f"<b>{_fmt_int(s_sub)}</b>", st_tot_r),
            Paragraph(f"<b>{_fmt_int(s_opt)}</b>", st_tot_r),
            Paragraph(f"<b>{_fmt_int(s_t1)}</b>", st_tot_r),
            Paragraph(f"<b>{_fmt_int(s_pen)}</b>", st_tot_r),
            Paragraph(f"<b>{_fmt_int(s_t2)}</b>", st_tot_r),
        ]],
        colWidths=col_w,
    )
    gt_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
    ]))
    elements.append(gt_tbl)
    elements.append(Spacer(1, 6))

    passed_str = f"Passed For Rs. {s_t2:,.0f}" if is_arr else f"Passed For Rs. {s_t2:,.2f}"
    bud_rows = [
        [Paragraph(f"Total Budget of {pf_label} =", st_bud_l), Paragraph('', st_bud_v), Paragraph('', st_tot_r)],
        [Paragraph('Current Expenditure =', st_bud_l), Paragraph('', st_bud_v), Paragraph(f"<b>{passed_str}</b>", st_tot_r)],
        [Paragraph('Previous Expenditure =', st_bud_l), Paragraph('', st_bud_v), Paragraph('', st_tot_r)],
        [Paragraph('Upto Date Expenditure =', st_bud_l), Paragraph('', st_bud_v), Paragraph('', st_tot_r)],
        [Paragraph('Balance Budget =', st_bud_l), Paragraph('', st_bud_v), Paragraph('', st_tot_r)],
    ]
    bt = Table(bud_rows, colWidths=[142, 160, usable_w - 302])
    bt.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
    elements.append(bt)
    elements.append(Spacer(1, 14))

    fav_tbl = Table(
        [[
            Paragraph('<b>Cheque In Favour Of :</b>', st_bud_l),
            Paragraph('Comptroller, CCS HAU, Hisar', st_bud_v),
            Paragraph('<b>DDO</b>', st_tot_r),
        ]],
        colWidths=[142, 260, usable_w - 402],
    )
    elements.append(fav_tbl)

    doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


def build_nps_voucher_pdf(rows, meta):
    """Exact match to NPS DEDUCTION VOUCHER.pdf (8 cols)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('NPSTH', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.6, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('NPSTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('NPSTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('NPSTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.4, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('NPSTR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)

    m_lbl = meta.get('month_label') or ''
    yr = meta.get('year') or ''
    bill_id = meta.get('account_bill_id') or ''

    elements = [
        _make_logo_header(
            usable_w,
            [
                ('NPS DEDUCTION VOUCHER', True),
                (f"NPS Deduction Voucher For {m_lbl} - {yr}", False),
                (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
            ],
            show_datetime=True,
            logo_size=50,
            univ_fs=9.6,
        ),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 2),
    ]

    col_w = [30, 62, 130, 66, 86, 64, 64, usable_w - 502]
    data = [[
        Paragraph('S.No.', st_th),
        Paragraph('Emp Code', st_th),
        Paragraph('Name', st_th),
        Paragraph('Monthly Pay', st_th),
        Paragraph('NPS No.', st_th),
        Paragraph('Subscription', st_th),
        Paragraph('Contribution', st_th),
        Paragraph('Total', st_th),
    ]]

    s_sub = s_con = s_tot = 0.0
    for idx, r in enumerate(rows, 1):
        sub = float(r.get('pf_sub') or 0)
        con = float(r.get('pf_contrib') or 0)
        tot = sub + con
        s_sub += sub; s_con += con; s_tot += tot
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
            Paragraph('', st_td_r),
            Paragraph(xml_escape(str(r.get('pf_no') or '')), st_td_c),
            Paragraph(_fmt_int(sub), st_td_r),
            Paragraph(_fmt_int(con), st_td_r),
            Paragraph(_fmt_int(tot), st_td_r),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 4.0),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 4.0),
        ('TOPPADDING', (0, 1), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
    ]))
    elements.append(tbl)
    elements.append(Table(
        [['', '', Paragraph('<b>Grand Total :</b>', st_tot_r), '', '',
          Paragraph(f"<b>{_fmt_int(s_sub)}</b>", st_tot_r),
          Paragraph(f"<b>{_fmt_int(s_con)}</b>", st_tot_r),
          Paragraph(f"<b>{_fmt_int(s_tot)}</b>", st_tot_r)]],
        colWidths=col_w,
    ))
    elements.append(Spacer(1, 14))
    elements.append(Paragraph(f"<b>Passed For Rs. {s_tot:,.2f}</b>", st_tot_r))
    elements.append(Spacer(1, 22))
    elements.append(Paragraph('<b>DDO</b>', st_tot_r))

    doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


def build_it_deduction_bill_pdf(rows, meta):
    """Exact match to INCOME TAX DEDUCTION BILL.pdf (6 cols + TAN)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('ITTH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('ITTDL', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('ITTDC', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('ITTDR', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('ITTR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)
    st_tot_l = ParagraphStyle('ITTL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_LEFT)

    m_lbl = meta.get('month_label') or ''
    yr = meta.get('year') or ''
    bill_id = meta.get('account_bill_id') or ''
    tan_no = meta.get('tan_no') or ''

    elements = [
        _make_logo_header(
            usable_w,
            [
                ('INCOME TAX DEDUCTION BILL', True),
                (f"TAX Deduction Bill For {m_lbl} - {yr}", False),
                (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
            ],
            show_datetime=False,
            logo_size=50,
            univ_fs=9.8,
        ),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
    ]
    if tan_no:
        elements.append(Paragraph(f"<b>TAN :</b> &nbsp;{xml_escape(str(tan_no))}", st_tot_l))
        elements.append(Spacer(1, 4))

    col_w = [34, 68, 148, 108, 96, usable_w - 454]
    data = [[
        Paragraph('S.No.', st_th),
        Paragraph('Emp Code', st_th),
        Paragraph('Name', st_th),
        Paragraph('CPF/GPF/NPS No', st_th),
        Paragraph('Amount', st_th),
        Paragraph('PANNO', st_th),
    ]]
    tot = 0.0
    for idx, r in enumerate(rows, 1):
        amt = float(r.get('amount') or 0)
        tot += amt
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
            Paragraph(xml_escape(str(r.get('pf_no') or '')), st_td_c),
            Paragraph(f"{amt:,.2f}", st_td_r),
            Paragraph(xml_escape(str(r.get('ref_no') or '')), st_td_c),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.8),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)
    elements.append(Table(
        [['', '', '', Paragraph('<b>Grand Total :</b>', st_tot_r), Paragraph(f"<b>{_fmt_int(tot)}</b>", st_tot_r), '']],
        colWidths=col_w,
    ))
    elements.append(Spacer(1, 10))
    elements.append(Table(
        [[Paragraph('<b>Cheque In Favour OF</b>', st_tot_l), Paragraph(f"<b>Passed For the Payment Of Rs. {tot:,.2f}</b>", st_tot_r)]],
        colWidths=[usable_w * 0.45, usable_w * 0.55],
    ))
    elements.append(Spacer(1, 34))
    elements.append(Table(
        [[Paragraph('<b>DDO</b>', st_tot_l), Paragraph('<b>DDO</b>', st_tot_r)]],
        colWidths=[usable_w * 0.5, usable_w * 0.5],
    ))

    doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


def build_lic_voucher_pdf(rows, meta):
    """Exact match to LIC Deduction Voucher.pdf (6 cols grouped by employee with multi-policy rows + employee total row)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('LICTH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('LICTDL', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('LICTDC', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('LICTDR', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('LICTR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)

    m_lbl = meta.get('month_label') or ''
    yr = meta.get('year') or ''
    bill_id = meta.get('account_bill_id') or ''

    elements = [
        _make_logo_header(
            usable_w,
            [
                ('LIC Deduction Voucher', True),
                (f"LIC Deduction For {m_lbl} - {yr}", False),
                (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
            ],
            show_datetime=False,
            logo_size=50,
            univ_fs=9.8,
        ),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 2),
    ]

    # Group policies per employee preserving order
    emp_groups = []
    seen = {}
    for r in rows:
        key = (r.get('empcode') or '', r.get('empname') or '')
        if key not in seen:
            seen[key] = []
            emp_groups.append((key, seen[key]))
        seen[key].append(r)

    col_w = [36, 76, 174, 96, 86, usable_w - 468]
    data = [[
        Paragraph('S.No.', st_th),
        Paragraph('Emp Code', st_th),
        Paragraph('Name', st_th),
        Paragraph('Policy No.', st_th),
        Paragraph('Inst. Amount', st_th),
        Paragraph('Total', st_th),
    ]]
    grand_tot = 0.0
    for idx, ((ec, en), grp) in enumerate(emp_groups, 1):
        emp_tot = 0.0
        for pi, pr in enumerate(grp):
            amt = float(pr.get('amount') or 0)
            emp_tot += amt
            data.append([
                Paragraph(str(idx), st_td_c) if pi == 0 else '',
                Paragraph(xml_escape(str(ec)), st_td_c) if pi == 0 else '',
                Paragraph(xml_escape(str(en)), st_td_l) if pi == 0 else '',
                Paragraph(xml_escape(str(pr.get('ref_no') or '0')), st_td_c),
                Paragraph(_fmt_int(amt), st_td_r),
                '',
            ])
        grand_tot += emp_tot
        data.append(['', '', '', '', '', Paragraph(f"<b>{_fmt_int(emp_tot)}</b>", st_tot_r)])

    data.append(['', '', '', '', Paragraph('<b>Total</b>', st_tot_r), Paragraph(f"<b>{_fmt_int(grand_tot)}</b>", st_tot_r)])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)

    doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


def build_five_col_deduction_pdf(rows, meta, mode='OTHER'):
    """
    Matches all 5-column live deduction vouchers & schedules:
      - mode='GSLIS': S.No. | Emp Code | Name | Policy No. | Inst. Amount
      - mode='LICENCE': S.No. | Emp Code | Name | House No. | Amount
      - mode='LOAN': S.No. | Code | Name | Designation | Ins Amt.
                     (GPF Advance Schedule.pdf, Marriage Loan Schedule.pdf)
      - mode='OTHER': S.No. | Emp Code | Name | Designation | Amount
                      (Faculty Club, Community Centre, Employee Welfare Fund Deduction Vouchers)
    """
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('F5TH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('F5TDL', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('F5TDC', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('F5TDR', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('F5TR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_RIGHT)
    st_tot_l = ParagraphStyle('F5TL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_LEFT)

    head_name = meta.get('head_name') or 'Deduction'
    m_lbl = meta.get('month_label') or ''
    yr = meta.get('year') or ''
    bill_id = meta.get('account_bill_id') or ''

    if mode == 'LOAN':
        title_lines = [
            (f"{head_name} Schedule For The Month Of {m_lbl} - {yr}", True),
            (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
        ]
        hdrs = ['S.No.', 'Code', 'Name', 'Designation', 'Ins Amt.']
        col_w = [36, 72, 168, 178, usable_w - 454]
    elif mode == 'GSLIS':
        title_lines = [
            ('GSLIS Deduction Voucher', True),
            (f"GSLIS Deduction For {m_lbl} - {yr}", False),
            (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
        ]
        hdrs = ['S.No.', 'Emp Code', 'Name', 'Policy No.', 'Inst. Amount']
        col_w = [36, 76, 198, 134, usable_w - 444]
    elif mode == 'LICENCE':
        title_lines = [
            ('Licence Fee Deduction Voucher', True),
            (f"Licence Fee Deduction For {m_lbl} - {yr}", False),
            (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
        ]
        hdrs = ['S.No.', 'Emp Code', 'Name', 'House No.', 'Amount']
        col_w = [36, 76, 198, 134, usable_w - 444]
    else:
        title_lines = [
            (f"{head_name} Deduction Voucher", True),
            (f"{head_name} Deduction For {m_lbl} - {yr}", False),
            (f"<b>Account Bill Id :</b> &nbsp;{xml_escape(bill_id)}", False),
        ]
        hdrs = ['S.No.', 'Emp Code', 'Name', 'Designation', 'Amount']
        col_w = [36, 74, 178, 168, usable_w - 456]

    elements = [
        _make_logo_header(usable_w, title_lines, show_datetime=False, logo_size=50, univ_fs=9.8),
        Spacer(1, 6),
        _make_ctrl_scheme_bar(usable_w, meta.get('controlling_office', ''), meta.get('scheme_label', '')),
        Spacer(1, 2),
    ]

    data = [[Paragraph(h, st_th) for h in hdrs]]
    tot = 0.0
    for idx, r in enumerate(rows, 1):
        amt = float(r.get('amount') or 0)
        tot += amt
        if mode == 'GSLIS':
            col4 = str(r.get('ref_no') or '')
        elif mode == 'LICENCE':
            col4 = str(r.get('house_no') or '')
        else:
            col4 = str(r.get('designation') or '')
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
            Paragraph(xml_escape(col4), st_td_c if mode in ('GSLIS', 'LICENCE') else st_td_l),
            Paragraph(_fmt_int(amt), st_td_r),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.8),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)

    gt_lbl = 'Total' if mode == 'GSLIS' else ('Grand Total' if mode == 'LOAN' else 'Grand Total :')
    elements.append(Table(
        [['', '', '', Paragraph(f"<b>{gt_lbl}</b>", st_tot_r), Paragraph(f"<b>{_fmt_int(tot)}</b>", st_tot_r)]],
        colWidths=col_w,
    ))
    elements.append(Spacer(1, 10))

    words = _number_to_words(tot)
    if mode == 'LOAN':
        elements.append(Paragraph(
            f"<b>Pre Audit &amp; Passed for payment of Rs. {_fmt_int(tot)} &nbsp;( {xml_escape(words)} )</b>",
            st_tot_l,
        ))
        elements.append(Spacer(1, 4))
        elements.append(Paragraph('<b>Cross Cheque May be Issued in Favour Of</b>', st_tot_l))
    else:
        elements.append(Paragraph(
            f"<b>Pre Audit &amp; Passed for payment of Rs. {tot:.2f} ( {xml_escape(words)} )</b>",
            st_tot_l,
        ))
        elements.append(Spacer(1, 4))
        elements.append(Paragraph('<b>Crossed cheque may be issued in favour of</b>', st_tot_l))
        elements.append(Spacer(1, 34))
        elements.append(Table(
            [[Paragraph('<b>DDO</b>', st_tot_l), Paragraph('<b>DDO</b>', st_tot_r)]],
            colWidths=[usable_w * 0.5, usable_w * 0.5],
        ))

    doc.build(elements, onFirstPage=_draw_bottom_center_page_num, onLaterPages=_draw_bottom_center_page_num)
    buf.seek(0)
    return buf


# ==============================================================================
# 7. YEARLY SALARY STATEMENT PDF (Salary Register Arrear Wise File.pdf)
#    US Legal Landscape (1008 x 612), one employee per page, dynamic Emoluments & Deductions
# ==============================================================================
def build_yearly_salary_statement_pdf(stmt_data):
    """Exact bit-by-bit match to live 'Salary Register Arrear Wise File.pdf'."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    ps = landscape((612, 1008))  # US Legal Landscape 1008 x 612 pt
    doc = SimpleDocTemplate(buf, pagesize=ps, leftMargin=44, rightMargin=44, topMargin=20, bottomMargin=20)
    usable_w = ps[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_univ = ParagraphStyle('YSUniv', parent=styles['Normal'], fontName=f_arb, fontSize=11.0, leading=13.5, alignment=TA_CENTER)
    st_sub = ParagraphStyle('YSSub', parent=styles['Normal'], fontName=f_arb, fontSize=10.5, leading=13.0, alignment=TA_CENTER)
    st_meta = ParagraphStyle('YSMeta', parent=styles['Normal'], fontName=f_arb, fontSize=7.4, leading=9.2, alignment=TA_LEFT)
    st_grp = ParagraphStyle('YSGrp', parent=styles['Normal'], fontName=f_arb, fontSize=9.2, leading=11.0, alignment=TA_CENTER)
    st_th = ParagraphStyle('YSTH', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=9.5, alignment=TA_CENTER)
    st_row_l = ParagraphStyle('YSRL', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=9.5, alignment=TA_LEFT)
    st_val = ParagraphStyle('YSV', parent=styles['Normal'], fontName=f_ar, fontSize=7.8, leading=9.5, alignment=TA_RIGHT)
    st_gt_c = ParagraphStyle('YSGTC', parent=styles['Normal'], fontName=f_arb, fontSize=8.0, leading=9.8, alignment=TA_CENTER)
    st_gt_r = ParagraphStyle('YSGTR', parent=styles['Normal'], fontName=f_ar, fontSize=8.0, leading=9.8, alignment=TA_RIGHT)
    st_note = ParagraphStyle('YSNote', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=11.0, alignment=TA_CENTER)

    year_label = stmt_data.get('year_label') or ''
    employees = stmt_data.get('employees') or []
    lp = _logo_path()

    elements = []
    if not employees:
        elements.append(Paragraph('No records found for selected period.', st_sub))
        doc.build(elements)
        buf.seek(0)
        return buf

    for e_idx, emp in enumerate(employees):
        if e_idx > 0:
            elements.append(PageBreak())

        logo_cell = Image(lp, width=54, height=54) if os.path.isfile(lp) else ''
        mid = [
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ),
            Spacer(1, 8),
            Paragraph(f"Salary Statement for the year {xml_escape(str(year_label))}", st_sub),
        ]
        hdr = Table([[logo_cell, mid, '']], colWidths=[70, usable_w - 140, 70])
        hdr.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(hdr)
        elements.append(Spacer(1, 8))

        # 5 numbered metadata items on a single horizontal strip (matching live!)
        meta_tbl = Table([[
            Paragraph(f"1. NAME OF EMPLOYEE: {xml_escape(str(emp['name_disp']))}", st_meta),
            Paragraph(f"2. DESIGNATION :{xml_escape(str(emp['designation']))}", st_meta),
            Paragraph(f"3. S.B.A/C NO.: {xml_escape(str(emp['bankacno']))}", st_meta),
            Paragraph(f"4. PAN NO: {xml_escape(str(emp['panno']))}", st_meta),
            Paragraph(f"5. SCHEME: {xml_escape(str(emp['scheme_str']))}", st_meta),
        ]], colWidths=[usable_w * 0.28, usable_w * 0.14, usable_w * 0.14, usable_w * 0.14, usable_w * 0.30])
        meta_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 1),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 1),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        elements.append(meta_tbl)

        e_cols = emp['e_cols']
        d_cols = emp['d_cols']
        n_e = len(e_cols)
        n_d = len(d_cols)
        total_cols = 1 + n_e + 1 + n_d + 2  # Label | e_cols | TOTAL | d_cols | TOTAL DEDUCTIONS | ITAX

        lbl_w = 158.0
        rem_w = usable_w - lbl_w
        num_cols = total_cols - 1
        unit_w = rem_w / max(1, num_cols)
        col_w = [lbl_w] + [unit_w] * num_cols

        emol_start = 1
        emol_end = 1 + n_e          # inclusive of TOTAL col
        ded_start = emol_end + 1
        ded_end = total_cols - 1    # inclusive of ITAX col
        tot_ded_col = ded_end - 1

        row0 = [''] * total_cols
        row0[emol_start] = Paragraph('EMOLUMENTS', st_grp)
        row0[ded_start] = Paragraph('DEDUCTIONS', st_grp)

        row1 = [Paragraph('NAME OF MONTH & YEAR', st_th)]
        for _, hname in e_cols:
            row1.append(Paragraph(xml_escape(hname), st_th))
        row1.append(Paragraph('TOTAL', st_th))
        for _, hname in d_cols:
            row1.append(Paragraph(xml_escape(hname), st_th))
        row1.append(Paragraph('TOTAL DEDUCTIONS', st_th))
        row1.append(Paragraph('ITAX', st_th))

        data = [row0, row1]
        tstyle = [
            ('BOX', (0, 0), (-1, -1), 1.1, colors.black),
            ('GRID', (0, 0), (-1, 1), 0.7, colors.black),
            ('SPAN', (emol_start, 0), (emol_end, 0)),
            ('SPAN', (ded_start, 0), (ded_end, 0)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3.0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3.5),
            ('LINEAFTER', (0, 0), (0, -1), 1.0, colors.black),
            ('LINEAFTER', (emol_end, 0), (emol_end, -1), 1.0, colors.black),
            ('LINEBELOW', (0, 1), (-1, 1), 1.1, colors.black),
        ]

        # Monthly rows + Arrear rows
        for mr in emp['month_rows'] + emp['arrear_rows']:
            ri = len(data)
            r_cells = [Paragraph(xml_escape(mr['label']), st_row_l)]
            r_cells += [Paragraph(_fmt_int(v), st_val) for v in mr['ev']]
            r_cells.append(Paragraph(_fmt_int(mr['etot']), st_val))
            r_cells += [Paragraph(_fmt_int(v), st_val) for v in mr['dv']]
            r_cells.append(Paragraph(_fmt_int(mr['dtot']), st_val))
            r_cells.append(Paragraph(_fmt_int(mr['it']), st_val))
            data.append(r_cells)
            tstyle.append(('GRID', (0, ri), (-1, ri), 0.7, colors.black))

        def _add_special_row(label, amount, it_val, put_in_basic=False):
            ri = len(data)
            r_cells = [''] * total_cols
            r_cells[0] = Paragraph(label, st_row_l)
            has_val = (abs(amount) > 0 or abs(it_val) > 0)
            if has_val:
                if put_in_basic:
                    r_cells[emol_start] = Paragraph(_fmt_int(amount), st_val)
                    if n_e > 1:
                        tstyle.append(('SPAN', (emol_start + 1, ri), (emol_end - 1, ri)))
                else:
                    if n_e > 1:
                        tstyle.append(('SPAN', (emol_start, ri), (emol_end - 1, ri)))
                r_cells[emol_end] = Paragraph(_fmt_int(amount), st_val)
                if put_in_basic:
                    if tot_ded_col >= ded_start:
                        tstyle.append(('SPAN', (ded_start, ri), (tot_ded_col, ri)))
                else:
                    if n_d > 1:
                        tstyle.append(('SPAN', (ded_start, ri), (tot_ded_col - 1, ri)))
                    r_cells[tot_ded_col] = Paragraph('0', st_val)
                r_cells[ded_end] = Paragraph(_fmt_int(it_val), st_val)
            else:
                tstyle.append(('SPAN', (emol_start, ri), (ded_end, ri)))
            data.append(r_cells)
            tstyle.append(('GRID', (0, ri), (-1, ri), 0.7, colors.black))

        le_tot, le_it = emp['leave_encashment']
        _add_special_row('Leave Encashment', le_tot, le_it, put_in_basic=False)

        ltc_tot, ltc_it = emp['ltc']
        _add_special_row('LTC', ltc_tot, ltc_it, put_in_basic=False)

        edu_tot, edu_it = emp['edu_allowance']
        _add_special_row('Education Allowance', edu_tot, edu_it, put_in_basic=True)

        grat_tot = emp['gratuity']
        _add_special_row('Gratuity', grat_tot, 0.0, put_in_basic=True)

        # NPS Contribution row (always shown, value in Emoluments TOTAL column!)
        ri_nps = len(data)
        nps_cells = [''] * total_cols
        nps_cells[0] = Paragraph('NPS Contribution', st_row_l)
        nps_cells[emol_end] = Paragraph(_fmt_int(emp['nps_contrib']), st_val)
        data.append(nps_cells)
        if n_e > 1:
            tstyle.append(('SPAN', (emol_start, ri_nps), (emol_end - 1, ri_nps)))
        if ded_end > ded_start:
            tstyle.append(('SPAN', (ded_start, ri_nps), (ded_end, ri_nps)))
        tstyle.append(('GRID', (0, ri_nps), (-1, ri_nps), 0.7, colors.black))

        # Grand Total row
        ri_gt = len(data)
        gt_cells = [Paragraph('Grand Total', st_gt_c)]
        gt_cells += [Paragraph(_fmt_int(v), st_gt_r) for v in emp['gt_e']]
        gt_cells.append(Paragraph(_fmt_int(emp['gt_emol_tot']), st_gt_r))
        gt_cells += [Paragraph(_fmt_int(v), st_gt_r) for v in emp['gt_d']]
        gt_cells.append(Paragraph(_fmt_int(emp['gt_ded_tot']), st_gt_r))
        gt_cells.append(Paragraph(_fmt_int(emp['gt_it']), st_gt_r))
        data.append(gt_cells)
        tstyle.append(('GRID', (0, ri_gt), (-1, ri_gt), 0.8, colors.black))
        tstyle.append(('LINEABOVE', (0, ri_gt), (-1, ri_gt), 1.1, colors.black))

        tbl = Table(data, colWidths=col_w, repeatRows=2)
        tbl.setStyle(TableStyle(tstyle))
        elements.append(tbl)
        elements.append(Spacer(1, 6))
        elements.append(Paragraph(
            'Note: Any other arrears paid by the department may be informed to this office so that the I-Tax may be calculated accordingly.',
            st_note,
        ))
        elements.append(Spacer(1, 3))
        elements.append(Paragraph(
            'This Salary statement may be returned along with the calculation sheet for the I-Tax to this office within a week.',
            st_note,
        ))

    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 8. YEARLY STATUS REPORT — LTC REPORT PDF (Report (4).pdf — A4 Portrait, 8 cols)
# ==============================================================================
def build_yearly_status_ltc_pdf(rows, from_m, from_y, to_m, to_y):
    """Exact bit-by-bit match to live 'Report (4).pdf' (LTC Report)."""
    import calendar
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=24)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('LTCTH', parent=styles['Normal'], fontName=f_arb, fontSize=8.0, leading=9.8, alignment=TA_CENTER)
    st_td_c = ParagraphStyle('LTCTDC', parent=styles['Normal'], fontName=f_ar, fontSize=7.8, leading=9.6, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('LTCTDL', parent=styles['Normal'], fontName=f_ar, fontSize=7.8, leading=9.6, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('LTCTDR', parent=styles['Normal'], fontName=f_ar, fontSize=7.8, leading=9.6, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('LTCTR', parent=styles['Normal'], fontName=f_arb, fontSize=8.2, leading=10.0, alignment=TA_RIGHT)

    short_mon = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun',
                 7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dec'}
    fm_i, fy_i = int(from_m or 1), int(from_y or datetime.now().year)
    tm_i, ty_i = int(to_m or 12), int(to_y or fy_i)
    last_day = calendar.monthrange(ty_i, tm_i)[1]
    sub_line = f"LTC Report from 01 {short_mon.get(fm_i, fm_i)} {fy_i} To {last_day:02d} {short_mon.get(tm_i, tm_i)} {ty_i}"

    elements = [
        _make_logo_header(usable_w, [(sub_line, True)], show_datetime=False, logo_size=50, univ_fs=9.8),
        Spacer(1, 6),
    ]

    # 8 exact columns fitting comfortably within A4 Portrait usable_w (559pt) with zero clipping!
    col_w = [28, 56, 98, 96, 114, 48, 56, usable_w - 496]
    data = [[
        Paragraph('SNo.', st_th),
        Paragraph('Emp<br/>Code', st_th),
        Paragraph('Bill No', st_th),
        Paragraph('Emp Name', st_th),
        Paragraph('Department', st_th),
        Paragraph('Scheme', st_th),
        Paragraph('Income<br/>Tax', st_th),
        Paragraph('Net<br/>Amount', st_th),
    ]]

    tot_it = 0.0
    tot_net = 0.0
    for idx, r in enumerate(rows, 1):
        if isinstance(r, dict):
            ec, bno, en, dep, sch = r.get('empcode', ''), r.get('billno', ''), r.get('empname', ''), r.get('department', ''), r.get('scheme_code', '')
            it_v = float(r.get('it_amt') or 0)
            net_v = float(r.get('net_amt') or 0)
        else:
            ec, bno, en, dep, sch = str(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5])
            it_v = float(str(r[6]).replace(',', '') or 0)
            net_v = float(str(r[7]).replace(',', '') or 0)
        tot_it += it_v
        tot_net += net_v
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(ec), st_td_c),
            Paragraph(xml_escape(bno), st_td_l),
            Paragraph(xml_escape(en), st_td_l),
            Paragraph(xml_escape(dep), st_td_l),
            Paragraph(xml_escape(sch), st_td_c),
            Paragraph(_fmt_comma_int(it_v), st_td_r),
            Paragraph(_fmt_comma_int(net_v), st_td_r),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.9, colors.black),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ]))
    elements.append(tbl)

    # Unboxed Total Amount footer directly beneath grid (matching Report (4).pdf p.2!)
    gt_tbl = Table([[
        '', '', '', '', '',
        Paragraph('<b>Total Amount</b>', st_tot_r),
        Paragraph(f"<b>{_fmt_int(tot_it)}</b>", st_tot_r),
        Paragraph(f"<b>{_fmt_int(tot_net)}</b>", st_tot_r),
    ]], colWidths=[28, 56, 98, 96, 92, 70, 56, usable_w - 496])
    gt_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 4.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ]))
    elements.append(gt_tbl)

    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 9. CHALLAN REPORT EXCEL (ChallanReport.xls exact 15-col NSDL/24Q format)
# ==============================================================================
def build_challan_report_excel(rows):
    """Exact bit-by-bit match to live ChallanReport.xls (15 columns starting at Row 1)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Sheet1'

    f_hdr = Font(name='Arial', size=10, bold=True)
    f_val = Font(name='Arial', size=10)
    thin = Side(border_style='thin', color='000000')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = [
        'S.No', 'TDS(Rs.)', 'Surcharge(Rs.)', 'Education Cess(Rs.)',
        'Higher Education Cess(Rs.)', 'Interest (Rs.)', 'Others(Rs.)', 'Fees(Rs.)',
        'Cheque/DD No.', 'BSR Code', 'Date on Which Tax Deposited',
        'Transfer Voucher/Challan No.', 'Whether TDS deposited by book entry ?',
        'Minor Head', 'Cheque No',
    ]
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=ci, value=h)
        c.font = f_hdr
        c.border = bdr
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    for idx, r in enumerate(rows, 1):
        r_idx = idx + 1
        tds = round(float(r.get('tds_amt') or 0), 2)
        vals = [
            idx,
            tds,
            '', '', '', '', '', '', '',
            str(r.get('bsr_code') or ''),
            str(r.get('deposit_date') or ''),
            str(r.get('challan_no') or ''),
            'NO',
            '200',
            str(r.get('cheque_no') or ''),
        ]
        for ci, v in enumerate(vals, 1):
            c = ws.cell(row=r_idx, column=ci, value=v)
            c.font = f_val
            c.border = bdr
            if ci == 2:
                c.number_format = '0.00'
                c.alignment = Alignment(horizontal='right')
            elif ci in (10, 12, 14, 15):
                c.number_format = '@'  # Preserve leading zeros (0002271, 04930, 003148)
                c.alignment = Alignment(horizontal='center')
            elif ci in (1, 11, 13):
                c.alignment = Alignment(horizontal='center')

    widths = [7, 14, 14, 16, 20, 13, 12, 10, 15, 12, 22, 24, 28, 12, 14]
    for ci, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = w

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


# ==============================================================================
# 10. ARREAR DIFFERENCE / DUE-DRAWN STATEMENT PDF (A3 Landscape mirror of live HTML)
# ==============================================================================
def build_arrear_due_drawn_pdf(data):
    """Exact A3 Landscape PDF version of live SAL_EmployeeArrear_DueDrawn_HtmlReport.aspx."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    ps = landscape(A3)
    doc = SimpleDocTemplate(buf, pagesize=ps, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=22)
    usable_w = ps[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('DDTH', parent=styles['Normal'], fontName=f_arb, fontSize=7.2, leading=8.8, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('DDTDL', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('DDTDC', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('DDTDR', parent=styles['Normal'], fontName=f_ar, fontSize=7.2, leading=8.8, alignment=TA_RIGHT)
    st_tot = ParagraphStyle('DDTR', parent=styles['Normal'], fontName=f_arb, fontSize=7.4, leading=9.0, alignment=TA_RIGHT)
    st_emp = ParagraphStyle('DDEmp', parent=styles['Normal'], fontName=f_arb, fontSize=8.2, leading=10.5, alignment=TA_LEFT)

    reason = data.get('arrear_reason') or 'Pay revise'
    elements = [
        _make_logo_header(usable_w, [(f"<u>Difference Statement ({xml_escape(reason)})</u>", True)], show_datetime=False, logo_size=48, univ_fs=11.0),
        Spacer(1, 4),
        _make_ctrl_scheme_bar(usable_w, data.get('controlling_office', ''), data.get('scheme_label', '')),
        Spacer(1, 4),
    ]

    col_w = [
        76, 54,
        46, 42, 48,        # TO BE PAID
        46, 42, 48,        # ALREADY PAID
        46, 42, 40, 48,    # DIFFERENCE
        42, 34, 34,        # TO BE DEDUCTED
        42, 34, 34,        # ALREADY DEDUCTED
        42, 34, 34,        # DIFFERENCE
        46, 40, 48, usable_w - 1102
    ]
    col_w[-1] = usable_w - sum(col_w[:-1])

    row0 = [
        Paragraph('Employee Name', st_th), Paragraph('MONTHS', st_th),
        Paragraph('TO BE PAID', st_th), '', '',
        Paragraph('ALREADY PAID', st_th), '', '',
        Paragraph('DIFFERENCE', st_th), '', '', '',
        Paragraph('TO BE DEDUCTED', st_th), '', '',
        Paragraph('ALREADY DeDUCTED', st_th), '', '',
        Paragraph('DIFFERENCE', st_th), '', '',
        Paragraph('Income Tax', st_th), Paragraph('Recovery', st_th),
        Paragraph('Total Deductions', st_th), Paragraph('Net Pay', st_th),
    ]
    row1 = [
        '', '',
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Total', st_th),
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Total', st_th),
        Paragraph('Pay', st_th), Paragraph('ADA', st_th), Paragraph('Recovery', st_th), Paragraph('Total', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        Paragraph('GPF', st_th), Paragraph('CPF', st_th), Paragraph('NPS', st_th),
        '', '', '', '',
    ]

    emps = data.get('employees') or []
    for ei, emp in enumerate(emps):
        if ei > 0:
            elements.append(Spacer(1, 8))
        elements.append(Paragraph(f"Name of Employee : {xml_escape(emp['empcode'])} {xml_escape(emp['empname'])}", st_emp))
        elements.append(Paragraph(f"Designation :{xml_escape(emp['designation'])}", st_emp))
        elements.append(Spacer(1, 3))

        tdata = [row0, row1]
        tstyle = [
            ('BOX', (0, 0), (-1, -1), 0.9, colors.black),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#DCDCDC')),
            ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)),
            ('SPAN', (2, 0), (4, 0)), ('SPAN', (5, 0), (7, 0)), ('SPAN', (8, 0), (11, 0)),
            ('SPAN', (12, 0), (14, 0)), ('SPAN', (15, 0), (17, 0)), ('SPAN', (18, 0), (20, 0)),
            ('SPAN', (21, 0), (21, 1)), ('SPAN', (22, 0), (22, 1)), ('SPAN', (23, 0), (23, 1)), ('SPAN', (24, 0), (24, 1)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 2.2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.2),
            ('LEFTPADDING', (0, 0), (-1, -1), 2), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ]
        for mr in emp['rows']:
            tdata.append([Paragraph(xml_escape(mr['empname']), st_td_l), Paragraph(xml_escape(mr['month_label']), st_td_c)]
                         + [Paragraph(_fmt_int(v), st_td_r) for v in mr['vals']])
        ri_tot = len(tdata)
        tdata.append([Paragraph('<b>Total</b>', st_tot), ''] + [Paragraph(f"<b>{_fmt_int(v)}</b>", st_tot) for v in emp['totals']])
        tstyle.append(('SPAN', (0, ri_tot), (1, ri_tot)))
        if ei == len(emps) - 1:
            ri_gt = len(tdata)
            tdata.append([Paragraph('<b>Grand Total</b>', st_tot), ''] + [Paragraph(f"<b>{_fmt_int(v)}</b>", st_tot) for v in data['grand_totals']])
            tstyle.append(('SPAN', (0, ri_gt), (1, ri_gt)))

        tbl = Table(tdata, colWidths=col_w, repeatRows=2)
        tbl.setStyle(TableStyle(tstyle))
        elements.append(tbl)

    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 11. MONTHLY SALARY REGISTER / PAY BILL PDF (A3 Landscape mirror of Monthly Salary Register.html)
# ==============================================================================
def build_pay_sheet_live_pdf(rows, e_cols, d_cols, hmap, meta):
    """Exact A3 Landscape PDF mirror of live SAL_SalaryRegister_View.aspx (Monthly Salary Register.html)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    ps = landscape(A3)
    doc = SimpleDocTemplate(buf, pagesize=ps, leftMargin=14, rightMargin=14, topMargin=16, bottomMargin=20)
    usable_w = ps[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('PSTH', parent=styles['Normal'], fontName=f_arb, fontSize=6.4, leading=7.8, alignment=TA_CENTER, textColor=colors.HexColor('#B31B1B'))
    st_td_c = ParagraphStyle('PSTDC', parent=styles['Normal'], fontName=f_ar, fontSize=6.4, leading=7.8, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('PSTDL', parent=styles['Normal'], fontName=f_ar, fontSize=6.4, leading=7.8, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('PSTDR', parent=styles['Normal'], fontName=f_ar, fontSize=6.4, leading=7.8, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('PSTR', parent=styles['Normal'], fontName=f_arb, fontSize=6.6, leading=8.0, alignment=TA_RIGHT)

    m_title = str(meta.get('month_label') or '').title()
    yr = str(meta.get('year') or '')
    bill_no = str(meta.get('bill_no') or '0')
    d_str, _ = _now_date_time()

    grouped = {}
    for r in rows:
        grouped.setdefault(r.get('scheme_label') or 'Unmapped Scheme', []).append(r)
    if not grouped:
        grouped[''] = []

    elements = []
    for gi, (sch_lbl, grp) in enumerate(grouped.items()):
        if gi > 0:
            elements.append(PageBreak())
        sal_type_name = grp[0].get('salary_type_name', 'Seventh Pay Scale') if grp else 'Seventh Pay Scale'
        ddo_name = grp[0].get('ddo_name', '') if grp else ''
        elements.append(_make_logo_header(
            usable_w,
            [
                (f"Pay Bill for the Month of {m_title} - {yr}", True),
                (f"Bill No : {xml_escape(bill_no)} &nbsp;&nbsp;|&nbsp;&nbsp; Date : {d_str}", False),
            ],
            show_datetime=False, logo_size=46, univ_fs=11.0,
        ))
        elements.append(Spacer(1, 3))
        st_ps_bar_l = ParagraphStyle('PSBL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_LEFT)
        st_ps_bar_r = ParagraphStyle('PSBR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_RIGHT)
        bar_tbl = Table([[
            Paragraph(f"Scheme : {xml_escape(str(sch_lbl))}", st_ps_bar_l),
            Paragraph(f"Salary Type : {xml_escape(str(sal_type_name))}", st_ps_bar_r),
        ]], colWidths=[usable_w * 0.56, usable_w * 0.44])
        bar_tbl.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        elements.append(bar_tbl)
        elements.append(Spacer(1, 2))

        n_e = len(e_cols)
        n_d = len(d_cols)
        fixed_w = [22, 32, 46, 68, 62]
        tot_e_w = 38.0
        tot_d_w = 38.0
        net_w = 40.0
        rem_w = usable_w - sum(fixed_w) - tot_e_w - tot_d_w - net_w
        head_cnt = max(1, n_e + n_d)
        uw = rem_w / head_cnt
        col_w = fixed_w + [uw] * n_e + [tot_e_w] + [uw] * n_d + [tot_d_w, net_w]

        e_start = 5
        e_end = 5 + n_e
        d_start = e_end + 1
        d_end = d_start + n_d - 1 if n_d > 0 else d_start
        tot_start = d_start + n_d
        tot_end = tot_start + 1

        r0 = [
            Paragraph('S.No.', st_th), Paragraph('ECR /<br/>Page', st_th),
            Paragraph('Employee Detail', st_th), '', '',
            Paragraph('Earning Part', st_th),
        ] + [''] * n_e
        if n_d > 0:
            r0 += [Paragraph('Deduction Part', st_th)] + [''] * (n_d - 1)
        r0 += [Paragraph('TOTAL', st_th), '']

        r1 = ['', '', Paragraph('Emp. No.', st_th), Paragraph('Emp. Name', st_th), Paragraph('Designation', st_th)]
        r1 += [Paragraph(xml_escape(n), st_th) for _, n in e_cols] + [Paragraph('TOTAL<br/>EARNING', st_th)]
        r1 += [Paragraph(xml_escape(n), st_th) for _, n in d_cols]
        r1 += [Paragraph('TOTAL<br/>DEDUCT', st_th), Paragraph('NETPAY', st_th)]

        tdata = [r0, r1]
        tstyle = [
            ('BOX', (0, 0), (-1, -1), 0.9, colors.black),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.black),
            ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#DCDCDC')),
            ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)),
            ('SPAN', (2, 0), (4, 0)),
            ('SPAN', (e_start, 0), (e_end, 0)),
            ('SPAN', (tot_start, 0), (tot_end, 0)),
            ('LINEAFTER', (4, 0), (4, -1), 1.2, colors.black),
            ('LINEAFTER', (e_end, 0), (e_end, -1), 1.2, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 2.0), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 1.5), ('RIGHTPADDING', (0, 0), (-1, -1), 1.5),
        ]
        if n_d > 0:
            tstyle.append(('SPAN', (d_start, 0), (d_end, 0)))
            tstyle.append(('LINEAFTER', (d_end, 0), (d_end, -1), 1.2, colors.black))

        gt_e = {hid: 0.0 for hid, _ in e_cols}
        gt_d = {hid: 0.0 for hid, _ in d_cols}
        gt_gross = gt_ded = gt_net = 0.0
        for idx, r in enumerate(grp, 1):
            hm = hmap.get(r['id'], {})
            ecr_txt = f"{r.get('ecrno', '')}/{r.get('ecrpageno', '')}".strip()
            if ecr_txt == '/':
                ecr_txt = ''
            row_c = [
                Paragraph(str(idx), st_td_c),
                Paragraph(xml_escape(ecr_txt), st_td_c),
                Paragraph(xml_escape(str(r.get('empcode') or '')), st_td_c),
                Paragraph(xml_escape(str(r.get('empname') or '')), st_td_l),
                Paragraph(xml_escape(str(r.get('designation') or '')), st_td_l),
            ]
            for hid, _ in e_cols:
                v = float(hm.get(hid, 0.0) or 0)
                gt_e[hid] += v
                row_c.append(Paragraph(_fmt_int(v) if abs(v) > 0 else '', st_td_r))
            gr = float(r.get('gross') or 0); gt_gross += gr
            row_c.append(Paragraph(_fmt_int(gr), st_td_r))
            for hid, _ in d_cols:
                v = float(hm.get(hid, 0.0) or 0)
                gt_d[hid] += v
                row_c.append(Paragraph(_fmt_int(v) if abs(v) > 0 else '', st_td_r))
            dd = float(r.get('deductions') or 0); gt_ded += dd
            np = float(r.get('net_pay') or 0); gt_net += np
            row_c.append(Paragraph(_fmt_int(dd), st_td_r))
            row_c.append(Paragraph(_fmt_int(np), st_td_r))
            tdata.append(row_c)

        ri_gt = len(tdata)
        gt_row = [Paragraph('<b>GRAND TOTAL :</b>', st_tot_r), '', '', '', '']
        gt_row += [Paragraph(f"<b>{_fmt_int(gt_e[hid])}</b>", st_tot_r) for hid, _ in e_cols]
        gt_row.append(Paragraph(f"<b>{_fmt_int(gt_gross)}</b>", st_tot_r))
        gt_row += [Paragraph(f"<b>{_fmt_int(gt_d[hid])}</b>", st_tot_r) for hid, _ in d_cols]
        gt_row += [Paragraph(f"<b>{_fmt_int(gt_ded)}</b>", st_tot_r), Paragraph(f"<b>{_fmt_int(gt_net)}</b>", st_tot_r)]
        tdata.append(gt_row)
        tstyle.append(('SPAN', (0, ri_gt), (4, ri_gt)))
        tstyle.append(('BACKGROUND', (0, ri_gt), (-1, ri_gt), colors.HexColor('#F2F2F2')))

        tbl = Table(tdata, colWidths=col_w, repeatRows=2)
        tbl.setStyle(TableStyle(tstyle))
        elements.append(tbl)
        if ddo_name:
            elements.append(Spacer(1, 24))
            elements.append(Paragraph(f"<b>{xml_escape(ddo_name)}</b>", ParagraphStyle('PSDDO', parent=styles['Normal'], fontName=f_arb, fontSize=8.5, alignment=TA_RIGHT)))

    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 12. QUARTERLY IT / TDS STATEMENT PDF (Mirror of Quarterly IT Statement.html)
# ==============================================================================
def build_quarterly_it_statement_pdf(it_data):
    """Exact PDF version of live SAL_IT_Statement_View.aspx (Quarterly IT Statement.html)."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    ps = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=ps, leftMargin=20, rightMargin=20, topMargin=18, bottomMargin=22)
    usable_w = ps[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_th = ParagraphStyle('QITTH', parent=styles['Normal'], fontName=f_arb, fontSize=7.6, leading=9.2, alignment=TA_CENTER, textColor=colors.HexColor('#B31B1B'))
    st_td_c = ParagraphStyle('QITTDC', parent=styles['Normal'], fontName=f_ar, fontSize=7.4, leading=9.0, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('QITTDL', parent=styles['Normal'], fontName=f_ar, fontSize=7.4, leading=9.0, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('QITTDR', parent=styles['Normal'], fontName=f_ar, fontSize=7.4, leading=9.0, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('QITTR', parent=styles['Normal'], fontName=f_arb, fontSize=7.8, leading=9.4, alignment=TA_RIGHT)

    sub1 = 'TDS Statement'
    sub2 = f"Scheme : {it_data.get('scheme_str', '')}  Period From {it_data.get('period_str', '')}"
    elements = [
        _make_logo_header(usable_w, [(sub1, True), (sub2, True)], show_datetime=False, logo_size=48, univ_fs=10.5),
        Spacer(1, 6),
    ]

    col_labels = it_data.get('col_labels') or []
    n_c = len(col_labels)
    base_w = [26, 174, 68]
    if n_c > 0:
        rem = usable_w - sum(base_w)
        uw = rem / (n_c + 1)
        col_w = base_w + [uw] * (n_c + 1)
    else:
        col_w = [36, usable_w - 156, 120]

    hdr = [Paragraph('S.No.', st_th), Paragraph('Name of The Employee', st_th), Paragraph('PAN No.', st_th)]
    if n_c > 0:
        hdr += [Paragraph(xml_escape(lbl), st_th) for _, lbl in col_labels] + [Paragraph('Total', st_th)]
    tdata = [hdr]

    for idx, r in enumerate(it_data.get('rows') or [], 1):
        rc = [
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(r['emp_disp']), st_td_l),
            Paragraph(xml_escape(r['panno']), st_td_c),
        ]
        if n_c > 0:
            for ym, _ in col_labels:
                v = r['by_ym'].get(ym, 0.0)
                rc.append(Paragraph(_fmt_int(v) if v > 0 else '', st_td_r))
            rc.append(Paragraph(f"<b>{_fmt_int(r['total'])}</b>", st_tot_r))
        tdata.append(rc)

    ri_tot = len(tdata)
    trow = [Paragraph('<b>Total Bill</b>', st_td_l), '', '']
    if n_c > 0:
        for ym, _ in col_labels:
            trow.append(Paragraph(f"<b>{_fmt_int(it_data['col_totals'].get(ym, 0.0))}</b>", st_tot_r))
        trow.append(Paragraph(f"<b>{_fmt_int(it_data.get('grand_total', 0.0))}</b>", st_tot_r))
    tdata.append(trow)

    tbl = Table(tdata, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DCDCDC')),
        ('SPAN', (0, ri_tot), (2, ri_tot)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(tbl)
    if it_data.get('ddo_name'):
        elements.append(Spacer(1, 28))
        elements.append(Paragraph(f"<b>{xml_escape(it_data['ddo_name'])}</b>", ParagraphStyle('QITDDO', parent=styles['Normal'], fontName=f_arb, fontSize=8.5, alignment=TA_RIGHT)))

    doc.build(elements)
    buf.seek(0)
    return buf


# ==============================================================================
# 13. LTC BANK SCROLL PDF (LTC_BankReport.pdf — A4 Portrait, per-bank grouped)
# ==============================================================================
def build_ltc_bank_scroll_pdf(det):
    """Exact bit-by-bit match to live 'LTC_BankReport.pdf'."""
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_univ = ParagraphStyle('LBUniv', parent=styles['Normal'], fontName=f_vdb, fontSize=9.6, leading=12.0, alignment=TA_CENTER)
    st_sub1 = ParagraphStyle('LBSub1', parent=styles['Normal'], fontName=f_vdb, fontSize=9.2, leading=11.5, alignment=TA_CENTER)
    st_sub2 = ParagraphStyle('LBSub2', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_CENTER)
    st_bar_l = ParagraphStyle('LBBarL', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_bar_r = ParagraphStyle('LBBarR', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_RIGHT)
    st_th = ParagraphStyle('LBTH', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.5, alignment=TA_CENTER)
    st_td_c = ParagraphStyle('LBTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.5, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('LBTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.5, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('LBTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.6, leading=9.5, alignment=TA_RIGHT)
    st_tot_r = ParagraphStyle('LBTR', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.8, alignment=TA_RIGHT)
    st_ft_l = ParagraphStyle('LBFTL', parent=styles['Normal'], fontName=f_vdb, fontSize=7.6, leading=10.0, alignment=TA_LEFT)
    st_ddo = ParagraphStyle('LBDDO', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_CENTER)

    m = det['master']
    emps = det.get('employees') or []
    grouped = {}
    for e in emps:
        grouped.setdefault(e.get('bank_name') or 'State Bank Of India', []).append(e)
    if not grouped:
        grouped[m.get('in_fav_bank') or 'State Bank Of India'] = []

    lp = _logo_path()
    block_lbl = m.get('block_label') or ''
    ltc_title = f"Leave Travel Concession (LTC) {block_lbl}".strip()
    ctrl_lbl = m.get('controlling_office') or ''
    sch_lbl = m.get('scheme_desc') or m.get('scheme_full') or ''

    elements = []
    for bi, (bname, grp) in enumerate(grouped.items()):
        if bi > 0:
            elements.append(PageBreak())
        logo_cell = Image(lp, width=50, height=50) if os.path.isfile(lp) else ''
        mid = [
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', st_univ),
            Spacer(1, 3),
            Paragraph(xml_escape(ltc_title), st_sub1),
            Spacer(1, 3),
            Paragraph(f"{xml_escape(bname)} Bank Scroll", st_sub2),
        ]
        hdr = Table([[logo_cell, mid]], colWidths=[58, usable_w - 58])
        hdr.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(hdr)
        elements.append(Spacer(1, 10))

        bar = Table([[
            Paragraph(f"Controlling Office : {xml_escape(ctrl_lbl)}", st_bar_l),
            Paragraph(f"Scheme: {xml_escape(sch_lbl)}", st_bar_r),
        ]], colWidths=[usable_w * 0.56, usable_w * 0.44])
        bar.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(bar)

        col_w = [36, 68, 104, 108, 92, 86, usable_w - 494]
        data = [[
            Paragraph('S.No.', st_th),
            Paragraph('Employee Code', st_th),
            Paragraph('Name', st_th),
            Paragraph('Deptt.', st_th),
            Paragraph('Bank Name', st_th),
            Paragraph('Bank A/C No.', st_th),
            Paragraph('Net Pay', st_th),
        ]]
        tot_net = 0.0
        for idx, e in enumerate(grp, 1):
            np = float(e.get('net_pay') or 0)
            tot_net += np
            data.append([
                Paragraph(str(idx), st_td_c),
                Paragraph(xml_escape(str(e.get('empcode') or '')), st_td_c),
                Paragraph(xml_escape(str(e.get('empname') or '')), st_td_l),
                Paragraph(xml_escape(str(e.get('dept_name') or '')), st_td_l),
                Paragraph(xml_escape(str(e.get('bank_name') or '')), st_td_l),
                Paragraph(xml_escape(str(e.get('account_no') or '')), st_td_c),
                Paragraph(_fmt_int(np), st_td_r),
            ])
        data.append(['', '', '', '', '', Paragraph('<b>Total</b>', st_tot_r), Paragraph(f"<b>{_fmt_int(tot_net)}</b>", st_tot_r)])

        tbl = Table(data, colWidths=col_w, repeatRows=1)
        tbl.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3.0), ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 3.0), ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
        ]))
        elements.append(tbl)
        elements.append(Spacer(1, 10))

        words = _number_to_words(tot_net).upper().replace('RUPEES ', '').replace(' RUPEES', '')
        ft = Table([[
            Paragraph(f"Pre Audit &amp; Passed for payment of Rs. {tot_net:.2f} {xml_escape(words)}", st_ft_l),
            '',
            Paragraph('Certified that Account No. and Amount is correct as mentioned above.', st_ft_l),
        ]], colWidths=[usable_w * 0.45, usable_w * 0.11, usable_w * 0.44])
        ft.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(ft)
        elements.append(Spacer(1, 30))
        elements.append(Table([['', Paragraph('DDO', st_ddo)]], colWidths=[usable_w * 0.56, usable_w * 0.44]))

    doc.build(elements, canvasmaker=_CenteredPageOfCanvas)
    buf.seek(0)
    return buf


# ==============================================================================
# 14. LTC BILL FORM PDF (LTC_BillReport.pdf — Form AU 6/4, A4 Portrait)
# ==============================================================================
def build_ltc_bill_form_pdf(det):
    """Exact bit-by-bit match to live 'LTC_BillReport.pdf' (Form AU 6/4)."""
    f_ar, f_arb, f_vd, f_vdb, f_vdi = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=24, rightMargin=24, topMargin=14, bottomMargin=28)
    usable_w = A4[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_rule = ParagraphStyle('LFVR', parent=styles['Normal'], fontName=f_vdi, fontSize=7.2, leading=9.0, alignment=TA_RIGHT)
    st_univ = ParagraphStyle('LFU', parent=styles['Normal'], fontName=f_vdb, fontSize=10.5, leading=13.0, alignment=TA_CENTER)
    st_form = ParagraphStyle('LFF', parent=styles['Normal'], fontName=f_vdb, fontSize=11.0, leading=13.5, alignment=TA_CENTER)
    st_hos = ParagraphStyle('LFH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.5, alignment=TA_CENTER)
    st_ml = ParagraphStyle('LFML', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=11.0, alignment=TA_LEFT)
    st_mv = ParagraphStyle('LFMV', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=11.0, alignment=TA_LEFT)
    st_th = ParagraphStyle('LFTH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=9.8, alignment=TA_CENTER)
    st_td_c = ParagraphStyle('LFTDC', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=9.8, alignment=TA_CENTER)
    st_td_l = ParagraphStyle('LFTDL', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=9.8, alignment=TA_LEFT)
    st_td_r = ParagraphStyle('LFTDR', parent=styles['Normal'], fontName=f_vd, fontSize=8.0, leading=9.8, alignment=TA_RIGHT)
    st_tot = ParagraphStyle('LFTot', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.2, alignment=TA_RIGHT)
    st_pass = ParagraphStyle('LFPass', parent=styles['Normal'], fontName=f_vdb, fontSize=8.2, leading=10.8, alignment=TA_LEFT)

    m = det['master']
    emps = det.get('employees') or []
    lp = _logo_path()

    # Top rule line
    top_rule = Table([['', Paragraph('(As Reffered to in Rules 6.9)', st_rule), Paragraph('Form AU 6/4', st_rule)]],
                     colWidths=[usable_w * 0.45, usable_w * 0.35, usable_w * 0.20])
    top_rule.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))

    logo_cell = Image(lp, width=54, height=54) if os.path.isfile(lp) else ''
    mid = [
        Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ),
        Spacer(1, 2),
        Paragraph('LTC BILL FORM', st_form),
        Spacer(1, 1),
        Paragraph('HEAD OF SERVICES', st_hos),
    ]
    hdr = Table([[logo_cell, mid]], colWidths=[64, usable_w - 64])
    hdr.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    # 3-column metadata strip with dotted underlines matching Form AU 6/4
    m_name_title = str(m.get('month_name') or '').title()
    meta_rows = [
        [
            Paragraph('Entry in bill Register', st_ml), '',
            Paragraph('Code No:-', st_ml), Paragraph(xml_escape(str(m.get('scheme_code') or '')), st_mv),
            Paragraph('Sub Voucher No:-', st_ml), Paragraph(xml_escape(str(m.get('sub_voucher_no') or '')), st_mv),
        ],
        [
            Paragraph('At Sr. No:', st_ml), Paragraph('', st_mv),
            Paragraph('Bill No:-', st_ml), Paragraph(xml_escape(str(m.get('billno') or '')), st_mv),
            Paragraph('Financial Year:-', st_ml), Paragraph(xml_escape(str(m.get('fin_year') or '')), st_mv),
        ],
        [
            Paragraph('Page No:', st_ml), Paragraph('', st_mv),
            Paragraph('Bill Date:-', st_ml), Paragraph(xml_escape(str(m.get('bill_date') or '')), st_mv),
            Paragraph('Month:-', st_ml), Paragraph(xml_escape(m_name_title), st_mv),
        ],
    ]
    meta_tbl = Table(meta_rows, colWidths=[62, 52, 52, 166, 86, usable_w - 418])
    meta_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 1), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LINEBELOW', (1, 1), (1, 1), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (1, 2), (1, 2), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (3, 1), (3, 1), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (3, 2), (3, 2), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (5, 1), (5, 1), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (5, 2), (5, 2), 0.5, colors.grey, None, (1, 2)),
    ]))

    sch_tbl = Table([
        [Paragraph('Scheme:-', st_ml), Paragraph(xml_escape(str(m.get('scheme_desc') or '')), st_mv)],
        [Paragraph('SOE:-', st_ml), Paragraph(xml_escape(str(m.get('soe_name') or 'LTC')), st_mv)],
    ], colWidths=[62, usable_w - 62])
    sch_tbl.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 1), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (1, 0), (1, 0), 0.5, colors.grey, None, (1, 2)),
        ('LINEBELOW', (1, 1), (1, 1), 0.5, colors.grey, None, (1, 2)),
    ]))

    col_w = [36, 62, 106, 120, 62, 62, 38, usable_w - 486]
    data = [[
        Paragraph('Sr.No', st_th),
        Paragraph('Employee<br/>Code', st_th),
        Paragraph('Employee Name', st_th),
        Paragraph('Department', st_th),
        Paragraph('Basic', st_th),
        Paragraph('DA', st_th),
        Paragraph('IT', st_th),
        Paragraph('Net<br/>Amount', st_th),
    ]]
    s_b = s_da = s_it = s_net = 0.0
    for idx, e in enumerate(emps, 1):
        bv = float(e.get('basic') or 0)
        dv = float(e.get('ada') or 0)
        iv = float(e.get('it_amt') or 0)
        nv = float(e.get('net_pay') or 0)
        s_b += bv; s_da += dv; s_it += iv; s_net += nv
        data.append([
            Paragraph(str(idx), st_td_c),
            Paragraph(xml_escape(str(e.get('empcode') or '')), st_td_c),
            Paragraph(xml_escape(str(e.get('empname') or '')), st_td_l),
            Paragraph(xml_escape(str(e.get('dept_name') or '')), st_td_l),
            Paragraph(f"{bv:,.2f}", st_td_r),
            Paragraph(f"{dv:,.2f}", st_td_r),
            Paragraph(_fmt_int(iv), st_td_c),
            Paragraph(_fmt_int(nv), st_td_r),
        ])

    tbl = Table(data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.0), ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0), ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ]))

    tot_tbl = Table([[
        '', '', '',
        Paragraph('<b>Total :</b>', st_tot),
        Paragraph(f"<b>{s_b:,.2f}</b>", st_tot),
        Paragraph(f"<b>{s_da:,.2f}</b>", st_tot),
        Paragraph(f"<b>{_fmt_int(s_it)}</b>", ParagraphStyle('LFTit', parent=st_tot, alignment=TA_CENTER)),
        Paragraph(f"<b>{_fmt_int(s_net)}</b>", st_tot),
    ]], colWidths=col_w)
    tot_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 4.0), ('BOTTOMPADDING', (0, 0), (-1, -1), 4.0),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.0), ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
    ]))

    words = _number_to_words(s_net).upper()
    if 'RUPEES' not in words:
        words = words.replace(' ONLY', ' RUPEES ONLY')

    elements = [
        top_rule,
        hdr,
        Spacer(1, 8),
        meta_tbl,
        Spacer(1, 4),
        sch_tbl,
        Spacer(1, 10),
        tbl,
        tot_tbl,
        Spacer(1, 8),
        Paragraph(f"Passed For Payment of Rs. &nbsp;{xml_escape(words)}", st_pass),
    ]
    doc.build(elements, canvasmaker=_CenteredPageOfCanvas)
    buf.seek(0)
    return buf


# ==============================================================================
# 15. OFFICIAL 2-PAGE BILL OF OFFICERS AND ESTABLISHMENT (TIME SCALE)
#     Matches live 'LTC Bills Report.pdf' BIT-FOR-BIT (Page 1 Portrait + Page 2 Landscape)
#     Used identically for LTC Bill Creation, Salary Pay Bill Creation, and Arrear Bill Creation!
# ==============================================================================
class _EstablishmentLandscapePageFlowable(Flowable):
    """Draws exact Page 2 Landscape 'Bill of Officers and Establishment (Time Scale)' with rotated 90-deg headers."""
    def __init__(self, width, height, bill):
        super().__init__()
        self.width = width
        self.height = height
        self.bill = bill

    def draw(self):
        c = self.canv
        f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
        w, h = self.width, self.height
        b = self.bill
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.black)

        # Title at top-left
        c.setFont(f_vdb, 9.5)
        c.drawString(26, h - 14, 'Bill of Officers and Establishment (Time Scale)')

        # --- UPPER SECTION: Vertical Head Chargeable Summary Band ---
        top_y = h - 22
        band_h = 252.0
        bot_y = top_y - band_h
        split_y = top_y - 90.0  # generous vertical space for 8-digit Rs. amounts without touching title

        # Outer top/bottom rules and vertical column dividers
        c.setLineWidth(0.8)
        c.line(0, top_y, w, top_y)
        c.line(0, bot_y, w, bot_y)

        # Dynamic section X coordinates so full multi-head Salary Bills show ALL earning & deduction heads
        earn_heads = (b.get('earn_heads') or [])[:16]
        ded_heads = (b.get('ded_heads') or [])[:20]
        x_hc_end = 26.0
        x_tded_end = w - 58.0
        x_net_end = w - 16.0
        x_ded_end = w - 110.0
        avail_mid = x_ded_end - x_hc_end
        if len(earn_heads) <= 3:
            sal_w = 88.0
        else:
            sal_w = min(avail_mid * 0.48, max(110.0, 44.0 + len(earn_heads) * 14.5))
        x_sal_end = x_hc_end + sal_w

        for xv in (x_hc_end, x_sal_end, x_ded_end, x_tded_end, x_net_end):
            c.line(xv, bot_y, xv, top_y)
        c.line(x_hc_end, split_y, x_net_end, split_y)

        def _draw_vtext(x, y, txt, font=f_vd, fs=7.5):
            c.saveState()
            c.translate(x, y)
            c.rotate(90)
            c.setFont(font, fs)
            c.drawString(0, 0, str(txt))
            c.restoreState()

        # Vertical "Head Chargeable"
        _draw_vtext(18, bot_y + 92, 'Head Chargeable', f_vdb, 8.8)

        # A. Salaries vertical entries
        _draw_vtext(x_hc_end + 12, bot_y + 6, 'A. Salaries', f_vdb, 8.0)
        sal_avail = max(20.0, x_sal_end - x_hc_end - 32.0)
        sal_slot = max(9.5, min(14.5, sal_avail / max(1, len(earn_heads))))
        sal_fs = 6.2 if len(earn_heads) > 8 else 6.8
        for idx, (hname, amt) in enumerate(earn_heads):
            xx = x_hc_end + 26 + idx * sal_slot
            if xx < x_sal_end - 15:
                _draw_vtext(xx, bot_y + 6, str(hname)[:24], f_vd, sal_fs)
                _draw_vtext(xx, split_y + 5, f"Rs. {float(amt or 0):,.2f}", f_vd, sal_fs)
        _draw_vtext(x_sal_end - 7, bot_y + 122, 'Total', f_vdb, 7.2)
        _draw_vtext(x_sal_end - 7, split_y + 5, f"Rs. {float(b.get('total_earn') or 0):,.2f}", f_vdb, 7.0)

        # B. Deductions vertical entries
        _draw_vtext(x_sal_end + 12, bot_y + 6, 'B. Deductions', f_vdb, 8.0)
        ded_avail = max(20.0, x_ded_end - x_sal_end - 32.0)
        ded_slot = max(9.5, min(16.0, ded_avail / max(1, len(ded_heads))))
        ded_fs = 6.2 if len(ded_heads) > 10 else 6.8
        for idx, (hname, amt) in enumerate(ded_heads):
            xx = x_sal_end + 26 + idx * ded_slot
            if xx < x_ded_end - 15:
                _draw_vtext(xx, bot_y + 6, str(hname)[:24], f_vd, ded_fs)
                _draw_vtext(xx, split_y + 5, f"Rs. {float(amt or 0):,.2f}", f_vd, ded_fs)
        _draw_vtext(x_ded_end - 7, bot_y + 122, 'Total', f_vdb, 7.2)
        _draw_vtext(x_ded_end - 7, split_y + 5, f"Rs. {float(b.get('total_ded') or 0):,.2f}", f_vdb, 7.0)

        # Total Deductions & Net Payable right summary columns
        _draw_vtext(x_ded_end + 20, bot_y + 38, 'Total', f_vdb, 8.0)
        _draw_vtext(x_ded_end + 32, bot_y + 30, 'Deductions', f_vdb, 8.0)
        _draw_vtext(x_ded_end + 26, split_y + 5, f"Rs. {float(b.get('total_ded') or 0):,.2f}", f_vdb, 7.4)

        _draw_vtext(x_tded_end + 22, bot_y + 28, 'Net Payable', f_vdb, 8.0)
        _draw_vtext(x_tded_end + 22, split_y + 5, f"Rs. {float(b.get('net_pay') or 0):,.2f}", f_vdb, 7.4)

        # --- LOWER SECTION: 20-Column Register Grid (SALARIES / DEDUCTIONS / Acquittance) ---
        g_top = bot_y - 34.0
        c.setFont(f_vdb, 8.8)
        c.drawCentredString(w * 0.27, g_top + 8, 'SALARIES')
        c.drawCentredString(w * 0.63, g_top + 8, 'DEDUCTIONS')

        # 20 exact column widths summing to w
        raw_w = [20, 88, 28, 44, 24, 24, 22, 26, 40, 42, 36, 32, 32, 24, 24, 24, 48, 52, 54, 48]
        scale = w / float(sum(raw_w))
        cw = [x * scale for x in raw_w]
        xs = [0.0]
        for v in cw:
            xs.append(xs[-1] + v)

        hdr_h = 64.0
        num_h = 18.0
        rs_h = 18.0
        row_h = 18.0
        n_blank = 6
        g_bot = g_top - hdr_h - num_h - rs_h - n_blank * row_h

        c.setLineWidth(0.7)
        c.line(0, g_top, w, g_top)
        c.line(0, g_top - hdr_h, w, g_top - hdr_h)
        c.line(0, g_top - hdr_h - num_h, w, g_top - hdr_h - num_h)
        c.line(0, g_top - hdr_h - num_h - rs_h, w, g_top - hdr_h - num_h - rs_h)
        for ri in range(1, n_blank + 1):
            yy = g_top - hdr_h - num_h - rs_h - ri * row_h
            c.line(0, yy, w, yy)

        # Others sub-header horizontal rule across cols 14, 15, 16 (indices 13..15)
        others_mid = g_top - 22.0
        c.line(xs[13], others_mid, xs[16], others_mid)

        # Vertical grid lines
        for ci in range(1, len(xs) - 1):
            y_start = others_mid if ci in (14, 15) else g_top
            c.line(xs[ci], g_bot, xs[ci], y_start)

        # Column Header labels (some vertical matching live PDF!)
        _draw_vtext(xs[0] + cw[0] * 0.65, g_top - hdr_h + 10, 'Serial No.', f_vd, 7.2)
        c.setFont(f_vd, 7.4)
        c.drawString(xs[1] + 4, g_top - 16, 'Section of')
        c.drawString(xs[1] + 4, g_top - 27, 'Establishment')
        _draw_vtext(xs[2] + cw[2] * 0.62, g_top - hdr_h + 6, 'Leave Salary', f_vd, 7.0)
        _draw_vtext(xs[3] + 10, g_top - hdr_h + 4, 'Substantive', f_vd, 6.4)
        _draw_vtext(xs[3] + 19, g_top - hdr_h + 4, 'Officiating,', f_vd, 6.4)
        _draw_vtext(xs[3] + 28, g_top - hdr_h + 4, 'special', f_vd, 6.4)
        _draw_vtext(xs[3] + 37, g_top - hdr_h + 4, 'Personal Pay', f_vd, 6.4)

        horiz_hdrs = {
            4: 'D.P', 5: 'D.A', 6: 'I.R.', 7: 'ADA', 8: 'HRA/OAH', 9: 'Total',
            10: 'CPF/adv', 11: 'H.R.', 12: 'IT', 16: 'Total', 18: 'Remarks',
        }
        c.setFont(f_vd, 7.2)
        for ci, lbl in horiz_hdrs.items():
            c.drawCentredString((xs[ci] + xs[ci + 1]) / 2.0, g_top - hdr_h / 2.0, lbl)
        c.drawCentredString((xs[13] + xs[16]) / 2.0, g_top - 14, 'Others')
        c.drawCentredString((xs[17] + xs[18]) / 2.0, g_top - 26, 'Net')
        c.drawCentredString((xs[17] + xs[18]) / 2.0, g_top - 37, 'Payable')
        _draw_vtext(xs[19] + cw[19] * 0.56, g_top - hdr_h + 6, 'Acquittance', f_vd, 7.2)

        # Row of column numbers 1. .. 20. and Rs.
        c.setFont(f_vd, 7.2)
        for ci in range(20):
            cx = (xs[ci] + xs[ci + 1]) / 2.0
            c.drawCentredString(cx, g_top - hdr_h - 12, f"{ci + 1}.")
            if 1 <= ci <= 17:
                c.drawCentredString(cx, g_top - hdr_h - num_h - 12, 'Rs.')

        c.restoreState()


class _MixedBillCanvas(rl_canvas.Canvas):
    """Draws 'Page X of Y' bottom-right on Portrait pages and bottom-center on Landscape pages (matching LTC Bills Report.pdf)."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        f_ar, _, _, _, _ = _fonts()
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.saveState()
            self.setFont(f_ar, 7.5)
            self.setFillColor(colors.black)
            w, h = self._pagesize
            lbl = f"Page {self._pageNumber} of {num_pages}"
            if w > h:
                self.drawCentredString(w / 2.0, 14, lbl)
            else:
                self.drawRightString(w - 22, 14, lbl)
            self.restoreState()
            super().showPage()
        super().save()


def build_official_establishment_bill_pdf(bills_list):
    """
    Exact bit-by-bit 2-page Official CCS HAU Bill matching 'LTC Bills Report.pdf':
      - Page 1 (A4 Portrait): Head Chargeable + B. Deductions + 6-point Official Certificate Box + TAN
                              + Net Pay + Bank Scroll + Absentee Grid + Budget + Comptroller's Office
      - Page 2 (A4 Landscape): Bill of Officers and Establishment (Time Scale) with rotated vertical headers
    Accepts a single bill dict or a list of bill dicts (for batch Salary/LTC/Arrear bill printing).
    """
    f_ar, f_arb, f_vd, f_vdb, _ = _fonts()
    if isinstance(bills_list, dict):
        bills_list = [bills_list]
    buf = io.BytesIO()

    p_w, p_h = A4
    l_w, l_h = landscape(A4)
    doc = BaseDocTemplate(buf, pagesize=A4)
    p_frame = Frame(16, 22, p_w - 32, p_h - 34, id='pframe', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    l_frame = Frame(16, 24, l_w - 32, l_h - 38, id='lframe', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id='Portrait', frames=[p_frame], pagesize=A4),
        PageTemplate(id='Landscape', frames=[l_frame], pagesize=landscape(A4)),
    ])

    usable_w = p_w - 32
    styles = getSampleStyleSheet()
    st_univ = ParagraphStyle('EBUniv', parent=styles['Normal'], fontName=f_vdb, fontSize=11.0, leading=14.0, alignment=TA_CENTER)
    st_bno = ParagraphStyle('EBBno', parent=styles['Normal'], fontName=f_vdb, fontSize=8.4, leading=10.5, alignment=TA_LEFT)
    st_hc = ParagraphStyle('EBHC', parent=styles['Normal'], fontName=f_vdb, fontSize=9.0, leading=11.0, alignment=TA_CENTER)
    st_th_l = ParagraphStyle('EBTHL', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.5, alignment=TA_LEFT)
    st_th_c = ParagraphStyle('EBTHC', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.5, alignment=TA_CENTER)
    st_th_r = ParagraphStyle('EBTHR', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=9.5, alignment=TA_RIGHT)
    st_td_l = ParagraphStyle('EBTDL', parent=styles['Normal'], fontName=f_vd, fontSize=7.5, leading=9.2, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('EBTDC', parent=styles['Normal'], fontName=f_vd, fontSize=7.5, leading=9.2, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('EBTDR', parent=styles['Normal'], fontName=f_vd, fontSize=7.5, leading=9.2, alignment=TA_RIGHT)
    st_cert_h = ParagraphStyle('EBCertH', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.0, alignment=TA_LEFT)
    st_cert = ParagraphStyle('EBCert', parent=styles['Normal'], fontName=f_vd, fontSize=6.8, leading=8.4, alignment=TA_LEFT)
    st_bold = ParagraphStyle('EBBold', parent=styles['Normal'], fontName=f_vdb, fontSize=8.0, leading=10.4, alignment=TA_LEFT)
    st_grid_h = ParagraphStyle('EBGH', parent=styles['Normal'], fontName=f_vdb, fontSize=7.2, leading=8.8, alignment=TA_CENTER)
    st_comp_c = ParagraphStyle('EBCC', parent=styles['Normal'], fontName=f_vdb, fontSize=7.8, leading=10.0, alignment=TA_CENTER)

    lp = _logo_path()
    elements = []

    for bi, b in enumerate(bills_list):
        if bi > 0:
            elements.append(NextPageTemplate('Portrait'))
            elements.append(PageBreak())

        logo_cell = Image(lp, width=54, height=54) if os.path.isfile(lp) else ''
        hdr = Table([[
            '',
            logo_cell,
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA<br/>AGRICULTURAL UNIVERSITY, HISAR', st_univ),
        ]], colWidths=[72, 66, usable_w - 138])
        hdr.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(hdr)
        elements.append(Spacer(1, 2))

        left_w = 248.0
        right_w = usable_w - left_w - 6.0

        # Bill No line right above the certificate box (exact live position!)
        elements.append(Table([['', Paragraph(f"Bill No : &nbsp;&nbsp;{xml_escape(str(b.get('billno') or ''))}", st_bno)]],
                              colWidths=[left_w + 6, right_w]))
        elements.append(Spacer(1, 2))

        # --- LEFT STACK: Head Chargeable + B. Deductions ---
        n_total_heads = len(b.get('earn_heads') or []) + len(b.get('ded_heads') or [])
        compact = (n_total_heads > 12)
        st_l_l = ParagraphStyle('EBLC_L', parent=st_td_l, fontSize=6.4, leading=7.5) if compact else st_td_l
        st_l_c = ParagraphStyle('EBLC_C', parent=st_td_c, fontSize=6.4, leading=7.5) if compact else st_td_c
        st_l_r = ParagraphStyle('EBLC_R', parent=st_td_r, fontSize=6.4, leading=7.5) if compact else st_td_r
        st_lh_l = ParagraphStyle('EBLH_L', parent=st_th_l, fontSize=7.0, leading=8.2) if compact else st_th_l
        st_lh_c = ParagraphStyle('EBLH_C', parent=st_th_c, fontSize=7.0, leading=8.2) if compact else st_th_c
        st_lh_r = ParagraphStyle('EBLH_R', parent=st_th_r, fontSize=7.0, leading=8.2) if compact else st_th_r
        row_pad = 1.1 if compact else 2.5

        hc_rows = [
            [Paragraph('Head Chargeable', st_hc), '', ''],
            [Paragraph('Sr.No.', st_lh_c), Paragraph('Head', st_lh_l), Paragraph('Amount(Rs)', st_lh_r)],
        ]
        for idx, (hname, amt) in enumerate(b.get('earn_heads') or [], 1):
            hc_rows.append([
                Paragraph(f"{idx}.", st_l_c),
                Paragraph(xml_escape(str(hname)), st_l_l),
                Paragraph(f"{float(amt or 0):,.2f}", st_l_r),
            ])
        hc_rows.append(['', Paragraph('Total', st_lh_c), Paragraph(f"{float(b.get('total_earn') or 0):,.2f}", st_l_r)])

        hc_tbl = Table(hc_rows, colWidths=[36, left_w - 106, 70])
        hc_last = len(hc_rows) - 1
        hc_tbl.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
            ('SPAN', (0, 0), (2, 0)),
            ('LINEBELOW', (0, 0), (-1, 0), 0.8, colors.black),
            ('LINEABOVE', (0, hc_last), (-1, hc_last), 0.7, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), row_pad), ('BOTTOMPADDING', (0, 0), (-1, -1), row_pad),
            ('LEFTPADDING', (0, 0), (-1, -1), 2.5), ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
        ]))

        ded_rows = [[Paragraph('B. Deductions', st_lh_l), Paragraph('Amount(Rs)', st_lh_r)]]
        for hname, amt in (b.get('ded_heads') or [('Income Tax', 0.0)]):
            ded_rows.append([
                Paragraph(xml_escape(str(hname)), st_l_l),
                Paragraph(f"{float(amt or 0):,.2f}", st_l_r),
            ])
        ded_rows.append([Paragraph('Total Deductions', st_lh_c), Paragraph(f"{float(b.get('total_ded') or 0):,.2f}", st_l_r)])

        ded_tbl = Table(ded_rows, colWidths=[left_w - 72, 72])
        ded_last = len(ded_rows) - 1
        ded_tbl.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
            ('LINEABOVE', (0, ded_last), (-1, ded_last), 0.7, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), row_pad), ('BOTTOMPADDING', (0, 0), (-1, -1), row_pad),
            ('LEFTPADDING', (0, 0), (-1, -1), 2.5), ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
        ]))

        left_stack = [hc_tbl, Spacer(1, 5 if compact else 14), ded_tbl]

        # --- RIGHT BOX: Official 6-Point Disbursement Certificate ---
        tan_txt = xml_escape(str(b.get('tan_no') or ''))
        cert_body = (
            f"1. Received contents and certified that I have satisfied myself that all emoluments included in bills drawn.<br/>"
            f"1 month* &nbsp;&nbsp;&nbsp; <b>TAN &nbsp;&nbsp;{tan_txt}</b><br/>"
            f"2 months previous to this date, 3 months With the exception of those detailed below (of which the total has been refunded by deductions from this bill), have been disbursed to the proper persons, and that their acquittances have been taken and filed in my office with receipt stamps duty cancelled for every payment in excess of Rs. 20.<br/>"
            f"* One line to be used and the other scored out.<br/>"
            f"2. Certified that no person in superior service has been absent either on other duty or suspension with or witout leave (except on casual leave during the month)<br/>"
            f"Note : When an absentee statement accompanies the bill, this certificate should be struck out.<br/>"
            f"3. Certified that on leave has been granted until by reference to the applicant's service book, leave accounts and to the leave rules applicable to him. I had satisfied myself that it was admissible and that all grants of leave and departures on and returns from leave all period of suspension and deputation and other events which are required under the rules to be so recorded in the service books and leave account under my initial or have been recorded under Comptroller's attestation.<br/>"
            f"4. Certified that no person for whom house-rent allowance has been drawn in this bill has been in occupation of University accommodation/rent free during the period for which the allowance has been drawn or has refused a house allotted b the University.<br/>"
            f"5. In the case of employees for who compensatory allowance has been drawn during leave, it is certified that the certificate regarding the likelihood of the employees to return on the expiry of the leave to the post to which the compensatory allowance was embodied in the original under sanctioning the leaves.<br/>"
            f"6. Certified that all appointment and permanent promotions and such of the officiating promotion besides punishments as have to entered into the S/books as per column in the Standard Form No. FR 10, have been entered in the S/Book of the persons concerned under my initial/Comptroller's attestation.<br/><br/>"
            f"(Signature &amp; Designation<br/>of Disbursing Officer)"
        )
        cert_tbl = Table([
            [Paragraph(xml_escape(str(b.get('scheme_full') or '')), st_cert_h)],
            [Paragraph(cert_body, st_cert)],
        ], colWidths=[right_w])
        cert_tbl.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))

        main_split = Table([[left_stack, '', cert_tbl]], colWidths=[left_w, 6, right_w])
        main_split.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(main_split)
        elements.append(Spacer(1, 3 if compact else 6))

        net_val = float(b.get('net_pay') or 0)
        words = _number_to_words(net_val).upper().replace('RUPEES ', '').replace(' RUPEES', '')
        np_tbl = Table([
            [Paragraph('Net Pay :', st_bold), Paragraph(f"{net_val:,.2f}", st_bold)],
            [Paragraph('Dept/ Section :', st_bold), Paragraph(xml_escape(str(b.get('ddo_name') or '')), st_bold)],
        ], colWidths=[96, usable_w - 96])
        np_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), 1 if compact else 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1 if compact else 2),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(np_tbl)
        elements.append(Spacer(1, 1 if compact else 2))
        elements.append(Paragraph(
            f"Verified and passed for payment of Rs. {net_val:,.2f} &nbsp;(In Words) Rs. ( {xml_escape(words)})",
            st_bold,
        ))
        elements.append(Spacer(1, 2 if compact else 4))
        chq_tbl = Table([[
            Paragraph('Cheque in favour of Bank Scroll', st_bold),
            Paragraph(xml_escape(str(b.get('in_fav_bank') or '')), st_td_l),
        ]], colWidths=[176, usable_w - 176])
        chq_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(chq_tbl)
        elements.append(Spacer(1, 5 if compact else 10))

        # --- 11-COLUMN BLANK ABSENTEE / ESTABLISHMENT GRID ---
        ab_w = [70, 52, 46, 48, 38, 44, 34, 40, 44, 46, 46, usable_w - 508]
        ab_rows = [
            [
                Paragraph('Section of<br/>Establishment', st_grid_h),
                Paragraph('Name', st_grid_h),
                Paragraph('Period', st_grid_h),
                Paragraph('Amount', st_grid_h), '', '', '', '',
                Paragraph('Section<br/>of Estt.', st_grid_h),
                Paragraph('Name', st_grid_h),
                Paragraph('Period', st_grid_h),
                Paragraph('Amount', st_grid_h),
            ],
            [
                '', '', '',
                Paragraph('Pay+GP', st_grid_h), Paragraph('DA', st_grid_h),
                Paragraph('OA &amp; H', st_grid_h), Paragraph('CPF', st_grid_h), Paragraph('Total', st_grid_h),
                '', '', '', '',
            ],
            [''] * 12,
            [''] * 12,
            [''] * 12,
        ]
        ab_rh = [14, 12, 12, 12, 12] if compact else [15, 14, 18, 18, 18]
        ab_tbl = Table(ab_rows, colWidths=ab_w, rowHeights=ab_rh)
        ab_tbl.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
            ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
            ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)), ('SPAN', (2, 0), (2, 1)),
            ('SPAN', (3, 0), (7, 0)),
            ('SPAN', (8, 0), (8, 1)), ('SPAN', (9, 0), (9, 1)), ('SPAN', (10, 0), (10, 1)), ('SPAN', (11, 0), (11, 1)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 1.5), ('RIGHTPADDING', (0, 0), (-1, -1), 1.5),
        ]))
        elements.append(ab_tbl)
        elements.append(Spacer(1, 7 if compact else 22))

        # --- BOTTOM BUDGET & COMPTROLLER'S OFFICE SPLIT ---
        bpad = 1.5 if compact else 3.0
        bud_tbl = Table([
            [Paragraph('Allotment for the current year', st_bold), Paragraph('. . . . . . . . . . . . . . . .', st_td_l)],
            [Paragraph('Amount of present bill', st_bold), Paragraph('. . . . . . . . . . . . . . . .', st_td_l)],
            [Paragraph('Total of previous bills', st_bold), Paragraph('. . . . . . . . . . . . . . . .', st_td_l)],
            [Paragraph('Total to-date', st_bold), Paragraph('. . . . . . . . . . . . . . . .', st_td_l)],
            [Paragraph('Balance available', st_bold), Paragraph('. . . . . . . . . . . . . . . .', st_td_l)],
        ], colWidths=[148, 120])
        bud_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), bpad), ('BOTTOMPADDING', (0, 0), (-1, -1), bpad),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ]))

        comp_tbl = Table([
            [Paragraph("For use in comptroller's office", st_comp_c), ''],
            [Paragraph('Pay Rs.', st_bold), ''],
            [Paragraph('Rupees', st_bold), ''],
            ['', Paragraph('Comptroller', st_comp_c)],
            [Paragraph('Paid-vide cheque No.', st_bold), Paragraph('. . . . . . . . . . . . . . . . .', st_td_l)],
            [Paragraph('Reviewer &nbsp;&nbsp;&nbsp;&nbsp; Dt................Classified', st_bold), ''],
            [Paragraph('Paid &amp; Cancelled', st_bold), ''],
            ['', ''],
            [Paragraph('Accounts Officer', st_bold), Paragraph('Asstt.', st_comp_c)],
        ], colWidths=[116, 130])
        comp_tbl.setStyle(TableStyle([
            ('SPAN', (0, 0), (1, 0)),
            ('SPAN', (0, 5), (1, 5)),
            ('SPAN', (0, 6), (1, 6)),
            ('LINEBELOW', (1, 1), (1, 1), 0.8, colors.black),
            ('LINEBELOW', (1, 2), (1, 2), 0.8, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), bpad), ('BOTTOMPADDING', (0, 0), (-1, -1), bpad),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ]))

        bot_split = Table([[bud_tbl, '', comp_tbl]], colWidths=[270, usable_w - 518, 248])
        bot_split.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(bot_split)

        # --- PAGE 2: LANDSCAPE BILL OF OFFICERS AND ESTABLISHMENT (TIME SCALE) ---
        elements.append(NextPageTemplate('Landscape'))
        elements.append(PageBreak())
        elements.append(_EstablishmentLandscapePageFlowable(l_w - 32, l_h - 40, b))

    doc.build(elements, canvasmaker=_MixedBillCanvas)
    buf.seek(0)
    return buf
