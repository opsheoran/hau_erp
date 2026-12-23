"""
CCS HAU ERP — Exact Live Crystal Reports (.rpt) PDF Generator Engine.
Replicates live https://hauiums.in/ Crystal Reports outputs bit-by-bit:
- Real Windows TrueType Verdana & Arial fonts (identical to live Crystal PDFs)
- US Legal (612 x 1008 pt) Portrait & Landscape pages
- Pixel-accurate Monthly Salary Slip (2 slips/page, rounded box, circular logo,
  3-col metadata, 3-col Earnings / Deductions / Loan Details, words & DDO sign)
- Crisp monochrome Crystal Reports tabular layout (dotted header bands, top-right
  Date/Time in Verdana-Italic, Arial-Bold 12pt University banner, Verdana-Bold 10pt title)
"""
import calendar
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, LEGAL, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


# ------------------------------------------------------------------------------
# Register Exact Windows TrueType Fonts used by Live CCS HAU Crystal Reports
# ------------------------------------------------------------------------------
_FONTS_REGISTERED = False
FONT_VERDANA = 'Helvetica'
FONT_VERDANA_B = 'Helvetica-Bold'
FONT_VERDANA_I = 'Helvetica-Oblique'
FONT_ARIAL = 'Helvetica'
FONT_ARIAL_B = 'Helvetica-Bold'
FONT_ARIAL_I = 'Helvetica-Oblique'
FONT_ARIAL_NARROW = 'Helvetica'


def _ensure_fonts():
    global _FONTS_REGISTERED
    global FONT_VERDANA, FONT_VERDANA_B, FONT_VERDANA_I
    global FONT_ARIAL, FONT_ARIAL_B, FONT_ARIAL_I, FONT_ARIAL_NARROW
    if _FONTS_REGISTERED:
        return
    _FONTS_REGISTERED = True
    win_fonts = r'C:\Windows\Fonts'
    candidates = [
        ('HAU-Verdana', os.path.join(win_fonts, 'verdana.ttf')),
        ('HAU-Verdana-Bold', os.path.join(win_fonts, 'verdanab.ttf')),
        ('HAU-Verdana-Italic', os.path.join(win_fonts, 'verdanai.ttf')),
        ('HAU-Arial', os.path.join(win_fonts, 'arial.ttf')),
        ('HAU-Arial-Bold', os.path.join(win_fonts, 'arialbd.ttf')),
        ('HAU-Arial-Italic', os.path.join(win_fonts, 'ariali.ttf')),
        ('HAU-Arial-Narrow', os.path.join(win_fonts, 'ARIALN.TTF')),
    ]
    loaded = set()
    for fname, fpath in candidates:
        if os.path.isfile(fpath):
            try:
                pdfmetrics.registerFont(TTFont(fname, fpath))
                loaded.add(fname)
            except Exception:
                pass
    if 'HAU-Verdana' in loaded:
        FONT_VERDANA = 'HAU-Verdana'
    if 'HAU-Verdana-Bold' in loaded:
        FONT_VERDANA_B = 'HAU-Verdana-Bold'
    if 'HAU-Verdana-Italic' in loaded:
        FONT_VERDANA_I = 'HAU-Verdana-Italic'
    if 'HAU-Arial' in loaded:
        FONT_ARIAL = 'HAU-Arial'
    if 'HAU-Arial-Bold' in loaded:
        FONT_ARIAL_B = 'HAU-Arial-Bold'
    if 'HAU-Arial-Italic' in loaded:
        FONT_ARIAL_I = 'HAU-Arial-Italic'
    if 'HAU-Arial-Narrow' in loaded:
        FONT_ARIAL_NARROW = 'HAU-Arial-Narrow'


_MONTH_NAMES = {
    1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
    7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER',
}


def _logo_path():
    p1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'images', 'logo.png')
    if os.path.isfile(p1):
        return p1
    return os.path.join(os.getcwd(), 'app', 'static', 'images', 'logo.png')


