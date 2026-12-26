import io
import os
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER
from pypdf import PdfReader, PdfWriter


_ONES = [
    '', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE',
    'TEN', 'ELEVEN', 'TWELVE', 'THIRTEEN', 'FOURTEEN', 'FIFTEEN', 'SIXTEEN',
    'SEVENTEEN', 'EIGHTEEN', 'NINETEEN',
]
_TENS = ['', '', 'TWENTY', 'THIRTY', 'FORTY', 'FIFTY', 'SIXTY', 'SEVENTY', 'EIGHTY', 'NINETY']
_MONTHS = [
    '', 'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
]


def _two_digits(n):
    if n < 20:
        return _ONES[n]
    t, u = divmod(n, 10)
    return f"{_TENS[t]}-{_ONES[u]}" if u else _TENS[t]


def _three_digits(n):
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(f"{_ONES[h]} HUNDRED")
    if r:
        parts.append(_two_digits(r))
    return ' '.join(parts)


def amount_to_indian_words(amount, include_rupees=True):
    """Exact live Crystal Report Indian currency wording."""
    val = round(abs(float(amount or 0)), 2)
    rupees = int(val)
    paise = int(round((val - rupees) * 100))
    if rupees == 0 and paise == 0:
        return 'ZERO RUPEES ONLY' if include_rupees else 'ZERO ONLY'

    parts = []
    crores, rem = divmod(rupees, 10000000)
    lakhs, rem = divmod(rem, 100000)
    thousands, rem = divmod(rem, 1000)
    if crores:
        parts.append(f"{_three_digits(crores)} {'CRORE' if crores == 1 else 'CRORES'}")
    if lakhs:
        parts.append(f"{_two_digits(lakhs)} {'LAKH' if lakhs == 1 else 'LAKHS'}")
    if thousands:
        parts.append(f"{_two_digits(thousands)} THOUSAND")
    if rem:
        parts.append(_three_digits(rem))

    words = ' '.join(parts) if parts else 'ZERO'
    if paise:
        return f"{words} RUPEES AND {_two_digits(paise)} PAISE ONLY" if include_rupees else f"{words} AND {_two_digits(paise)} PAISE ONLY"
    return f"{words} RUPEES ONLY" if include_rupees else f"{words} ONLY"


def _logo_path():
    return os.path.join(os.getcwd(), 'app', 'static', 'images', 'logo.png')


def _draw_dotted_line(c, x1, y, x2):
    c.saveState()
    c.setStrokeColor(colors.HexColor('#333333'))
    c.setLineWidth(0.55)
    c.setDash(1, 2.2)
    c.line(x1, y, x2, y)
    c.restoreState()


def _wrap_text(c, text, font, size, max_w):
    raw_lines = str(text or '').replace('\r\n', '\n').split('\n')
    out = []
    for raw in raw_lines:
        words = raw.split()
        if not words:
            continue
        cur = words[0]
        for w in words[1:]:
            test = f"{cur} {w}"
            if c.stringWidth(test, font, size) <= max_w:
                cur = test
            else:
                out.append(cur)
                cur = w
        out.append(cur)
    return out or ['']


def _month_from_mst(m):
    mname = (m.get('fk_month_name') or '').strip()
    if mname:
        return mname
    mid = m.get('Fk_MonthId')
    if mid and 1 <= int(mid) <= 12:
        return _MONTHS[int(mid)]
    bdt = m.get('BillDate')
    if bdt and hasattr(bdt, 'strftime'):
        return bdt.strftime('%B')
    bfmt = (m.get('bill_date_fmt') or '').strip()
    if bfmt:
        try:
            return datetime.strptime(bfmt, '%d/%m/%Y').strftime('%B')
        except Exception:
            pass
    return ''


def _draw_univ_header(c, margin_l, margin_r, top_y, subtitle_line, show_head_of_services=True,
                      receipt_no='', receipt_date='', gstin_line=False, head_text='HEAD OF SERVICES'):
    usable_w = margin_r - margin_l
    c.setFillColor(colors.black)
    # Top-right Receipt No / Date
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 56 * mm, top_y, 'Receipt No')
    if receipt_no:
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_r - 35 * mm, top_y + 0.4, str(receipt_no))
    _draw_dotted_line(c, margin_r - 36 * mm, top_y - 1.4, margin_r - 1 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 56 * mm, top_y - 4.8 * mm, 'Date')
    if receipt_date:
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_r - 35 * mm, top_y - 4.4 * mm, str(receipt_date))
    _draw_dotted_line(c, margin_r - 36 * mm, top_y - 6.2 * mm, margin_r - 1 * mm)

    # Logo
    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, margin_l - 1 * mm, top_y - 20 * mm, width=21 * mm, height=21 * mm, preserveAspectRatio=True, mask='auto')

    # Centered University title
    cx = margin_l + usable_w * 0.54
    c.setFont('Helvetica-Bold', 11.8)
    c.drawCentredString(cx, top_y - 11.2 * mm, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL')
    c.drawCentredString(cx, top_y - 17.0 * mm, 'UNIVERSITY, HISAR')
    c.setFont('Helvetica-Bold', 11.2)
    c.drawCentredString(cx, top_y - 22.8 * mm, subtitle_line)
    ny = top_y - 27.6 * mm
    if gstin_line:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawCentredString(cx, ny, 'GSTIN No :')
        ny -= 4.6 * mm
    if show_head_of_services:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawCentredString(cx, ny, head_text)
        ny -= 5.8 * mm
    return ny


def _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=True, month_upper=False, colon_dash=True):
    col1_x = margin_l
    col2_x = margin_l + 44 * mm
    col3_x = margin_l + 128 * mm
    suf = ':-' if colon_dash else ':'
    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    bill_date_fmt = (m.get('bill_date_fmt') or '').strip()
    fin_year = (m.get('fin_year') or '').strip()
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    soe_name = (m.get('soe_name') or '').strip()
    sub_vch = str(m.get('ManualVoucherNo') or '').strip()
    page_no = str(m.get('PageNo') or '').strip()
    month_name = _month_from_mst(m)
    if month_upper:
        month_name = month_name.upper()

    # Row 1
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col1_x, y, 'Entry in bill Register')
    c.drawString(col2_x, y, f'Code No{suf}')
    c.setFont('Helvetica', 8.5)
    c.drawString(col2_x + 21 * mm, y + 0.5, scheme_code)
    _draw_dotted_line(c, col2_x + 20 * mm, y - 1.4, col3_x - 6 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col3_x, y, f'Sub Voucher No{suf}')
    c.setFont('Helvetica', 8.5)
    if sub_vch:
        c.drawString(col3_x + 31 * mm, y + 0.5, sub_vch)
    _draw_dotted_line(c, col3_x + 30 * mm, y - 1.4, margin_r)

    # Row 2
    y -= 5.1 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col1_x + 2 * mm, y, 'At Sr. No:')
    _draw_dotted_line(c, col1_x + 21 * mm, y - 1.4, col2_x - 3 * mm)
    c.drawString(col2_x, y, f'Bill No{suf}')
    c.setFont('Helvetica', 8.2)
    c.drawString(col2_x + 21 * mm, y + 0.5, bill_no[:44])
    _draw_dotted_line(c, col2_x + 20 * mm, y - 1.4, col3_x - 6 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col3_x, y, f'Financial Year{suf}')
    c.setFont('Helvetica', 8.5)
    c.drawString(col3_x + 31 * mm, y + 0.5, fin_year)
    _draw_dotted_line(c, col3_x + 30 * mm, y - 1.4, margin_r)

    # Row 3
    y -= 5.1 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col1_x + 2 * mm, y, 'Page No:')
    c.setFont('Helvetica', 8.5)
    if page_no:
        c.drawString(col1_x + 21.5 * mm, y + 0.5, page_no)
    _draw_dotted_line(c, col1_x + 21 * mm, y - 1.4, col2_x - 3 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col2_x, y, f'Bill Date{suf}')
    c.setFont('Helvetica', 8.5)
    c.drawString(col2_x + 21 * mm, y + 0.5, bill_date_fmt)
    _draw_dotted_line(c, col2_x + 20 * mm, y - 1.4, col3_x - 6 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col3_x, y, f'Month{suf}')
    c.setFont('Helvetica', 8.5)
    c.drawString(col3_x + 31 * mm, y + 0.5, month_name)
    _draw_dotted_line(c, col3_x + 30 * mm, y - 1.4, margin_r)

    # Scheme:-
    y -= 6.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(col1_x + 2 * mm, y, 'Scheme:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(col1_x + 22 * mm, y + 0.5, scheme_desc)
    _draw_dotted_line(c, col1_x + 21 * mm, y - 1.6, margin_r)

    if include_soe:
        y -= 6.2 * mm
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(col1_x + 2 * mm, y, 'SOE:-')
        c.setFont('Helvetica', 8.5)
        c.drawString(col1_x + 22 * mm, y + 0.5, soe_name)
        _draw_dotted_line(c, col1_x + 21 * mm, y - 1.6, margin_r)

    return y


def _draw_budget_summary_right(c, rx, r_val_x, start_y, bs, present_fallback=0.0):
    r_dot_x = r_val_x - 44 * mm
    by = start_y
    rows = [
        ('Allotment for the current year', float(bs.get('allotted') or 0)),
        ('Amount of present bill', float(bs.get('bill_amount') or present_fallback)),
        ('Total of previous bills', float(bs.get('prev_bills') or 0)),
        ('Total to-date', float(bs.get('total_todate') or 0)),
        ('Balance available', float(bs.get('balance') or 0)),
    ]
    for lbl, val in rows:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(rx, by, lbl)
        c.setFont('Helvetica', 8.5)
        c.drawRightString(r_val_x, by + 0.3, f"{val:.2f}")
        _draw_dotted_line(c, r_dot_x, by - 1.5 * mm, r_val_x)
        by -= 5.5 * mm
    return by


def _draw_audit_trail(c, margin_l, margin_r, y, audit_trail):
    if not audit_trail or y < 32 * mm:
        return y
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Auditor Approval Details')
    y -= 4.8 * mm
    c.drawString(margin_l, y, 'Level/Name')
    c.drawString(margin_l + 46 * mm, y, 'Status')
    c.drawString(margin_l + 84 * mm, y, 'Status Date')
    c.drawString(margin_l + 132 * mm, y, 'Remarks')
    y -= 4.8 * mm
    c.setFont('Helvetica', 8.0)
    for row in audit_trail:
        if y < 18 * mm:
            break
        lvl_lines = _wrap_text(c, row.get('level', ''), 'Helvetica', 8.0, 44 * mm)
        rem_lines = _wrap_text(c, row.get('remarks', ''), 'Helvetica', 8.0, (margin_r - (margin_l + 132 * mm)))
        c.drawString(margin_l + 46 * mm, y, str(row.get('status', '')))
        c.drawString(margin_l + 84 * mm, y, str(row.get('date', '')))
        ty = y
        for ll in lvl_lines[:2]:
            c.drawString(margin_l, ty, ll)
            ty -= 3.8 * mm
        ry = y
        for rl in rem_lines[:2]:
            if rl:
                c.drawString(margin_l + 132 * mm, ry, rl)
                ry -= 3.8 * mm
        y = min(ty, ry) - 1.0 * mm
    return y


# ==============================================================================
# 1. TEMPORARY ADVANCE BILL (Medical Advance / Contingent Advance / TA Advance)
# ==============================================================================
def build_temporary_advance_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    items = detail.get('adv_items') or detail.get('fvc') or []
    vch = detail.get('vch_info') or {}

    bill_type = (m.get('bill_type') or 'Advance Bill').strip()
    bill_date_fmt = (m.get('bill_date_fmt') or '').strip()
    accorded_by = (m.get('accorded_by_name') or m.get('ddo_name') or '').strip()
    vide_no = (m.get('VideNo') or '').strip()
    vide_date = (m.get('vide_date_fmt') or '').strip()
    clerk_name = (m.get('clerk_name') or '').strip()
    hod_name = (m.get('hod_name') or '').strip()

    first_item = items[0] if items else {}
    pay_to = (first_item.get('party_name') or m.get('InFavourOf') or '').strip()
    acc_no = (first_item.get('acc_no') or '').strip()
    ifsc = (first_item.get('ifsc_code') or '').strip()
    bank_loc = ', '.join([x for x in ((first_item.get('bank_name') or '').strip(), (first_item.get('branch_name') or '').strip()) if x])

    gross_total = sum(float(it.get('amount') or 0) for it in items) if items else float(m.get('GrossBillAmount') or m.get('BillAmount') or 0)
    net_payable = float(m.get('BillAmount') or gross_total or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': gross_total, 'prev_bills': 0.0, 'total_todate': gross_total, 'balance': 0.0}

    margin_l = 14 * mm
    margin_r = page_w - 14 * mm
    usable_w = margin_r - margin_l

    y = _draw_univ_header(c, margin_l, margin_r, page_h - 11 * mm, bill_type, show_head_of_services=True)
    y = _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=True, colon_dash=False)

    # Charges Table
    y -= 5 * mm
    tbl_top = y
    hdr_h = 7.5 * mm
    col_sr_x = margin_l + 16 * mm
    col_amt_x = margin_r - 36 * mm

    render_rows = []
    if items:
        for idx, it in enumerate(items, 1):
            pname = (it.get('party_name') or pay_to or '').strip()
            rem = (it.get('Description') or m.get('Remarks') or '').strip()
            amt = float(it.get('amount') or 0)
            p_lines = _wrap_text(c, pname, 'Helvetica-Bold', 8.5, (col_amt_x - col_sr_x) - 5 * mm) if pname else []
            r_lines = _wrap_text(c, rem, 'Helvetica', 8.5, (col_amt_x - col_sr_x) - 5 * mm) if rem else []
            row_h = max(13 * mm, (len(p_lines) + len(r_lines)) * 4.2 * mm + 4 * mm)
            render_rows.append((idx, p_lines, r_lines, amt, row_h))
    else:
        p_lines = _wrap_text(c, pay_to, 'Helvetica-Bold', 8.5, (col_amt_x - col_sr_x) - 5 * mm) if pay_to else []
        r_lines = _wrap_text(c, (m.get('Remarks') or bill_type).strip(), 'Helvetica', 8.5, (col_amt_x - col_sr_x) - 5 * mm)
        render_rows.append((1, p_lines, r_lines, gross_total, max(13 * mm, (len(p_lines) + len(r_lines)) * 4.2 * mm + 4 * mm)))

    body_h = max(16 * mm, sum(r[4] for r in render_rows))
    tbl_bot = tbl_top - hdr_h - body_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(margin_l, tbl_bot, usable_w, hdr_h + body_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    c.saveState()
    c.setLineWidth(0.55)
    c.setDash(1, 2.2)
    c.line(col_sr_x, tbl_top, col_sr_x, tbl_bot)
    c.line(col_amt_x, tbl_top, col_amt_x, tbl_bot)
    c.restoreState()

    c.setFont('Helvetica-Bold', 9)
    c.drawCentredString((margin_l + col_sr_x) / 2, tbl_top - 5.2 * mm, 'Sr.No.')
    c.drawString(col_sr_x + 2 * mm, tbl_top - 5.2 * mm, 'Description of Charges')
    c.drawRightString(margin_r - 2 * mm, tbl_top - 5.2 * mm, 'Amount(Rs)')

    cur_y = tbl_top - hdr_h - 4.5 * mm
    for idx, p_lines, r_lines, amt, row_h in render_rows:
        c.setFont('Helvetica', 8.5)
        c.drawCentredString((margin_l + col_sr_x) / 2, cur_y, str(idx))
        ty = cur_y
        c.setFont('Helvetica-Bold', 8.5)
        for pl in p_lines:
            c.drawString(col_sr_x + 2 * mm, ty, pl)
            ty -= 4.2 * mm
        c.setFont('Helvetica', 8.5)
        for rl in r_lines:
            c.drawString(col_sr_x + 2 * mm, ty, rl)
            ty -= 4.2 * mm
        c.drawRightString(margin_r - 2 * mm, min(cur_y, ty + 4.2 * mm), f"{amt:.2f}")
        cur_y -= row_h

    # Sanction & Total
    y = tbl_bot - 5.2 * mm
    sanction_end_x = margin_l + 65 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Sanction has been accorded by the')
    c.drawString(margin_r - 65 * mm, y - 1.5 * mm, 'Total Rs')
    _draw_dotted_line(c, margin_r - 45 * mm, y - 3.0 * mm, margin_r)
    c.drawRightString(margin_r - 1.5 * mm, y - 1.5 * mm, f"{gross_total:.2f}")

    y -= 5.0 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l, y, accorded_by)
    _draw_dotted_line(c, margin_l, y - 1.6 * mm, sanction_end_x)

    y -= 5.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Vide No.')
    c.setFont('Helvetica', 8.5)
    if vide_no:
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_no)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.5 * mm, sanction_end_x)

    y -= 5.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Dated')
    c.setFont('Helvetica', 8.5)
    if vide_date:
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_date)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.5 * mm, sanction_end_x)

    # Payment Box (Left) + Budget Summary (Right)
    box_top = y - 2.5 * mm
    box_x = margin_l - 1 * mm
    box_w = 74 * mm
    words_str = amount_to_indian_words(net_payable)
    pay_lines = _wrap_text(c, pay_to, 'Helvetica', 8.5, box_w - 36 * mm)
    style_w = ParagraphStyle('words', fontName='Helvetica', fontSize=8.0, leading=10.5, alignment=TA_LEFT)
    pw = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_str}", style_w)
    _, pw_h = pw.wrap(box_w - 3 * mm, 28 * mm)
    box_h = max(56 * mm, 46 * mm + pw_h + 2 * mm)
    box_bot = box_top - box_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(box_x, box_bot, box_w, box_h, stroke=1, fill=0)

    py = box_top - 4.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(box_x + 2 * mm, py, 'Details of payment through')
    py -= 4.0 * mm
    c.drawString(box_x + 2 * mm, py, 'cheque/RTGS')

    py -= 5.5 * mm
    c.drawString(box_x + 1.5 * mm, py, 'Payment is to be')
    c.drawString(box_x + 1.5 * mm, py - 3.8 * mm, 'made')
    c.setFont('Helvetica', 8.5)
    p_ty = py
    for pl in pay_lines[:2]:
        c.drawString(box_x + 34 * mm, p_ty, pl)
        p_ty -= 3.8 * mm
    _draw_dotted_line(c, box_x + 33 * mm, py - 5.2 * mm, box_x + box_w - 2 * mm)

    py -= 9.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(box_x + 1.5 * mm, py, 'Bank A/c No.')
    c.setFont('Helvetica', 8.5)
    if acc_no:
        c.drawString(box_x + 34 * mm, py + 0.3, acc_no)
    _draw_dotted_line(c, box_x + 33 * mm, py - 1.5 * mm, box_x + box_w - 2 * mm)

    py -= 5.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(box_x + 1.5 * mm, py, 'IFS Code')
    c.setFont('Helvetica', 8.5)
    if ifsc:
        c.drawString(box_x + 34 * mm, py + 0.3, ifsc)
    _draw_dotted_line(c, box_x + 33 * mm, py - 1.5 * mm, box_x + box_w - 2 * mm)

    py -= 5.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(box_x + 1.5 * mm, py, 'Name of the Bank with Location:-')
    py -= 5.2 * mm
    c.setFont('Helvetica', 8.2)
    if bank_loc:
        c.drawString(box_x + 2 * mm, py + 0.5, bank_loc[:44])
    _draw_dotted_line(c, box_x + 1.5 * mm, py - 1.5 * mm, box_x + box_w - 2 * mm)

    py -= 6.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(box_x + 1.5 * mm, py, 'Amt Payable :')
    c.drawRightString(box_x + box_w - 2 * mm, py + 0.3, f"{net_payable:.2f}")
    _draw_dotted_line(c, box_x + 28 * mm, py - 1.5 * mm, box_x + box_w - 2 * mm)

    py -= 4.5 * mm
    pw.drawOn(c, box_x + 1.5 * mm, py - pw_h + 2.5 * mm)

    if include_budget:
        _draw_budget_summary_right(c, box_x + box_w + 3 * mm, margin_r - 1 * mm, box_top - 3.5 * mm, bs, gross_total)

    # Accounts Branch + DDO Signature
    y = box_bot - 6 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'For use in Accounts Branch of')
    c.drawString(margin_l, y - 4.2 * mm, 'Comptroller office')
    c.drawCentredString(margin_r - 36 * mm, y - 3.2 * mm, 'Dated Signature of DDO')
    c.drawCentredString(margin_r - 36 * mm, y - 7.4 * mm, 'with Stamp')

    y -= 10.5 * mm
    for lbl, val in [('Cheque No.', vch.get('cheque_no', '')), ('Vr. No.', vch.get('voucher_no', '')), ('Date', vch.get('cheque_date') or vch.get('voucher_date', ''))]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l, y, lbl)
        if val:
            c.setFont('Helvetica', 8.5)
            c.drawString(margin_l + 24 * mm, y + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 23 * mm, y - 1.5 * mm, margin_l + 65 * mm)
        y -= 5.2 * mm

    y -= 2.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 1 * mm, y, 'Cheque Writer')
    c.drawString(margin_l + 38 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 75 * mm, y, 'Comptroller')

    y -= 13 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 1 * mm, y, 'Clerk Name')
    c.drawString(margin_l + 31 * mm, y, 'HOD Name')
    y -= 4.5 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 1 * mm, y, clerk_name)
    c.drawString(margin_l + 31 * mm, y, hod_name)
    y -= 9.0 * mm
    c.drawString(margin_l + 1 * mm, y, bill_date_fmt)

    c.setFont('Helvetica', 8.5)
    c.drawRightString(margin_r - 8 * mm, 12 * mm, 'Page 1 of 1')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 2. PERMANENT / IMPREST BILL (Fk_BillTypeId IN (13, 14))
