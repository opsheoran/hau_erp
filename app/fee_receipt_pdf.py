"""
Official CCS HAU Fee Receipt PDF Generator.
Matches live https://hauiums.in/FMS/FORMS/Recept.aspx bit-by-bit:
  - Top maroon centered university header: CCS HARYANA AGRICULTURAL UNIVERSITY
  - Two identical crisp bordered boxes stacked vertically on A4 Portrait:
      1) ORIGINAL RECEIPT (Collection / Refund)
      2) DUPLICATE RECEIPT (Collection / Refund)
  - University emblem (app/static/images/logo.png) top-left of each box
  - Exact live fields: Payment Date, Receipt No., Received with thanks from Shri/M/s,
    a Sum of Rs., By Cash/Draft/Online/POS, URN / Draft No., Rupees (in Words),
    Only on account of ... as details given below, bordered S.No. / Fee Head Name / Amount table,
    Total row, and CASHIER signature line.
"""
import io
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


_ONES = [
    '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
    'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
    'Seventeen', 'Eighteen', 'Nineteen',
]
_TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def amount_to_indian_words(amount):
    """Convert numeric amount into exact live phrasing e.g. 'Eight Thousand Sixty only'."""
    try:
        val = int(round(abs(float(amount or 0))))
    except (TypeError, ValueError):
        val = 0
    if val == 0:
        return 'Zero only'

    def _two(n):
        if n < 20:
            return _ONES[n]
        return (_TENS[n // 10] + (' ' + _ONES[n % 10] if n % 10 else '')).strip()

    def _three(n):
        if n < 100:
            return _two(n)
        rem = n % 100
        return (_ONES[n // 100] + ' Hundred' + (' ' + _two(rem) if rem else '')).strip()

    parts = []
    crore = val // 10000000
    val %= 10000000
    lakh = val // 100000
    val %= 100000
    thousand = val // 1000
    val %= 1000

    if crore:
        parts.append(f'{_three(crore)} Crore')
    if lakh:
        parts.append(f'{_two(lakh)} Lakh')
    if thousand:
        parts.append(f'{_two(thousand)} Thousand')
    if val:
        parts.append(_three(val))
    return ' '.join(parts) + ' only'


def _fmt_amt_plain(val):
    try:
        f = float(val or 0)
        return str(int(round(f))) if abs(f - round(f)) < 1e-6 else f'{f:.2f}'
    except (TypeError, ValueError):
        return '0'


def _fmt_amt_total(val):
    try:
        return f'Rs. {float(val or 0):,.2f}'
    except (TypeError, ValueError):
        return 'Rs. 0.00'


def _draw_receipt_box(c, x, top_y, width, box_h, receipt, copy_label, logo_reader):
    """Draw one complete receipt box (ORIGINAL or DUPLICATE) inside [x, top_y - box_h, x + width, top_y]."""
    bottom_y = top_y - box_h
    pad = 4 * mm

    # Outer border
    c.setStrokeColor(colors.HexColor('#333333'))
    c.setLineWidth(0.7)
    c.rect(x, bottom_y, width, box_h, stroke=1, fill=0)

    # Cancelled watermark if cancelled
    if receipt.get('is_cancel'):
        c.saveState()
        c.setFont('Helvetica-Bold', 30)
        c.setFillColor(colors.Color(0.85, 0.1, 0.1, alpha=0.18))
        c.translate(x + width / 2.0, bottom_y + box_h / 2.0)
        c.rotate(25)
        c.drawCentredString(0, 0, 'CANCELLED')
        c.restoreState()

    # Logo top-left
    logo_size = 11.5 * mm
    if logo_reader:
        try:
            c.drawImage(logo_reader, x + pad, top_y - 2.2 * mm - logo_size,
                        width=logo_size, height=logo_size, mask='auto', preserveAspectRatio=True)
        except Exception:
            pass

    # College Name + Copy Title centered
    c.setFillColor(colors.black)
    cx = x + width / 2.0
    y = top_y - 5.5 * mm
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(cx, y, str(receipt.get('collegename') or 'CCS HAU, Hisar'))
    y -= 4.5 * mm
    txn_kind = 'Refund' if receipt.get('coll_or_refund') == 'R' else 'Collection'
    c.setFont('Helvetica-Bold', 9.2)
    c.drawCentredString(cx, y, f'{copy_label} ({txn_kind})')

    # Meta lines
    lx = x + pad
    rx = x + width - pad
    y -= 7.8 * mm

    def _kv(y_pos, k, v):
        c.setFont('Helvetica-Bold', 8.0)
        c.drawString(lx, y_pos, k)
        kw = c.stringWidth(k, 'Helvetica-Bold', 8.0)
        c.setFont('Helvetica', 8.0)
        c.drawString(lx + kw + 1.5, y_pos, str(v or ''))

    def _kv_right(y_pos, k, v):
        val_s = str(v or '')
        vw = c.stringWidth(val_s, 'Helvetica', 8.0)
        kw = c.stringWidth(k, 'Helvetica-Bold', 8.0)
        c.setFont('Helvetica-Bold', 8.0)
        c.drawString(rx - vw - kw - 1.5, y_pos, k)
        c.setFont('Helvetica', 8.0)
        c.drawString(rx - vw, y_pos, val_s)

    # Row 1: Payment Date | Receipt No.
    _kv(y, 'Payment Date : ', receipt.get('pay_date_long') or receipt.get('pay_date') or '')
    _kv_right(y, 'Receipt No. : ', receipt.get('receipt_no') or '')
    y -= 4.3 * mm

    # Row 2: Received with thanks from Shri/M/s
    stu_line = f"{receipt.get('student_name') or ''} // {receipt.get('enrollment_no') or ''}".strip(' /')
    _kv(y, 'Received with thanks from Shri/M/s : ', stu_line)
    y -= 4.3 * mm

    # Row 3: a Sum of Rs.
    pay_amt = float(receipt.get('pay_amt') or 0)
    _kv(y, 'a Sum of Rs. : ', _fmt_amt_plain(pay_amt))
    y -= 4.3 * mm

    # Row 4: By Cash/Draft/Online/POS | URN / Draft No.
    _kv(y, 'By Cash/Draft/Online/POS : ', receipt.get('pay_mode_label') or '')
    if receipt.get('urn'):
        _kv_right(y, 'URN : ', receipt.get('urn'))
    elif receipt.get('draft_no'):
        _kv_right(y, 'Draft No. : ', receipt.get('draft_no'))
    y -= 4.3 * mm

    # Row 5: Rupees (in Words)
    _kv(y, 'Rupees (in Words): ', receipt.get('amount_words') or amount_to_indian_words(pay_amt))
    y -= 4.3 * mm

    # Row 6: Only on account of | as details given below
    acct = f"{receipt.get('year_label') or ''} {receipt.get('degreename') or ''}".strip()
    _kv(y, 'Only on account of : ', acct)
    c.setFont('Helvetica-Bold', 8.0)
    c.drawRightString(rx, y, 'as details given below')
    y -= 3.0 * mm

    # Fee Heads Table
    items = receipt.get('items') or []
    avail_h = (y - bottom_y) - 11 * mm
    n_rows = len(items) + 2  # header + items + total
    row_h = min(4.6 * mm, max(3.3 * mm, avail_h / max(n_rows, 1)))
    font_sz = 7.8 if row_h >= 4.0 * mm else 7.0

    tbl_w = width - 2 * pad
    col_sno = 12 * mm
    col_amt = 34 * mm
    col_head = tbl_w - col_sno - col_amt

    c1 = lx
    c2 = c1 + col_sno
    c3 = c2 + col_head
    c4 = lx + tbl_w

    # Draw outer double/crisp header + rows
    c.setStrokeColor(colors.HexColor('#444444'))
    c.setLineWidth(0.5)

    # Header row
    hdr_top = y
    hdr_bot = hdr_top - row_h
    c.rect(c1, hdr_bot, tbl_w, row_h, stroke=1, fill=0)
    c.line(c2, hdr_bot, c2, hdr_top)
    c.line(c3, hdr_bot, c3, hdr_top)
    c.setFont('Helvetica-Bold', font_sz)
    ty = hdr_bot + (row_h - font_sz * 0.72) / 2.0
    c.drawCentredString(c1 + col_sno / 2.0, ty, 'S.No.')
    c.drawCentredString(c2 + col_head / 2.0, ty, 'Fee Head Name')
    c.drawCentredString(c3 + col_amt / 2.0, ty, 'Amount')

    cur_top = hdr_bot
    total_sum = 0.0
    for idx, it in enumerate(items, 1):
        cur_bot = cur_top - row_h
        c.rect(c1, cur_bot, tbl_w, row_h, stroke=1, fill=0)
        c.line(c2, cur_bot, c2, cur_top)
        c.line(c3, cur_bot, c3, cur_top)
        amt = float(it.get('amount') or 0)
        total_sum += amt
        c.setFont('Helvetica', font_sz)
        ty = cur_bot + (row_h - font_sz * 0.72) / 2.0
        c.drawCentredString(c1 + col_sno / 2.0, ty, str(idx))
        head_txt = str(it.get('head_name') or '')[:72]
        c.drawString(c2 + 1.8 * mm, ty, head_txt)
        c.drawRightString(c4 - 1.8 * mm, ty, _fmt_amt_plain(amt))
        cur_top = cur_bot

    # Total row
    tot_bot = cur_top - row_h
    c.rect(c1, tot_bot, tbl_w, row_h, stroke=1, fill=0)
    c.line(c2, tot_bot, c2, cur_top)
    c.line(c3, tot_bot, c3, cur_top)
    c.setFont('Helvetica-Bold', font_sz)
    ty = tot_bot + (row_h - font_sz * 0.72) / 2.0
    c.drawRightString(c3 - 2.0 * mm, ty, 'Total')
    grand_tot = pay_amt if pay_amt else total_sum
    c.drawRightString(c4 - 1.8 * mm, ty, _fmt_amt_total(grand_tot))

    # Cashier signature at bottom-left
    c.setFont('Helvetica-Bold', 8.2)
    c.drawString(lx + 8 * mm, bottom_y + 2.5 * mm, 'CASHIER')


def generate_fee_receipt_pdf(receipts):
    """
    Generate Official CCS HAU Fee Receipt PDF (Original + Duplicate per page).
    Accepts a single receipt dict or a list of receipt dicts.
    Returns BytesIO buffer.
    """
    if isinstance(receipts, dict):
        receipts = [receipts]

    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle('CCS HAU - Official Fee Receipt')

    logo_path = os.path.join(os.path.dirname(__file__), 'static', 'images', 'logo.png')
    logo_reader = ImageReader(logo_path) if os.path.exists(logo_path) else None

    margin_x = 12 * mm
    box_w = page_w - 2 * margin_x
    gap = 6 * mm
    header_h = 10 * mm
    avail_vertical = page_h - 14 * mm - header_h - gap
    box_h = avail_vertical / 2.0

    for idx, rec in enumerate(receipts):
        if idx > 0:
            c.showPage()
        # Top maroon university title matching live Recept.aspx
        c.setFont('Helvetica-Bold', 12)
        c.setFillColor(colors.HexColor('#8B1A1A'))
        c.drawCentredString(page_w / 2.0, page_h - 11 * mm, 'CCS HARYANA AGRICULTURAL UNIVERSITY')

        # Box 1: ORIGINAL RECEIPT
        top1 = page_h - 15 * mm
        _draw_receipt_box(c, margin_x, top1, box_w, box_h, rec, 'ORIGINAL RECEIPT', logo_reader)

        # Dashed tear line between Original and Duplicate
        tear_y = top1 - box_h - (gap / 2.0)
        c.saveState()
        c.setStrokeColor(colors.HexColor('#aaaaaa'))
        c.setDash(3, 3)
        c.setLineWidth(0.5)
        c.line(margin_x, tear_y, page_w - margin_x, tear_y)
        c.restoreState()

        # Box 2: DUPLICATE RECEIPT
        top2 = top1 - box_h - gap
        _draw_receipt_box(c, margin_x, top2, box_w, box_h, rec, 'DUPLICATE RECEIPT', logo_reader)

    c.save()
    buf.seek(0)
    return buf
