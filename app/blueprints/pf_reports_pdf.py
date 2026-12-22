"""
Exact live Crystal Report PDF generator for PF / Provident Fund Reports:
- GPF / CPF / NPS YEARLY STATEMENT (GPF DETAIL REPORT / CPF DETAIL REPORT)
Matches CCS HAU live Crystal Report layout pixel-for-pixel:
  - Landscape A4, University logo top-left, Date & Time top-right
  - O/B SUBS, GPF NO / CPF NO, Name header block
  - 2-row grouped header: S. No. | Months | GPF SUBSCRIPTION (REC. ADV, COMP, Optnl, Arrears, Sub Total, Tot) | Withdrawls (Refund, Non_Refu) | Final Payment
  - Exact April label "MARCH YY Paid in APRIL YY", integer values, Yearly Interest@rate + Yes/No row, bold Total row, centered page number footer
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import report_engine as re_eng


MONTH_LABELS = {
    1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
    7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER',
}


def format_pf_month_label(month_id, year_id):
    m = int(month_id or 4)
    yy = str(int(year_id or datetime.now().year))[-2:]
    if m == 4:
        return f"MARCH {yy} Paid in APRIL {yy}"
    return f"{MONTH_LABELS.get(m, str(m))} {yy}"


def _int_fmt(val):
    try:
        return str(int(round(float(val or 0))))
    except Exception:
        return '0'


def _st(name, font, size, align=TA_LEFT, leading=None):
    return ParagraphStyle(
        name=name, fontName=font, fontSize=size,
        leading=leading or (size + 2.5), alignment=align, textColor=colors.black,
    )


def _logo_img(w=52, h=52):
    lp = re_eng._logo_path()
    if lp and os.path.isfile(lp):
        try:
            return Image(lp, width=w, height=h)
        except Exception:
            pass
    return ''


class CenteredPageNumCanvas(rl_canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont('Helvetica', 8)
            self.drawCentredString(self._pagesize[0] / 2.0, 14, str(self._pageNumber))
            super().showPage()
        super().save()


def build_pf_detail_statement_pdf(statements, fin_name, pf_type='G'):
    """Builds exact live GPF/CPF YEARLY STATEMENT landscape PDF (1 page per employee)."""
    re_eng._ensure_fonts()
    f_reg, f_bold = re_eng.FONT_VERDANA, re_eng.FONT_VERDANA_B
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4),
        leftMargin=36, rightMargin=36, topMargin=22, bottomMargin=28,
    )
    pw = doc.width

    pft_lbl = {'G': 'GPF', 'C': 'CPF', 'P': 'NPS'}.get((pf_type or 'G').upper(), 'GPF')
    fy_disp = str(fin_name or '').replace('--', '-').replace('  ', ' ').strip()
    if '-' in fy_disp and ' - ' not in fy_disp:
        parts = [p.strip() for p in fy_disp.split('-', 1)]
        fy_disp = f"{parts[0]} - {parts[1]}"

    now = datetime.now()
    dt_str = now.strftime('%d/%m/%Y')
    tm_str = now.strftime('%I:%M:%S%p').lstrip('0')

    s_uni = _st('uni', f_bold, 11.5, TA_CENTER, 14)
    s_sub = _st('sub', f_bold, 9.5, TA_CENTER, 13)
    s_dt_l = _st('dtl', f_bold, 7.5, TA_LEFT, 10)
    s_dt_v = _st('dtv', f_reg, 7.5, TA_LEFT, 10)
    s_meta_l = _st('ml', f_bold, 8.5, TA_LEFT, 12)
    s_meta_v = _st('mv', f_reg, 8.5, TA_LEFT, 12)
    s_th = _st('th', f_bold, 8.2, TA_CENTER, 10.5)
    s_td_c = _st('tdc', f_reg, 8.0, TA_CENTER, 10.5)
    s_td_l = _st('tdl', f_reg, 8.0, TA_LEFT, 10.5)
    s_td_r = _st('tdr', f_reg, 8.0, TA_RIGHT, 10.5)
    s_td_lb = _st('tdlb', f_bold, 8.0, TA_LEFT, 10.5)
    s_td_rb = _st('tdrb', f_bold, 8.2, TA_RIGHT, 10.5)

    # 11 columns matching exact proportions of live PDF
    col_w = [
        pw * 0.045,  # S. No.
        pw * 0.175,  # Months
        pw * 0.075,  # REC. ADV
        pw * 0.075,  # COMP
        pw * 0.065,  # Optnl
        pw * 0.070,  # Arrears
        pw * 0.095,  # Sub Total
        pw * 0.110,  # Tot
        pw * 0.070,  # Refund
        pw * 0.075,  # Non_Refu
        pw * 0.145,  # Final Payment
    ]

    story = []
    if not statements:
        statements = [{
            'pf_no': '-', 'emp_name': 'No Record Found', 'ob_subs': 0,
            'int_rate': 0.0, 'yearly_int': 0, 'closing_bal': 0,
            'is_final': 'No', 'months': [],
        }]

    for idx_s, st in enumerate(statements):
        if idx_s > 0:
            story.append(PageBreak())

        dt_tbl = Table([
            [Paragraph("Date:", s_dt_l), Paragraph(dt_str, s_dt_v)],
            [Paragraph("Time:", s_dt_l), Paragraph(tm_str, s_dt_v)],
        ], colWidths=[34, 66])
        dt_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), 1),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ]))

        hdr = Table([[
            _logo_img(50, 50),
            [
                Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
                Spacer(1, 5),
                Paragraph(f"{pft_lbl} YEARLY STATEMENT", s_sub),
                Spacer(1, 3),
                Paragraph(f"YEAR &nbsp;&nbsp; {xml_escape(fy_disp)}", s_sub),
            ],
            dt_tbl,
        ]], colWidths=[64, pw - 168, 104])
        hdr.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
        story.append(hdr)
        story.append(Spacer(1, 14))

        meta = Table([
            [Paragraph("O/B SUBS :", s_meta_l), Paragraph(_int_fmt(st.get('ob_subs')), s_meta_v), '', '', ''],
            [
                Paragraph(f"{pft_lbl} NO :", s_meta_l),
                Paragraph(xml_escape(str(st.get('pf_no') or '')), s_meta_v),
                '',
                Paragraph("Name :", s_meta_l),
                Paragraph(xml_escape(str(st.get('emp_name') or '')), s_meta_v),
            ],
        ], colWidths=[72, 130, 80, 58, pw - 340])
        meta.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(meta)
        story.append(Spacer(1, 8))

        tdata = [
            [
                Paragraph("S. No.", s_th),
                Paragraph("Months", s_th),
                Paragraph(f"{pft_lbl} SUBSCRIPTION", s_th), '', '', '', '', '',
                Paragraph("Withdrawls", s_th), '',
                Paragraph("Final Payment", s_th),
            ],
            [
                '', '',
                Paragraph("REC. ADV", s_th),
                Paragraph("COMP", s_th),
                Paragraph("Optnl", s_th),
                Paragraph("Arrears", s_th),
                Paragraph("Sub Total", s_th),
                Paragraph("Tot", s_th),
                Paragraph("Refund", s_th),
                Paragraph("Non_Refu", s_th),
                '',
            ],
        ]

        for i, m in enumerate(st.get('months', []), 1):
            tdata.append([
                Paragraph(str(i), s_td_c),
                Paragraph(xml_escape(str(m.get('month_label') or '')), s_td_l),
                Paragraph(_int_fmt(m.get('rec_adv')), s_td_r),
                Paragraph(_int_fmt(m.get('comp')), s_td_r),
                Paragraph(_int_fmt(m.get('optnl')), s_td_r),
                Paragraph(_int_fmt(m.get('arrears')), s_td_r),
                Paragraph(_int_fmt(m.get('sub_total')), s_td_r),
                Paragraph(_int_fmt(m.get('tot')), s_td_r),
                Paragraph(_int_fmt(m.get('refund')), s_td_r),
                Paragraph(_int_fmt(m.get('non_refu')), s_td_r),
                Paragraph('', s_td_l),
            ])

        rate_f = float(st.get('int_rate') or 0.0)
        tdata.append([
            Paragraph('', s_td_c),
            Paragraph(f"Yearly Interest@{rate_f:.1f}", s_td_lb),
            '', '', '', '',
            Paragraph(_int_fmt(st.get('yearly_int')), s_td_r),
            '', '', '',
            Paragraph(xml_escape(str(st.get('is_final') or 'No')), s_td_l),
        ])
        tdata.append([
            Paragraph('', s_td_c),
            Paragraph("Total", s_td_lb),
            '', '', '', '', '',
            Paragraph(_int_fmt(st.get('closing_bal')), s_td_rb),
            '', '', '',
        ])

        tbl = Table(tdata, colWidths=col_w, repeatRows=2)
        tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
            ('SPAN', (2, 0), (7, 0)),   # GPF SUBSCRIPTION
            ('SPAN', (8, 0), (9, 0)),   # Withdrawls
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(tbl)

    doc.build(story, canvasmaker=CenteredPageNumCanvas)
    buf.seek(0)
    return buf



def build_pf_monthly_ledger_pdf(rows, fin_name, month_name, year_val, pf_type='G'):
    """Builds exact live 'GPF Ledger HAU Monthly Report - YYYY - YYYY' landscape PDF matching live Crystal Report."""
    re_eng._ensure_fonts()
    f_reg, f_bold = re_eng.FONT_VERDANA, re_eng.FONT_VERDANA_B
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4),
        leftMargin=26, rightMargin=26, topMargin=20, bottomMargin=34,
    )
    pw = doc.width

    pft_lbl = {'G': 'GPF', 'C': 'CPF', 'P': 'NPS'}.get((pf_type or 'G').upper(), 'GPF')
    fy_disp = str(fin_name or '').replace('--', '-').replace('  ', ' ').strip()
    if '-' in fy_disp and ' - ' not in fy_disp:
        parts = [p.strip() for p in fy_disp.split('-', 1)]
        fy_disp = f"{parts[0]} - {parts[1]}"

    now = datetime.now()
    dt_str = now.strftime('%d/%m/%Y')
    tm_str = now.strftime('%I:%M:%S%p').lstrip('0')

    s_uni = _st('m_uni', f_bold, 11.2, TA_CENTER, 14)
    s_sub = _st('m_sub', f_bold, 10.2, TA_CENTER, 13)
    s_dt_l = _st('m_dtl', f_bold, 7.2, TA_LEFT, 9.5)
    s_dt_v = _st('m_dtv', f_reg, 7.2, TA_LEFT, 9.5)
    s_mon = _st('m_mon', f_bold, 9.0, TA_LEFT, 12)
    s_th = _st('m_th', f_bold, 7.8, TA_CENTER, 10)
    s_td_c = _st('m_tdc', f_reg, 7.8, TA_CENTER, 10)
    s_td_cb = _st('m_tdcb', f_bold, 7.8, TA_CENTER, 10)
    s_td_l = _st('m_tdl', f_reg, 7.8, TA_LEFT, 10)
    s_td_r = _st('m_tdr', f_reg, 7.8, TA_RIGHT, 10)
    s_tot_l = _st('m_totl', f_bold, 8.0, TA_CENTER, 10.5)
    s_tot_r = _st('m_totr', f_bold, 8.0, TA_RIGHT, 10.5)

    dt_tbl = Table([
        [Paragraph("Date:", s_dt_l), Paragraph(dt_str, s_dt_v)],
        [Paragraph("Time:", s_dt_l), Paragraph(tm_str, s_dt_v)],
    ], colWidths=[34, 66])
    dt_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('LEFTPADDING', (0, 0), (-1, -1), 2), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
    ]))

    hdr = Table([[
        _logo_img(52, 52),
        [
            Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", s_uni),
            Spacer(1, 14),
            Paragraph(f"{pft_lbl} Ledger HAU Monthly Report - {xml_escape(fy_disp)}", s_sub),
        ],
        dt_tbl,
    ]], colWidths=[64, pw - 168, 104])
    hdr.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))

    story = [hdr, Spacer(1, 8)]
    mon_heading = f"{(month_name or '').upper()}-{year_val}" if month_name and year_val else (month_name or '')
    if mon_heading:
        story.append(Paragraph(xml_escape(mon_heading), s_mon))
        story.append(Spacer(1, 4))

    # 13 exact live columns:
    # S.No | Name | GPF No. | Opening Balance | Subscription (Recovery of Adv, Total Recovery, Comp, Optional, Arrear, Total) | Withdrawls (Refund, Non Refund) | Balance GPF
    col_w = [
        pw * 0.036,  # S.No
        pw * 0.132,  # Name
        pw * 0.056,  # GPF No.
        pw * 0.082,  # Opening Balance
        pw * 0.082,  # Recovery of Adv
        pw * 0.082,  # Total Recovery
        pw * 0.082,  # Comp
        pw * 0.062,  # Optional
        pw * 0.064,  # Arrear
        pw * 0.082,  # Total
        pw * 0.074,  # Refund
        pw * 0.074,  # Non Refund
        pw * 0.092,  # Balance GPF
    ]

    tdata = [
        [
            Paragraph("S.No", s_th),
            Paragraph("Name", s_th),
            Paragraph(f"{pft_lbl}<br/>No.", s_th),
            Paragraph("Opening<br/>Balance", s_th),
            Paragraph("Subscription", s_th), '', '', '', '', '',
            Paragraph("Withdrawls", s_th), '',
            Paragraph(f"Balance {pft_lbl}", s_th),
        ],
        [
            '', '', '', '',
            Paragraph("Recovery<br/>of Adv", s_th),
            Paragraph("Total<br/>Recovery", s_th),
            Paragraph("Comp", s_th),
            Paragraph("Optio<br/>nal", s_th),
            Paragraph("Arrear", s_th),
            Paragraph("Total", s_th),
            Paragraph("Refund", s_th),
            Paragraph("Non<br/>Refund", s_th),
            '',
        ],
    ]

    t_ob = t_rec = t_trec = t_comp = t_opt = t_arr = t_sub = t_ref = t_nr = t_bal = 0.0
    for idx, r in enumerate(rows, 1):
        ob = float(r.get('op_bal') or 0)
        rec = float(r.get('rec_adv') or 0)
        trec = float(r.get('tot_rec') or rec)
        comp = float(r.get('comp') or 0)
        opt = float(r.get('optnl') or 0)
        arr = float(r.get('arrear') or 0)
        sub = float(r.get('sub_total') or (trec + comp + opt + arr))
        ref = float(r.get('refund') or 0)
        nr = float(r.get('non_refu') or 0)
        bal = float(r.get('bal_gpf') or (ob + sub - ref - nr))
        t_ob += ob; t_rec += rec; t_trec += trec; t_comp += comp; t_opt += opt
        t_arr += arr; t_sub += sub; t_ref += ref; t_nr += nr; t_bal += bal
        tdata.append([
            Paragraph(str(idx), s_td_r),
            Paragraph(xml_escape(str(r.get('emp_name') or '')), s_td_l),
            Paragraph(xml_escape(str(r.get('pf_no') or '')), s_td_cb),
            Paragraph(_int_fmt(ob), s_td_r),
            Paragraph(f"{rec:,.2f}", s_td_r),
            Paragraph(f"{trec:,.2f}", s_td_r),
            Paragraph(f"{comp:,.2f}", s_td_r),
            Paragraph(f"{opt:,.2f}", s_td_r),
            Paragraph(f"{arr:,.2f}", s_td_r),
            Paragraph(f"{sub:,.2f}", s_td_r),
            Paragraph(f"{ref:,.2f}", s_td_r),
            Paragraph(f"{nr:,.2f}", s_td_r),
            Paragraph(_int_fmt(bal), s_td_r),
        ])

    tdata.append([
        '',
        Paragraph("Grand Total", s_tot_l),
        '',
        Paragraph(_int_fmt(t_ob), s_tot_r),
        Paragraph(_int_fmt(t_rec), s_tot_r),
        Paragraph(_int_fmt(t_trec), s_tot_r),
        Paragraph(_int_fmt(t_comp), s_tot_r),
        Paragraph(_int_fmt(t_opt), s_tot_r),
        Paragraph(_int_fmt(t_arr), s_tot_r),
        Paragraph(_int_fmt(t_sub), s_tot_r),
        Paragraph(_int_fmt(t_ref), s_tot_r),
        Paragraph(_int_fmt(t_nr), s_tot_r),
        Paragraph(_int_fmt(t_bal), s_tot_r),
    ])

    tbl = Table(tdata, colWidths=col_w, repeatRows=2)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
        ('SPAN', (4, 0), (9, 0)),    # Subscription
        ('SPAN', (10, 0), (11, 0)),  # Withdrawls
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 14))

    foot_tot = Table([['', Paragraph("Total", s_tot_r), Paragraph(_int_fmt(t_bal), s_tot_r)]],
                     colWidths=[pw * 0.78, pw * 0.10, pw * 0.12])
    story.append(foot_tot)

    doc.build(story, canvasmaker=CenteredPageNumCanvas)
    buf.seek(0)
    return buf

def build_pf_loan_refund_pdf(rows, title='GPF REFUND REPORT'):
    """Builds exact live Portrait A4 'GPF REFUND REPORT' PDF (7 cols, repeating header, Total :- row)."""
    re_eng._ensure_fonts()
    f_reg, f_bold = re_eng.FONT_VERDANA, re_eng.FONT_VERDANA_B
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=26, rightMargin=22, topMargin=88, bottomMargin=26,
    )
    pw = doc.width

    now = datetime.now()
    dt_str = now.strftime('%m/%d/%Y')
    tm_str = now.strftime('%I:%M:%S%p').lstrip('0')
    lp = re_eng._logo_path()

    def _draw_header(canv, _doc):
        canv.saveState()
        page_w, page_h = A4
        if lp and os.path.isfile(lp):
            try:
                canv.drawImage(lp, 26, page_h - 74, width=54, height=54, preserveAspectRatio=True, mask='auto')
            except Exception:
                pass
        canv.setFont(f_bold, 10.5)
        canv.drawCentredString(page_w / 2.0 + 18, page_h - 38, "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR")
        canv.setFont(f_bold, 9.8)
        canv.drawCentredString(page_w / 2.0 + 10, page_h - 58, title)
        canv.setFont(f_bold, 7.2)
        canv.drawString(page_w - 110, page_h - 54, "Date :")
        canv.setFont(f_reg, 7.2)
        canv.drawString(page_w - 82, page_h - 54, dt_str)
        canv.setFont(f_bold, 7.2)
        canv.drawString(page_w - 110, page_h - 66, "Time :")
        canv.setFont(f_reg, 7.2)
        canv.drawString(page_w - 82, page_h - 66, tm_str)
        canv.restoreState()

    s_th = _st('lr_th', f_bold, 8.0, TA_CENTER, 10.5)
    s_td_r = _st('lr_tdr', f_reg, 8.0, TA_RIGHT, 10.5)
    s_td_l = _st('lr_tdl', f_reg, 8.0, TA_LEFT, 10.5)
    s_tot_r = _st('lr_totr', f_bold, 8.2, TA_RIGHT, 10.5)

    # 7 exact columns: S.No | Emp Code | Emp Name | PF No. | Amount | Interest | No. of Installment
    col_w = [pw * 0.065, pw * 0.145, pw * 0.295, pw * 0.115, pw * 0.130, pw * 0.125, pw * 0.125]
    tdata = [[
        Paragraph("S.No", s_th),
        Paragraph("Emp Code", s_th),
        Paragraph("Emp Name", s_th),
        Paragraph("PF No.", s_th),
        Paragraph("Amount", s_th),
        Paragraph("Interest", s_th),
        Paragraph("No. of<br/>Installment", s_th),
    ]]

    t_amt = 0.0
    t_int = 0.0
    for idx, r in enumerate(rows, 1):
        amt = float(r.get('amt') or 0)
        intr = float(r.get('interest') or 0)
        inst = int(r.get('installment') or 0)
        t_amt += amt
        t_int += intr
        tdata.append([
            Paragraph(str(idx), s_td_r),
            Paragraph(xml_escape(str(r.get('emp_code') or '')), s_td_l),
            Paragraph(xml_escape(str(r.get('emp_name') or '')), s_td_l),
            Paragraph(xml_escape(str(r.get('pf_no') or '')), s_td_l),
            Paragraph(_int_fmt(amt), s_td_r),
            Paragraph(_int_fmt(intr), s_td_r),
            Paragraph(str(inst), s_td_r),
        ])

    tdata.append([
        '', '', '',
        Paragraph("Total :-", s_tot_r),
        Paragraph(_int_fmt(t_amt), s_tot_r),
        Paragraph(f"{t_int:.2f}", s_tot_r),
        '',
    ])

    tbl = Table(tdata, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 8),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
        ('TOPPADDING', (0, 1), (-1, -1), 4.5),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    doc.build([tbl], onFirstPage=_draw_header, onLaterPages=_draw_header)
    buf.seek(0)
    return buf