# ==============================================================================
def build_imprest_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    items = detail.get('fvc') or []
    vch = detail.get('vch_info') or {}
    audit_trail = detail.get('audit_trail') or []

    bill_date_fmt = (m.get('bill_date_fmt') or '').strip()
    sent_date_fmt = (m.get('sent_date_fmt') or '').strip()
    accorded_by = (m.get('accorded_by_name') or '').strip()
    vide_no = (m.get('VideNo') or '').strip()
    vide_date = (m.get('vide_date_fmt') or '').strip()
    clerk_name = (m.get('clerk_name') or '').strip()
    hod_name = (m.get('hod_name') or '').strip()

    first_item = items[0] if items else {}
    pay_to = (first_item.get('party_name') or m.get('InFavourOf') or '').strip()
    acc_no = (first_item.get('acc_no') or '').strip()
    cheque_favour = f"{pay_to} , Account No. : {acc_no}" if (pay_to and acc_no) else pay_to

    gross_total = sum(float(it.get('amount') or 0) for it in items) if items else float(m.get('GrossBillAmount') or m.get('BillAmount') or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': gross_total, 'prev_bills': 0.0, 'total_todate': gross_total, 'balance': 0.0}

    margin_l = 14 * mm
    margin_r = page_w - 14 * mm
    usable_w = margin_r - margin_l

    y = _draw_univ_header(
        c, margin_l, margin_r, page_h - 11 * mm, 'Permanent/Imprest',
        show_head_of_services=True, receipt_no=(m.get('scroll_no') or ''), receipt_date=sent_date_fmt
    )
    y = _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=True, colon_dash=True)

    # 5-column Charges table (S.No | Description of Charges | Firm Bill No | Firm Bill Date | Amount(Rs))
    y -= 6 * mm
    tbl_top = y
    hdr_h = 7.2 * mm
    x_sr = margin_l + 11 * mm
    x_fb = margin_l + 95 * mm
    x_fd = margin_l + 123 * mm
    x_am = margin_r - 30 * mm

    render_rows = []
    if items:
        for idx, it in enumerate(items, 1):
            pname = (it.get('party_name') or pay_to).strip()
            desc = (it.get('Description') or m.get('Remarks') or '').strip()
            fbno = (it.get('FarmBillNo') or '').strip()
            fbdt = (it.get('firm_date') or '').strip()
            amt = float(it.get('amount') or 0)
            p_lines = _wrap_text(c, pname, 'Helvetica-Bold', 8.3, (x_fb - x_sr) - 4 * mm) if pname else []
            d_lines = _wrap_text(c, desc, 'Helvetica', 8.3, (x_fb - x_sr) - 4 * mm) if desc else []
            row_h = max(13 * mm, (len(p_lines) + len(d_lines)) * 4.0 * mm + 3.5 * mm)
            render_rows.append((idx, p_lines, d_lines, fbno, fbdt, amt, row_h))
    else:
        render_rows.append((1, [pay_to] if pay_to else [], _wrap_text(c, m.get('Remarks') or '', 'Helvetica', 8.3, (x_fb - x_sr) - 4 * mm), '', '', gross_total, 14 * mm))

    body_h = max(15 * mm, sum(r[6] for r in render_rows))
    tbl_bot = tbl_top - hdr_h - body_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(margin_l, tbl_bot, usable_w, hdr_h + body_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)

    c.setFont('Helvetica-Bold', 8.5)
    c.drawCentredString((margin_l + x_sr) / 2, tbl_top - 5.0 * mm, 'S.No')
    c.drawString(x_sr + 1.5 * mm, tbl_top - 5.0 * mm, 'Description of Charges')
    c.drawString(x_fb + 1 * mm, tbl_top - 5.0 * mm, 'Firm Bill No')
    c.drawString(x_fd + 1 * mm, tbl_top - 5.0 * mm, 'Firm Bill Date')
    c.drawRightString(margin_r - 1.5 * mm, tbl_top - 5.0 * mm, 'Amount(Rs)')

    cur_y = tbl_top - hdr_h - 4.2 * mm
    for idx, p_lines, d_lines, fbno, fbdt, amt, row_h in render_rows:
        ty = cur_y
        c.setFont('Helvetica-Bold', 8.3)
        for pl in p_lines:
            c.drawString(x_sr + 1.5 * mm, ty, pl)
            ty -= 4.0 * mm
        c.setFont('Helvetica', 8.3)
        c.drawCentredString((margin_l + x_sr) / 2, ty if p_lines else cur_y, str(idx))
        c.drawString(x_fb + 1 * mm, ty if p_lines else cur_y, fbno[:16])
        c.drawString(x_fd + 1 * mm, ty if p_lines else cur_y, fbdt)
        c.drawRightString(margin_r - 1.5 * mm, ty if p_lines else cur_y, f"{amt:.2f}")
        for dl in d_lines:
            c.drawString(x_sr + 1.5 * mm, ty, dl)
            ty -= 4.0 * mm
        cur_y -= row_h

    # (In words) Rupees ... | Total Rs
    y = tbl_bot - 5.2 * mm
    words_str = amount_to_indian_words(gross_total)
    st_w = ParagraphStyle('iw', fontName='Helvetica', fontSize=8.3, leading=10.8)
    pw = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_str}", st_w)
    _, pw_h = pw.wrap(108 * mm, 16 * mm)
    pw.drawOn(c, margin_l, y - pw_h + 3 * mm)

    c.setFont('Helvetica-Bold', 8.8)
    c.drawString(margin_r - 66 * mm, y, 'Total Rs')
    c.drawRightString(margin_r - 1.5 * mm, y, f"{gross_total:.2f}")
    _draw_dotted_line(c, margin_r - 40 * mm, y - 1.8 * mm, margin_r)

    # Left: Sanction + Cheque in favour of box | Right: Budget summary
    y = y - max(pw_h, 7 * mm) - 3.5 * mm
    sec_top = y
    sanction_end_x = margin_l + 68 * mm

    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Sanction has been accorded by the')
    y -= 4.8 * mm
    if accorded_by and accorded_by not in ('DCOBS&H',):
        c.setFont('Helvetica', 8.3)
        c.drawString(margin_l, y + 0.3, accorded_by)
    _draw_dotted_line(c, margin_l, y - 1.4 * mm, sanction_end_x)

    y -= 4.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Vide No.')
    if vide_no:
        c.setFont('Helvetica', 8.3)
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_no)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.4 * mm, sanction_end_x)

    y -= 4.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Dated')
    if vide_date:
        c.setFont('Helvetica', 8.3)
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_date)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.4 * mm, sanction_end_x)

    y -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Cheque in favour of')
    cf_box_top = y - 2.2 * mm
    cf_box_h = 10.5 * mm
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(margin_l, cf_box_top - cf_box_h, 68 * mm, cf_box_h, stroke=1, fill=0)
    st_cf = ParagraphStyle('cf', fontName='Helvetica', fontSize=8.3, leading=10.5)
    pcf = Paragraph(cheque_favour, st_cf)
    _, cf_h = pcf.wrap(65 * mm, cf_box_h)
    pcf.drawOn(c, margin_l + 1.5 * mm, cf_box_top - cf_h - 1.2 * mm)

    if include_budget:
        _draw_budget_summary_right(c, margin_l + 75 * mm, margin_r - 1 * mm, sec_top - 5.5 * mm, bs, gross_total)

    # Accounts Branch + DDO Signature
    y = cf_box_top - cf_box_h - 6.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'For use in Accounts Branch of')
    c.drawString(margin_l, y - 4.2 * mm, 'Comptroller office')
    c.drawCentredString(margin_r - 36 * mm, y - 3.5 * mm, 'Dated Signature of DDO')
    c.drawCentredString(margin_r - 36 * mm, y - 7.8 * mm, 'with Stamp')

    y -= 9.5 * mm
    for lbl, val in [('Cheque No.', vch.get('cheque_no', '')), ('Vr. No.', vch.get('voucher_no', '')), ('Date', vch.get('cheque_date') or vch.get('voucher_date', ''))]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l, y, lbl)
        if val:
            c.setFont('Helvetica', 8.5)
            c.drawString(margin_l + 24 * mm, y + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 23 * mm, y - 1.4 * mm, margin_l + 68 * mm)
        y -= 5.0 * mm

    y -= 2.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Cheque Writer')
    c.drawString(margin_l + 37 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 75 * mm, y, 'Comptroller')

    y -= 13.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Clerk Name')
    c.drawString(margin_l + 29 * mm, y, 'HOD Name')
    y -= 4.2 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l, y, clerk_name)
    c.drawString(margin_l + 29 * mm, y, hod_name)
    y -= 4.4 * mm
    c.drawString(margin_l, y, bill_date_fmt)
    c.drawString(margin_l + 29 * mm, y, bill_date_fmt)

    y -= 7.0 * mm
    _draw_audit_trail(c, margin_l, margin_r, y, audit_trail)

    c.setFont('Helvetica', 8.5)
    c.drawRightString(margin_r - 8 * mm, 12 * mm, 'Page 1 of 1')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 3. CONTINGENT BILL FORM (2-PAGE EXACT LIVE REPLICA, Fk_BillTypeId = 1)
# ==============================================================================
def build_contingent_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    items = detail.get('fvc') or []
    taxes = detail.get('taxes') or []
    vch = detail.get('vch_info') or {}
    audit_trail = detail.get('audit_trail') or []

    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    bill_date_fmt = (m.get('bill_date_fmt') or '').strip()
    fin_year = (m.get('fin_year') or '').strip()
    month_name = _month_from_mst(m)
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    soe_name = (m.get('soe_name') or '').strip()
    sub_vch = str(m.get('ManualVoucherNo') or '').strip()
    page_no = str(m.get('PageNo') or '').strip()
    budget_nature = (m.get('budget_nature') or 'Revenue').strip()
    bill_dept = (m.get('bill_dept_name') or '').strip()
    ddo_tan = (m.get('ddo_tan') or 'RTKD02742F').strip()
    accorded_by = (m.get('accorded_by_name') or '').strip()
    vide_no = (m.get('VideNo') or '').strip()
    vide_date = (m.get('vide_date_fmt') or '').strip()

    first_item = items[0] if items else {}
    pay_to = (first_item.get('party_name') or m.get('InFavourOf') or '').strip()
    party_pan = (first_item.get('pan_no') or '').strip()
    acc_no = (first_item.get('acc_no') or '').strip()
    ifsc = (first_item.get('ifsc_code') or '').strip()
    bank_loc = ', '.join([x for x in ((first_item.get('bank_name') or '').strip(), (first_item.get('branch_name') or '').strip()) if x])
    mobile_no = (first_item.get('contact_no') or '').strip()

    gross_total = float(m.get('GrossBillAmount') or sum(float(it.get('amount') or 0) for it in items) or m.get('BillAmount') or 0)
    net_payable = float(m.get('BillAmount') or gross_total)

    # Tax breakdowns from Acct_Bill_Mst_Tax
    it_amt = sum(float(t.get('amount') or 0) for t in taxes if t.get('fk_taxId') == 2 or 'income' in (t.get('tax_name') or '').lower())
    gst_rows = [t for t in taxes if t.get('fk_taxId') == 3 or 'gst' in (t.get('tax_name') or '').lower()]
    gst_base = sum(float(t.get('amount') or 0) for t in gst_rows)
    gst_party = sum(float(t.get('party_amount') or 0) for t in gst_rows)
    gst_univ = sum(float(t.get('univ_amount') or 0) for t in gst_rows)
    gst_igst = sum(float(t.get('igst_amt') or 0) for t in gst_rows)
    gst_sgst = sum(float(t.get('sgst_amt') or 0) for t in gst_rows)
    gst_cgst = sum(float(t.get('cgst_amt') or 0) for t in gst_rows)
    gst_pct_str = ', '.join(f"{float(t.get('univ_pct') or 0):g}%" for t in gst_rows if float(t.get('univ_pct') or 0) > 0)
    other_deds = [t for t in taxes if t.get('fk_taxId') not in (2, 3) and 'income' not in (t.get('tax_name') or '').lower() and 'gst' not in (t.get('tax_name') or '').lower() and float(t.get('amount') or 0) > 0]

    bs = bal_summary or {'allotted': 0.0, 'bill_amount': net_payable, 'prev_bills': 0.0, 'total_todate': net_payable, 'balance': 0.0}

    margin_l = 14 * mm
    margin_r = page_w - 14 * mm
    usable_w = margin_r - margin_l

    # ========================== PAGE 1 ==========================
    top_y = page_h - 12 * mm
    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, margin_l + 2 * mm, top_y - 19 * mm, width=21 * mm, height=21 * mm, preserveAspectRatio=True, mask='auto')

    cx = margin_l + usable_w * 0.56
    c.setFont('Helvetica-Bold', 12)
    c.drawCentredString(cx, top_y - 3 * mm, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL')
    c.drawCentredString(cx, top_y - 9.2 * mm, 'UNIVERSITY, HISAR')
    c.drawCentredString(cx, top_y - 15.2 * mm, 'CONTINGENT BILL FORM')
    c.setFont('Helvetica-Bold', 8.5)
    c.drawCentredString(cx, top_y - 20.5 * mm, 'HEAD OF SERVICE')

    # Top-right Sub Voucher No / Financial Year
    y = top_y - 24.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 58 * mm, y, 'Sub Voucher No:-')
    c.setFont('Helvetica', 8.5)
    if sub_vch:
        c.drawString(margin_r - 25 * mm, y + 0.3, sub_vch)
    _draw_dotted_line(c, margin_r - 26 * mm, y - 1.4, margin_r)

    y -= 5.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 58 * mm, y, 'Financial Year:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_r - 25 * mm, y + 0.3, fin_year)
    _draw_dotted_line(c, margin_r - 26 * mm, y - 1.4, margin_r)

    # Month / Bill Date
    y -= 5.2 * mm
    mid_x = margin_l + 88 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Month:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 17 * mm, y + 0.3, month_name)
    _draw_dotted_line(c, margin_l + 16 * mm, y - 1.4, margin_l + 60 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(mid_x, y, 'Bill Date:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(mid_x + 20 * mm, y + 0.3, bill_date_fmt)
    _draw_dotted_line(c, mid_x + 19 * mm, y - 1.4, margin_r - 24 * mm)

    # PFMS VENDOR ID / PFMS SCHEME Code
    y -= 6.0 * mm
    c.setFont('Helvetica-Bold', 8.3)
    c.drawString(margin_l, y, 'PFMS VENDOR ID:-')
    c.drawString(mid_x, y, 'PFMS SCHEME Code:-')
    y -= 2.2 * mm
    c.setLineWidth(0.8)
    c.line(margin_l, y, margin_r, y)

    # 2-column Metadata Block
    y -= 4.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Entry in bill Register')
    c.drawString(mid_x, y, 'Code No:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(mid_x + 20 * mm, y + 0.3, scheme_code)
    _draw_dotted_line(c, mid_x + 19 * mm, y - 1.4, margin_r - 24 * mm)

    left_meta = [
        ('At Sr. No:', sub_vch, 19 * mm, 42 * mm),
        ('Page No:', page_no, 19 * mm, 42 * mm),
        ('Budget Nature:-', budget_nature, 30 * mm, 76 * mm),
        ('PAN No of Party :-', party_pan, 34 * mm, 76 * mm),
        ('TAN No of Deductor :-', ddo_tan, 40 * mm, 76 * mm),
    ]
    right_meta = [
        ('Scheme:-', scheme_desc),
        ('SOE:-', soe_name),
        ('Bill No:-', bill_no),
        ('Department:-', bill_dept),
        ('Sub-Department:-', ''),
    ]
    for (llbl, lval, lx_off, lend_off), (rlbl, rval) in zip(left_meta, right_meta):
        y -= 4.8 * mm
        c.setFont('Helvetica-Bold', 8.4)
        c.drawString(margin_l, y, llbl)
        c.setFont('Helvetica-Bold' if 'TAN' in llbl else 'Helvetica', 8.4)
        if lval:
            c.drawString(margin_l + lx_off, y + 0.3, lval[:26])
        _draw_dotted_line(c, margin_l + lx_off - 1 * mm, y - 1.4, margin_l + lend_off)

        c.setFont('Helvetica-Bold', 8.4)
        c.drawString(mid_x, y, rlbl)
        c.setFont('Helvetica', 8.4)
        roff = 29 * mm if len(rlbl) > 10 else 20 * mm
        if rval:
            c.drawString(mid_x + roff, y + 0.3, rval[:34])
        _draw_dotted_line(c, mid_x + roff - 1 * mm, y - 1.4, margin_r)

    y -= 2.2 * mm
    c.setLineWidth(0.8)
    c.line(margin_l, y, margin_r, y)
    y -= 4.2 * mm
    c.setFont('Helvetica', 8.5)
    c.drawCentredString(margin_l + usable_w * 0.48, y, 'Full Details of the payment be recorded')
    y -= 2.2 * mm
    c.line(margin_l, y, margin_r, y)

    # Middle section: Left (Sanctioned by VC/CO/HOD) | Right (Charges Table inside double frame)
    mid_top = y - 2.5 * mm
    left_w = 66 * mm
    rbox_x = margin_l + left_w + 2 * mm
    rbox_w = margin_r - rbox_x

    # Left Sanction Info
    sy = mid_top - 3 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, sy, 'Sanctioned by VC/CO/HOD')
    sy -= 5.2 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l, sy, accorded_by)
    _draw_dotted_line(c, margin_l, sy - 1.5 * mm, margin_l + left_w - 3 * mm)
    sy -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, sy, 'Vide No.')
    if vide_no:
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_l + 17 * mm, sy + 0.3, vide_no)
    _draw_dotted_line(c, margin_l + 16 * mm, sy - 1.5 * mm, margin_l + left_w - 3 * mm)
    sy -= 6.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, sy, 'Dated')
    if vide_date:
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_l + 17 * mm, sy + 0.3, vide_date)
    _draw_dotted_line(c, margin_l + 16 * mm, sy - 1.5 * mm, margin_l + left_w - 3 * mm)

    # Right Charges Table (inside bordered box)
    t_in_x = rbox_x + 1.2 * mm
    t_in_r = margin_r - 1.2 * mm
    t_in_w = t_in_r - t_in_x
    c_sn = t_in_x + 9 * mm
    c_fb = t_in_x + 48 * mm
    c_dt = t_in_x + 67 * mm
    c_am = t_in_r - 22 * mm

    r_items = []
    for idx, it in enumerate(items or [{}], 1):
        pname = (it.get('party_name') or pay_to).strip()
        desc = (it.get('Description') or m.get('Remarks') or '').strip()
        fbno = (it.get('FarmBillNo') or '-').strip()
        fbdt = (it.get('firm_date') or bill_date_fmt).strip()
        amt = float(it.get('amount') or gross_total)
        d_lines = _wrap_text(c, desc, 'Helvetica', 8.0, (c_fb - c_sn) - 2 * mm)
        p_lines = _wrap_text(c, pname, 'Helvetica-Bold', 8.0, (c_dt - c_sn) - 2 * mm) if pname else []
        rh = max(14 * mm, (len(p_lines) + len(d_lines)) * 3.8 * mm + 4 * mm)
        r_items.append((idx, p_lines, d_lines, fbno, fbdt, amt, rh))

    ch_hdr_h = 6.5 * mm
    ch_body_h = max(32 * mm, sum(x[6] for x in r_items))
    ch_total_h = ch_hdr_h + ch_body_h
    rbox_top = mid_top - 1 * mm
    rbox_bot = rbox_top - ch_total_h - 3 * mm

    # Outer right box + inner table box
    c.setLineWidth(0.8)
    c.rect(rbox_x, rbox_bot, rbox_w, ch_total_h + 3 * mm, stroke=1, fill=0)
    c.rect(t_in_x, rbox_bot + 1.5 * mm, t_in_w, ch_total_h, stroke=1, fill=0)
    c.line(t_in_x, rbox_top - 1.5 * mm - ch_hdr_h, t_in_r, rbox_top - 1.5 * mm - ch_hdr_h)

    c.setFont('Helvetica-Bold', 8.2)
    hy = rbox_top - 6.0 * mm
    c.drawCentredString((t_in_x + c_sn) / 2, hy, 'S.No')
    c.drawString(c_sn + 1 * mm, hy, 'Description of Charges')
    c.drawString(c_fb, hy, 'Firm Bill No')
    c.drawString(c_dt + 1 * mm, hy, 'Date')
    c.drawRightString(t_in_r - 1.5 * mm, hy, 'Amount(Rs)')

    cy = rbox_top - 1.5 * mm - ch_hdr_h - 4.0 * mm
    for idx, p_lines, d_lines, fbno, fbdt, amt, rh in r_items:
        ty = cy
        c.setFont('Helvetica-Bold', 8.0)
        for pl in p_lines:
            c.drawString(c_sn + 1 * mm, ty, pl)
            ty -= 4.0 * mm
        c.setFont('Helvetica', 8.0)
        c.drawCentredString((t_in_x + c_sn) / 2, ty, str(idx))
        c.drawString(c_fb + 1 * mm, ty, fbno[:10])
        c.drawString(c_dt + 1 * mm, ty, fbdt)
        c.drawRightString(t_in_r - 1.5 * mm, ty, f"{amt:,.2f}")
        for dl in d_lines:
            c.drawString(c_sn + 1 * mm, ty, dl)
            ty -= 3.8 * mm
        cy -= rh

    # Lower Left: Details of payment through cheque/RTGS | Lower Right: Gross/IT box + GST/Net Payable box
    lbox_top = rbox_bot - 1.5 * mm
    lbox_w = left_w
    words_net = amount_to_indian_words(net_payable)
    st_nw = ParagraphStyle('nw', fontName='Helvetica-Bold', fontSize=7.8, leading=10.0)
    pnw = Paragraph(f"In (Words) :- {words_net}", st_nw)
    _, pnw_h = pnw.wrap(lbox_w - 3.5 * mm, 28 * mm)
    lbox_h = max(76 * mm, 66.5 * mm + pnw_h + 4.0 * mm)
    lbox_bot = lbox_top - lbox_h
    c.setLineWidth(0.8)
    c.rect(margin_l, lbox_bot, lbox_w, lbox_h, stroke=1, fill=0)
    c.line(margin_l, lbox_top - 9.5 * mm, margin_l + lbox_w, lbox_top - 9.5 * mm)

    ly = lbox_top - 4.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 1.5 * mm, ly, 'Details of payment through')
    c.drawString(margin_l + 1.5 * mm, ly - 4.0 * mm, 'cheque/RTGS')

    ly = lbox_top - 13.5 * mm
    c.drawString(margin_l + 1.5 * mm, ly, 'Name of the Firm/Employee to')
    c.drawString(margin_l + 1.5 * mm, ly - 4.0 * mm, 'whom')

    ly -= 14.0 * mm
    c.drawString(margin_l + 1.5 * mm, ly, '(i). Payment is to')
    c.drawString(margin_l + 1.5 * mm, ly - 3.8 * mm, 'be made')
    c.setFont('Helvetica', 8.3)
    plines = _wrap_text(c, pay_to, 'Helvetica', 8.3, lbox_w - 35 * mm)
    pty = ly
    for pl in plines[:2]:
        c.drawString(margin_l + 33 * mm, pty, pl)
        pty -= 3.8 * mm
    _draw_dotted_line(c, margin_l + 32 * mm, ly - 5.2 * mm, margin_l + lbox_w - 2 * mm)

    ly -= 9.2 * mm
    for lbl, val in [('Bank A/c No.', acc_no), ('IFS Code', ifsc)]:
        c.setFont('Helvetica-Bold', 8.4)
        c.drawString(margin_l + 1.5 * mm, ly, lbl)
        if val:
            c.setFont('Helvetica', 8.3)
            c.drawString(margin_l + 33 * mm, ly + 0.3, val)
        _draw_dotted_line(c, margin_l + 32 * mm, ly - 1.4 * mm, margin_l + lbox_w - 2 * mm)
        ly -= 5.0 * mm

    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(margin_l + 1.5 * mm, ly, 'Name of the Bank with Location:-')
    ly -= 4.8 * mm
    if bank_loc:
        c.setFont('Helvetica', 8.0)
        c.drawString(margin_l + 2 * mm, ly + 0.4, bank_loc[:38])
    _draw_dotted_line(c, margin_l + 1.5 * mm, ly - 1.4 * mm, margin_l + lbox_w - 2 * mm)

    ly -= 5.8 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(margin_l + 1.5 * mm, ly, 'Mobile No.')
    if mobile_no:
        c.setFont('Helvetica', 8.3)
        c.drawString(margin_l + 25 * mm, ly + 0.3, mobile_no)
    _draw_dotted_line(c, margin_l + 24 * mm, ly - 1.4 * mm, margin_l + lbox_w - 2 * mm)

    ly -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 1.5 * mm, ly, 'Amt Payable :-')
    c.drawRightString(margin_l + lbox_w - 2 * mm, ly + 0.3, f"{net_payable:.2f}")
    _draw_dotted_line(c, margin_l + 28 * mm, ly - 1.4 * mm, margin_l + lbox_w - 2 * mm)

    pnw.drawOn(c, margin_l + 1.5 * mm, ly - 3.0 * mm - pnw_h)

    # Lower Right Top Box: Gross Amount & Income Tax (+ other deductions)
    rt1_top = lbox_top
    rt1_h = 25 * mm + len(other_deds) * 4.5 * mm
    rt1_bot = rt1_top - rt1_h
    c.rect(rbox_x, rt1_bot, rbox_w, rt1_h, stroke=1, fill=0)
    ry = rt1_top - 8.5 * mm
    c.setFont('Helvetica-Bold', 8.6)
    c.drawString(rbox_x + 2.5 * mm, ry, 'Gross Amount')
    c.drawRightString(margin_r - 2.5 * mm, ry, f"{gross_total:.2f}")
    ry -= 5.8 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(rbox_x + 2.5 * mm, ry, 'Income Tax')
    c.drawRightString(margin_r - 2.5 * mm, ry, f"{it_amt:.2f}" if it_amt else '0')
    for od in other_deds:
        ry -= 4.5 * mm
        c.drawString(rbox_x + 2.5 * mm, ry, (od.get('tax_name') or 'Other Deduction')[:32])
        c.drawRightString(margin_r - 2.5 * mm, ry, f"{float(od.get('amount') or 0):.2f}")

    # Lower Right Bottom Box: GST Details & Net Payable
    rt2_top = rt1_bot - 3.5 * mm
    rt2_h = 45.5 * mm
    rt2_bot = rt2_top - rt2_h
    c.rect(rbox_x, rt2_bot, rbox_w, rt2_h, stroke=1, fill=0)
    gy = rt2_top - 4.2 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 1.8 * mm, gy, 'Amount of the Bill on which GST is to be')
    gy -= 4.2 * mm
    c.drawString(rbox_x + 1.8 * mm, gy, 'deducted :-')
    if gst_base > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 30 * mm, gy, f"{gst_base:.2f}")
    gy -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 1.8 * mm, gy, 'GST : -')
    if gst_party > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 22 * mm, gy, f"{gst_party:.2f}")
    gy -= 5.5 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 1.8 * mm, gy, 'Amount Deducted on')
    gy -= 4.2 * mm
    c.drawString(rbox_x + 1.8 * mm, gy, 'account of GST : -')
    c.drawString(rbox_x + 54 * mm, gy, f"[{gst_pct_str}]")
    if gst_univ > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 34 * mm, gy, f"{gst_univ:.2f}")
    gy -= 5.8 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 1.8 * mm, gy, 'IGST :-')
    if gst_igst > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 18 * mm, gy, f"{gst_igst:.2f}")
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 54 * mm, gy, 'SGST :-')
    if gst_sgst > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 70 * mm, gy, f"{gst_sgst:.2f}")
    gy -= 5.6 * mm
    c.setFont('Helvetica-Bold', 8.4)
    c.drawString(rbox_x + 1.8 * mm, gy, 'CGST :-')
    if gst_cgst > 0:
        c.setFont('Helvetica', 8.4)
        c.drawString(rbox_x + 18 * mm, gy, f"{gst_cgst:.2f}")
    gy -= 5.6 * mm
    c.setFont('Helvetica-Bold', 8.6)
    c.drawString(rbox_x + 1.8 * mm, gy, 'Net Payable :-')
    c.drawString(rbox_x + 36 * mm, gy, f"{net_payable:.2f}")

    c.setFont('Helvetica', 8.0)
    c.drawRightString(margin_r - 2 * mm, 10 * mm, 'Page 1 of 2')
    c.showPage()

    # ========================== PAGE 2 ==========================
    y = page_h - 15 * mm
    c.setFont('Helvetica-Bold', 8.6)
    c.drawString(margin_l + 94 * mm, y, 'Passed for  payment of Rs .')
    c.drawRightString(margin_r - 8 * mm, y, f"{net_payable:.2f}")
    y -= 5.5 * mm
    st_p2 = ParagraphStyle('p2w', fontName='Helvetica', fontSize=8.3, leading=11, alignment=TA_RIGHT)
    pp2 = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_net}", st_p2)
    _, pp2_h = pp2.wrap(86 * mm, 16 * mm)
    pp2.drawOn(c, margin_r - 86 * mm, y - pp2_h + 2.5 * mm)

    y -= max(pp2_h, 8 * mm) + 4 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'For use in Accounts Branch of')
    c.drawString(margin_l, y - 4.2 * mm, 'Comptroller office')
    c.drawString(margin_l + 104 * mm, y, 'Auditor')
    c.drawString(margin_l + 154 * mm, y, 'RAO')
    _draw_dotted_line(c, margin_l, y - 6.0 * mm, margin_l + 30 * mm)

    sec2_top = y - 10 * mm
    ly = sec2_top
    for lbl, val in [
        ('PFMS Vr. No:', ''),
        ('Vr. No.', vch.get('voucher_no', '')),
        ('Cheque No.', vch.get('cheque_no', '')),
        ('Date', vch.get('cheque_date') or vch.get('voucher_date', '')),
    ]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l, ly, lbl)
        if val:
            c.setFont('Helvetica', 8.5)
            c.drawString(margin_l + 24 * mm, ly + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 23 * mm, ly - 1.5 * mm, margin_l + 86 * mm)
        ly -= 6.5 * mm

    if include_budget:
        _draw_budget_summary_right(c, margin_l + 91 * mm, margin_r - 1 * mm, sec2_top + 2.5 * mm, bs, net_payable)

    y = ly - 6 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Cheque Writer')
    c.drawString(margin_l + 38 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 124 * mm, y, 'Signature of DDO')

    y -= 11 * mm
    _draw_audit_trail(c, margin_l, margin_r, y, audit_trail)

    c.setFont('Helvetica', 8.0)
    c.drawRightString(margin_r - 2 * mm, 10 * mm, 'Page 2 of 2')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 4. MEDICAL REIMBURSEMENT BILL (Form AU 5/13, Fk_BillTypeId = 3)