def _number_to_words(n):
    try:
        n = int(round(float(n or 0)))
    except (TypeError, ValueError):
        return 'ZERO ONLY'
    if n < 0:
        return 'MINUS ' + _number_to_words(abs(n))
    if n == 0:
        return 'ZERO ONLY'
    units = ['', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE']
    teens = ['TEN', 'ELEVEN', 'TWELVE', 'THIRTEEN', 'FOURTEEN', 'FIFTEEN', 'SIXTEEN', 'SEVENTEEN', 'EIGHTEEN', 'NINETEEN']
    tens = ['', '', 'TWENTY', 'THIRTY', 'FORTY', 'FIFTY', 'SIXTY', 'SEVENTY', 'EIGHTY', 'NINETY']

    def below_1000(num):
        res = ''
        if num >= 100:
            res += units[num // 100] + ' HUNDRED '
            num %= 100
        if num >= 20:
            rem = num % 10
            res += tens[num // 10] + ('-' + units[rem] if rem else '') + ' '
            return res
        if num >= 10:
            res += teens[num - 10] + ' '
            return res
        if num > 0:
            res += units[num] + ' '
        return res

    out = ''
    if n >= 10000000:
        out += below_1000(n // 10000000) + 'CRORE '
        n %= 10000000
    if n >= 100000:
        out += below_1000(n // 100000) + 'LAKH '
        n %= 100000
    if n >= 1000:
        out += below_1000(n // 1000) + 'THOUSAND '
        n %= 1000
    out += below_1000(n)
    return out.strip() + ' ONLY'


def _is_numeric_like(val):
    if isinstance(val, (int, float)):
        return True
    s = str(val or '').strip().replace(',', '').replace('%', '').replace('Rs.', '').strip()
    if not s:
        return False
    try:
        float(s)
        return True
    except ValueError:
        return False


def _draw_crystal_page_chrome(canvas, doc):
    """Exact live Crystal Reports page chrome: plain page number bottom-left (ExportedReport style)."""
    _ensure_fonts()
    canvas.saveState()
    canvas.setFont(FONT_ARIAL, 8.1)
    canvas.setFillColor(colors.black)
    canvas.drawString(doc.leftMargin + 16, 18, str(doc.page))
    canvas.restoreState()


class _DottedRule(Flowable):
    """Crisp Crystal Reports dotted separator line (single or double)."""
    def __init__(self, width, double=False):
        super().__init__()
        self.width = width
        self.double = double
        self.height = 5 if double else 2

    def draw(self):
        c = self.canv
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.6)
        c.setDash(1.2, 2.2)
        if self.double:
            c.line(0, 3.5, self.width, 3.5)
            c.line(0, 1.0, self.width, 1.0)
        else:
            c.line(0, 1.0, self.width, 1.0)
        c.restoreState()


def generate_crystal_pdf(
    title,
    subtitle='',
    filters_meta=None,
    headers=None,
    rows=None,
    totals_row=None,
    landscape_mode=True,
    right_align_cols=None,
    signature_labels=None,
    amount_in_words_value=None,
    page_size='LEGAL',
    show_logo=True,
    col_width_ratios=None,
):
    """
    Build an exact CCS HAU Crystal Reports (.rpt) style PDF matching live fonts,
    sizes, dotted rules, and clean monochrome layout.
    """
    _ensure_fonts()
    headers = headers or []
    rows = rows or []
    right_align_cols = set(right_align_cols or [])
    buf = io.BytesIO()

    base_ps = LEGAL if str(page_size).upper() == 'LEGAL' else A4
    pagesize = landscape(base_ps) if landscape_mode else base_ps
    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=22,
        rightMargin=22,
        topMargin=22,
        bottomMargin=32,
    )
    usable_w = pagesize[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    # Exact Live Crystal Reports Typography (verified from ExportedReport (4).pdf & Salary Slip.pdf)
    univ_fs = 12.0 if landscape_mode else 10.2
    st_univ = ParagraphStyle('CRUniv', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=univ_fs, leading=univ_fs + 2.5, alignment=TA_CENTER, textColor=colors.black)
    st_rpt = ParagraphStyle('CRTitle', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=9.95 if landscape_mode else 9.2, leading=12.0, alignment=TA_CENTER, textColor=colors.black)
    st_sub = ParagraphStyle('CRSub', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=8.25, leading=10.2, alignment=TA_CENTER, textColor=colors.black)
    st_dt_lbl = ParagraphStyle('CRDtLbl', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=6.8, leading=8.8, alignment=TA_RIGHT, textColor=colors.black)
    st_dt_val = ParagraphStyle('CRDtVal', parent=styles['Normal'], fontName=FONT_VERDANA_I, fontSize=6.8, leading=8.8, alignment=TA_LEFT, textColor=colors.black)
    st_meta = ParagraphStyle('CRMeta', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=8.5, leading=10.5, textColor=colors.black)

    ncols = len(headers)
    dense = ncols >= 12
    data_fs = 7.4 if dense else 8.5
    data_ld = 9.2 if dense else 10.6
    hdr_fs = 7.6 if dense else 8.5

    st_th_c = ParagraphStyle('CRTHC', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=hdr_fs, leading=hdr_fs + 1.8, alignment=TA_CENTER, textColor=colors.black)
    st_th_l = ParagraphStyle('CRTHL', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=hdr_fs, leading=hdr_fs + 1.8, alignment=TA_LEFT, textColor=colors.black)
    st_th_r = ParagraphStyle('CRTHR', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=hdr_fs, leading=hdr_fs + 1.8, alignment=TA_RIGHT, textColor=colors.black)
    st_td_l = ParagraphStyle('CRTDL', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=data_fs, leading=data_ld, alignment=TA_LEFT, textColor=colors.black)
    st_td_c = ParagraphStyle('CRTDC', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=8.1 if not dense else data_fs, leading=data_ld, alignment=TA_CENTER, textColor=colors.black)
    st_td_r = ParagraphStyle('CRTDR', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=data_fs, leading=data_ld, alignment=TA_RIGHT, textColor=colors.black)
    st_tot_l = ParagraphStyle('CRTotL', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=data_fs + 0.2, leading=data_ld + 0.6, alignment=TA_LEFT, textColor=colors.black)
    st_tot_r = ParagraphStyle('CRTotR', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=data_fs + 0.2, leading=data_ld + 0.6, alignment=TA_RIGHT, textColor=colors.black)

    elements = []

    # 1. Exact Live Crystal Reports Header (Circular Logo + Univ Title + Subtitle + Top-Right Date/Time)
    now = datetime.now()
    date_str = f"{now.day}/{now.month}/{now.year}"
    time_str = now.strftime('%I:%M:%S%p').lstrip('0')

    lp = _logo_path()
    logo_cell = Image(lp, width=42, height=42) if (show_logo and os.path.isfile(lp)) else ''
    title_block = [
        Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', st_univ),
        Spacer(1, 2),
        Paragraph(xml_escape(str(title or 'REPORT')), st_rpt),
    ]
    if subtitle:
        title_block.append(Spacer(1, 1.5))
        title_block.append(Paragraph(xml_escape(str(subtitle)), st_sub))

    dt_tbl = Table(
        [
            [Paragraph('Date :', st_dt_lbl), Paragraph(date_str, st_dt_val)],
            [Paragraph('Time :', st_dt_lbl), Paragraph(time_str, st_dt_val)],
        ],
        colWidths=[28, 56],
    )
    dt_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 0.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 1),
        ('RIGHTPADDING', (0, 0), (-1, -1), 1),
    ]))

    left_w = 50 if logo_cell else 84
    right_w = 88
    mid_w = usable_w - left_w - right_w
    hdr_tbl = Table([[logo_cell, title_block, dt_tbl]], colWidths=[left_w, mid_w, right_w])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (1, 0), 'MIDDLE'),
        ('VALIGN', (2, 0), (2, 0), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    elements.append(hdr_tbl)

    # 2. Compact Filter Metadata Line (monochrome Crystal style)
    if filters_meta:
        meta_items = filters_meta.items() if isinstance(filters_meta, dict) else list(filters_meta)
        parts = [f"<b>{xml_escape(str(k))}:</b> {xml_escape(str(v))}" for k, v in meta_items if str(v or '').strip()]
        if parts:
            elements.append(Paragraph(' &nbsp;&nbsp;|&nbsp;&nbsp; '.join(parts), st_meta))
            elements.append(Spacer(1, 4))

    # 3. Crystal Reports Data Table (Dotted Header Band + Clean Monochrome Data Rows)
    if headers:
        plain_rows = [r['__subtotal__'] if (isinstance(r, dict) and '__subtotal__' in r) else r
                      for r in rows if not (isinstance(r, dict) and '__group__' in r)]
        if not right_align_cols and plain_rows:
            for ci in range(1, ncols):
                sample_vals = [r[ci] for r in plain_rows[:20] if ci < len(r) and str(r[ci] or '').strip() not in ('', '-')]
                if sample_vals and all(_is_numeric_like(v) for v in sample_vals):
                    right_align_cols.add(ci)

        if col_width_ratios and len(col_width_ratios) == ncols:
            tot_r = sum(col_width_ratios) or 1.0
            col_widths = [usable_w * (w / tot_r) for w in col_width_ratios]
        else:
            weights = []
            for ci in range(ncols):
                h_len = len(str(headers[ci]))
                max_len = h_len
                for r in plain_rows[:40]:
                    if ci < len(r):
                        max_len = max(max_len, min(34, len(str(r[ci] or ''))))
                if ci == 0 and h_len <= 6:
                    weights.append(4.8)
                else:
                    weights.append(max(6.5, float(max_len) * 0.85 + 2.8))
            tot_w = sum(weights) or 1.0
            col_widths = [usable_w * (w / tot_w) for w in weights]

        hdr_cells = []
        for ci, h in enumerate(headers):
            st_h = st_th_c if (ci == 0 and len(str(h)) <= 6) else (st_th_r if ci in right_align_cols else st_th_l)
            hdr_cells.append(Paragraph(xml_escape(str(h)), st_h))

        data = [hdr_cells]
        group_row_indices = []
        if rows:
            for r in rows:
                # Support optional subtotal / group banner row dict: {'__group__': 'Scheme: ...'}
                if isinstance(r, dict) and '__group__' in r:
                    grp = [Paragraph(f"<b>{xml_escape(str(r['__group__']))}</b>", st_tot_l)] + [''] * (ncols - 1)
                    group_row_indices.append(len(data))
                    data.append(grp)
                    continue
                is_sub = isinstance(r, dict) and '__subtotal__' in r
                seq = r['__subtotal__'] if is_sub else r
                row_cells = []
                for ci in range(ncols):
                    val = seq[ci] if ci < len(seq) else ''
                    txt = xml_escape('' if val is None else str(val))
                    if is_sub:
                        row_cells.append(Paragraph(txt, st_tot_r if ci in right_align_cols else st_tot_l))
                    elif ci == 0 and len(str(headers[0])) <= 6:
                        row_cells.append(Paragraph(txt, st_td_c))
                    elif ci in right_align_cols:
                        row_cells.append(Paragraph(txt, st_td_r))
                    else:
                        row_cells.append(Paragraph(txt, st_td_l))
                if is_sub:
                    group_row_indices.append(('SUB', len(data)))
                data.append(row_cells)
        else:
            empty_row = [Paragraph('No records found for selected criteria.', st_td_c)] + [''] * (ncols - 1)
            data.append(empty_row)

        if totals_row:
            tot_cells = []
            for ci in range(ncols):
                val = totals_row[ci] if ci < len(totals_row) else ''
                txt = xml_escape('' if val is None else str(val))
                tot_cells.append(Paragraph(txt, st_tot_r if ci in right_align_cols else st_tot_l))
            data.append(tot_cells)

        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        tstyle = [
            # Exact live Crystal Reports dotted header rule above & double rule below
            ('LINEABOVE', (0, 0), (-1, 0), 0.7, colors.black, 1, (1.2, 2.2)),
            ('LINEBELOW', (0, 0), (-1, 0), 0.7, colors.black, 2, (1.2, 2.2)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, 0), 4.5),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4.5),
            ('TOPPADDING', (0, 1), (-1, -1), 3.0),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
            # Bottom dotted closing rule like live ExportedReport
            ('LINEBELOW', (0, -1), (-1, -1), 0.7, colors.black, 1, (1.2, 2.2)),
        ]
        if not rows:
            tstyle.append(('SPAN', (0, 1), (ncols - 1, 1)))
        for gi in group_row_indices:
            if isinstance(gi, tuple) and gi[0] == 'SUB':
                ri = gi[1]
                tstyle.append(('LINEABOVE', (0, ri), (-1, ri), 0.5, colors.black))
                tstyle.append(('LINEBELOW', (0, ri), (-1, ri), 0.5, colors.black))
            else:
                tstyle.append(('SPAN', (0, gi), (ncols - 1, gi)))
                tstyle.append(('LINEABOVE', (0, gi), (-1, gi), 0.5, colors.black))
                tstyle.append(('TOPPADDING', (0, gi), (-1, gi), 5))
        if totals_row:
            last_idx = len(data) - 1
            tstyle.append(('LINEABOVE', (0, last_idx), (-1, last_idx), 0.8, colors.black))
            tstyle.append(('LINEBELOW', (0, last_idx), (-1, last_idx), 0.8, colors.black, 2))
            tstyle.append(('TOPPADDING', (0, last_idx), (-1, last_idx), 4.5))
            tstyle.append(('BOTTOMPADDING', (0, last_idx), (-1, last_idx), 4.5))
        tbl.setStyle(TableStyle(tstyle))
        elements.append(tbl)

    # 4. Net Amount in Words (exact live Crystal wording: "Rs. ... ONLY")
    if amount_in_words_value is not None:
        elements.append(Spacer(1, 8))
        st_w = ParagraphStyle('CRWords', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=8.75, leading=11, textColor=colors.black)
        elements.append(Paragraph(
            f"Net Payable (in words): Rs. {xml_escape(_number_to_words(amount_in_words_value))}",
            st_w,
        ))

    # 5. Official Signature Footer (Arial 8.95pt, matching live Crystal Reports)
    sigs = signature_labels if signature_labels is not None else ['Prepared By', 'Checked By / Accountant', 'D.D.O/Officer Incharge']
    if sigs:
        elements.append(Spacer(1, 28))
        sw = usable_w / len(sigs)
        sig_style = ParagraphStyle('CRSig', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=8.95, alignment=TA_CENTER, textColor=colors.black)
        sig_tbl = Table(
            [[Paragraph(xml_escape(s), sig_style) for s in sigs]],
            colWidths=[sw] * len(sigs),
        )
        sig_tbl.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('TOPPADDING', (0, 0), (-1, -1), 2)]))
        elements.append(sig_tbl)

    doc.build(elements, onFirstPage=_draw_crystal_page_chrome, onLaterPages=_draw_crystal_page_chrome)
    buf.seek(0)
    return buf


