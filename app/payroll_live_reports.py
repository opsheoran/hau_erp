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
    Image,
    PageBreak,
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
    """Draws 'Page X of Y' bottom-right (matching Arrear BankStatement & IT Arrear Report)."""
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
            data.append(['', '', '', '', Paragraph('<b>Total</b>', st_tot_r), Paragraph(f"<b>{bank_tot:,.2f}</b>", st_tot_r)])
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
        elements.append(Spacer(1, 10))

        ver_txt = f"<b>Verified For Rs. :</b> {'Rs. ' if is_arrear else ''}&nbsp;&nbsp;<b>{bank_tot:,.2f}</b>"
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
        doc.build(elements, canvasmaker=_NumberedCanvas)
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