# ==============================================================================
def build_medical_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    med_hdr = detail.get('med_hdr') or {}
    med_rels = detail.get('med_relations') or []
    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    soe_name = (m.get('soe_name') or 'Medical Reimbursement').strip()
    month_name = _month_from_mst(m)
    yr_str = str(m.get('Fk_YearId') or (m['BillDate'].year if m.get('BillDate') and hasattr(m['BillDate'], 'year') else ''))
    emp_lbl = ', '.join([x for x in ((med_hdr.get('empname') or '').strip(), (med_hdr.get('designation') or '').strip()) if x])
    net_payable = float(m.get('BillAmount') or m.get('GrossBillAmount') or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': net_payable, 'prev_bills': 0.0, 'total_todate': net_payable, 'balance': 0.0}

    margin_l = 10 * mm
    margin_r = page_w - 10 * mm
    usable_w = margin_r - margin_l

    top_y = page_h - 11 * mm
    c.setFont('Helvetica-BoldOblique', 8.0)
    c.drawRightString(margin_r, top_y, 'Form AU 5/13')
    c.drawRightString(margin_r, top_y - 3.8 * mm, '[Reffered to in Rules 5.14(c)]')

    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, margin_l + 2 * mm, top_y - 22 * mm, width=21 * mm, height=21 * mm, preserveAspectRatio=True, mask='auto')

    cx = margin_l + usable_w * 0.55
    c.setFont('Helvetica-Bold', 12.2)
    c.drawCentredString(cx, top_y - 10 * mm, 'CHAUDHARY CHARAN SINGH HARYANA')
    c.drawCentredString(cx, top_y - 16.5 * mm, 'AGRICULTURAL UNIVERSITY, HISAR')
    c.drawCentredString(cx, top_y - 25.5 * mm, 'MEDICAL REIMBURSEMENT BILL')

    y = top_y - 34.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Medical Charges - Reimbursement bill for the Month of:-')
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 88 * mm, y, f"{month_name}, {yr_str}".strip(', '))

    for lbl, val in [
        ('Bill No:-', bill_no),
        ('Code No:-', scheme_code),
        ('Scheme:-', scheme_desc),
        ('SOE:-', soe_name),
    ]:
        y -= 5.6 * mm
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l, y, lbl)
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_l + 22 * mm, y, val)

    y -= 5.8 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l, y, 'Other Allowances & Honorariam(Medical charges)')

    # 7-Column Table
    y -= 3.5 * mm
    tbl_top = y
    col_w = [12 * mm, 38 * mm, 20 * mm, 26 * mm, 26 * mm, 24 * mm, usable_w - 146 * mm]
    xs = [margin_l]
    for w in col_w:
        xs.append(xs[-1] + w)
    hdrs = [
        ['Sr.', 'No.'], ['Name & Designation'], ['Relation'], ['Patient', 'Name'],
        ['Period/', 'Month'], ['Net Amount', 'Payable', '(Rs.)'], ['Remarks'],
    ]
    hdr_h = 14.5 * mm

    rows_data = []
    if med_rels:
        for idx, mr in enumerate(med_rels, 1):
            period = f"{mr.get('from_date') or ''} - {mr.get('to_date') or ''}".strip(' -')
            rows_data.append((
                str(idx), emp_lbl or mr.get('patient_name') or '', mr.get('relation') or '',
                mr.get('patient_name') or '', period, f"{float(mr.get('amount') or 0):.2f}",
                mr.get('remarks') or m.get('Remarks') or ''
            ))
    else:
        period = f"{med_hdr.get('from_date') or ''} - {med_hdr.get('to_date') or ''}".strip(' -')
        rows_data.append(('1', emp_lbl, 'Self', med_hdr.get('empname') or '', period, f"{net_payable:.2f}", m.get('Remarks') or 'Medical bill'))

    # Measure rows
    measured = []
    for r in rows_data:
        wrapped = [_wrap_text(c, r[i], 'Helvetica', 8.3, col_w[i] - 3 * mm) for i in range(7)]
        rh = max(11 * mm, max(len(w) for w in wrapped) * 4.2 * mm + 3 * mm)
        measured.append((wrapped, rh))

    tot_h = hdr_h + sum(x[1] for x in measured)
    tbl_bot = tbl_top - tot_h
    c.setLineWidth(0.75)
    c.rect(margin_l, tbl_bot, usable_w, tot_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    for x in xs[1:-1]:
        c.line(x, tbl_top, x, tbl_bot)

    c.setFont('Helvetica-Bold', 8.5)
    for i, hlines in enumerate(hdrs):
        hy = tbl_top - 4.8 * mm
        for hl in hlines:
            c.drawCentredString((xs[i] + xs[i + 1]) / 2, hy, hl)
            hy -= 4.2 * mm

    cy = tbl_top - hdr_h
    for wrapped, rh in measured:
        c.line(margin_l, cy - rh, margin_r, cy - rh)
        c.setFont('Helvetica', 8.3)
        for i in range(7):
            ty = cy - 4.5 * mm
            for ln in wrapped[i]:
                if i == 0:
                    c.drawCentredString((xs[i] + xs[i + 1]) / 2, ty, ln)
                elif i == 5:
                    c.drawRightString(xs[i + 1] - 2 * mm, ty, ln)
                else:
                    c.drawString(xs[i] + 1.5 * mm, ty, ln)
                ty -= 4.1 * mm
        cy -= rh

    # Lower Left: Medical Register Sr. No. / Page No. / Cheque InFavourOf | Lower Right: Budget Box
    y = tbl_bot - 6 * mm
    left_y = y - 2 * mm
    c.setFont('Helvetica', 8.4)
    c.drawString(margin_l + 2 * mm, left_y, 'Medical Register Sr. No.')
    if med_hdr.get('EntryPage'):
        c.drawString(margin_l + 42 * mm, left_y + 0.3, str(med_hdr['EntryPage']))
    _draw_dotted_line(c, margin_l + 40 * mm, left_y - 1.4, margin_l + 80 * mm)
    left_y -= 6.5 * mm
    c.drawString(margin_l + 2 * mm, left_y, 'Page No.')
    if m.get('PageNo'):
        c.drawString(margin_l + 18 * mm, left_y + 0.3, str(m['PageNo']))
    _draw_dotted_line(c, margin_l + 16 * mm, left_y - 1.4, margin_l + 80 * mm)
    left_y -= 12 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, left_y, 'Cheque InFavourOf/Bank')
    c.drawString(margin_l + 2 * mm, left_y - 4.2 * mm, 'Scroll')
    if m.get('InFavourOf'):
        c.setFont('Helvetica', 8.3)
        c.drawString(margin_l + 16 * mm, left_y - 4.2 * mm, str(m['InFavourOf'])[:38])
    _draw_dotted_line(c, margin_l + 2 * mm, left_y - 6.5 * mm, margin_l + 82 * mm)

    bbox_bot = y - 40 * mm
    if include_budget:
        bx = margin_r - 82 * mm
        bw = 78 * mm
        bh = 37 * mm
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(bx, y + 1 * mm, 'Budget :')
        c.line(bx, y + 0.2 * mm, bx + 14 * mm, y + 0.2 * mm)
        b_top = y - 1.5 * mm
        bbox_bot = b_top - bh
        c.setLineWidth(0.9)
        c.rect(bx, bbox_bot, bw, bh, stroke=1, fill=0)
        c.line(bx + 44 * mm, b_top, bx + 44 * mm, bbox_bot)
        by = b_top - 6 * mm
        for lbl, val in [
            ('Allotment', float(bs.get('allotted') or 0)),
            ('Present Bill', float(bs.get('bill_amount') or net_payable)),
            ('Previous Bill', float(bs.get('prev_bills') or 0)),
            ('Total', float(bs.get('total_todate') or 0)),
            ('Balance', float(bs.get('balance') or 0)),
        ]:
            c.setFont('Helvetica-Bold', 8.5)
            c.drawString(bx + 2 * mm, by, lbl)
            c.setFont('Helvetica', 8.5)
            c.drawString(bx + 47 * mm, by, f"{val:.2f}")
            by -= 6.8 * mm

    # Passed for payment + Signature
    py = bbox_bot - 7 * mm
    words_med = amount_to_indian_words(net_payable)
    st_p = ParagraphStyle('mp', fontName='Helvetica-Bold', fontSize=8.5, leading=11.5, alignment=TA_RIGHT)
    pm = Paragraph(f"Passed for payment of Rs {words_med}", st_p)
    _, pm_h = pm.wrap(120 * mm, 18 * mm)
    pm.drawOn(c, margin_r - 120 * mm, py - pm_h + 2 * mm)

    sy = py - pm_h - 14 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawCentredString(margin_r - 38 * mm, sy, 'Signature & Designation')
    c.drawCentredString(margin_r - 38 * mm, sy - 4.4 * mm, 'of D & D.O. Station')

    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 5. T.A. BILL FORM (2-PAGE Contd. Form AU 5/8, Fk_BillTypeId = 4)