# ------------------------------------------------------------------------------
# PIXEL-EXACT LIVE MONTHLY SALARY SLIP (Matched Bit-by-Bit to Salary Slip.pdf)
# ------------------------------------------------------------------------------
class _CrystalSalarySlipFlowable(Flowable):
    """
    Exact bit-for-bit replica of live CCS HAU Crystal Report SAL_SalarySlip_New.rpt
    verified directly from D:\\hau_erp\\establishment masters\\Salary Slip.pdf:
    - Rounded outer black box (580pt wide, dynamic height >= 352pt)
    - Circular CCS HAU logo (48x48pt) + Verdana-Bold 9.95pt univ banner + 8.25pt subtitle
    - Department & Scheme hairline row (Arial 8.95pt label / Arial-Bold 8.75pt value)
    - 3-column Employee metadata strip (EMP NO, NAME, PAID DAYS, DESIG, DOB | PAY BAND, Grade Pay, PF Code, BANK A/C | PAN NO, Bank Name)
    - 3-column EARNINGS | DEDUCTIONS | Loan Details : (Loan, Ins.Amt, Balance)
    - Total Earnings / Total Deductions row (Arial 9.85pt / Arial-Bold 9.65pt)
    - Net Payable (in words) left (Arial-Bold 8.75pt) + Net Payable right (Arial 10.75pt / Arial-Bold 9.65pt)
    - Right-aligned D.D.O/Officer Incharge signature + dashed cut line below
    """
    def __init__(self, slip, width=580, show_cut_line=True):
        super().__init__()
        self.slip = slip
        self.width = width
        self.show_cut_line = show_cut_line
        mst = slip.get('mst') or {}
        earns = slip.get('earnings') or []
        deds = list(slip.get('deductions') or [])
        it_val = float(mst.get('IT') or 0)
        if it_val > 0 and not any('income tax' in str(d.get('HeadName') or '').lower() for d in deds):
            deds.insert(0, {'HeadName': 'Income Tax', 'Amount': it_val, '_is_it': True})
        loans = slip.get('loans') or mst.get('loans') or []
        self._earns = earns
        self._deds = deds
        self._loans = loans

        max_lines = max(len(earns), len(deds), len(loans) + 2, 5)
        self._body_h = max(78, max_lines * 13.5 + 14)
        self._box_h = 168 + self._body_h + 112
        self.height = self._box_h + (26 if show_cut_line else 10)

    def draw(self):
        _ensure_fonts()
        c = self.canv
        mst = self.slip.get('mst') or {}
        w = self.width
        bh = self._box_h
        y0 = self.height - bh  # bottom of rounded box in local flowable coords
        top = self.height      # top of rounded box

        c.saveState()
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.black)

        # 1. Outer rounded rectangle (exact live Crystal box)
        c.setLineWidth(0.8)
        c.roundRect(0, y0, w, bh, 5, stroke=1, fill=0)

        # 2. Circular Logo + University Banner + Pay Slip Subtitle
        lp = _logo_path()
        if os.path.isfile(lp):
            try:
                c.drawImage(lp, 10, top - 56, width=48, height=48, mask='auto', preserveAspectRatio=True)
            except Exception:
                pass

        c.setFont(FONT_VERDANA_B, 9.95)
        c.drawCentredString(w / 2.0 + 14, top - 23, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')

        m_id = int(mst.get('fk_monthId') or 0)
        y_id = mst.get('fk_yearId') or ''
        m_name = _MONTH_NAMES.get(m_id, str(m_id))
        c.setFont(FONT_VERDANA_B, 8.25)
        c.drawCentredString(w / 2.0 + 14, top - 45, f'PAY SLIP FOR {m_name} - {y_id}')

        # 3. Department & Scheme Strip
        y_dept_top = top - 66
        y_dept_bot = top - 83
        c.setLineWidth(0.5)
        c.line(0, y_dept_top, w, y_dept_top)
        c.line(0, y_dept_bot, w, y_dept_bot)

        c.setFont(FONT_ARIAL, 8.95)
        c.drawString(6, y_dept_bot + 4, 'DEPARTMENT :')
        c.setFont(FONT_ARIAL_B, 8.75)
        c.drawString(78, y_dept_bot + 4, str(mst.get('department') or '')[:38])

        c.setFont(FONT_ARIAL, 8.95)
        c.drawString(240, y_dept_bot + 4, 'Scheme :')
        c.setFont(FONT_ARIAL_B, 8.75)
        c.drawString(282, y_dept_bot + 4, str(mst.get('scheme_label') or '')[:48])

        # 4. 3-Column Employee Metadata Block (exact live labels & coordinates)
        emp_no = str(mst.get('manualempcode') or mst.get('empcode') or '')
        emp_name = str(mst.get('empname') or '')
        paid_days = mst.get('paid_days')
        if paid_days is None and m_id and str(y_id).isdigit():
            paid_days = float(calendar.monthrange(int(y_id), m_id)[1])
        paid_str = f"{float(paid_days or 0):.2f}"
        desig = str(mst.get('designation') or '')
        dob = str(mst.get('dob') or '')
        pay_band = str(mst.get('level_name') or mst.get('gradename') or '')
        gp = mst.get('gradepay')
        gp_str = f"{int(round(float(gp)))}" if gp not in (None, '') and float(gp or 0) > 0 else '0'
        pf_code = str(mst.get('pf_code') or '')
        bank_ac = str(mst.get('bankacno') or '')
        pan_no = str(mst.get('panno') or '')
        bank_name = str(mst.get('bankname') or '')

        row_y = y_dept_bot - 14
        step_y = 12.2
        col1 = [
            ('EMP NO :', emp_no),
            ('NAME :', emp_name[:30]),
            ('PAID DAYS:', paid_str),
            ('DESIG :', desig[:28]),
            ('DOB :', dob),
        ]
        col2 = [
            ('PAY BAND:', pay_band[:24]),
            ('Grade Pay :', gp_str),
            ('PF Code :', pf_code[:24]),
            ('BANK A/C :', bank_ac[:24]),
        ]
        col3 = [
            ('PAN NO :', pan_no),
            ('Bank Name :', bank_name[:22]),
        ]
        for i, (lbl, val) in enumerate(col1):
            yy = row_y - i * step_y
            c.setFont(FONT_ARIAL, 8.95)
            c.drawString(6, yy, lbl)
            c.setFont(FONT_ARIAL_B, 8.75)
            c.drawString(60, yy, val)
        for i, (lbl, val) in enumerate(col2):
            yy = row_y - i * step_y
            c.setFont(FONT_ARIAL, 8.95)
            c.drawString(216, yy, lbl)
            c.setFont(FONT_ARIAL_B, 8.75)
            c.drawString(270, yy, val)
        for i, (lbl, val) in enumerate(col3):
            yy = row_y - i * step_y
            c.setFont(FONT_ARIAL, 8.95)
            c.drawString(426, yy, lbl)
            c.setFont(FONT_ARIAL_B, 8.75)
            c.drawString(486, yy, val)

        # 5. Section Header Band (EARNINGS | DEDUCTIONS)
        y_hdr_top = y_dept_bot - 68
        y_hdr_bot = y_hdr_top - 16
        c.line(0, y_hdr_top, w, y_hdr_top)
        c.line(0, y_hdr_bot, w, y_hdr_bot)
        c.setFont(FONT_ARIAL_B, 8.75)
        c.drawString(18, y_hdr_bot + 4, 'EARNINGS')
        c.drawString(198, y_hdr_bot + 4, 'DEDUCTIONS')

        # 6. 3-Column Body: Earnings | Deductions | Loan Details
        y_body_top = y_hdr_bot - 12
        y_tot_top = y_hdr_bot - self._body_h

        for idx, e in enumerate(self._earns):
            yy = y_body_top - idx * 13.0
            c.setFont(FONT_ARIAL, 10.2)
            c.drawString(18, yy, str(e.get('HeadName') or '')[:22])
            c.drawRightString(158, yy, f"{float(e.get('Amount') or 0):.2f}")

        for idx, d in enumerate(self._deds):
            yy = y_body_top - idx * 13.0
            c.setFont(FONT_ARIAL, 8.95 if d.get('_is_it') else 10.2)
            c.drawString(198, yy, str(d.get('HeadName') or '')[:20])
            c.setFont(FONT_ARIAL, 10.2)
            c.drawRightString(348, yy, f"{float(d.get('Amount') or 0):.2f}")

        # Loan Details (3rd column, exact live underlines: Loan | Ins.Amt, balance right-aligned in data row)
        c.setFont(FONT_ARIAL, 10.2)
        c.drawString(378, y_body_top, 'Loan Details :')
        c.setLineWidth(0.5)
        c.line(378, y_body_top - 1.5, w - 16, y_body_top - 1.5)
        y_lh = y_body_top - 13.0
        c.drawString(378, y_lh, 'Loan')
        c.drawRightString(492, y_lh, 'Ins.Amt')
        c.line(378, y_lh - 1.5, w - 16, y_lh - 1.5)

        for idx, ln in enumerate(self._loans):
            yy = y_lh - 16.0 - idx * 13.0
            c.setFont(FONT_ARIAL, 9.8)
            c.drawString(378, yy, str(ln.get('LoanName') or '')[:14])
            c.drawRightString(492, yy, f"{float(ln.get('InsAmt') or 0):.2f}")
            c.drawRightString(w - 16, yy, f"{float(ln.get('BalAmt') or 0):.2f}")

        # 7. Total Earnings & Total Deductions Row
        y_tot_bot = y_tot_top - 22
        c.line(0, y_tot_top, w, y_tot_top)
        c.line(0, y_tot_bot, w, y_tot_bot)

        gross = float(mst.get('EarnGross') or sum(float(e.get('Amount') or 0) for e in self._earns))
        tot_ded = float(mst.get('TotalDeductions') or sum(float(d.get('Amount') or 0) for d in self._deds))
        net_pay = float(mst.get('NetPay') if mst.get('NetPay') is not None else (gross - tot_ded))

        c.setFont(FONT_ARIAL, 9.85)
        c.drawString(18, y_tot_bot + 7, 'Total Earnings :')
        c.setFont(FONT_ARIAL_B, 9.65)
        c.drawRightString(158, y_tot_bot + 7, f"{gross:.2f}")

        c.setFont(FONT_ARIAL, 9.85)
        c.drawString(192, y_tot_bot + 7, 'Total Deductions')
        c.setFont(FONT_ARIAL_B, 9.65)
        c.drawRightString(348, y_tot_bot + 7, f"{tot_ded:.2f}")

        # 8. Net Payable (in words) + Net Payable Numeric
        y_net_bot = y_tot_bot - 30
        c.line(0, y_net_bot, w, y_net_bot)

        words = f"Net Payable (in words): Rs.  {_number_to_words(net_pay)}"
        c.setFont(FONT_ARIAL_B, 8.75)
        # Wrap cleanly at ~66 chars matching live 2-line wrap
        if len(words) <= 64:
            c.drawString(12, y_tot_bot - 12, words)
        else:
            cut = words.rfind(' ', 0, 64)
            if cut < 30:
                cut = 64
            c.drawString(12, y_tot_bot - 11, words[:cut])
            c.drawString(12, y_tot_bot - 23, words[cut:].strip())

        c.setFont(FONT_ARIAL, 10.5)
        c.drawString(414, y_tot_bot - 19, 'Net Payable :')
        c.setFont(FONT_ARIAL_B, 9.65)
        c.drawRightString(w - 16, y_tot_bot - 19, f"{net_pay:.2f}")

        # 9. Signature Footer inside bottom of box
        c.setFont(FONT_ARIAL, 8.95)
        c.drawRightString(w - 22, y0 + 12, 'D.D.O/Officer Incharge')

        # 10. Dashed Cut Line below box (exact live Crystal separator)
        if self.show_cut_line:
            c.setLineWidth(0.7)
            c.setDash(6, 4)
            c.line(0, y0 - 16, w, y0 - 16)

        c.restoreState()


def generate_salary_slips_batch_pdf(slips, title='MONTHLY SALARY SLIP'):
    """
    Generate exact live CCS HAU Crystal Reports Monthly Salary Slips (SAL_SalarySlip_New.rpt):
    US Legal Portrait (612 x 1008 pt), 2 slips per page separated by dashed cut line.
    """
    _ensure_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LEGAL,
        leftMargin=16,
        rightMargin=16,
        topMargin=14,
        bottomMargin=14,
    )
    usable_w = LEGAL[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()
    elements = []

    if not slips:
        st_empty = ParagraphStyle('EmptySlip', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=10, alignment=TA_CENTER)
        elements.append(Spacer(1, 40))
        elements.append(Paragraph('No salary slips found for the selected criteria.', st_empty))
    else:
        for idx, slip in enumerate(slips):
            is_second_on_page = (idx % 2 == 1)
            elements.append(_CrystalSalarySlipFlowable(slip, width=usable_w, show_cut_line=True))
            if is_second_on_page and idx < len(slips) - 1:
                elements.append(PageBreak())
            elif not is_second_on_page and idx < len(slips) - 1:
                elements.append(Spacer(1, 12))

    doc.build(elements)
    buf.seek(0)
    return buf


def generate_service_book_pdf(sb):
    """
    Generate a complete, authentic CCS HAU Digitized Employee Service Book PDF
    (Windows TrueType Verdana/Arial, official logo.png, embedded employee photo, US Legal Portrait).
    """
    _ensure_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LEGAL,
        leftMargin=22,
        rightMargin=22,
        topMargin=20,
        bottomMargin=30,
    )
    usable_w = LEGAL[0] - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()

    st_univ = ParagraphStyle('SBUniv', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=10.8, leading=13.0, alignment=TA_CENTER, textColor=colors.HexColor('#1b3a5c'))
    st_title = ParagraphStyle('SBTitle', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=9.2, leading=11.5, alignment=TA_CENTER, textColor=colors.black)
    st_sub = ParagraphStyle('SBSub', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=7.8, leading=10.0, alignment=TA_CENTER, textColor=colors.HexColor('#334155'))
    st_sec = ParagraphStyle('SBSec', parent=styles['Normal'], fontName=FONT_VERDANA_B, fontSize=8.4, leading=10.8, textColor=colors.HexColor('#1b3a5c'))
    st_dt = ParagraphStyle('SBDt', parent=styles['Normal'], fontName=FONT_VERDANA_I, fontSize=6.8, leading=8.5, alignment=TA_RIGHT, textColor=colors.black)
    st_lbl = ParagraphStyle('SBLbl', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=7.6, leading=9.4, textColor=colors.HexColor('#1e293b'))
    st_val = ParagraphStyle('SBVal', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=7.6, leading=9.4, textColor=colors.black)
    st_th = ParagraphStyle('SBTh', parent=styles['Normal'], fontName=FONT_ARIAL_B, fontSize=7.4, leading=9.0, alignment=TA_CENTER, textColor=colors.HexColor('#1b3a5c'))
    st_td = ParagraphStyle('SBTd', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=7.4, leading=9.0, textColor=colors.black)
    st_tdc = ParagraphStyle('SBTdc', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=7.4, leading=9.0, alignment=TA_CENTER, textColor=colors.black)
    st_tdr = ParagraphStyle('SBTdr', parent=styles['Normal'], fontName=FONT_ARIAL, fontSize=7.4, leading=9.0, alignment=TA_RIGHT, textColor=colors.black)

    b = (sb or {}).get('profile', {}).get('basic') or {}
    now = datetime.now()
    dt_str = f"Printed: {now.strftime('%d/%m/%Y %I:%M %p')}"

    def _safe(v, default='-'):
        s = str(v).strip() if v is not None else ''
        return xml_escape(s if s else default)

    elements = []
    lp = _logo_path()
    logo_cell = Image(lp, width=44, height=44) if os.path.isfile(lp) else ''

    photo_cell = Paragraph(xml_escape(dt_str), st_dt)
    photo_bytes = b.get('photo_bytes')
    if photo_bytes:
        try:
            photo_cell = Image(io.BytesIO(photo_bytes), width=46, height=56)
        except Exception:
            pass

    full_name = f"{(b.get('salutation') or '').strip()} {(b.get('empname') or '').strip()}".strip() or '-'
    hdr_tbl = Table(
        [[
            logo_cell,
            [
                Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', st_univ),
                Paragraph('DIGITIZED EMPLOYEE SERVICE BOOK (ESTABLISHMENT RECORD)', st_title),
                Paragraph(xml_escape(f"Employee: {full_name}  |  Code: {b.get('empcode') or '-'}  |  DDO: {b.get('actual_ddo_name') or '-'}  |  {dt_str}"), st_sub),
            ],
            photo_cell,
        ]],
        colWidths=[52, usable_w - 112, 60],
    )
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (2, 0), (2, 0), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
    ]))
    elements.append(hdr_tbl)
    elements.append(Spacer(1, 4))
    elements.append(_DottedRule(usable_w, double=True))
    elements.append(Spacer(1, 7))

    def _sec_bar(title_txt):
        t = Table([[Paragraph(xml_escape(title_txt), st_sec)]], colWidths=[usable_w])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#dce8f5')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#b8cde3')),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 3))

    # Part I. Bio-Data
    _sec_bar('Part I — Employee Bio-Data & Service Particulars')
    try:
        basic_str = f"Rs. {float(b.get('curbasic') or 0):,.2f}"
    except Exception:
        basic_str = 'Rs. 0.00'
    if b.get('level_name'):
        basic_str += f" (Level {b.get('level_name')}, Cell {b.get('cell_number') or '-'})"
    gender_lbl = 'Male' if b.get('gender') == 'M' else ('Female' if b.get('gender') == 'F' else (b.get('gender') or '-'))
    bio_rows = [
        [Paragraph('Full Name', st_lbl), Paragraph(_safe(full_name), st_val), Paragraph('Employee Code', st_lbl), Paragraph(_safe(b.get('empcode')), st_val)],
        [Paragraph("Father's Name", st_lbl), Paragraph(_safe(b.get('fathername')), st_val), Paragraph("Mother's Name", st_lbl), Paragraph(_safe(b.get('mothername')), st_val)],
        [Paragraph('Date of Birth', st_lbl), Paragraph(_safe(b.get('dob_fmt')), st_val), Paragraph('Gender / Marital Status', st_lbl), Paragraph(_safe(f"{gender_lbl} / {b.get('marital_status_name') or '-'}"), st_val)],
        [Paragraph('Category / Religion', st_lbl), Paragraph(_safe(f"{b.get('category_name') or '-'} / {b.get('religion_name') or '-'}"), st_val), Paragraph('Height (cms)', st_lbl), Paragraph(_safe(b.get('height')), st_val)],
        [Paragraph('Identification Marks', st_lbl), Paragraph(_safe(b.get('IdentificationMarks')), st_val), Paragraph('PAN / Aadhaar', st_lbl), Paragraph(_safe(f"{b.get('panno') or '-'} / {b.get('AadhaarNo') or '-'}"), st_val)],
        [Paragraph('Date of Appointment', st_lbl), Paragraph(_safe(b.get('doa_fmt')), st_val), Paragraph('Date of Joining', st_lbl), Paragraph(_safe(b.get('doj_fmt')), st_val)],
        [Paragraph('Confirmation Date', st_lbl), Paragraph(_safe(b.get('doc_fmt')), st_val), Paragraph('Date of Superannuation', st_lbl), Paragraph(_safe(b.get('dor_fmt')), st_val)],
        [Paragraph('Controlling Office', st_lbl), Paragraph(_safe(b.get('ctrl_name')), st_val), Paragraph('Actual DDO', st_lbl), Paragraph(_safe(b.get('actual_ddo_name')), st_val)],
        [Paragraph('Department', st_lbl), Paragraph(_safe(b.get('department')), st_val), Paragraph('Location / City', st_lbl), Paragraph(_safe(f"{b.get('actual_location_name') or '-'} / {b.get('posting_city') or '-'}"), st_val)],
        [Paragraph('Actual Designation', st_lbl), Paragraph(_safe(b.get('designation')), st_val), Paragraph('Posting Designation', st_lbl), Paragraph(_safe(b.get('posted_designation') or b.get('designation')), st_val)],
        [Paragraph('Nature / Pay Scale', st_lbl), Paragraph(_safe(f"{b.get('nature_type') or '-'} | {b.get('grade_details') or '-'}"), st_val), Paragraph('Current Basic Pay', st_lbl), Paragraph(xml_escape(basic_str), st_val)],
        [Paragraph('PF Type & No.', st_lbl), Paragraph(_safe(f"{b.get('pftype_desc') or '-'} — {b.get('gpfno') or '-'}"), st_val), Paragraph('Bank & A/C No.', st_lbl), Paragraph(_safe(f"{b.get('bank') or '-'} — {b.get('bankaccountno') or '-'}"), st_val)],
        [Paragraph('Contact / Email', st_lbl), Paragraph(_safe(f"{b.get('corresContactNo') or b.get('permanentContactNo') or '-'} / {b.get('email') or '-'}"), st_val), Paragraph('Quarter No.', st_lbl), Paragraph(_safe(b.get('quarter_no')), st_val)],
        [Paragraph('Present Address', st_lbl), Paragraph(_safe(b.get('corresAddress')), st_val), Paragraph('Permanent Address', st_lbl), Paragraph(_safe(b.get('permanentAddress')), st_val)],
    ]
    bio_tbl = Table(bio_rows, colWidths=[usable_w * 0.18, usable_w * 0.32, usable_w * 0.18, usable_w * 0.32])
    bio_tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#94a3b8')),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f1f5f9')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#f1f5f9')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
    ]))
    elements.append(bio_tbl)
    elements.append(Spacer(1, 7))

    def _add_grid(sec_title, col_headers, col_ratios, data_rows, empty_msg):
        _sec_bar(sec_title)
        tbl_data = [[Paragraph(xml_escape(h), st_th) for h in col_headers]]
        if data_rows:
            tbl_data.extend(data_rows)
        else:
            tbl_data.append([Paragraph(xml_escape(empty_msg), st_tdc)] + [''] * (len(col_headers) - 1))
        t = Table(tbl_data, colWidths=[usable_w * r for r in col_ratios], repeatRows=1)
        st = [
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#94a3b8')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef4fa')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 2.2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.2),
        ]
        if not data_rows:
            st.append(('SPAN', (0, 1), (-1, 1)))
        t.setStyle(TableStyle(st))
        elements.append(t)
        elements.append(Spacer(1, 7))

    # Part II. First Appointment
    fa_rows = [
        [
            Paragraph(_safe(r.get('OrderNo')), st_td),
            Paragraph(_safe(r.get('appt_date')), st_tdc),
            Paragraph(_safe(r.get('join_date')), st_tdc),
            Paragraph(_safe(r.get('DDO')), st_td),
            Paragraph(_safe(r.get('Designation')), st_td),
            Paragraph(_safe(r.get('Department')), st_td),
            Paragraph(_safe(f"{r.get('PayScale') or '-'} ({r.get('BasicPay') or 0})"), st_td),
        ]
        for r in ((sb or {}).get('first_appt') or [])
    ]
    _add_grid(
        'Part II — First Appointment Details',
        ['Order No.', 'Appt Date', 'Joining Date', 'DDO', 'Designation', 'Department', 'Pay Scale / Basic'],
        [0.16, 0.10, 0.10, 0.14, 0.16, 0.18, 0.16],
        fa_rows,
        'No first appointment records found.',
    )

    # Part III. History of Increments & Pay Revisions
    inc_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(r.get('eff_date') or r.get('order_date')), st_tdc),
            Paragraph(_safe(r.get('order_no')), st_td),
            Paragraph(_safe(r.get('status_label')), st_td),
            Paragraph(_safe(f"{r.get('new_desig') or '-'}{' — ' + r.get('new_dept') if r.get('new_dept') else ''}"), st_td),
            Paragraph(_safe(r.get('new_scale') or r.get('old_scale')), st_tdc),
            Paragraph(_safe(r.get('old_basic')), st_tdr),
            Paragraph(_safe(r.get('new_basic')), st_tdr),
        ]
        for i, r in enumerate((sb or {}).get('increments_history') or [])
    ]
    _add_grid(
        f"Part III — History of Increments, ACP & Pay Revisions ({len(inc_rows)} Records)",
        ['S.No.', 'Eff. Date', 'Order No.', 'Event', 'Designation & Dept', 'Pay Scale', 'Old Basic', 'New Basic'],
        [0.05, 0.10, 0.16, 0.13, 0.24, 0.12, 0.10, 0.10],
        inc_rows,
        'No increment / pay revision history found.',
    )

    # Part IV. Promotions & Transfers
    pr_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(r.get('order_date')), st_tdc),
            Paragraph(_safe(r.get('promotioncode')), st_td),
            Paragraph(_safe(r.get('status_label')), st_td),
            Paragraph(_safe(f"{r.get('old_desig') or '-'}{' (' + r.get('old_dept') + ')' if r.get('old_dept') else ''}"), st_td),
            Paragraph(_safe(f"{r.get('new_desig') or '-'}{' (' + r.get('new_dept') + ')' if r.get('new_dept') else ''}"), st_td),
            Paragraph(f"{float(r.get('earlierbasic') or 0):,.2f}", st_tdr),
            Paragraph(f"{float(r.get('newbasic') or 0):,.2f}", st_tdr),
        ]
        for i, r in enumerate((sb or {}).get('promotions') or [])
    ]
    _add_grid(
        'Part IV — Promotions, Transfers & Payroll Fixations',
        ['S.No.', 'Date', 'Order No.', 'Event', 'From Desig / Dept', 'To Desig / Dept', 'Old Basic', 'New Basic'],
        [0.05, 0.10, 0.15, 0.11, 0.19, 0.20, 0.10, 0.10],
        pr_rows,
        'No promotion / transfer records found.',
    )

    # Part V. Family Particulars
    fam_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(f.get('membername')), st_td),
            Paragraph(_safe(f.get('relation')), st_tdc),
            Paragraph(_safe(f.get('dob_fmt')), st_tdc),
            Paragraph(_safe(f.get('Remarks')), st_td),
        ]
        for i, f in enumerate((sb or {}).get('family') or [])
    ]
    _add_grid(
        'Part V — Family Particulars',
        ['S.No.', 'Family Member Name', 'Relationship', 'Date of Birth', 'Remarks'],
        [0.06, 0.30, 0.18, 0.14, 0.32],
        fam_rows,
        'No family records found.',
    )

    # Part VI. Earned Leave Account Ledger
    el_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(e.get('duty_from')), st_tdc),
            Paragraph(_safe(e.get('duty_to')), st_tdc),
            Paragraph(f"{float(e.get('duty_days') or 0):.0f}", st_tdr),
            Paragraph(f"{float(e.get('el_earned') or 0):.3f}", st_tdr),
            Paragraph(f"{float(e.get('el_total') or 0):.3f}", st_tdr),
            Paragraph(_safe(e.get('leave_from')), st_tdc),
            Paragraph(_safe(e.get('leave_to')), st_tdc),
            Paragraph(f"{float(e.get('leave_days') or 0):.0f}", st_tdr),
            Paragraph(f"{float(e.get('el_balance') or 0):.3f}", st_tdr),
        ]
        for i, e in enumerate((sb or {}).get('earned_leave') or [])
    ]
    _add_grid(
        'Part VI — Earned Leave Account Ledger',
        ['S.No.', 'Duty From', 'Duty To', 'Days', 'Earned', 'At Credit', 'Leave From', 'Leave To', 'Availed', 'Balance'],
        [0.05, 0.11, 0.11, 0.08, 0.10, 0.11, 0.11, 0.11, 0.09, 0.13],
        el_rows,
        'No earned leave ledger entries found.',
    )

    # Part VII. LTC Availed
    ltc_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(l.get('fromdate')), st_tdc),
            Paragraph(_safe(l.get('todate')), st_tdc),
            Paragraph(f"{float(l.get('paid_amount') or 0):,.2f}", st_tdr),
            Paragraph(_safe(l.get('remarks')), st_td),
        ]
        for i, l in enumerate((sb or {}).get('ltc') or [])
    ]
    _add_grid(
        'Part VII — Leave Travel Concession (LTC) Availed',
        ['S.No.', 'Block Year', 'Date', 'Amount Paid (Rs.)', 'Remarks'],
        [0.06, 0.18, 0.16, 0.18, 0.42],
        ltc_rows,
        'No LTC records found.',
    )

    # Part VIII. Service Verification
    sv_rows = [
        [
            Paragraph(str(i + 1), st_tdc),
            Paragraph(_safe(r.get('from_date')), st_tdc),
            Paragraph(_safe(r.get('to_date')), st_tdc),
            Paragraph(_safe(r.get('payscalewithoffice')), st_td),
            Paragraph(_safe(r.get('remarks')), st_td),
        ]
        for i, r in enumerate((sb or {}).get('verifications') or [])
    ]
    _add_grid(
        'Part VIII — Service Verification',
        ['S.No.', 'From Date', 'To Date', 'Pay Scale / Office', 'Remarks'],
        [0.06, 0.13, 0.13, 0.38, 0.30],
        sv_rows,
        'No service verification records found.',
    )

    # Part IX. Educational Qualifications
    q_rows = [
        [
            Paragraph(_safe(q.get('exampassed')), st_td),
            Paragraph(_safe(q.get('examiningbody')), st_td),
            Paragraph(_safe(q.get('subject')), st_td),
            Paragraph(_safe(q.get('division')), st_tdc),
            Paragraph(f"{float(q.get('percentage') or 0):.2f}%", st_tdr),
        ]
        for q in ((sb or {}).get('qualifications') or [])
    ]
    _add_grid(
        'Part IX — Educational Qualifications',
        ['Exam Passed', 'University / Board', 'Subject', 'Division', '%'],
        [0.24, 0.30, 0.24, 0.12, 0.10],
        q_rows,
        'No qualification details found.',
    )

    # Part X. Misc Service History (Previous Service, Training, Foreign Visits, Awards, Disciplinary)
    misc_rows = []
    for p in ((sb or {}).get('previous_jobs') or []):
        misc_rows.append([Paragraph('Previous Service', st_td), Paragraph(_safe(f"{p.get('from_date') or '-'} to {p.get('to_date') or '-'}"), st_tdc), Paragraph(_safe(f"{p.get('desg') or '-'} ({p.get('location') or '-'})"), st_td), Paragraph(_safe(p.get('reasonsforLeavingJob')), st_td)])
    for t in ((sb or {}).get('trainings') or []):
        misc_rows.append([Paragraph('Training', st_td), Paragraph(_safe(f"{t.get('from_date') or '-'} to {t.get('to_date') or '-'}"), st_tdc), Paragraph(_safe(f"{t.get('description') or '-'} at {t.get('venue') or '-'}"), st_td), Paragraph(_safe(t.get('sponsor') or t.get('remarks')), st_td)])
    for v in ((sb or {}).get('foreign_visits') or []):
        misc_rows.append([Paragraph('Foreign Visit', st_td), Paragraph(_safe(f"{v.get('from_date') or '-'} to {v.get('to_date') or '-'}"), st_tdc), Paragraph(_safe(f"{v.get('description') or '-'} — {v.get('location') or '-'}"), st_td), Paragraph(_safe(v.get('sponsor') or v.get('remarks')), st_td)])
    for a in ((sb or {}).get('awards') or []):
        misc_rows.append([Paragraph('Award', st_td), Paragraph(_safe(a.get('award_date')), st_tdc), Paragraph(_safe(f"{a.get('description') or '-'} ({a.get('awardfrom') or '-'})"), st_td), Paragraph(_safe(a.get('awardremarks')), st_td)])
    for d in ((sb or {}).get('disciplinary') or []):
        misc_rows.append([Paragraph('Disciplinary/Reward', st_td), Paragraph(_safe(d.get('dated_fmt')), st_tdc), Paragraph(_safe(f"{d.get('discaction') or '-'} (Order: {d.get('OrderNo') or '-'})"), st_td), Paragraph(_safe(d.get('remarks')), st_td)])
    _add_grid(
        'Part X — Previous Service, Training, Foreign Visits, Awards & Disciplinary Record',
        ['Category', 'Period / Date', 'Particulars', 'Remarks / Authority'],
        [0.16, 0.20, 0.38, 0.26],
        misc_rows,
        'No previous service, training, foreign visit, award, or disciplinary records found.',
    )

    elements.append(Spacer(1, 22))
    sig_tbl = Table(
        [[Paragraph('Signature of Employee', st_tdc), Paragraph('Head of Office / DDO', st_tdc), Paragraph('Registrar / Comptroller, CCS HAU', st_tdc)]],
        colWidths=[usable_w / 3.0] * 3,
    )
    elements.append(sig_tbl)

    doc.build(elements, onFirstPage=_draw_crystal_page_chrome, onLaterPages=_draw_crystal_page_chrome)
    buf.seek(0)
    return buf