# ==============================================================================
def build_ta_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    ta_hdr = detail.get('ta_hdr') or {}
    vch = detail.get('vch_info') or {}
    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    soe_name = (m.get('soe_name') or 'TA').strip()
    emp_name = (ta_hdr.get('empname') or m.get('InFavourOf') or '').strip().upper()
    net_payable = float(m.get('BillAmount') or m.get('GrossBillAmount') or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': net_payable, 'prev_bills': 0.0, 'total_todate': net_payable, 'balance': 0.0}

    margin_l = 12 * mm
    margin_r = page_w - 12 * mm
    usable_w = margin_r - margin_l

    # ========================== PAGE 1 ==========================
    top_y = page_h - 11 * mm
    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, margin_l + 1 * mm, top_y - 21 * mm, width=21 * mm, height=21 * mm, preserveAspectRatio=True, mask='auto')
    cx = margin_l + usable_w * 0.54
    c.setFont('Helvetica-Bold', 12)
    c.drawCentredString(cx, top_y - 5.5 * mm, 'CHAUDHARY CHARAN SINGH HARYANA')
    c.drawCentredString(cx, top_y - 12.0 * mm, 'AGRICULTURAL UNIVERSITY, HISAR')
    c.setFont('Helvetica-Bold', 11.2)
    c.drawCentredString(cx, top_y - 20.5 * mm, 'T.A Bill Form')

    y = top_y - 27 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 45 * mm, y, 'Receipt No')
    _draw_dotted_line(c, margin_r - 22 * mm, y - 1.2, margin_r)
    c.drawString(margin_r - 45 * mm, y - 5.2 * mm, 'Date')
    _draw_dotted_line(c, margin_r - 22 * mm, y - 6.4 * mm, margin_r)

    y -= 10.5 * mm
    c.drawString(margin_l, y, 'Contd. Form AU 5/8')
    y -= 5.8 * mm
    rx = margin_l + 95 * mm
    c.drawString(margin_l, y, 'Date of Examination/Meeting/Visit,verified')
    c.drawString(rx, y - 2 * mm, 'AutoGenearate Bill No')
    c.setFont('Helvetica', 8.5)
    c.drawString(rx + 42 * mm, y - 1.7 * mm, bill_no)
    _draw_dotted_line(c, rx + 36 * mm, y - 3.2 * mm, margin_r)

    y -= 8.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'For Payment on the spot')
    c.drawString(rx, y, 'Voucher No.')
    if vch.get('voucher_no'):
        c.setFont('Helvetica', 8.5)
        c.drawString(rx + 37 * mm, y + 0.3, str(vch['voucher_no']))
    _draw_dotted_line(c, rx + 36 * mm, y - 1.4, margin_r)

    y -= 5.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'SOE :')
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 11 * mm, y, soe_name)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(rx, y, 'Cash Book page No.')
    _draw_dotted_line(c, rx + 36 * mm, y - 1.4, margin_r)

    y -= 6.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(rx, y, 'Cashier')
    _draw_dotted_line(c, rx + 14 * mm, y - 1.2, rx + 44 * mm)
    c.drawString(rx + 45 * mm, y, 'D. & D.O.')
    _draw_dotted_line(c, rx + 62 * mm, y - 1.2, margin_r)

    y -= 3.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Scheme')
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 14 * mm, y, f"{scheme_code}/ {scheme_desc}".strip('/ '))

    # BUDGET PROVISION
    y -= 21 * mm
    if include_budget:
        c.setFont('Helvetica-Bold', 10)
        c.drawCentredString(page_w / 2, y, 'BUDGET PROVISION')
        y -= 5.5 * mm
        c.setFont('Helvetica-Bold', 8.8)
        c.drawCentredString(page_w / 2, y, '(To be filled in by Controlling Officer)')
        y -= 6.5 * mm
        val_x = margin_l + 58 * mm
        b_rows = [
            ('Allotment For the current year', f"{float(bs.get('allotted') or 0):.2f}", ''),
            ('Amount of present bill', f"{float(bs.get('bill_amount') or net_payable):.2f}", '(less advance payment if any)'),
            ('Total of previous bills', f"{float(bs.get('prev_bills') or 0):.2f}", ''),
            ('Total to date', f"{float(bs.get('total_todate') or 0):.2f}", ''),
            ('Balance Available', f"{float(bs.get('balance') or 0):.2f}", ''),
            ('Passed for payment of Rs.', f"{net_payable:.2f}", ''),
            ('Rs. In Words', amount_to_indian_words(net_payable), ''),
        ]
        for lbl, val, extra in b_rows:
            c.setFont('Helvetica-Bold', 8.5)
            c.drawString(margin_l, y, lbl)
            c.setFont('Helvetica', 8.5)
            c.drawString(val_x, y + 0.4, val)
            if extra:
                c.setFont('Helvetica-Bold', 8.5)
                c.drawString(margin_l + 112 * mm, y, extra)
            _draw_dotted_line(c, val_x, y - 1.4 * mm, margin_r)
            y -= 6.2 * mm
    else:
        y -= 6 * mm

    # Cheque Issued To box + Controlling Officer
    y -= 2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Cheque may be Prefered/Issued To')
    c.drawRightString(margin_r - 10 * mm, y + 1.5 * mm, 'Controlling Officer')
    c.setLineWidth(0.8)
    c.rect(margin_l + 2 * mm, y - 13 * mm, 74 * mm, 10 * mm, stroke=1, fill=0)
    c.setFont('Helvetica', 9.2)
    c.drawString(margin_l + 3.5 * mm, y - 7.5 * mm, emp_name)

    # FOR USE IN AUDIT OFFICE
    y -= 19 * mm
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(page_w / 2, y, '(FOR USE IN AUDIT OFFICE)')
    y -= 7.5 * mm
    for lbl, off in [('Pre-audited and passed for payment of Rs.', 72 * mm), ('Rs. In Words', 24 * mm), ('Auditor/Senior Auditor/RSA/JD', 56 * mm)]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l, y, lbl)
        _draw_dotted_line(c, margin_l + off, y - 1.2, margin_r)
        y -= 6.5 * mm

    # FOR USE IN COMPTROLLER'S OFFICE
    y -= 2.5 * mm
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(page_w / 2, y, "(FOR USE IN COMPTROLLER'S OFFICE)")
    y -= 7.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Paid vide cheque No.')
    if vch.get('cheque_no'):
        c.setFont('Helvetica', 8.5)
        c.drawString(margin_l + 38 * mm, y + 0.3, str(vch['cheque_no']))
    _draw_dotted_line(c, margin_l + 36 * mm, y - 1.2, margin_r)
    y -= 6.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Vr. No.')
    _draw_dotted_line(c, margin_l + 14 * mm, y - 1.2, margin_l + 110 * mm)
    c.drawString(margin_l + 112 * mm, y, 'Dated')
    _draw_dotted_line(c, margin_l + 124 * mm, y - 1.2, margin_r)
    y -= 6.5 * mm
    c.drawString(margin_l, y, 'and expenditure classified.')
    y -= 12 * mm
    c.setFont('Helvetica-Bold', 9.2)
    c.drawString(margin_l, y, 'Accountant')
    c.drawRightString(margin_r - 15 * mm, y, 'Asstt. Comptroller')

    c.setFont('Helvetica-Bold', 8.5)
    c.drawRightString(margin_r - 6 * mm, 12 * mm, 'Assistant Registrar(A)/(E)/(G)/(E)')
    c.showPage()

    # ========================== PAGE 2 (CERTIFICATES) ==========================
    y = page_h - 14 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l, y, 'Contd. Form AU 5/8')
    y -= 6.0 * mm
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(page_w / 2, y, 'CERTIFICATES FOR JOURNEYS ON TOUR/TRANSFER ETC.')

    st_cert = ParagraphStyle('cert', fontName='Helvetica', fontSize=8.8, leading=12.2)

    def _draw_cert(num, txt, yy):
        c.setFont('Helvetica', 8.8)
        c.drawString(margin_l + 7 * mm, yy, num)
        p = Paragraph(txt, st_cert)
        _, ph = p.wrap(usable_w - 16 * mm, 40 * mm)
        p.drawOn(c, margin_l + 13 * mm, yy - ph + 3.2 * mm)
        return yy - ph - 2.8 * mm

    y -= 8.0 * mm
    c.setFont('Helvetica-Bold', 9.2)
    c.drawString(margin_l, y, 'I.')
    c.drawString(margin_l + 12 * mm, y, 'ON TOUR CERTIFIED THAT :')
    y -= 6.5 * mm
    y = _draw_cert('1.', 'Journey fare has been charged by the mode/class of travel and this includes sleeper/reservation of Rs. ................................................................................................', y)
    y = _draw_cert('2.', 'Particulars provided in the bill are correct.', y)
    y = _draw_cert('3.', 'The claim for this journey has not been preferred earlier or claimed for any other sources.', y)
    y = _draw_cert('4.', 'I have performed journey by my own car or Taxi/Auto rickshaw playing on hire the whole accomodation of which was reserved by me.', y)
    y = _draw_cert('5.', 'I was not provided free lodging and or boarding except on ................................................', y)
    y = _draw_cert('6.', 'I was on duty in camp during the period for which daily allowance has been claimed.', y)

    y -= 4.5 * mm
    c.setFont('Helvetica-Bold', 9.2)
    c.drawString(margin_l, y, 'II.')
    c.drawString(margin_l + 12 * mm, y, 'ON TRANSFER')
    y -= 6.0 * mm
    c.setFont('Helvetica', 8.8)
    c.drawString(margin_l + 7 * mm, y, '1-4. Same as on tour.')
    y -= 6.0 * mm
    y = _draw_cert('5.', 'Certified that ............................. truck load of household goods were actually transported and actual charges were not less than those claimed in the bill and admissible under the rules.', y)
    y = _draw_cert('6.', 'Certified that the family members for whom T.A. has been claimed are wholy dependent upon me and residing with me and accompanied me/followed/proceeded me as admissible under rules.', y)

    y -= 4.5 * mm
    c.setFont('Helvetica-Bold', 9.2)
    c.drawString(margin_l, y, 'III.')
    c.drawString(margin_l + 12 * mm, y, 'FOR EXAMINERS /EXPERTS/MEMBERS OF BOM/FC')
    y -= 6.0 * mm
    c.setFont('Helvetica', 8.8)
    c.drawString(margin_l + 7 * mm, y, '1-4. Same as on tour.')
    y -= 6.0 * mm
    y = _draw_cert('5.', 'Certified that I shall perform the return journey by the same mode as claimed in the T.A. bill and shall refund within 15 days the excess amount if any, received by me. On the completion of this period it may be taken that there is no change in the particulars furnished in the T.A. bill and the responsibility for correctness thereof will be upon me.', y)
    y -= 3 * mm
    y = _draw_cert('6.', 'I declare that the railway return ticket was not available.', y)

    # Bottom right Signature / Address / Pre-receipted
    y -= 8 * mm
    sx = margin_r - 70 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(sx, y, 'Signature')
    _draw_dotted_line(c, sx + 18 * mm, y - 1.2, margin_r)
    y -= 5.8 * mm
    c.drawString(sx, y, 'Address')
    _draw_dotted_line(c, sx + 18 * mm, y - 1.2, margin_r)
    y -= 5.8 * mm
    _draw_dotted_line(c, sx, y - 1.2, margin_r)
    y -= 6.0 * mm
    c.drawString(sx, y, 'Pre-receipted (Received payment)')
    y -= 6.2 * mm
    c.drawCentredString(sx + 44 * mm, y, '(Affix stamp)')
    y -= 7.2 * mm
    c.drawString(sx, y, 'Signature')
    _draw_dotted_line(c, sx + 18 * mm, y - 1.2, margin_r)

    c.setFont('Helvetica-Bold', 8.5)
    c.drawRightString(margin_r - 6 * mm, 12 * mm, 'Assistant Registrar(A)/(E)/(G)/(E)')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 6. SALARY DEDUCTION / TAX BILL (DEDUCTION BILL FORM, Fk_BillTypeId = 15)
# ==============================================================================
def build_salary_deduction_bill_pdf(detail):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    vch = detail.get('vch_info') or {}
    audit_trail = detail.get('audit_trail') or []
    ded_map = detail.get('ded_map') or {}

    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    bill_date_fmt = (m.get('bill_date_fmt') or '').strip()
    accorded_by = (m.get('accorded_by_name') or m.get('ddo_name') or 'Comptroller').strip()
    in_favour = (m.get('InFavourOf') or m.get('InFavourOfIT') or '').strip()
    clerk_name = (m.get('clerk_name') or '').strip()
    hod_name = (m.get('hod_name') or '').strip()
    amt = float(m.get('BillAmount') or m.get('GrossBillAmount') or 0)

    # Deduction head description (from ded_map party_name or tail of billno after last '-')
    ded_head = (ded_map.get('party_name') or '').strip()
    if not ded_head and '-' in bill_no:
        ded_head = bill_no.rsplit('-', 1)[-1].strip()
    if not ded_head:
        ded_head = (m.get('Remarks') or 'SALARY DEDUCTION').strip()

    margin_l = 14 * mm
    margin_r = page_w - 14 * mm
    usable_w = margin_r - margin_l

    y = _draw_univ_header(
        c, margin_l, margin_r, page_h - 11 * mm, 'DEDUCTION BILL FORM',
        show_head_of_services=False, receipt_no=(m.get('scroll_no') or ''), receipt_date=''
    )
    y -= 2 * mm
    y = _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=False, month_upper=True, colon_dash=True)

    # Bordered Table with (In words) + Total inside the box
    y -= 5 * mm
    tbl_top = y
    hdr_h = 7.5 * mm
    row_h = 10.5 * mm
    words_str = amount_to_indian_words(amt)
    st_w = ParagraphStyle('dw', fontName='Helvetica', fontSize=8.3, leading=11)
    pw = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_str}", st_w)
    _, pw_h = pw.wrap(120 * mm, 18 * mm)
    foot_h = max(14 * mm, pw_h + 6 * mm)
    tot_h = hdr_h + row_h + foot_h
    tbl_bot = tbl_top - tot_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(margin_l, tbl_bot, usable_w, tot_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    c.line(margin_l, tbl_top - hdr_h - row_h, margin_r, tbl_top - hdr_h - row_h)

    c.setFont('Helvetica-Bold', 8.8)
    c.drawString(margin_l + 2 * mm, tbl_top - 5.2 * mm, 'Sr.No.')
    c.drawString(margin_l + 18 * mm, tbl_top - 5.2 * mm, 'Description of Deduction Head')
    c.drawRightString(margin_r - 4 * mm, tbl_top - 5.2 * mm, 'Amount(Rs)')

    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 6 * mm, tbl_top - hdr_h - 6.0 * mm, '1')
    c.drawString(margin_l + 18 * mm, tbl_top - hdr_h - 6.0 * mm, ded_head)
    c.drawRightString(margin_r - 4 * mm, tbl_top - hdr_h - 6.0 * mm, f"{amt:.2f}")

    pw.drawOn(c, margin_l + 2 * mm, tbl_top - hdr_h - row_h - pw_h - 3.5 * mm)
    c.setFont('Helvetica-Bold', 8.8)
    c.drawString(margin_r - 39 * mm, tbl_top - hdr_h - row_h - 7.0 * mm, 'Total')
    c.drawRightString(margin_r - 4 * mm, tbl_top - hdr_h - row_h - 7.0 * mm, f"{amt:.2f}")

    # Sanction + Cheque in favour of box
    y = tbl_bot - 10 * mm
    s_end = margin_l + 70 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Sanction has been accorded by the')
    y -= 4.5 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 3 * mm, y, accorded_by)
    _draw_dotted_line(c, margin_l + 2 * mm, y - 1.5 * mm, s_end)

    y -= 5.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Vide No.')
    _draw_dotted_line(c, margin_l + 18 * mm, y - 1.4 * mm, s_end)

    y -= 5.2 * mm
    c.drawString(margin_l + 2 * mm, y, 'Dated')
    _draw_dotted_line(c, margin_l + 18 * mm, y - 1.4 * mm, s_end)

    y -= 5.0 * mm
    c.drawString(margin_l + 2 * mm, y, 'Cheque in favour of')
    c.setLineWidth(0.8)
    c.rect(margin_l + 2 * mm, y - 10 * mm, 68 * mm, 8.2 * mm, stroke=1, fill=0)
    c.setFont('Helvetica', 8.6)
    c.drawString(margin_l + 4 * mm, y - 6.8 * mm, in_favour)

    # Accounts Branch + DDO Signature
    y -= 20 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'For use in Accounts Branch of')
    c.drawString(margin_l + 2 * mm, y - 4.2 * mm, 'Comptroller office')

    y -= 10.5 * mm
    c.drawCentredString(margin_r - 36 * mm, y - 6.0 * mm, 'Dated Signature of DDO')
    c.drawCentredString(margin_r - 36 * mm, y - 10.2 * mm, 'with Stamp')

    for lbl, val in [('Cheque No.', vch.get('cheque_no', '')), ('Vr. No.', vch.get('voucher_no', '')), ('Date', vch.get('cheque_date') or vch.get('voucher_date', ''))]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l + 2 * mm, y, lbl)
        if val:
            c.setFont('Helvetica', 8.5)
            c.drawString(margin_l + 25 * mm, y + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 24 * mm, y - 1.4 * mm, s_end)
        y -= 5.6 * mm

    y -= 1.2 * mm
    c.setFont('Helvetica-Bold', 8.2)
    c.drawString(margin_l + 1 * mm, y, 'Cheque Writer')
    c.drawString(margin_l + 30 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 60 * mm, y, 'Comptroller')

    y -= 14 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 1 * mm, y, 'Clerk Name')
    c.drawString(margin_l + 29 * mm, y, 'HOD Name')
    y -= 4.5 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 1 * mm, y, clerk_name)
    c.drawString(margin_l + 29 * mm, y, hod_name)
    y -= 4.5 * mm
    c.drawString(margin_l + 1 * mm, y, bill_date_fmt)

    y -= 9.5 * mm
    _draw_audit_trail(c, margin_l + 1 * mm, margin_r, y, audit_trail)

    c.setFont('Helvetica', 8.0)
    c.drawRightString(margin_r - 8 * mm, 12 * mm, 'Page 1 of 1')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 7. GST DEDUCTION BILL (Fk_BillTypeId = 42)
# ==============================================================================
def build_gst_deduction_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    items = detail.get('fvc') or []
    vch = detail.get('vch_info') or {}
    fin_year = (m.get('fin_year') or '').strip()
    month_name = _month_from_mst(m)
    sent_date = (m.get('sent_date_fmt') or '').strip()
    accorded_by = (m.get('accorded_by_name') or '').strip()
    vide_no = (m.get('VideNo') or '').strip()
    vide_date = (m.get('vide_date_fmt') or '').strip()
    in_favour = (m.get('InFavourOf') or '').strip()

    tot_igst = sum(float(it.get('igst') or 0) for it in items)
    tot_sgst = sum(float(it.get('sgst') or 0) for it in items)
    tot_cgst = sum(float(it.get('cgst') or 0) for it in items)
    gross_total = float(m.get('BillAmount') or (tot_igst + tot_sgst + tot_cgst))
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': gross_total, 'prev_bills': 0.0, 'total_todate': gross_total, 'balance': 0.0}

    margin_l = 12 * mm
    margin_r = page_w - 12 * mm
    usable_w = margin_r - margin_l

    title = f"GST Payment For the Month of {month_name} - {fin_year}"
    y = _draw_univ_header(c, margin_l, margin_r, page_h - 10 * mm, title, show_head_of_services=True,
                          receipt_no=(m.get('scroll_no') or ''), receipt_date=sent_date, gstin_line=True)
    y = _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=True, colon_dash=True)

    # 10-column GST table
    y -= 4.5 * mm
    tbl_top = y
    col_w = [9 * mm, 21 * mm, 22 * mm, 16 * mm, 26 * mm, 16 * mm, 16 * mm, 18 * mm, 18 * mm, usable_w - 162 * mm]
    xs = [margin_l]
    for w in col_w:
        xs.append(xs[-1] + w)
    hdrs = [
        ['Sr.', 'No.'], ['GSTIN Of', 'The', 'Deductee'], ['Firm', 'Name'], ['Place Of', 'Supply'],
        ['Amount', 'paid to the', 'deductee on', 'which tax is', 'deducted'], ['Firm Bill', 'No'],
        ['IGST', '(Rs)'], ['SGST', '(Rs)'], ['CGST', '(Rs)'], ['Total'],
    ]
    hdr_h = 22 * mm
    body_h = max(24 * mm, len(items or [1]) * 16 * mm)
    foot_h = 7.5 * mm
    tot_h = hdr_h + body_h + foot_h
    tbl_bot = tbl_top - tot_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.85)
    c.rect(margin_l, tbl_bot, usable_w, tot_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    c.line(margin_l, tbl_bot + foot_h, margin_r, tbl_bot + foot_h)
    for x in xs[1:-1]:
        c.line(x, tbl_top, x, tbl_bot + foot_h)
    for x in xs[6:-1]:
        c.line(x, tbl_bot + foot_h, x, tbl_bot)

    c.setFont('Helvetica-Bold', 8.0)
    for i, hl in enumerate(hdrs):
        hy = tbl_top - 4.2 * mm
        for ln in hl:
            c.drawCentredString((xs[i] + xs[i + 1]) / 2, hy, ln)
            hy -= 3.9 * mm

    cy = tbl_top - hdr_h - 5.2 * mm
    for idx, it in enumerate(items or [{}], 1):
        igst = float(it.get('igst') or 0)
        sgst = float(it.get('sgst') or 0)
        cgst = float(it.get('cgst') or 0)
        rtot = float(it.get('amount') or (igst + sgst + cgst))
        taxable = float(it.get('taxable_amount') or 0)
        if not taxable and rtot > 0:
            taxable = rtot * 50.0  # standard 2% TDS-GST base fallback
        gstin = (it.get('gst_no') or '').strip()
        pname = (it.get('party_name') or '').strip()
        pos = (m.get('PlaceOfSupply') or '').strip()
        fbno = (it.get('FarmBillNo') or '').strip()

        c.setFont('Helvetica-Bold', 8.0)
        c.drawCentredString((xs[0] + xs[1]) / 2, cy, str(idx))
        # Wrap GSTIN cleanly
        g_chunks = [gstin[j:j + 7] for j in range(0, len(gstin), 7)] if gstin else ['']
        gy = cy
        for gc in g_chunks[:3]:
            c.drawCentredString((xs[1] + xs[2]) / 2, gy, gc)
            gy -= 3.8 * mm
        py = cy
        for pl in _wrap_text(c, pname, 'Helvetica-Bold', 7.8, col_w[2] - 2 * mm)[:3]:
            c.drawCentredString((xs[2] + xs[3]) / 2, py, pl)
            py -= 3.8 * mm
        c.drawCentredString((xs[3] + xs[4]) / 2, cy, pos[:10])
        c.drawRightString(xs[5] - 1.5 * mm, cy, f"{taxable:.2f}")
        c.drawCentredString((xs[5] + xs[6]) / 2, cy, fbno[:10])
        c.drawRightString(xs[7] - 1.5 * mm, cy, f"{igst:.2f}")
        c.drawRightString(xs[8] - 1.5 * mm, cy, f"{sgst:.2f}")
        c.drawRightString(xs[9] - 1.5 * mm, cy, f"{cgst:.2f}")
        c.drawRightString(xs[10] - 1.5 * mm, cy, f"{rtot:.2f}")
        cy -= 15 * mm

    # Gross Amount footer row
    c.setFont('Helvetica-Bold', 9.0)
    c.drawString(margin_l + 2 * mm, tbl_bot + 2.3 * mm, 'Gross Amount')
    c.setFont('Helvetica-Bold', 8.2)
    c.drawRightString(xs[7] - 1.5 * mm, tbl_bot + 2.3 * mm, f"{tot_igst:.2f}")
    c.drawRightString(xs[8] - 1.5 * mm, tbl_bot + 2.3 * mm, f"{tot_sgst:.2f}")
    c.drawRightString(xs[9] - 1.5 * mm, tbl_bot + 2.3 * mm, f"{tot_cgst:.2f}")
    c.drawRightString(xs[10] - 1.5 * mm, tbl_bot + 2.3 * mm, f"{gross_total:.2f}")

    # Words + Total
    y = tbl_bot - 6.5 * mm
    words_str = amount_to_indian_words(gross_total)
    st_w = ParagraphStyle('gw', fontName='Helvetica', fontSize=8.2, leading=10.5)
    pw = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_str}", st_w)
    _, pw_h = pw.wrap(122 * mm, 16 * mm)
    pw.drawOn(c, margin_l + 2 * mm, y - pw_h + 2.5 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 45 * mm, y, 'Total')
    c.drawRightString(margin_r - 1.5 * mm, y, f"{gross_total:.2f}")

    # Lower Left + Right Budget
    y = y - max(pw_h, 7 * mm) - 5 * mm
    sec_top = y
    s_end = margin_l + 70 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Sanctioned By')
    y -= 4.8 * mm
    c.setFont('Helvetica', 8.4)
    c.drawString(margin_l + 2 * mm, y, accorded_by)
    _draw_dotted_line(c, margin_l + 2 * mm, y - 1.4 * mm, s_end)
    y -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Vide No.')
    if vide_no:
        c.setFont('Helvetica', 8.4)
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_no)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.4 * mm, s_end)
    y -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Dated')
    if vide_date:
        c.setFont('Helvetica', 8.4)
        c.drawString(margin_l + 18 * mm, y + 0.3, vide_date)
    _draw_dotted_line(c, margin_l + 17 * mm, y - 1.4 * mm, s_end)
    y -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Cheque in favour of')
    y -= 4.5 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 2 * mm, y, in_favour)

    if include_budget:
        _draw_budget_summary_right(c, margin_l + 76 * mm, margin_r - 1 * mm, sec_top - 12 * mm, bs, gross_total)

    y -= 15 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'For use in Accounts Branch of')
    c.drawString(margin_l + 2 * mm, y - 4.2 * mm, 'Comptroller office')
    c.drawCentredString(margin_r - 36 * mm, y - 6.0 * mm, 'Dated Signature of DDO')
    c.drawCentredString(margin_r - 36 * mm, y - 10.2 * mm, 'with Stamp')

    y -= 10 * mm
    for lbl, val in [('Cheque No.', vch.get('cheque_no', '')), ('Vr. No.', vch.get('voucher_no', '')), ('Date', vch.get('cheque_date') or vch.get('voucher_date', ''))]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l + 2 * mm, y, lbl)
        if val:
            c.setFont('Helvetica', 8.4)
            c.drawString(margin_l + 24 * mm, y + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 23 * mm, y - 1.4 * mm, s_end)
        y -= 5.0 * mm

    y -= 2.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 5 * mm, y, 'Cheque Writer')
    c.drawString(margin_l + 44 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 82 * mm, y, 'Comptroller')

    y -= 11 * mm
    c.drawString(margin_l + 4 * mm, y, 'Clerk Name')
    c.drawString(margin_l + 28 * mm, y, 'HOD Name')

    c.setFont('Helvetica', 8.5)
    c.drawRightString(margin_r - 8 * mm, 12 * mm, 'Page 1 of 1')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 8. OTHER DEDUCTION BILLS: TDS (46), Water (47), Electricity (48),
#    Security (49), Labour Cess (50), Recovery (52)
# ==============================================================================
def build_other_deduction_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    items = detail.get('fvc') or []
    vch = detail.get('vch_info') or {}
    bt_id = m.get('Fk_BillTypeId')
    prefix_map = {
        46: 'TDS Payment',
        47: 'Water charges',
        48: 'Electricity charges',
        49: 'Security charges',
        50: 'Labour Cess',
        52: 'Recovery charges',
    }
    prefix = prefix_map.get(bt_id, m.get('bill_type') or 'Deduction')
    fin_year = (m.get('fin_year') or '').strip()
    month_name = _month_from_mst(m)
    accorded_by = (m.get('accorded_by_name') or '').strip()
    vide_no = (m.get('VideNo') or '').strip()
    vide_date = (m.get('vide_date_fmt') or '').strip()
    in_favour = (m.get('InFavourOf') or '').strip()
    gross_total = float(m.get('BillAmount') or sum(float(it.get('amount') or 0) for it in items) or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': gross_total, 'prev_bills': 0.0, 'total_todate': gross_total, 'balance': 0.0}

    margin_l = 12 * mm
    margin_r = page_w - 12 * mm
    usable_w = margin_r - margin_l

    title = f"{prefix} for the month of {month_name}  {fin_year}"
    y = _draw_univ_header(c, margin_l, margin_r, page_h - 10 * mm, title, show_head_of_services=True,
                          receipt_no=(m.get('scroll_no') or ''), receipt_date='', gstin_line=True)
    y = _draw_std_meta_block(c, margin_l, margin_r, y, m, include_soe=True, colon_dash=True)

    # 6-column bordered table (Sr. No. | GSTIN Of The Deductee | Firm Name | Amount paid to the deductee on which tax is deducted | Firm Bill No | Total)
    y -= 4.5 * mm
    tbl_top = y
    col_w = [10 * mm, 31 * mm, 45 * mm, 42 * mm, 32 * mm, usable_w - 160 * mm]
    xs = [margin_l]
    for w in col_w:
        xs.append(xs[-1] + w)
    hdrs = [
        ['Sr.', 'No.'], ['GSTIN Of', 'The', 'Deductee'], ['Firm Name'],
        ['Amount paid to the', 'deductee on which', 'tax is deducted'], ['Firm Bill No'], ['Total'],
    ]
    hdr_h = 20 * mm
    body_h = max(14 * mm, len(items or [1]) * 14 * mm)
    foot_h = 7.2 * mm
    tot_h = hdr_h + body_h + foot_h
    tbl_bot = tbl_top - tot_h

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.85)
    c.rect(margin_l, tbl_bot, usable_w, tot_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    c.line(margin_l, tbl_bot + foot_h, margin_r, tbl_bot + foot_h)
    for x in xs[1:-1]:
        c.line(x, tbl_top, x, tbl_bot + foot_h)
    c.line(xs[5], tbl_bot + foot_h, xs[5], tbl_bot)

    c.setFont('Helvetica-Bold', 8.3)
    for i, hl in enumerate(hdrs):
        hy = tbl_top - 4.5 * mm
        for ln in hl:
            c.drawCentredString((xs[i] + xs[i + 1]) / 2, hy, ln)
            hy -= 4.1 * mm

    cy = tbl_top - hdr_h - 6.0 * mm
    for idx, it in enumerate(items or [{}], 1):
        amt = float(it.get('amount') or gross_total)
        gstin = (it.get('gst_no') or '').strip()
        pname = (it.get('party_name') or '').strip()
        fbno = (it.get('FarmBillNo') or '').strip()

        c.setFont('Helvetica-Bold', 8.2)
        c.drawCentredString((xs[0] + xs[1]) / 2, cy, str(idx))
        if gstin:
            c.setFont('Helvetica-Bold', 7.5)
            c.drawCentredString((xs[1] + xs[2]) / 2, cy, gstin[:15])
            c.setFont('Helvetica-Bold', 8.2)
        py = cy
        for pl in _wrap_text(c, pname, 'Helvetica-Bold', 8.2, col_w[2] - 3 * mm)[:3]:
            c.drawString(xs[2] + 1.5 * mm, py, pl)
            py -= 4.0 * mm
        c.drawRightString(xs[4] - 2 * mm, cy, f"{amt:.2f}")
        c.drawString(xs[4] + 2 * mm, cy, fbno[:18])
        c.drawRightString(xs[6] - 1.5 * mm, cy, f"{amt:,.2f}")
        cy -= 13.5 * mm

    c.setFont('Helvetica-Bold', 9.0)
    c.drawString(margin_l + 2 * mm, tbl_bot + 2.2 * mm, 'Gross Amount')
    c.setFont('Helvetica-Bold', 8.4)
    c.drawRightString(xs[6] - 1.5 * mm, tbl_bot + 2.2 * mm, f"{gross_total:,.2f}")

    # Words + Total
    y = tbl_bot - 6.8 * mm
    words_str = amount_to_indian_words(gross_total)
    st_w = ParagraphStyle('odw', fontName='Helvetica', fontSize=8.2, leading=10.5)
    pw = Paragraph(f"<b>(In words) Rupees</b> &nbsp;{words_str}", st_w)
    _, pw_h = pw.wrap(122 * mm, 16 * mm)
    pw.drawOn(c, margin_l + 3 * mm, y - pw_h + 2.5 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_r - 45 * mm, y, 'Total')
    c.drawRightString(margin_r - 1.5 * mm, y, f"{gross_total:,.2f}")

    # Lower Left: Sanctioned By + Cheque in favour of box | Lower Right: Budget summary
    y = y - max(pw_h, 7 * mm) - 5.5 * mm
    sec_top = y
    s_end = margin_l + 72 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 3 * mm, y, 'Sanctioned By')
    y -= 5.2 * mm
    if accorded_by:
        c.setFont('Helvetica', 8.4)
        c.drawString(margin_l + 5 * mm, y + 0.3, accorded_by)
    _draw_dotted_line(c, margin_l + 3 * mm, y - 1.4 * mm, s_end)

    y -= 5.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 3 * mm, y, 'Vide No.')
    if vide_no:
        c.setFont('Helvetica', 8.4)
        c.drawString(margin_l + 20 * mm, y + 0.3, vide_no)
    _draw_dotted_line(c, margin_l + 19 * mm, y - 1.4 * mm, s_end)

    y -= 5.0 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 3 * mm, y, 'Dated')
    if vide_date:
        c.setFont('Helvetica', 8.4)
        c.drawString(margin_l + 21 * mm, y + 0.3, vide_date)
    _draw_dotted_line(c, margin_l + 19 * mm, y - 1.4 * mm, s_end)

    y -= 7.8 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 2 * mm, y, 'Cheque in favour of')
    c.setLineWidth(0.8)
    c.rect(margin_l + 2 * mm, y - 11.2 * mm, 69 * mm, 8.8 * mm, stroke=1, fill=0)
    c.setFont('Helvetica', 8.8)
    c.drawString(margin_l + 4 * mm, y - 7.5 * mm, in_favour)

    if include_budget:
        _draw_budget_summary_right(c, margin_l + 76 * mm, margin_r - 1 * mm, sec_top - 12 * mm, bs, gross_total)

    y -= 16 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 3 * mm, y, 'For use in Accounts Branch of')
    c.drawString(margin_l + 3 * mm, y - 4.2 * mm, 'Comptroller office')
    c.drawCentredString(margin_r - 40 * mm, y - 6.0 * mm, 'Dated Signature of DDO')
    c.drawCentredString(margin_r - 40 * mm, y - 10.2 * mm, 'with Stamp')

    y -= 12 * mm
    for lbl, val in [('Vr. No.', vch.get('voucher_no', '')), ('Date', vch.get('cheque_date') or vch.get('voucher_date', ''))]:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(margin_l + 3 * mm, y, lbl)
        if val:
            c.setFont('Helvetica', 8.4)
            c.drawString(margin_l + 20 * mm, y + 0.3, str(val))
        _draw_dotted_line(c, margin_l + 19 * mm, y - 1.4 * mm, s_end)
        y -= 5.2 * mm

    y -= 3.2 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin_l + 6 * mm, y, 'Cheque Writer')
    c.drawString(margin_l + 44 * mm, y, 'Booking Clerk')
    c.drawString(margin_l + 82 * mm, y, 'Comptroller')

    y -= 11 * mm
    c.drawString(margin_l + 5 * mm, y, 'Clerk Name')
    c.drawString(margin_l + 29 * mm, y, 'HOD Name')

    c.setFont('Helvetica', 8.5)
    c.drawRightString(margin_r - 8 * mm, 12 * mm, 'Page 1 of 1')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 9. STUDENT SCHOLARSHIP / STIPEND BILL (Fk_BillTypeId = 51)
# ==============================================================================
def build_stipend_bill_pdf(detail, bal_summary=None, include_budget=True):
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    m = detail['mst']
    s_items = detail.get('stipend_items') or []
    fin_year = (m.get('fin_year') or '').strip()
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    soe_name = (m.get('soe_name') or 'Scholarship & Stipend').strip()
    net_payable = float(m.get('BillAmount') or sum(float(x.get('amount') or 0) for x in s_items) or 0)
    bs = bal_summary or {'allotted': 0.0, 'bill_amount': net_payable, 'prev_bills': 0.0, 'total_todate': net_payable, 'balance': 0.0}

    margin_l = 10 * mm
    margin_r = page_w - 10 * mm
    usable_w = margin_r - margin_l

    top_y = page_h - 11 * mm
    c.setFont('Helvetica-BoldOblique', 8.2)
    c.drawRightString(margin_r - 36 * mm, top_y, 'Date :')
    c.setFont('Helvetica', 8.2)
    now_str = datetime.now().strftime('%m/%d/%Y  %I:%M:%S%p').lstrip('0').replace('/0', '/')
    c.drawRightString(margin_r - 4 * mm, top_y, now_str)

    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, margin_l + 2 * mm, top_y - 23 * mm, width=22 * mm, height=22 * mm, preserveAspectRatio=True, mask='auto')

    cx = margin_l + usable_w * 0.56
    c.setFont('Helvetica-Bold', 13.5)
    c.drawCentredString(cx, top_y - 10 * mm, 'CHAUDHARY CHARAN SINGH HARYANA')
    c.drawCentredString(cx, top_y - 17 * mm, 'AGRICULTURAL UNIVERSITY, HISAR')
    title = f'SCHOLARSHIP/STIPEND BILL FOR : {fin_year}'
    c.setFont('Helvetica-Bold', 12)
    c.drawCentredString(cx, top_y - 24.5 * mm, title)
    tw = c.stringWidth(title, 'Helvetica-Bold', 12)
    c.setLineWidth(1.0)
    c.line(cx - tw / 2, top_y - 25.5 * mm, cx + tw / 2, top_y - 25.5 * mm)

    # Bordered Scheme Box
    sb_top = top_y - 29 * mm
    sb_h = 19 * mm
    sb_bot = sb_top - sb_h
    c.setLineWidth(0.8)
    c.rect(margin_l, sb_bot, usable_w, sb_h, stroke=1, fill=0)
    sy = sb_top - 5.2 * mm
    for lbl, val in [('Scheme Code No:-', scheme_code), ('Scheme Name:-', scheme_desc), ('SOE:-', soe_name)]:
        c.setFont('Helvetica-Bold', 8.8)
        c.drawString(margin_l + 1.5 * mm, sy, lbl)
        c.setFont('Helvetica', 8.8)
        c.drawString(margin_l + 40 * mm, sy, val)
        sy -= 6.0 * mm

    # 6-Column Student Table
    tbl_top = sb_bot - 3 * mm
    col_w = [12 * mm, 33 * mm, 32 * mm, 44 * mm, 33 * mm, usable_w - 154 * mm]
    xs = [margin_l]
    for w in col_w:
        xs.append(xs[-1] + w)
    hdrs = [['S. NO.'], ['Name of Scholarship', 'Holder'], ['Class with Rollno'], ['Period'], ['Rate Per Month'], ['Amount Payable']]
    hdr_h = 10 * mm

    rows_built = []
    for idx, it in enumerate(s_items or [{}], 1):
        nm = (it.get('student_name') or 'List of students enclosed').strip()
        deg = (it.get('degree_name') or '').strip()
        roll = (it.get('roll_no') or '---------').strip()
        cls_txt = f"{deg} -({roll})" if deg else roll
        per = f"{it.get('from_date') or ''}-To-{it.get('to_date') or ''}".strip('-To')
        rate = float(it.get('rate') or net_payable)
        amt = float(it.get('amount') or net_payable)
        c1 = _wrap_text(c, nm, 'Helvetica', 8.4, col_w[1] - 3 * mm)
        c2 = _wrap_text(c, cls_txt, 'Helvetica', 8.4, col_w[2] - 3 * mm)
        rh = max(14 * mm, max(len(c1), len(c2)) * 4.2 * mm + 3 * mm)
        rows_built.append((str(idx), c1, c2, per, f"{rate:,.2f}", f"{amt:,.2f}", rh))

    foot_h = 8 * mm
    body_h = sum(x[6] for x in rows_built)
    tot_h = hdr_h + body_h + foot_h
    tbl_bot = tbl_top - tot_h

    c.setLineWidth(0.8)
    c.rect(margin_l, tbl_bot, usable_w, tot_h, stroke=1, fill=0)
    c.line(margin_l, tbl_top - hdr_h, margin_r, tbl_top - hdr_h)
    c.line(margin_l, tbl_bot + foot_h, margin_r, tbl_bot + foot_h)
    for x in xs[1:-1]:
        c.line(x, tbl_top, x, tbl_bot + foot_h)
    c.line(xs[4], tbl_bot + foot_h, xs[4], tbl_bot)

    c.setFont('Helvetica', 8.5)
    for i, hl in enumerate(hdrs):
        hy = tbl_top - (4.2 * mm if len(hl) > 1 else 6.0 * mm)
        for ln in hl:
            c.drawCentredString((xs[i] + xs[i + 1]) / 2, hy, ln)
            hy -= 4.0 * mm

    cy = tbl_top - hdr_h
    for s_no, c1, c2, per, rate_s, amt_s, rh in rows_built:
        c.setFont('Helvetica', 8.4)
        c.drawCentredString((xs[0] + xs[1]) / 2, cy - 5.2 * mm, s_no)
        ty = cy - 4.8 * mm
        for ln in c1:
            c.drawString(xs[1] + 2 * mm, ty, ln)
            ty -= 4.1 * mm
        ty = cy - 4.8 * mm
        for ln in c2:
            c.drawString(xs[2] + 2 * mm, ty, ln)
            ty -= 4.1 * mm
        c.drawCentredString((xs[3] + xs[4]) / 2, cy - 5.2 * mm, per)
        c.drawCentredString((xs[4] + xs[5]) / 2, cy - 5.2 * mm, rate_s)
        c.drawRightString(xs[6] - 2 * mm, cy - 5.2 * mm, amt_s)
        cy -= rh

    c.setFont('Helvetica', 8.6)
    c.drawCentredString((xs[4] + xs[5]) / 2, tbl_bot + 2.5 * mm, 'Total Amount')
    c.drawRightString(xs[6] - 2 * mm, tbl_bot + 2.5 * mm, f"{net_payable:,.2f}")

    # Budget Box (Left) + Total Payable (Right)
    y = tbl_bot - 6 * mm
    bbox_h = 33 * mm
    bbox_top = y - 3.5 * mm
    bbox_bot = bbox_top - bbox_h
    if include_budget:
        c.setFont('Helvetica-Bold', 8.8)
        c.drawCentredString(margin_l + 42 * mm, y, 'Budget :')
        c.line(margin_l + 35 * mm, y - 1, margin_l + 49 * mm, y - 1)
        c.setLineWidth(0.9)
        c.rect(margin_l + 2 * mm, bbox_bot, 86 * mm, bbox_h, stroke=1, fill=0)
        by = bbox_top - 5.2 * mm
        for lbl, val in [
            ('Total Budget Allotment', float(bs.get('allotted') or 0)),
            ('Amount of the Bill', float(bs.get('bill_amount') or net_payable)),
            ('Amount of Previous Bills', float(bs.get('prev_bills') or 0)),
            ('Total to date', float(bs.get('total_todate') or 0)),
            ('Balance', float(bs.get('balance') or 0)),
        ]:
            c.setFont('Helvetica-Bold', 8.5)
            c.drawString(margin_l + 3.5 * mm, by, lbl)
            c.setFont('Helvetica', 8.5)
            c.drawRightString(margin_l + 86 * mm, by, f"{val:,.2f}")
            by -= 6.2 * mm

    # Right: Total Payable
    rx = margin_r - 68 * mm
    c.setFont('Helvetica-Bold', 8.8)
    c.drawCentredString(rx + 28 * mm, y, 'Total Payable :')
    c.line(rx + 16 * mm, y - 1, rx + 40 * mm, y - 1)
    st_r = ParagraphStyle('sr', fontName='Helvetica', fontSize=8.3, leading=11)
    pr = Paragraph('Less amount refunded by short drawal as per details in the margin.', st_r)
    _, pr_h = pr.wrap(64 * mm, 14 * mm)
    pr.drawOn(c, rx, y - pr_h - 3 * mm)

    ny = y - pr_h - 11 * mm
    c.setFont('Helvetica-Bold', 8.6)
    c.drawString(rx, ny, 'Net Payable :')
    c.drawRightString(margin_r - 8 * mm, ny, f"{net_payable:,.2f}")

    words_st = amount_to_indian_words(net_payable)
    st_wc = ParagraphStyle('swc', fontName='Helvetica', fontSize=8.2, leading=10.5, alignment=TA_CENTER)
    pwc = Paragraph(words_st, st_wc)
    _, pwc_h = pwc.wrap(66 * mm, 18 * mm)
    pwc.drawOn(c, rx - 1 * mm, ny - pwc_h - 5 * mm)
    c.setFont('Helvetica', 8.0)
    c.drawCentredString(rx + 32 * mm, ny - pwc_h - 9.5 * mm, '(In words)')

    # Signature of Disbursing Officer + Certification
    y = bbox_bot - 19 * mm
    c.setFont('Helvetica', 8.5)
    c.drawRightString(margin_r - 12 * mm, y, 'Signature of the Disbursing Officer')

    y -= 7 * mm
    st_cert = ParagraphStyle('scert', fontName='Helvetica', fontSize=8.6, leading=12)
    pcert = Paragraph(
        'I hereby certify that, the scholars and stipendaries on whose account the amount stated above is claimed have '
        'been regular in attendance and have conferred to the rules under which the scholarhip and stipend tenable.',
        st_cert
    )
    _, pc_h = pcert.wrap(usable_w - 4 * mm, 20 * mm)
    pcert.drawOn(c, margin_l + 2 * mm, y - pc_h)

    y = y - pc_h - 16 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 22 * mm, y, 'For Pre-Audit')
    c.drawRightString(margin_r - 22 * mm, y, 'Dean /Director')

    y -= 9 * mm
    c.setFont('Helvetica-Bold', 8.6)
    c.drawString(rx + 8 * mm, y, 'Pay Rs.')
    c.drawRightString(margin_r - 8 * mm, y, f"{net_payable:,.2f}")

    pwc2 = Paragraph(words_st, st_r)
    _, pwc2_h = pwc2.wrap(64 * mm, 18 * mm)
    pwc2.drawOn(c, rx - 3 * mm, y - pwc2_h - 4 * mm)
    c.setFont('Helvetica', 8.0)
    c.drawCentredString(rx + 28 * mm, y - pwc2_h - 8.5 * mm, '(In words)')

    y = y - pwc2_h - 24 * mm
    c.setFont('Helvetica', 8.5)
    c.drawString(margin_l + 6 * mm, y, 'Paid Vide Cheque No :')
    c.drawString(margin_l + 108 * mm, y, 'Supdt.')
    c.drawString(margin_l + 150 * mm, y, 'Comptroller')

    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 10. HRMS SALARY BILL & ARREAR BILL (MULTI-PAGE: COVER + LANDSCAPE + VOUCHERS)
# ==============================================================================
def _stamp_page_numbers(pdf_bytes):
    """Stamp 'Page X of N' cleanly at bottom-right of every page in a merged PDF."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    total = len(reader.pages)
    for idx, page in enumerate(reader.pages, 1):
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        ov_buf = io.BytesIO()
        oc = canvas.Canvas(ov_buf, pagesize=(w, h))
        # Mask any existing bottom-right page number neatly
        oc.setFillColor(colors.white)
        oc.rect(w - 40 * mm, 2 * mm, 38 * mm, 7 * mm, stroke=0, fill=1)
        oc.setFillColor(colors.black)
        oc.setFont('Helvetica', 7.8)
        oc.drawRightString(w - 10 * mm, 4.5 * mm, f"Page {idx} of {total}")
        oc.save()
        ov_buf.seek(0)
        page.merge_page(PdfReader(ov_buf).pages[0])
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    out.seek(0)
    return out


def build_hrms_bill_pdf(detail, hrms_payload, include_budget=True):
    from app.models.hrms_payroll import HrmsPayrollModel
    from app.payroll_live_reports import (
        build_it_deduction_bill_pdf,
        build_nps_voucher_pdf,
        build_gpf_voucher_pdf,
        build_lic_voucher_pdf,
        build_five_col_deduction_pdf,
        build_arrear_it_pdf,
    )

    m = detail['mst']
    hp = hrms_payload
    is_arrear = hp['is_arrear']
    ddo_lbl = (m.get('app_ddo_name') or m.get('ddo_name') or '').strip()
    bill_no = (m.get('AutogenerateBillNo') or m.get('ManualBillNo') or '').strip()
    scheme_code = (m.get('scheme_code') or '').strip()
    scheme_desc = (m.get('scheme_desc') or m.get('scheme_name') or '').strip()
    ddo_tan = (m.get('ddo_tan') or 'RTKD02742F').strip()
    sal_m = hp.get('sal_month') or (m['BillDate'].month if m.get('BillDate') else 1)
    sal_y = hp.get('sal_year') or (m['BillDate'].year if m.get('BillDate') else 2026)
    sal_m_name = (_MONTHS[sal_m] if 1 <= sal_m <= 12 else '').upper()
    paid_m = m['BillDate'].month if (m.get('BillDate') and hasattr(m['BillDate'], 'month')) else sal_m
    paid_y = m['BillDate'].year if (m.get('BillDate') and hasattr(m['BillDate'], 'year')) else sal_y
    paid_m_name = (_MONTHS[paid_m] if 1 <= paid_m <= 12 else sal_m_name).upper()

    pay_amt = float(hp.get('pay_amt') or 0)
    da_amt = float(hp.get('da_amt') or 0)
    gross_total = float(hp.get('gross_total') or (pay_amt + da_amt))
    ded_list = hp.get('ded_list') or []
    tot_ded = float(hp.get('tot_ded') or 0)
    net_pay = float(hp.get('net_pay') or (gross_total - tot_ded))
    bank_scroll_txt = (m.get('InFavourOf') or '').strip()
    words_net = amount_to_indian_words(net_pay, include_rupees=False)

    # -------------------- PAGE 1: PORTRAIT COVER SHEET --------------------
    p1_buf = io.BytesIO()
    pw, ph = A4
    c = canvas.Canvas(p1_buf, pagesize=A4)
    ml = 8 * mm
    mr = pw - 8 * mm
    uw = mr - ml

    top_y = ph - 8 * mm
    lp = _logo_path()
    if os.path.exists(lp):
        c.drawImage(lp, ml + 26 * mm, top_y - 20 * mm, width=20 * mm, height=20 * mm, preserveAspectRatio=True, mask='auto')

    cx = ml + uw * 0.58
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(cx, top_y - 3.5 * mm, f"{'ARREAR BILL' if is_arrear else 'PAY BILL'} [{ddo_lbl}]")
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(cx, top_y - 9.0 * mm, f"{'Arrear' if is_arrear else 'Pay'} for the month of  {sal_m_name},{sal_y}")
    c.setFont('Helvetica-Bold', 9.0)
    c.drawCentredString(cx, top_y - 14.5 * mm, f"Paid In  {paid_m_name}, {paid_y}")
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(ml + 88 * mm, top_y - 21.5 * mm, f"Bill No :  {bill_no}")

    # Two-column body: Left = (A) + (B), Right = (C) Certificate Box
    body_top = top_y - 23.5 * mm
    left_w = 86 * mm
    right_x = ml + left_w + 1.5 * mm
    right_w = mr - right_x

    # (A) Head Chargeable box
    a_h = 26 * mm
    a_bot = body_top - a_h
    c.setLineWidth(0.75)
    c.rect(ml, a_bot, left_w, a_h, stroke=1, fill=0)
    c.line(ml, body_top - 6.5 * mm, ml + left_w, body_top - 6.5 * mm)
    c.line(ml, a_bot + 5.8 * mm, ml + left_w, a_bot + 5.8 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(ml + 1.5 * mm, body_top - 4.5 * mm, '(A)')
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(ml + left_w * 0.52, body_top - 4.5 * mm, 'Head Chargeable')
    c.setFont('Helvetica-Bold', 8.2)
    c.drawString(ml + 2 * mm, body_top - 10.5 * mm, 'Sr.No.')
    c.drawString(ml + 16 * mm, body_top - 10.5 * mm, 'Head')
    c.drawRightString(ml + left_w - 3 * mm, body_top - 10.5 * mm, 'Amount(Rs)')
    c.setFont('Helvetica', 8.2)
    c.drawString(ml + 5 * mm, body_top - 14.8 * mm, '1')
    c.drawString(ml + 16 * mm, body_top - 14.8 * mm, 'Pay')
    c.drawRightString(ml + left_w - 3 * mm, body_top - 14.8 * mm, f"{pay_amt:.2f}")
    c.drawString(ml + 5 * mm, body_top - 19.0 * mm, '2')
    c.drawString(ml + 16 * mm, body_top - 19.0 * mm, 'DA')
    c.drawRightString(ml + left_w - 3 * mm, body_top - 19.0 * mm, f"{da_amt:.2f}")
    c.setFont('Helvetica-Bold', 8.4)
    c.drawCentredString(ml + left_w * 0.45, a_bot + 1.8 * mm, 'Total')
    c.drawRightString(ml + left_w - 3 * mm, a_bot + 1.8 * mm, f"{gross_total:.2f}")

    # (B) Deductions box
    b_top = a_bot - 3.5 * mm
    b_rows = max(3, len(ded_list))
    b_h = max(21 * mm, 12 * mm + b_rows * 4.3 * mm)
    b_bot = b_top - b_h
    c.rect(ml, b_bot, left_w, b_h, stroke=1, fill=0)
    c.line(ml, b_bot + 5.5 * mm, ml + left_w, b_bot + 5.5 * mm)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(ml + 3 * mm, b_top - 4.5 * mm, '(B). Deductions')
    c.drawRightString(ml + left_w - 3 * mm, b_top - 4.5 * mm, 'Amount(Rs)')
    dy = b_top - 9.0 * mm
    c.setFont('Helvetica', 8.0)
    for d in ded_list[:18]:
        c.drawString(ml + 3 * mm, dy, str(d['head'])[:34])
        c.drawRightString(ml + left_w - 3 * mm, dy, f"{float(d['amount']):.2f}")
        dy -= 4.2 * mm
    c.setFont('Helvetica-Bold', 8.3)
    c.drawCentredString(ml + left_w * 0.35, b_bot + 1.8 * mm, 'Total Deductions')
    c.drawRightString(ml + left_w - 3 * mm, b_bot + 1.8 * mm, f"{tot_ded:.2f}")

    # (C) Right Certificate Box
    c_h = max(116 * mm, body_top - b_bot + 12 * mm)
    c_bot = body_top - c_h
    c.rect(right_x, c_bot, right_w, c_h, stroke=1, fill=0)
    c.setFont('Helvetica-Bold', 8.3)
    c.drawString(right_x + 1.5 * mm, body_top - 4.2 * mm, f"(C) {scheme_desc} - {scheme_code}")
    c.drawString(right_x + 1.5 * mm, body_top - 8.8 * mm, f"{m.get('ddo_name') or 'Comptroller'}  -  ({m.get('sector_name') or '-'})")

    st_c = ParagraphStyle('hcert', fontName='Helvetica', fontSize=7.3, leading=9.2)
    cert_html = (
        "1. Received contents and certified that I have satisfied myself that all emoluments included in bills drawn.<br/>"
        f"1 month* &nbsp;&nbsp;&nbsp; <b>TAN &nbsp;&nbsp; {ddo_tan}</b><br/>"
        "2 months previous to this date, 3 months With the exception of those detailed below (of which the total has been refunded by deductions from this bill), "
        "have been disbursed to the proper persons, and that their acquittances have been taken and filed in my office with receipt stamps duty cancelled for every payment in excess of Rs. 20.<br/>"
        "* One line to be used and the other scored out.<br/>"
        "2. Certified that no person in superior service has been absent either on other duty or suspension with or witout leave (except on casual leave during the month)<br/>"
        "Note : When an absentee statement accompanies the bill, this certificate should be struck out.<br/>"
        "3. Certified that on leave has been granted until by reference to the applicant's service book, leave accounts and to the leave rules applicable to him. I had satisfied myself that it was admissible and that all grants of leave and departures on and returns from leave all period of suspension and deputation and other events which are required under the rules to be so recorded in the service books and leave account under my initial or have been recorded under Comptroller's attestation.<br/>"
        "4. Certified that no person for whom house-rent allowance has been drawn in this bill has been in occupation of University accommodation/rent free during the period for which the allowance has been drawn or has refused a house allotted b the University.<br/>"
        "5. In the case of employees for who compensatory allowance has been drawn during leave, it is certified that the certificate regarding the likelihood of the employees to return on the expiry of the leave to the post to which the compensatory allowance was embodied in the original under sanctioning the leaves.<br/>"
        "6. Certified that all appointment and permanent promotions and such of the officiating promotion besides punishments as have to entered into the S/books as per column in the Standard Form No. FR 10, have been entered in the S/Book of the persons concerned under my initial/Comptroller's attestation.<br/><br/>"
        "(Signature &amp; Designation<br/>of Disbursing Officer)"
    )
    pc = Paragraph(cert_html, st_c)
    _, pc_h = pc.wrap(right_w - 3 * mm, c_h - 11 * mm)
    pc.drawOn(c, right_x + 1.5 * mm, body_top - 11 * mm - pc_h)

    # Below (A)/(B)/(C): Net Pay, Dept/Section, Verified, Bank Scroll
    y = min(b_bot, c_bot) - 4.5 * mm
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(ml + 12 * mm, y, 'Net Pay :')
    c.drawRightString(ml + 82 * mm, y, f"{net_pay:.2f}")
    y -= 4.5 * mm
    c.drawString(ml, y, f"Dept/ Section :   {ddo_lbl if is_arrear else ''}")
    y -= 4.5 * mm
    st_v = ParagraphStyle('hv', fontName='Helvetica-Bold', fontSize=8.0, leading=10.2)
    pv = Paragraph(f"Verified (A,B &amp; C) and passed for payment of Rs. {net_pay:.2f}  (In Words) Rs. ( {words_net})", st_v)
    _, pv_h = pv.wrap(uw, 14 * mm)
    pv.drawOn(c, ml, y - pv_h + 2.5 * mm)
    y = y - pv_h - 3 * mm

    c.setFont('Helvetica-Bold', 8.0)
    c.drawString(ml, y, 'Cheque in favour of Bank Scroll')
    st_bs = ParagraphStyle('hbs', fontName='Helvetica', fontSize=7.8, leading=10)
    pbs = Paragraph(bank_scroll_txt, st_bs)
    _, pbs_h = pbs.wrap(uw - 58 * mm, 16 * mm)
    pbs.drawOn(c, ml + 56 * mm, y - pbs_h + 2.5 * mm)
    y = y - max(pbs_h, 5 * mm) - 3 * mm

    # Establishment Blank Strip
    est_h = 11 * mm
    est_bot = y - est_h
    c.setLineWidth(0.75)
    c.rect(ml, est_bot, uw, est_h, stroke=1, fill=0)
    ecols = [24, 18, 16, 17, 15, 17, 11, 13, 15, 13, 13, uw / mm - 172]
    exs = [ml]
    for w in ecols:
        exs.append(exs[-1] + w * mm)
    for x in exs[1:-1]:
        c.line(x, y, x, est_bot)
    c.line(exs[3], y - 5.2 * mm, exs[8], y - 5.2 * mm)
    c.setFont('Helvetica-Bold', 7.3)
    c.drawCentredString((exs[0] + exs[1]) / 2, y - 4.0 * mm, 'Section of')
    c.drawCentredString((exs[0] + exs[1]) / 2, y - 7.8 * mm, 'Establishment')
    c.drawCentredString((exs[1] + exs[2]) / 2, y - 6.0 * mm, 'Name')
    c.drawCentredString((exs[2] + exs[3]) / 2, y - 6.0 * mm, 'Period')
    c.drawCentredString((exs[3] + exs[8]) / 2, y - 3.6 * mm, 'Amount')
    for idx_s, sl in enumerate(['Pay+GP', 'DA', 'OA & H', 'CPF', 'Total'], 3):
        c.drawCentredString((exs[idx_s] + exs[idx_s + 1]) / 2, y - 8.6 * mm, sl)
    c.drawCentredString((exs[8] + exs[9]) / 2, y - 4.0 * mm, 'Section')
    c.drawCentredString((exs[8] + exs[9]) / 2, y - 7.8 * mm, 'of Estt.')
    c.drawCentredString((exs[9] + exs[10]) / 2, y - 6.0 * mm, 'Name')
    c.drawCentredString((exs[10] + exs[11]) / 2, y - 6.0 * mm, 'Period')
    c.drawCentredString((exs[11] + exs[12]) / 2, y - 6.0 * mm, 'Amount')

    # DDO / Passed for payment / Auditor / RAO
    y = est_bot - 6.5 * mm
    c.setFont('Helvetica-Bold', 8.3)
    c.drawCentredString(ml + 24 * mm, y, 'DDO')
    c.drawCentredString(ml + 24 * mm, y - 5.0 * mm, ddo_lbl)
    c.drawString(ml + 108 * mm, y, f"Passed for payment of Rs.    {net_pay:.2f}")
    pw2 = Paragraph(f"<b>(In Words) Rs.</b> &nbsp;{words_net}", ParagraphStyle('p2n', fontName='Helvetica-Bold', fontSize=7.8, leading=10))
    _, pw2_h = pw2.wrap(80 * mm, 16 * mm)
    pw2.drawOn(c, ml + 108 * mm, y - pw2_h - 4 * mm)
    c.drawString(ml + 118 * mm, y - pw2_h - 11 * mm, 'Auditor')
    c.drawString(ml + 156 * mm, y - pw2_h - 11 * mm, 'RAO')

    # Bottom section: Left SOE Heads (Pay | ADA) Budget + Right For use in comptroller's office
    by_top = y - pw2_h - 22 * mm
    if include_budget:
        pbal = hp.get('pay_bal') or {}
        dbal = hp.get('da_bal') or {}
        c.setFont('Helvetica-Bold', 8.2)
        c.drawString(ml + 12 * mm, by_top, 'SOE Heads')
        c.drawCentredString(ml + 68 * mm, by_top, 'Pay')
        c.drawCentredString(ml + 96 * mm, by_top, 'ADA')
        by = by_top - 5.2 * mm
        for lbl, pk in [
            ('Allotment for the current year', 'allotted'),
            ('Amount of present bill', 'bill_amount'),
            ('Total of previous bills', 'prev_bills'),
            ('Total to-date', 'total_todate'),
            ('Balance available', 'balance'),
        ]:
            c.setFont('Helvetica-Bold', 8.0)
            c.drawString(ml, by, lbl)
            c.setFont('Helvetica', 8.0)
            pv_num = pay_amt if pk == 'bill_amount' else float(pbal.get(pk) or 0)
            dv_num = da_amt if pk == 'bill_amount' else float(dbal.get(pk) or 0)
            c.drawRightString(ml + 80 * mm, by + 0.3, f"{pv_num:.2f}")
            _draw_dotted_line(c, ml + 56 * mm, by - 1.4 * mm, ml + 80 * mm)
            c.drawRightString(ml + 108 * mm, by + 0.3, f"{dv_num:.2f}")
            _draw_dotted_line(c, ml + 85 * mm, by - 1.4 * mm, ml + 108 * mm)
            by -= 5.6 * mm

    # Right Comptroller's office
    cx_r = ml + 112 * mm
    c.setFont('Helvetica-Bold', 8.2)
    c.drawString(cx_r + 22 * mm, by_top, "For use in comptroller's office")
    c.drawString(cx_r + 22 * mm, by_top - 6.0 * mm, 'Pay Rs.')
    _draw_dotted_line(c, cx_r + 36 * mm, by_top - 7.0 * mm, mr)
    c.drawString(cx_r + 22 * mm, by_top - 11.5 * mm, 'Rupees')
    _draw_dotted_line(c, cx_r + 36 * mm, by_top - 12.5 * mm, mr)
    c.drawCentredString(cx_r + 48 * mm, by_top - 19.5 * mm, 'Comptroller')
    c.drawString(cx_r, by_top - 24.5 * mm, 'Paid-vide cheque No.')
    _draw_dotted_line(c, cx_r + 34 * mm, by_top - 25.5 * mm, mr)
    c.drawString(cx_r, by_top - 29.8 * mm, 'Reviewer            Dt....................Classified')
    c.drawString(cx_r, by_top - 35.2 * mm, 'Paid & Cancelled')
    c.drawString(cx_r - 8 * mm, 14 * mm, 'Accounts Officer')
    c.drawRightString(mr - 4 * mm, 14 * mm, 'Asstt.')

    c.showPage()
    c.save()
    p1_buf.seek(0)

    # -------------------- PAGE 2: LANDSCAPE SUMMARY & 20-COL SCHEDULE --------------------
    p2_buf = io.BytesIO()
    lw, lh = landscape(A4)
    c2 = canvas.Canvas(p2_buf, pagesize=landscape(A4))
    lml, lmr = 8 * mm, lw - 8 * mm
    luw = lmr - lml

    c2.setFont('Helvetica-Bold', 9.5)
    c2.drawString(lml + 2 * mm, lh - 11 * mm, f"Bill of Officers and Establishment (Time Scale) of the                    for the month of {sal_m_name}  {sal_y}")
    c2.setLineWidth(0.9)
    c2.line(lml, lh - 12.8 * mm, lmr, lh - 12.8 * mm)

    # Vertical rotated head breakdown strip (matching exact live Page 2)
    dc = hp.get('ded_by_cat') or {}
    pf_tot = sum(dc.get(k, 0) for k in ('gpf_sub', 'gpf_adv', 'gpf_opt', 'cpf_sub', 'cpf_adv', 'cpf_opt', 'nps_sub'))
    rec_items = [
        ('(i) Adarsh Society Loan', dc.get('adarsh', 0)),
        ('(ii) Co-Operative Bank Loan', dc.get('coop', 0)),
        ('(iii) House Building Loan', dc.get('hbl', 0)),
        ('(iv) Festive Loan', dc.get('festive', 0)),
        ('(v) Employee Community Center', dc.get('ecc', 0)),
        ('(vi) Electricity', dc.get('elec', 0)),
        ('(vii) Faculty Club', dc.get('faculty', 0)),
        ('(viii) LIC', dc.get('lic', 0)),
        ('(ix) Marriage Loan', dc.get('marriage_loan', 0)),
        ('(x) Marriage Loan Interest', dc.get('marriage_int', 0)),
        ('(xi) Water Allowance', dc.get('water', 0)),
        ('(xii) Miscellaneous Recovery', dc.get('misc_rec', 0)),
        ('(xiii) Recovery', dc.get('other_rec', 0)),
        ('(xiv) Wheat Loan Advance', dc.get('wheat', 0)),
        ('(xv) Union Funds', dc.get('union', 0)),
        ('(xvi) Corona Relief Fund', dc.get('corona', 0)),
    ]
    rec_tot = sum(x[1] for x in rec_items)

    strip_top = lh - 13 * mm
    strip_bot = lh - 104 * mm
    c2.line(lml, strip_bot, lmr, strip_bot)
    c2.line(lml + 12 * mm, strip_top, lml + 12 * mm, strip_bot)

    def _rot_txt(x, y, txt, font='Helvetica', sz=7.4):
        c2.saveState()
        c2.translate(x, y)
        c2.rotate(90)
        c2.setFont(font, sz)
        c2.drawString(0, 0, txt)
        c2.restoreState()

    _rot_txt(lml + 8.5 * mm, strip_bot + 52 * mm, 'Head Chargeable', 'Helvetica-Bold', 9.0)
    cols_v = [
        ('A. Salaries', None, True),
        ('(i) Pay/D.P.', pay_amt, False),
        ('(ii) D.A./A.R./A.D.R.', da_amt, False),
        ('Total', gross_total, True),
        ('B. Deductions', None, True),
        ('1.(i) GPF (Sub.)', dc.get('gpf_sub', 0), False),
        ('(ii) GPF (Adv.)', dc.get('gpf_adv', 0), False),
        ('(iii) GPF (Opt.)', dc.get('gpf_opt', 0), False),
        ('(iv) CPF (Sub.)', dc.get('cpf_sub', 0), False),
        ('(v) CPF (Adv.)', dc.get('cpf_adv', 0), False),
        ('(vi) CPF (Opt.)', dc.get('cpf_opt', 0), False),
        ('(vii) NPS (Sub.)', dc.get('nps_sub', 0), False),
        ('Total', pf_tot, True),
        ('2. Income Tax', dc.get('income_tax', 0), True),
        ('3. House Rent', dc.get('house_rent', 0), True),
        ('4. GSLIS', dc.get('gslis', 0), True),
        ('5. Employee Welfare', dc.get('ewf', 0), True),
        ('6. Misc. Recovery', None, True),
    ] + [(lbl, val, False) for lbl, val in rec_items] + [
        ('Total Rec.', rec_tot, True),
        ('Total Deduction (1 to 6)', tot_ded, True),
        ('Net Payable (A-B)', net_pay, True),
    ]
    step_x = (luw - 14 * mm) / len(cols_v)
    for idx_v, (lbl, val, is_b) in enumerate(cols_v):
        vx = lml + 15 * mm + idx_v * step_x
        _rot_txt(vx, strip_bot + 3 * mm, lbl, 'Helvetica-Bold' if is_b else 'Helvetica', 7.0)
        if val is not None:
            _rot_txt(vx, strip_bot + 56 * mm, f"Rs. {val:.2f}", 'Helvetica-Bold' if is_b else 'Helvetica', 7.0)
        if lbl in ('Total', 'Total Rec.', 'Total Deduction (1 to 6)', 'Net Payable (A-B)'):
            c2.line(vx + step_x * 0.45, strip_top, vx + step_x * 0.45, strip_bot)

    # Bottom 20-column blank Schedule Grid (SALARIES | DEDUCTIONS)
    g_top = strip_bot - 11 * mm
    c2.setFont('Helvetica-Bold', 8.8)
    c2.drawCentredString(lml + 85 * mm, g_top + 3 * mm, 'SALARIES')
    c2.drawCentredString(lml + 190 * mm, g_top + 3 * mm, 'DEDUCTIONS')

    w20 = [8, 28, 11, 18, 9, 10, 9, 10, 14, 15, 14, 11, 13, 10, 10, 10, 16, 17, 22, luw / mm - 255]
    x20 = [lml]
    for w in w20:
        x20.append(x20[-1] + w * mm)
    g_hdr_h = 22 * mm
    g_num_h = 11 * mm
    g_rows = 6
    g_rh = 6.5 * mm
    g_bot = g_top - g_hdr_h - g_num_h - g_rows * g_rh

    c2.setLineWidth(0.75)
    c2.line(lml, g_top, lmr, g_top)
    c2.line(lml, g_top - g_hdr_h, lmr, g_top - g_hdr_h)
    c2.line(lml, g_top - g_hdr_h - g_num_h, lmr, g_top - g_hdr_h - g_num_h)
    for r in range(1, g_rows + 1):
        c2.line(lml, g_top - g_hdr_h - g_num_h - r * g_rh, lmr, g_top - g_hdr_h - g_num_h - r * g_rh)
    for i, x in enumerate(x20[1:-1], 1):
        top_pt = g_top - 6 * mm if i in (14, 15) else g_top
        c2.line(x, top_pt, x, g_bot)
    c2.line(x20[13], g_top - 6 * mm, x20[16], g_top - 6 * mm)

    c2.setFont('Helvetica', 7.5)
    _rot_txt(x20[0] + 5 * mm, g_top - g_hdr_h + 2 * mm, 'Serial No.', 'Helvetica', 7.5)
    c2.drawString(x20[1] + 2 * mm, g_top - 5 * mm, 'Section of')
    c2.drawString(x20[1] + 2 * mm, g_top - 9 * mm, 'Establishment')
    _rot_txt(x20[2] + 6 * mm, g_top - g_hdr_h + 2 * mm, 'Leave Salary', 'Helvetica', 7.4)
    _rot_txt(x20[3] + 5 * mm, g_top - g_hdr_h + 1 * mm, 'Substantive', 'Helvetica', 7.2)
    _rot_txt(x20[3] + 9.5 * mm, g_top - g_hdr_h + 1 * mm, 'Officiating,', 'Helvetica', 7.2)
    _rot_txt(x20[3] + 14 * mm, g_top - g_hdr_h + 1 * mm, 'Personal Pay', 'Helvetica', 7.2)
    for idx_h, lbl_h in [(4, 'D.P'), (5, 'D.A'), (6, 'I.R.'), (7, 'ADA'), (8, 'HRA/OAH'), (9, 'Total'),
                         (10, 'CPF/adv'), (11, 'H.R.'), (12, 'IT'), (16, 'Total'), (17, 'Net Payable'), (18, 'Remarks')]:
        c2.drawCentredString((x20[idx_h] + x20[idx_h + 1]) / 2, g_top - 11 * mm, lbl_h)
    c2.drawCentredString((x20[13] + x20[16]) / 2, g_top - 4.2 * mm, 'Others')
    _rot_txt(x20[19] + 7 * mm, g_top - g_hdr_h + 2 * mm, 'Acquittance', 'Helvetica', 7.5)

    for i in range(20):
        c2.drawCentredString((x20[i] + x20[i + 1]) / 2, g_top - g_hdr_h - 4.5 * mm, f"{i + 1}.")
        if i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17):
            c2.drawCentredString((x20[i] + x20[i + 1]) / 2, g_top - g_hdr_h - 9.5 * mm, 'Rs.')

    c2.showPage()
    c2.save()
    p2_buf.seek(0)

    # -------------------- PAGES 3..N: MERGE DEDUCTION SCHEDULES --------------------
    writer = PdfWriter()
    for p in PdfReader(p1_buf).pages:
        writer.add_page(p)
    for p in PdfReader(p2_buf).pages:
        writer.add_page(p)

    # Attach exact live employee-wise deduction vouchers from app/payroll_live_reports.py!
    try:
        if not is_arrear and hp.get('sal_bill_id'):
            base_f = {
                'month': str(sal_m),
                'year': str(sal_y),
                'bill_id': hp['sal_bill_id'],
                'ddo_id': hp.get('sal_ddo_id') or '',
                'suppress_zero': '1',
            }
            voucher_specs = [
                ('T', None, build_it_deduction_bill_pdf, {}),
                ('P', None, build_nps_voucher_pdf, {}),
                ('G', None, build_gpf_voucher_pdf, {'pf_label': 'GPF'}),
                ('C', None, build_gpf_voucher_pdf, {'pf_label': 'CPF'}),
                ('I', 14, build_lic_voucher_pdf, {}),
                ('I', 15, build_five_col_deduction_pdf, {'mode': 'GSLIS'}),
            ]
            for lhid in (hp.get('loan_head_ids') or []):
                voucher_specs.append(('L', lhid, build_five_col_deduction_pdf, {'mode': 'LOAN'}))
            for ohid in (hp.get('other_head_ids') or []):
                voucher_specs.append(('O', ohid, build_five_col_deduction_pdf, {'mode': 'LICENCE' if ohid == 95 else 'OTHER'}))

            for dt_code, head_id, fn, kw in voucher_specs:
                vf = dict(base_f, deduction_type=dt_code)
                if head_id:
                    vf['head_id'] = str(head_id)
                _, vrows, vmeta = HrmsPayrollModel.get_deduction_voucher_data(vf)
                if vrows:
                    if not vmeta.get('controlling_office'):
                        vmeta['controlling_office'] = hp.get('ctrl_office') or ''
                    if not vmeta.get('scheme_label'):
                        vmeta['scheme_label'] = f"{scheme_desc} - {scheme_code}".strip(' -')
                    if not vmeta.get('account_bill_id'):
                        vmeta['account_bill_id'] = bill_no
                    vbuf = fn(vrows, vmeta, **kw)
                    for vp in PdfReader(vbuf).pages:
                        writer.add_page(vp)
        elif is_arrear and hp.get('arr_bill_id'):
            from app.db import DB
            af = {
                'month': str(sal_m),
                'year': str(sal_y),
                'bill_id': hp['arr_bill_id'],
            }
            drows, ameta, _, _ = HrmsPayrollModel.get_arrear_detailed_report_data(af)
            if drows:
                ameta['scheme_label'] = f"{scheme_desc} -- {scheme_code}".strip(' -')
                if not ameta.get('controlling_office'):
                    ameta['controlling_office'] = hp.get('ctrl_office') or ''
                # Enrich per-employee arrear PF/NPS/CPF head amounts directly from SAL_Employee_ArrearHead_Mst
                aids = [r['pk_arrearid'] for r in drows if r.get('pk_arrearid')]
                ah_map = {}
                if aids:
                    ph = ','.join(['?'] * len(aids))
                    for hr in DB.fetch_all(
                        f"SELECT fk_arrearid, fk_headid, CAST(SUM(ISNULL(paid_amount, 0)) AS FLOAT) AS amt "
                        f"FROM SAL_Employee_ArrearHead_Mst WHERE fk_arrearid IN ({ph}) GROUP BY fk_arrearid, fk_headid",
                        aids,
                    ):
                        ah_map.setdefault(hr['fk_arrearid'], {})[int(hr['fk_headid'])] = float(hr['amt'] or 0)

                it_rows = [r for r in drows if float(r.get('it_amt') or 0) > 0]
                if it_rows:
                    am1 = dict(ameta, account_bill_id=f"{bill_no}-INCOME TAX")
                    for vp in PdfReader(build_arrear_it_pdf(it_rows, am1)).pages:
                        writer.add_page(vp)

                nps_rows = []
                gpf_rows = []
                cpf_rows = []
                for r in drows:
                    hm = ah_map.get(r.get('pk_arrearid'), {})
                    n_sub, n_con = hm.get(107, 0.0), hm.get(106, 0.0)
                    if (n_sub + n_con) > 0:
                        nps_rows.append(dict(r, pf_sub=n_sub, pf_contrib=n_con))
                    g_adv, g_sub, g_opt, g_con = hm.get(27, 0.0), hm.get(89, 0.0), hm.get(10, 0.0), hm.get(149, 0.0)
                    if (g_adv + g_sub + g_opt + g_con) > 0:
                        gpf_rows.append(dict(r, pf_adv=g_adv, pf_sub=g_sub, pf_opt=g_opt, pf_contrib=g_con))
                    c_adv, c_sub, c_opt, c_con = hm.get(91, 0.0), hm.get(93, 0.0), hm.get(125, 0.0), hm.get(114, 0.0)
                    if (c_adv + c_sub + c_opt + c_con) > 0:
                        cpf_rows.append(dict(r, pf_adv=c_adv, pf_sub=c_sub, pf_opt=c_opt, pf_contrib=c_con))

                if nps_rows:
                    am2 = dict(ameta, account_bill_id=f"{bill_no}-NPS")
                    for vp in PdfReader(build_nps_voucher_pdf(nps_rows, am2)).pages:
                        writer.add_page(vp)
                if gpf_rows:
                    am3 = dict(ameta, account_bill_id=f"{bill_no}-GPF")
                    for vp in PdfReader(build_gpf_voucher_pdf(gpf_rows, am3, pf_label='GPF')).pages:
                        writer.add_page(vp)
                if cpf_rows:
                    am4 = dict(ameta, account_bill_id=f"{bill_no}-CPF")
                    for vp in PdfReader(build_gpf_voucher_pdf(cpf_rows, am4, pf_label='CPF')).pages:
                        writer.add_page(vp)
    except Exception:
        pass

    merged_buf = io.BytesIO()
    writer.write(merged_buf)
    return _stamp_page_numbers(merged_buf.getvalue())


# ==============================================================================
# 11. BILL CYCLE REPORT PDF (EXACT LIVE AcctBillCycle.aspx CRYSTAL REPORT)
# ==============================================================================
def build_bill_cycle_report_pdf(cycle_data):
    """Exact live Bill Cycle Report PDF matching AcctBillCycle.aspx (A4 Portrait, Logo, 6 cols, green active-stage arrow)."""
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)

    hdr = cycle_data['hdr']
    steps = cycle_data.get('steps') or []

    ml = 14 * mm
    mr = page_w - 10 * mm
    uw = mr - ml

    # Column boundaries (clean spacing with zero DDO/LevelName overlap)
    x_sn = ml
    x_ddo = ml + 14 * mm
    x_lvl = ml + 52 * mm
    x_st = ml + 109 * mm
    x_dt = ml + 137 * mm
    x_rm = ml + 163 * mm

    def _draw_header():
        top_y = page_h - 10 * mm
        lp = _logo_path()
        if os.path.exists(lp):
            c.drawImage(lp, ml - 5 * mm, top_y - 21 * mm, width=22 * mm, height=22 * mm, preserveAspectRatio=True, mask='auto')

        cx = ml + uw * 0.52
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 12.2)
        c.drawCentredString(cx, top_y - 5.5 * mm, 'CHAUDHARY CHARAN SINGH HARYANA')
        c.drawCentredString(cx, top_y - 11.8 * mm, 'AGRICULTURAL UNIVERSITY, HISAR')
        c.setFont('Helvetica-Bold', 11.2)
        c.drawCentredString(cx, top_y - 18.2 * mm, 'Bill Cycle Report')

        y = top_y - 28.0 * mm
        mid_x = ml + 91 * mm

        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(ml, y, 'Bill No. :')
        c.setFont('Helvetica', 8.6)
        c.drawString(ml + 15.5 * mm, y, (hdr.get('bill_no') or '')[:42])
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(mid_x, y, 'Manual Bill No. :')
        c.setFont('Helvetica', 8.6)
        c.drawString(mid_x + 28 * mm, y, (hdr.get('manual_bill_no') or '')[:34])

        y -= 6.0 * mm
        scheme_str = f"{hdr.get('scheme_code') or ''}/{hdr.get('scheme_desc') or ''}".strip('/')
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(ml, y, 'Scheme Code :')
        c.setFont('Helvetica', 8.6)
        c.drawString(ml + 26 * mm, y, scheme_str)

        y -= 6.8 * mm
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(ml, y, 'SOE :')
        c.setFont('Helvetica', 8.6)
        c.drawString(ml + 12 * mm, y, (hdr.get('soe_list') or '')[:105])

        y -= 5.8 * mm
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(ml, y, 'Bill Date :')
        c.setFont('Helvetica', 8.6)
        c.drawString(ml + 17 * mm, y, hdr.get('bill_date') or '')
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(mid_x - 3 * mm, y, 'Gross Amount :')
        c.setFont('Helvetica', 8.6)
        c.drawString(mid_x + 23 * mm, y, f"{float(hdr.get('gross_amt') or 0):.2f}")

        y -= 4.8 * mm
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(ml, y, 'Bill Type :')
        c.setFont('Helvetica', 8.6)
        c.drawString(ml + 17.5 * mm, y, hdr.get('bill_type') or '')
        c.setFont('Helvetica-Bold', 8.6)
        c.drawString(mid_x + 1 * mm, y, 'Net Amount :')
        c.setFont('Helvetica', 8.6)
        c.drawString(mid_x + 23 * mm, y, f"{float(hdr.get('net_amt') or 0):.2f}")

        y -= 3.0 * mm
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.75)
        c.line(ml - 4 * mm, y, mr, y)

        hy = y - 5.0 * mm
        c.setFont('Helvetica-Bold', 8.6)
        c.drawCentredString((x_sn + x_ddo) / 2, hy, 'S.No.')
        c.drawString(x_ddo + 1 * mm, hy, 'DDO')
        c.drawString(x_lvl + 1 * mm, hy, 'Level Order/Name')
        c.drawCentredString((x_st + x_dt) / 2, hy, 'Status')
        c.drawCentredString((x_dt + x_rm) / 2, hy, 'Status Date')
        c.drawString(x_rm + 2 * mm, hy, 'Remark')

        y2 = hy - 2.6 * mm
        c.line(ml - 4 * mm, y2, mr, y2)
        return y2 - 5.2 * mm

    def _draw_green_arrow(ax, ay):
        c.saveState()
        c.setStrokeColor(colors.HexColor('#2e7d32'))
        c.setFillColor(colors.HexColor('#2e7d32'))
        c.setLineWidth(1.3)
        c.line(ax, ay + 1.2 * mm, ax + 5.2 * mm, ay + 1.2 * mm)
        p = c.beginPath()
        p.moveTo(ax + 6.4 * mm, ay + 1.2 * mm)
        p.lineTo(ax + 4.4 * mm, ay + 2.3 * mm)
        p.lineTo(ax + 4.4 * mm, ay + 0.1 * mm)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.restoreState()

    cur_y = _draw_header()
    if not steps:
        c.setFont('Helvetica-Oblique', 9)
        c.drawCentredString(page_w / 2, cur_y - 6 * mm, 'No bill cycle approval history found for this bill.')
    else:
        for idx, s in enumerate(steps, 1):
            ddo_lines = _wrap_text(c, s.get('ddo') or '', 'Helvetica', 8.4, (x_lvl - x_ddo) - 3 * mm)
            lvl_lines = _wrap_text(c, s.get('level_name') or '', 'Helvetica', 8.4, (x_st - x_lvl) - 3 * mm)
            st_lines = _wrap_text(c, s.get('status_display') or '', 'Helvetica', 8.4, (x_dt - x_st) - 2 * mm)
            dt_lines = _wrap_text(c, s.get('status_date') or '', 'Helvetica', 8.2, (x_rm - x_dt) - 2 * mm)
            rm_lines = _wrap_text(c, s.get('remark') or '', 'Helvetica', 8.2, (mr - x_rm) - 2 * mm)

            max_l = max(len(ddo_lines), len(lvl_lines), len(st_lines), len(dt_lines), len(rm_lines), 1)
            row_h = max(11.5 * mm, max_l * 4.2 * mm + 5.5 * mm)

            if cur_y - row_h < 18 * mm:
                c.showPage()
                cur_y = _draw_header()

            if s.get('is_current'):
                _draw_green_arrow(ml - 7.5 * mm, cur_y - 0.5 * mm)

            c.setFillColor(colors.black)
            c.setFont('Helvetica', 8.5)
            c.drawCentredString((x_sn + x_ddo) / 2, cur_y, str(idx))

            ty = cur_y
            for ln in ddo_lines:
                c.drawString(x_ddo + 1 * mm, ty, ln)
                ty -= 4.1 * mm

            ty = cur_y
            for ln in lvl_lines:
                c.drawString(x_lvl + 1 * mm, ty, ln)
                ty -= 4.1 * mm

            ty = cur_y
            for ln in st_lines:
                c.drawCentredString((x_st + x_dt) / 2, ty, ln)
                ty -= 4.1 * mm

            c.setFont('Helvetica', 8.2)
            ty = cur_y
            for ln in dt_lines:
                c.drawCentredString((x_dt + x_rm) / 2, ty, ln)
                ty -= 4.1 * mm

            ty = cur_y
            for ln in rm_lines:
                if ln:
                    c.drawString(x_rm + 2 * mm, ty, ln)
                    ty -= 4.1 * mm

            cur_y -= row_h

    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 12. BILL RECEIPT REPORT PDF (EXACT LIVE Bill Receipt Register CRYSTAL REPORT)
# ==============================================================================
def build_bill_receipt_register_pdf(rows, meta):
    """Exact live BILL RECEIPT REPORT PDF (A4 Landscape, Logo, 4-col filter bar, 11 cols, dotted row lines, Page X of N)."""
    buf = io.BytesIO()
    page_w, page_h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=landscape(A4))

    ml = 6 * mm
    mr = page_w - 6 * mm
    uw = mr - ml

    col_w = [
        21 * mm,  # Bill Receipt No.
        19 * mm,  # Bill Date
        39 * mm,  # Bill No.
        36 * mm,  # Particulars
        25 * mm,  # Gross Amount
        25 * mm,  # Net Amount
        19 * mm,  # Status
        18 * mm,  # Auditor
        22 * mm,  # Auditor Date
        24 * mm,  # Sent To Account
        uw - 248 * mm,  # Rejected Reason (~37 mm)
    ]
    xs = [ml]
    for w in col_w:
        xs.append(xs[-1] + w)

    now = datetime.now()
    pdate = f"{now.month}/{now.day}/{now.year}"
    ptime = now.strftime('%I:%M:%S%p').lstrip('0')

    def _measure_row(r):
        p_lines = _wrap_text(c, r.get('particulars') or '', 'Helvetica', 8.0, col_w[3] - 2.5 * mm) if (r.get('particulars') or '').strip() else ['']
        bn_lines = _wrap_text(c, r.get('bill_no') or '', 'Helvetica', 8.0, col_w[2] - 2 * mm)
        rr_lines = _wrap_text(c, r.get('rejected_reason') or '', 'Helvetica', 7.8, col_w[10] - 2 * mm) if (r.get('rejected_reason') or '').strip() else ['']
        n_lines = max(len(p_lines), len(bn_lines), len(rr_lines), 1)
        rh = max(5.6 * mm, n_lines * 3.8 * mm + 1.8 * mm)
        return p_lines, bn_lines, rr_lines, rh

    measured = [(r, *_measure_row(r)) for r in (rows or [])]

    first_page_top = page_h - 62.5 * mm
    later_page_top = page_h - 21.5 * mm
    bottom_limit = 16 * mm

    pages = []
    cur_page = []
    avail = first_page_top - bottom_limit
    used = 0.0
    for item in measured:
        rh = item[4]
        if cur_page and used + rh > avail:
            pages.append(cur_page)
            cur_page = [item]
            avail = later_page_top - bottom_limit
            used = rh
        else:
            cur_page.append(item)
            used += rh
    if cur_page or not pages:
        pages.append(cur_page)
    total_pages = len(pages)

    def _draw_col_header(top_y):
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.7)
        c.line(ml, top_y, mr, top_y)
        hdrs = [
            ['Bill Receipt', 'No.'], ['Bill Date'], ['Bill No.'], ['Particulars'],
            ['Gross Amount'], ['Net Amount'], ['Status'], ['Auditor'],
            ['Auditor Date'], ['Sent To', 'Account'], ['Rejected', 'Reason'],
        ]
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 8.2)
        for i, hlines in enumerate(hdrs):
            hy = top_y - 4.0 * mm
            for ln in hlines:
                c.drawCentredString((xs[i] + xs[i + 1]) / 2, hy, ln)
                hy -= 3.8 * mm
        bot_y = top_y - 9.2 * mm
        c.line(ml, bot_y, mr, bot_y)
        return bot_y

    for pno, p_items in enumerate(pages, 1):
        if pno == 1:
            top = page_h - 6 * mm
            lp = _logo_path()
            if os.path.exists(lp):
                c.drawImage(lp, ml, top - 23 * mm, width=23 * mm, height=23 * mm, preserveAspectRatio=True, mask='auto')

            cx = page_w / 2.0
            c.setFillColor(colors.black)
            c.setFont('Helvetica-Bold', 13.0)
            c.drawCentredString(cx + 4 * mm, top - 6.0 * mm, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')
            c.setFont('Helvetica-Bold', 10.5)
            c.drawCentredString(cx + 4 * mm, top - 12.2 * mm, 'BILL RECEIPT  REPORT')

            dt_y = top - 17.8 * mm
            p1, p2, p3, p4 = 'Between Dates : ', f"{meta.get('from_lbl', '')} ", 'To ', meta.get('to_lbl', '')
            tw = (c.stringWidth(p1, 'Helvetica-Bold', 8.5) + c.stringWidth(p2, 'Helvetica', 8.5)
                  + c.stringWidth(p3, 'Helvetica-Bold', 8.5) + c.stringWidth(p4, 'Helvetica', 8.5))
            dx = (cx + 4 * mm) - tw / 2.0
            c.setFont('Helvetica-Bold', 8.5); c.drawString(dx, dt_y, p1); dx += c.stringWidth(p1, 'Helvetica-Bold', 8.5)
            c.setFont('Helvetica', 8.5); c.drawString(dx, dt_y, p2); dx += c.stringWidth(p2, 'Helvetica', 8.5)
            c.setFont('Helvetica-Bold', 8.5); c.drawString(dx, dt_y, p3); dx += c.stringWidth(p3, 'Helvetica-Bold', 8.5)
            c.setFont('Helvetica', 8.5); c.drawString(dx, dt_y, p4)

            fx1, fx2, fx3, fx4 = ml, ml + 84 * mm, ml + 158 * mm, ml + 232 * mm

            def _kv(x, y, k, v, max_chars=40):
                c.setFont('Helvetica-Bold', 8.0)
                c.drawString(x, y, k)
                kw = c.stringWidth(k, 'Helvetica-Bold', 8.0)
                c.setFont('Helvetica', 8.0)
                c.drawString(x + kw, y, str(v or '')[:max_chars])

            fy1 = top - 29.5 * mm
            _kv(fx1, fy1, 'DDO:-', meta.get('ddo', 'All'), 38)
            _kv(fx2, fy1, 'SCHEME:-', meta.get('scheme', 'All'), 36)
            _kv(fx3, fy1, 'AUDITOR TYPE:-', meta.get('auditor_type', 'All'), 24)
            _kv(fx4, fy1, 'Print Date:-', pdate, 20)

            fy2 = fy1 - 5.2 * mm
            _kv(fx1, fy2, 'SECTOR:-', meta.get('sector', 'All'), 38)
            _kv(fx2, fy2, 'FUND TYPE:-', meta.get('fund', 'All'), 36)
            _kv(fx3, fy2, 'BILL TYPE:-', meta.get('bill_type', 'All'), 26)
            _kv(fx4, fy2, 'Print Time:- ', ptime, 20)

            fy3 = fy2 - 5.4 * mm
            _kv(fx1, fy3, 'SOE:-', meta.get('soe', 'All'), 42)

            cur_y = _draw_col_header(fy3 - 3.5 * mm)
        else:
            cur_y = _draw_col_header(page_h - 10 * mm)

        if not p_items:
            c.setFont('Helvetica-Oblique', 9.0)
            c.drawCentredString(page_w / 2.0, cur_y - 10 * mm, 'No records found for selected criteria.')
        else:
            for r, p_lines, bn_lines, rr_lines, rh in p_items:
                text_y = cur_y - 4.0 * mm
                c.setFillColor(colors.black)
                c.setFont('Helvetica', 8.0)
                c.drawCentredString((xs[0] + xs[1]) / 2, text_y, r.get('receipt_no') or '')
                c.drawCentredString((xs[1] + xs[2]) / 2, text_y, r.get('bill_date') or '')

                ty = text_y
                for ln in bn_lines:
                    c.drawString(xs[2] + 1 * mm, ty, ln)
                    ty -= 3.8 * mm

                ty = text_y
                for ln in p_lines:
                    if ln:
                        c.drawString(xs[3] + 1 * mm, ty, ln)
                        ty -= 3.8 * mm

                c.drawRightString(xs[5] - 1.5 * mm, text_y, f"{float(r.get('gross_amt') or 0):.2f}")
                c.drawRightString(xs[6] - 1.5 * mm, text_y, f"{float(r.get('net_amt') or 0):.2f}")
                c.drawCentredString((xs[6] + xs[7]) / 2, text_y, r.get('status') or '')
                c.drawCentredString((xs[7] + xs[8]) / 2, text_y, r.get('auditor_type') or '')
                c.drawCentredString((xs[8] + xs[9]) / 2, text_y, r.get('auditor_date') or '')
                c.drawCentredString((xs[9] + xs[10]) / 2, text_y, r.get('sent_to_acct') or '')

                c.setFont('Helvetica', 7.8)
                ty = text_y
                for ln in rr_lines:
                    if ln:
                        c.drawString(xs[10] + 1 * mm, ty, ln)
                        ty -= 3.8 * mm

                cur_y -= rh
                _draw_dotted_line(c, ml, cur_y, mr)

        c.setFillColor(colors.black)
        c.setFont('Helvetica', 8.2)
        c.drawRightString(mr - 4 * mm, 8.5 * mm, f"Page {pno} of {total_pages}")
        c.showPage()

    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 13. MEDICAL REIMBURSEMENT BILL CLAIMED REGISTER (EMPLOYEE WISE) PDF
# ==============================================================================
def build_medical_emp_register_pdf(rows, meta):
    """Exact live Medical Reimbursement Bill claimed Register (A4 Landscape, Logo, 6 cols, dotted rows, bold Total & Page X of N)."""
    buf = io.BytesIO()
    page_w, page_h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=landscape(A4))

    ml = 6 * mm
    mr = page_w - 6 * mm
    uw = mr - ml

    # 6 exact columns matching live PDF (S.No. | Bill Date | Auto Generate Bill No. | Manual Bill No. | Remarks | Claim)
    col_w = [
        23 * mm,        # S.No.
        39 * mm,        # Bill Date
        49 * mm,        # Auto Generate Bill No.
        49 * mm,        # Manual Bill No.
        uw - 196 * mm,  # Remarks (~89 mm)
        36 * mm,        # Claim
    ]
    xs = [ml]
    for w in col_w:
        xs.append(xs[-1] + w)

    now = datetime.now()
    pdate = f"{now.month}/{now.day}/{now.year}"
    ptime = now.strftime('%I:%M:%S%p').lstrip('0')

    # Pre-measure rows
    measured = []
    for idx, r in enumerate(rows or [], 1):
        rem_lines = _wrap_text(c, r.get('remarks') or '', 'Helvetica', 8.5, col_w[4] - 3 * mm) if (r.get('remarks') or '').strip() else ['']
        rh = max(6.4 * mm, len(rem_lines) * 4.0 * mm + 2.4 * mm)
        measured.append((idx, r, rem_lines, rh))

    first_top = page_h - 60 * mm
    later_top = page_h - 20 * mm
    bot_lim = 20 * mm

    pages = []
    cur = []
    avail = first_top - bot_lim
    used = 0.0
    for item in measured:
        rh = item[3]
        if cur and used + rh > avail:
            pages.append(cur)
            cur = [item]
            avail = later_top - bot_lim
            used = rh
        else:
            cur.append(item)
            used += rh
    if cur or not pages:
        pages.append(cur)
    total_pages = len(pages)

    def _draw_col_hdr(top_y):
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.7)
        c.line(ml, top_y, mr, top_y)
        hy = top_y - 5.2 * mm
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 8.5)
        c.drawCentredString((xs[0] + xs[1]) / 2, hy, 'S.No.')
        c.drawString(xs[1] + 1 * mm, hy, 'Bill Date')
        c.drawString(xs[2] + 1 * mm, hy, 'Auto Generate Bill No.')
        c.drawString(xs[3] + 1 * mm, hy, 'Manual Bill No.')
        c.drawString(xs[4] + 1 * mm, hy, 'Remarks')
        c.drawRightString(xs[6] - 7 * mm, hy, 'Claim')
        bot_y = top_y - 7.4 * mm
        _draw_dotted_line(c, ml, bot_y, mr)
        return bot_y

    grand_tot = sum(float(r.get('amount') or 0) for r in (rows or []))

    for pno, p_items in enumerate(pages, 1):
        if pno == 1:
            top = page_h - 5 * mm
            lp = _logo_path()
            if os.path.exists(lp):
                c.drawImage(lp, ml, top - 23 * mm, width=23 * mm, height=23 * mm, preserveAspectRatio=True, mask='auto')

            cx = page_w / 2.0 + 3 * mm
            c.setFillColor(colors.black)
            c.setFont('Helvetica-Bold', 13.8)
            c.drawCentredString(cx, top - 7.0 * mm, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')
            c.setFont('Helvetica-Bold', 11.2)
            c.drawCentredString(cx, top - 14.5 * mm, 'Medical Reimbursement Bill claimed Register')

            # Centered 'From <d1> to <d2>'
            fy = top - 20.8 * mm
            f_str = meta.get('from_date') or ''
            t_str = meta.get('to_date') or ''
            p1, p2, p3, p4 = 'From ', f"{f_str} ", 'to ', t_str
            tw = (c.stringWidth(p1, 'Helvetica-Bold', 8.4) + c.stringWidth(p2, 'Helvetica', 8.4)
                  + c.stringWidth(p3, 'Helvetica-Bold', 8.4) + c.stringWidth(p4, 'Helvetica', 8.4))
            dx = cx - tw / 2.0
            c.setFont('Helvetica-Bold', 8.4); c.drawString(dx, fy, p1); dx += c.stringWidth(p1, 'Helvetica-Bold', 8.4)
            c.setFont('Helvetica', 8.4); c.drawString(dx, fy, p2); dx += c.stringWidth(p2, 'Helvetica', 8.4)
            c.setFont('Helvetica-Bold', 8.4); c.drawString(dx, fy, p3); dx += c.stringWidth(p3, 'Helvetica-Bold', 8.4)
            c.setFont('Helvetica', 8.4); c.drawString(dx, fy, p4)

            # Right Print Date / Print Time
            px = mr - 56 * mm
            c.setFont('Helvetica-Bold', 8.4)
            c.drawString(px, top - 25.0 * mm, f"Print Date : {pdate}")
            c.drawString(px, top - 30.2 * mm, f"Print Time :  {ptime}")

            # Left Employee Metadata (Employee Name / Designation / Pay Scale)
            def _kv(y, k, v):
                c.setFont('Helvetica-Bold', 8.5)
                c.drawString(ml, y, k)
                kw = c.stringWidth(k, 'Helvetica-Bold', 8.5)
                c.setFont('Helvetica', 8.5)
                c.drawString(ml + kw, y, str(v or ''))

            _kv(top - 33.0 * mm, 'Employee Name : ', meta.get('empname', ''))
            _kv(top - 38.4 * mm, 'Designation : ', meta.get('designation', ''))
            _kv(top - 43.6 * mm, 'Pay Scale: ', meta.get('pay_scale', '0.00'))

            cur_y = _draw_col_hdr(top - 46.5 * mm)
        else:
            cur_y = _draw_col_hdr(page_h - 10 * mm)

        if not p_items:
            c.setFont('Helvetica-Oblique', 9.0)
            c.drawCentredString(page_w / 2.0, cur_y - 10 * mm, 'No medical bills found for this employee.')
        else:
            for idx, r, rem_lines, rh in p_items:
                text_y = cur_y - 4.4 * mm
                c.setFillColor(colors.black)
                c.setFont('Helvetica', 8.5)
                c.drawCentredString((xs[0] + xs[1]) / 2, text_y, str(idx))
                c.drawString(xs[1] + 1 * mm, text_y, r.get('bill_date') or '')
                c.drawString(xs[2] + 1 * mm, text_y, (r.get('auto_bill_no') or '')[:28])
                c.drawString(xs[3] + 1 * mm, text_y, (r.get('manual_bill_no') or '')[:28])
                ty = text_y
                for ln in rem_lines:
                    if ln:
                        c.drawString(xs[4] + 1 * mm, ty, ln)
                        ty -= 4.0 * mm
                c.drawRightString(xs[6] - 7 * mm, text_y, f"{float(r.get('amount') or 0):.2f}")
                cur_y -= rh
                _draw_dotted_line(c, ml, cur_y, mr)

            if pno == total_pages:
                tot_y = cur_y - 4.6 * mm
                c.setFillColor(colors.black)
                c.setFont('Helvetica-Bold', 8.6)
                c.drawRightString(xs[5] - 12 * mm, tot_y, 'Total')
                c.setFont('Helvetica', 8.6)
                c.drawRightString(xs[6] - 7 * mm, tot_y, f"{grand_tot:.2f}")

        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 8.4)
        c.drawRightString(mr - 30 * mm, 8.5 * mm, f"Page {pno} of {total_pages}")
        c.showPage()

    c.save()
    buf.seek(0)
    return buf


# ==============================================================================
# 14. BILL REPORT (Acct_MasterBill_Report.aspx) PDF
# ==============================================================================
_VERDANA_REGISTERED = None


def _get_bill_report_fonts():
    """Register Windows Verdana/Verdana-Bold once for exact Crystal Report typeface; fallback to Helvetica."""
    global _VERDANA_REGISTERED
    if _VERDANA_REGISTERED is None:
        reg_path = r'C:\Windows\Fonts\verdana.ttf'
        bold_path = r'C:\Windows\Fonts\verdanab.ttf'
        if os.path.exists(reg_path) and os.path.exists(bold_path):
            try:
                pdfmetrics.registerFont(TTFont('Verdana', reg_path))
                pdfmetrics.registerFont(TTFont('Verdana-Bold', bold_path))
                _VERDANA_REGISTERED = ('Verdana', 'Verdana-Bold')
            except Exception:
                _VERDANA_REGISTERED = ('Helvetica', 'Helvetica-Bold')
        else:
            _VERDANA_REGISTERED = ('Helvetica', 'Helvetica-Bold')
    return _VERDANA_REGISTERED


def _wrap_cell_fast(text, font_name, font_size, max_w):
    """Word + character wrap matching Crystal Reports fixed-width fields with fast single-line exit."""
    s = str(text or '').strip()
    if not s:
        return []
    sw = pdfmetrics.stringWidth
    if sw(s, font_name, font_size) <= max_w:
        return [s]

    lines = []
    for para in s.splitlines():
        words = para.split(' ')
        cur = ''
        for w in words:
            if not w:
                continue
            cand = f"{cur} {w}".strip() if cur else w
            if sw(cand, font_name, font_size) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                    cur = ''
                if sw(w, font_name, font_size) <= max_w:
                    cur = w
                else:
                    # Break over-wide token (e.g. Bill No like CU/-/MED/2627-1366)
                    chunk = ''
                    for ch in w:
                        if chunk and sw(chunk + ch, font_name, font_size) > max_w:
                            lines.append(chunk)
                            chunk = ch
                        else:
                            chunk += ch
                    cur = chunk
        if cur:
            lines.append(cur)
    return lines


def _split_sql100_dt(dt_str):
    """Split SQL style-100 datetime 'Nov  2 2026 10:00AM' into ('Nov 2 2026', '10:00AM')."""
    if not dt_str:
        return None
    parts = str(dt_str).strip().split()
    if len(parts) >= 4:
        return (f"{parts[0]} {parts[1]} {parts[2]}", parts[3])
    if len(parts) == 3:
        return (f"{parts[0]} {parts[1]} {parts[2]}", '')
    return (str(dt_str).strip(), '')


def build_bill_approval_report_pdf(rows):
    """Exact live Bill Report (Acct_MasterBill_Report.aspx) PDF in US Letter Landscape (792x612pt)."""
    buf = io.BytesIO()
    page_w, page_h = landscape(letter)
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))
    font_reg, font_bold = _get_bill_report_fonts()

    ml = 18.0
    mr = 774.0
    # 16 exact columns summing to 756.0 pt (18.0 .. 774.0)
    col_w = [
        24.0,  # 0: S.No.
        58.0,  # 1: Department
        58.0,  # 2: Bill Date
        74.0,  # 3: Bill No
        50.0,  # 4: BillType
        46.0,  # 5: Party Name
        64.0,  # 6: Approval Department
        42.0,  # 7: Bill Amount
        40.0,  # 8: Gross Bill
        40.0,  # 9: DDO
        42.0,  # 10: Auditor
        42.0,  # 11: RAO
        41.0,  # 12: PayCell
        44.0,  # 13: Voucher Marking
        43.0,  # 14: Cheque Marking
        48.0,  # 15: Bill Posting
    ]
    xs = [ml]
    for w in col_w:
        xs.append(xs[-1] + w)
    cx_cols = [(xs[i] + xs[i + 1]) / 2.0 for i in range(len(col_w))]

    hdr_spec = [
        (0, 'L', ('S.No.',)),
        (1, 'L', ('Department',)),
        (2, 'C', ('Bill Date',)),
        (3, 'C', ('Bill No',)),
        (4, 'L', ('BillType',)),
        (5, 'C', ('Party', 'Name')),
        (6, 'C', ('Approval', 'Department')),
        (7, 'C', ('Bill', 'Amount')),
        (8, 'C', ('Gross', 'Bill')),
        (9, 'C', ('DDO',)),
        (10, 'C', ('Auditor',)),
        (11, 'C', ('RAO',)),
        (12, 'C', ('PayCell',)),
        (13, 'C', ('Voucher', 'Marking')),
        (14, 'C', ('Cheque', 'Marking')),
        (15, 'C', ('Bill', 'Posting')),
    ]

    def _draw_page_header(is_first):
        c.setFillColor(colors.black)
        if is_first:
            lp = _logo_path()
            if os.path.exists(lp):
                c.drawImage(lp, 24.0, page_h - 76.5, width=64.0, height=58.5, preserveAspectRatio=True, mask='auto')
            c.setFont(font_bold, 12.6)
            c.drawCentredString(422.0, page_h - 33.0, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')
            c.setFont(font_bold, 11.4)
            c.drawCentredString(420.0, page_h - 67.0, 'Bill Report')
            hdr_line1_y = page_h - 95.5
        else:
            hdr_line1_y = page_h - 28.0

        hdr_line2_y = hdr_line1_y - 11.5
        c.setFont(font_bold, 7.9)
        for ci, align, lines in hdr_spec:
            if align == 'L':
                c.drawString(xs[ci] + (0.0 if ci <= 1 else 2.0), hdr_line1_y, lines[0])
                if len(lines) > 1:
                    c.drawString(xs[ci] + 2.0, hdr_line2_y, lines[1])
            else:
                c.drawCentredString(cx_cols[ci], hdr_line1_y, lines[0])
                if len(lines) > 1:
                    c.drawCentredString(cx_cols[ci], hdr_line2_y, lines[1])

        rule_y = hdr_line2_y - 4.0
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.95)
        c.line(ml, rule_y, mr, rule_y)
        return rule_y

    bot_lim = 26.0
    cur_y = _draw_page_header(is_first=True)

    if not rows:
        c.setFont(font_reg, 8.5)
        c.drawCentredString(page_w / 2.0, cur_y - 18.0, 'Record Not Found!')
        c.showPage()
        c.save()
        buf.seek(0)
        return buf

    status_cols = [
        (9, 'ddo_st', 'ddo_dt'),
        (10, 'auditor_st', 'auditor_dt'),
        (11, 'rao_st', 'rao_dt'),
        (12, 'paycell_st', 'paycell_dt'),
        (13, 'voucher_marking', 'voucher_dt'),
        (14, 'cheque_marking', 'cheque_dt'),
        (15, 'bill_posting', 'posting_dt'),
    ]

    body_sz = 7.7
    body_lh = 10.6
    dt_sz = 4.9

    for idx, r in enumerate(rows, 1):
        dept_lines = _wrap_cell_fast(r.get('budget_dept'), font_reg, body_sz, col_w[1] - 3.0)
        bno_lines = _wrap_cell_fast(r.get('bill_no'), font_reg, body_sz, col_w[3] - 4.0)
        bt_lines = _wrap_cell_fast(r.get('bill_type'), font_reg, body_sz, col_w[4] - 3.5)
        pty_lines = _wrap_cell_fast(r.get('party_name'), font_reg, body_sz, col_w[5] - 3.5)
        adept_lines = _wrap_cell_fast(r.get('bill_dept'), font_reg, body_sz, col_w[6] - 3.5)

        st_items = []
        has_dt = False
        for ci, st_k, dt_k in status_cols:
            st_val = str(r.get(st_k) or 'P').strip()
            dt_pair = None
            if st_val not in ('P', 'N/A', ''):
                dt_pair = _split_sql100_dt(r.get(dt_k))
                if dt_pair:
                    has_dt = True
            st_items.append((ci, st_val, dt_pair))

        max_lines = max(1, len(dept_lines), len(bno_lines), len(bt_lines), len(pty_lines), len(adept_lines))
        text_h = max_lines * body_lh + 6.5
        status_h = 31.0 if has_dt else 18.5
        rh = max(text_h, status_h)

        if cur_y - rh < bot_lim:
            c.showPage()
            cur_y = _draw_page_header(is_first=False)

        top_text_y = cur_y - 12.0
        c.setFillColor(colors.black)
        c.setFont(font_reg, body_sz)

        # 0: S.No.
        c.drawString(xs[0] + 1.5, top_text_y, f"{idx:,}")
        # 1: Department
        ty = top_text_y
        for ln in dept_lines:
            c.drawString(xs[1] + 1.0, ty, ln)
            ty -= body_lh
        # 2: Bill Date
        c.drawCentredString(cx_cols[2], top_text_y, str(r.get('bill_date') or ''))
        # 3: Bill No
        ty = top_text_y
        for ln in bno_lines:
            c.drawString(xs[3] + 2.0, ty, ln)
            ty -= body_lh
        # 4: BillType
        ty = top_text_y
        for ln in bt_lines:
            c.drawString(xs[4] + 2.0, ty, ln)
            ty -= body_lh
        # 5: Party Name
        ty = top_text_y
        for ln in pty_lines:
            c.drawString(xs[5] + 2.0, ty, ln)
            ty -= body_lh
        # 6: Approval Department
        ty = top_text_y
        for ln in adept_lines:
            c.drawString(xs[6] + 2.0, ty, ln)
            ty -= body_lh
        # 7 & 8: Bill Amount & Gross Bill (integer rounded matching live)
        c.drawCentredString(cx_cols[7], top_text_y, str(int(round(float(r.get('net_amt') or 0)))))
        c.drawCentredString(cx_cols[8], top_text_y, str(int(round(float(r.get('gross_amt') or 0)))))

        # 9..15: Status + 2-line timestamp
        for ci, st_val, dt_pair in st_items:
            c.setFont(font_reg, body_sz)
            c.drawCentredString(cx_cols[ci], top_text_y, st_val)
            if dt_pair:
                c.setFont(font_reg, dt_sz)
                c.drawCentredString(cx_cols[ci], top_text_y - 9.0, dt_pair[0])
                if dt_pair[1]:
                    c.drawCentredString(cx_cols[ci], top_text_y - 15.8, dt_pair[1])

        cur_y -= rh
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.85)
        c.line(ml, cur_y, mr, cur_y)

    c.showPage()
    c.save()
    buf.seek(0)
    return buf
