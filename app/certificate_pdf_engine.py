"""
Official CCS HAU Certificate PDF Engine.
Replicates live Crystal Reports university certificates bit-by-bit from verified live PDFs:
  1. Admission Certificate (Registration No. Certificate -> SMS_ADMCertificate_Rpt.aspx)
     - 1 student per A4 Portrait page, two halves separated by a dotted cut line:
       Top half: Student Copy (with Note:)
       Bottom half: Office Copy (with "(Office copy)" below CONTROLLER OF EXAMINATION)
  2. UG Provisional Degree Certificate (Pre-printed letterhead, Serial No, upper-right disclaimer box)
  3. PG Provisional Degree Certificate (Green university header, logo, faded circular watermark, bottom-left blue disclaimer box)
  4. UG Character Certificate (No. CAH/A-6/, underlined title, Dean signature & stamp)
  5. PG Character Certificate (Green university header, logo, faded circular watermark, Dean Postgraduate Studies; supports OGPA & Marks-based MBA)
  6. UG & PG Migration Certificate (Serial No., MIGRATION CERTIFICATE, Assistant Registrar (Acad.) / (PGS))
"""
import io
import math
import os
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph


HAU_GREEN = colors.HexColor('#0C5E18')
DISCLAIMER_BLUE = colors.HexColor('#14328C')


def _get_logo_path():
    return os.path.join(os.path.dirname(__file__), 'static', 'images', 'logo.png')


def _load_logo_reader():
    p = _get_logo_path()
    return ImageReader(p) if os.path.exists(p) else None


def _load_watermark_reader(opacity=0.20):
    """Build a faded RGBA circular university emblem via Pillow so watermark opacity renders identically in every PDF viewer."""
    p = _get_logo_path()
    if not os.path.exists(p):
        return None
    try:
        img = Image.open(p).convert('RGBA')
        r, g, b, a = img.split()
        a = a.point(lambda px: int(px * opacity))
        faded = Image.merge('RGBA', (r, g, b, a))
        out = io.BytesIO()
        faded.save(out, format='PNG')
        out.seek(0)
        return ImageReader(out)
    except Exception:
        return None


def _trunc2(val):
    """CCS HAU truncates OGPA to 2 decimal places (e.g. 7.835263 -> 7.83, 7.956667 -> 7.95)."""
    try:
        f = float(val or 0.0)
        if f <= 0:
            return 0.0
        return math.floor(f * 100.0 + 1e-9) / 100.0
    except Exception:
        return 0.0


def _gender_words(gender):
    g = str(gender or '').strip().upper()
    if g in ('F', 'FEMALE'):
        return {
            'title': 'Ms.',
            'child': 'daughter',
            'Poss': 'Her',
            'poss': 'her',
            'obj': 'her',
        }
    return {
        'title': 'Mr.',
        'child': 'son',
        'Poss': 'His',
        'poss': 'his',
        'obj': 'him',
    }


def _ug_pdc_division(ogpa_t):
    if ogpa_t >= 8.00:
        return 'First Division with Distinction'
    if ogpa_t >= 7.00:
        return 'First Division'
    if ogpa_t >= 6.00:
        return 'Second Division'
    return 'Pass'


def _ug_char_division(ogpa_t):
    if ogpa_t >= 7.50:
        return 'First Division with Distinction'
    if ogpa_t >= 6.00:
        return 'First Division'
    return 'Second Division'


def _pg_division_html(pct_or_ogpa, is_ogpa=True):
    pct = (pct_or_ogpa * 10.0) if is_ogpa else pct_or_ogpa
    if pct >= 60.0:
        return '1<super>st</super> Division'
    return '2<super>nd</super> Division'


def _behavior_rating(pct_or_ogpa, is_ogpa=True):
    pct = (pct_or_ogpa * 10.0) if is_ogpa else pct_or_ogpa
    if pct >= 80.0:
        return 'Excellent'
    if pct >= 70.0:
        return 'Very Good'
    return 'Good'


def _next_serial(start_serial, idx, pad_width=4, fallback=''):
    raw = str(start_serial or '').strip()
    if not raw:
        raw = str(fallback or '').strip()
    if not raw:
        return ''
    if raw.isdigit():
        width = max(len(raw), pad_width)
        return str(int(raw) + idx).zfill(width)
    return raw if idx == 0 else f"{raw}-{idx + 1}"


def _fmt_dot_date(issue_date, student=None, prefer_log_date=False):
    if issue_date:
        if hasattr(issue_date, 'strftime'):
            return issue_date.strftime('%d.%m.%Y')
        s = str(issue_date).strip()
        if s:
            return s.replace('/', '.').replace('-', '.')
    if student:
        order = ('log_inserted_date', 'dgcompleteddate') if prefer_log_date else ('dgcompleteddate', 'log_inserted_date')
        for k in order:
            v = student.get(k)
            if v:
                if hasattr(v, 'strftime'):
                    return v.strftime('%d.%m.%Y')
                s = str(v).strip()
                if s:
                    return s[:10].replace('/', '.').replace('-', '.')
    return datetime.now().strftime('%d.%m.%Y')


def _effective_ogpa(stu):
    """Return best non-zero float OGPA from student row (falling back to Overall_CreditPoint / Overall_CrHr)."""
    try:
        v = float(stu.get('ogpa') or 0.0)
        if v > 0:
            return v
    except Exception:
        pass
    try:
        ocp = float(stu.get('overall_cp') or 0.0)
        ocr = float(stu.get('overall_crhr') or 0.0)
        if ocp > 0 and ocr > 0:
            return ocp / ocr
    except Exception:
        pass
    return 0.0


def _draw_pg_branded_header(c, page_w, top_y, logo_reader):
    """Draw the exact green CCS HAU header + Parliament Act subtitle + centered emblem used on PG certificates."""
    cx = page_w / 2.0
    c.setFillColor(HAU_GREEN)
    c.setFont('Helvetica-Bold', 15.5)
    c.drawCentredString(cx, top_y, 'CHAUDHARY CHARAN SINGH')
    c.drawCentredString(cx, top_y - 6.8 * mm, 'HARYANA AGRICULTURAL UNIVERSITY, HISAR')

    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 10.0)
    c.drawCentredString(cx, top_y - 13.5 * mm, '(Established by Parliament Act No. 16 of 1970)')

    logo_size = 26 * mm
    if logo_reader:
        try:
            c.drawImage(
                logo_reader,
                cx - logo_size / 2.0,
                top_y - 16.5 * mm - logo_size,
                width=logo_size,
                height=logo_size,
                mask='auto',
                preserveAspectRatio=True,
            )
        except Exception:
            pass
    return top_y - 16.5 * mm - logo_size


def _draw_center_watermark(c, page_w, center_y, wm_reader, size_mm=78):
    if not wm_reader:
        return
    sz = size_mm * mm
    try:
        c.drawImage(
            wm_reader,
            (page_w - sz) / 2.0,
            center_y - sz / 2.0,
            width=sz,
            height=sz,
            mask='auto',
            preserveAspectRatio=True,
        )
    except Exception:
        pass


def _draw_paragraph(c, html_text, style, x, y_top, max_w):
    """Draw a ReportLab Paragraph anchored at y_top (top edge) and return the new y below it."""
    p = Paragraph(html_text, style)
    w, h = p.wrap(max_w, 500 * mm)
    p.drawOn(c, x, y_top - h)
    return y_top - h


# ---------------------------------------------------------------------------
# 1. ADMISSION CERTIFICATE (Registration No. Certificate)
# ---------------------------------------------------------------------------

def _draw_admission_cert_half(c, page_w, top_y, student, today_dmy, logo_reader, is_office_copy=False):
    """Draw one half of the official Admission Certificate matching live SMS_ADMCertificate_Rpt.aspx."""
    left_x = 12 * mm
    right_x = page_w - 12 * mm

    # University Logo top-left
    logo_size = 25 * mm
    if logo_reader:
        try:
            c.drawImage(logo_reader, left_x - 2 * mm, top_y - logo_size + 2 * mm,
                        width=logo_size, height=logo_size, mask='auto', preserveAspectRatio=True)
        except Exception:
            pass

    # University Title + Certificate Heading (centered in area right of logo)
    hdr_cx = (left_x + logo_size + right_x) / 2.0
    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 11.2)
    c.drawCentredString(hdr_cx, top_y - 4.5 * mm, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')

    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(hdr_cx, top_y - 13.5 * mm, 'ADMISSION CERTIFICATE')

    c.setFont('Helvetica-Bold', 9.0)
    c.drawCentredString(hdr_cx, top_y - 24.5 * mm, 'Candidate having following details has been enrolled as a student of this university.')

    # Key-Value rows matching exact live order, casing, spacing, and alignment
    fields = [
        ('ADMISSION No', student.get('enrollmentno') or ''),
        ('NAME OF STUDENT', student.get('fullname') or ''),
        ("FATHER'S NAME", student.get('fname') or ''),
        ("MOTHER'S NAME", student.get('mname') or ''),
        ('INSTITUTE CODE', student.get('collegecode') or ''),
        ('INSTITUTE NAME', student.get('collegename') or ''),
        ('SPECIALISATION', student.get('Branchname') or ''),
    ]

    lbl_x = left_x - 1 * mm
    colon_x = 58 * mm
    val_x = 69 * mm
    y = top_y - 38.5 * mm
    row_step = 8.4 * mm

    for idx, (label, val) in enumerate(fields):
        # Slight extra gap before SPECIALISATION as on live report
        if idx == 6:
            y -= 2.2 * mm
        c.setFont('Helvetica-Bold', 9.0)
        c.drawString(lbl_x, y, label)
        c.drawString(colon_x, y, ':')
        c.setFont('Helvetica', 9.0)
        c.drawString(val_x, y, str(val or '').strip())
        y -= row_step

    # Place / Date (left) and CONTROLLER OF EXAMINATION (right)
    y -= 2.0 * mm
    c.setFont('Helvetica', 9.0)
    c.drawString(lbl_x, y, 'Place :')
    y -= 6.8 * mm
    c.drawString(lbl_x, y, f'Date  :   {today_dmy}')

    coe_x = right_x - 42 * mm
    c.setFont('Helvetica', 10.2)
    c.drawCentredString(coe_x, y + 2.2 * mm, 'CONTROLLER OF EXAMINATION')

    if is_office_copy:
        c.setFont('Helvetica-Bold', 9.2)
        c.drawCentredString(coe_x + 4 * mm, y - 5.2 * mm, '(Office copy)')
    else:
        # Student Copy Note (wording matches live Crystal Report)
        y -= 9.0 * mm
        c.setFont('Helvetica-Bold', 8.8)
        c.drawString(lbl_x + 1 * mm, y, 'Note:')
        c.setFont('Helvetica', 8.5)
        c.drawString(lbl_x + 12 * mm, y, 'Please Check spellings if there is any error, report it to the office immediately and return the original')
        c.drawString(lbl_x + 12 * mm, y - 4.3 * mm, 'enrollment certificate along with Xth Marksheet Photocopy.')


def generate_admission_certificate_pdf(students, issue_date=None):
    """
    Generate Official CCS HAU Admission Certificate PDF (Student Copy + Office Copy per page).
    Matches live SMS_ADMCertificate_Rpt.aspx bit-by-bit.
    Returns BytesIO buffer.
    """
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle('CCS HAU - Admission Certificate')

    logo_reader = _load_logo_reader()
    today_dmy = issue_date or datetime.now().strftime('%d/%m/%Y')

    for idx, stu in enumerate(students):
        if idx > 0:
            c.showPage()

        # Top Half: Student Copy
        _draw_admission_cert_half(c, page_w, page_h - 14 * mm, stu, today_dmy, logo_reader, is_office_copy=False)

        # Dotted separation line in middle of page
        mid_y = page_h / 2.0 + 4 * mm
        c.saveState()
        c.setStrokeColor(colors.HexColor('#666666'))
        c.setDash(2, 2.5)
        c.setLineWidth(0.6)
        c.line(8 * mm, mid_y, page_w - 8 * mm, mid_y)
        c.restoreState()

        # Bottom Half: Office Copy
        _draw_admission_cert_half(c, page_w, mid_y - 6 * mm, stu, today_dmy, logo_reader, is_office_copy=True)

    c.save()
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# 2 & 3. PROVISIONAL DEGREE CERTIFICATE (UG & PG)
# ---------------------------------------------------------------------------

def _draw_ug_pdc_page(c, page_w, page_h, stu, serial_str, month_year, date_str, logo_reader=None, wm_reader=None, include_header=True):
    """Replicate live UG Provisional Degree Certificate (with optional university header/logo/watermark for plain paper)."""
    margin_l = 15 * mm
    margin_r = 15 * mm
    body_w = page_w - margin_l - margin_r

    enr = str(stu.get('enrollmentno') or '').strip()
    fullname = xml_escape(str(stu.get('fullname') or '').strip())
    fname = xml_escape(str(stu.get('fname') or '').strip())
    mname = xml_escape(str(stu.get('mname') or '').strip())
    deg_desc = xml_escape(str(stu.get('degree_desc') or stu.get('degreename') or '').strip())
    my_clean = xml_escape(str(month_year or stu.get('log_month_year') or '').strip().rstrip('.'))

    gw = _gender_words(stu.get('gender'))
    ogpa_t = _trunc2(_effective_ogpa(stu))
    pct_t = ogpa_t * 10.0
    division = _ug_pdc_division(ogpa_t)

    # Top row: Serial No (left) & Admission No (right)
    top_y = page_h - 14 * mm
    c.setFillColor(colors.black)
    c.setFont('Times-Roman', 11.5)
    c.drawString(23 * mm, top_y, 'Serial No')
    c.setFont('Times-Bold', 11.5)
    c.drawString(42 * mm, top_y, serial_str)
    c.drawRightString(page_w - 23 * mm, top_y, f'Admission No {enr}')

    if include_header:
        logo_bottom_y = _draw_pg_branded_header(c, page_w, page_h - 26 * mm, logo_reader)
        # Upper-right disclaimer box positioned cleanly below logo row
        box_w = 66 * mm
        box_h = 18.0 * mm
        box_x = page_w - margin_r - box_w + 2 * mm
        box_y = logo_bottom_y - 14.5 * mm
        title_y = box_y - 12 * mm
        _draw_center_watermark(c, page_w, title_y - 36 * mm, wm_reader, size_mm=76)
    else:
        # Pre-printed letterhead spacing
        box_w = 66 * mm
        box_h = 18.5 * mm
        box_x = page_w - margin_r - box_w + 2 * mm
        box_y = page_h - 62 * mm
        title_y = page_h - 86 * mm

    c.saveState()
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.9)
    c.rect(box_x, box_y, box_w, box_h, stroke=1, fill=0)
    c.restoreState()

    disc_style = ParagraphStyle(
        'UGPdcDisc',
        fontName='Times-Roman',
        fontSize=8.3,
        leading=10.6,
        alignment=TA_JUSTIFY,
        firstLineIndent=3.5 * mm,
        textColor=colors.black,
    )
    disc_text = (
        '"Valid only upto the award of Degree at convocation. '
        'Please insist upon production of Degree after one year of the date of issue of '
        'this Provisional Degree Certificate."'
    )
    _draw_paragraph(c, disc_text, disc_style, box_x + 2.8 * mm, box_y + box_h - 2.0 * mm, box_w - 5.6 * mm)

    # Title
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 14.5)
    c.drawCentredString(page_w / 2.0, title_y, 'Provisional Degree Certificate')

    # Body Paragraph 1 & 2
    body_style = ParagraphStyle(
        'UGPdcBody',
        fontName='Times-Roman',
        fontSize=12.0,
        leading=21.5,
        alignment=TA_JUSTIFY,
        firstLineIndent=15 * mm,
        textColor=colors.black,
    )
    month_part = f'<b>{my_clean}.</b>' if my_clean else '<b>__________.</b>'
    p1_html = (
        f'This is to certify that <b>{fullname}</b> {gw["child"]} of Shri '
        f'<b>{fname}</b> and Smt. <b>{mname}</b> has successfully completed the '
        f'graduation requirements for the Degree of <b>{deg_desc}</b> of this '
        f'University in the month of {month_part}'
    )
    y_after_p1 = _draw_paragraph(c, p1_html, body_style, margin_l, title_y - 10 * mm, body_w)

    p2_html = (
        f'{gw["Poss"]} overall grade point average is <b>{ogpa_t:.2f}</b> (10.00 basis) '
        f'which is equivalent to <b>{pct_t:.2f}</b> percent marks ({division}) .'
    )
    y_after_p2 = _draw_paragraph(c, p2_html, body_style, margin_l, y_after_p1 - 4.5 * mm, body_w)

    # Footer: Hisar / Dated : (left) and Assistant Registrar (Acad.) (right)
    foot_y = y_after_p2 - 22 * mm
    c.setFont('Times-Bold', 11.2)
    c.drawString(margin_l, foot_y, 'Hisar')
    c.drawString(margin_l, foot_y - 6.5 * mm, 'Dated :')
    c.drawString(margin_l + 17 * mm, foot_y - 6.5 * mm, date_str)
    c.drawRightString(page_w - margin_r - 2 * mm, foot_y - 6.5 * mm, 'Assistant Registrar (Acad.)')


def _draw_pg_pdc_page(c, page_w, page_h, stu, serial_str, month_year, date_str, logo_reader, wm_reader):
    """Replicate live PG Provisional Degree Certificate bit-by-bit (with green header, emblem, watermark & blue disclaimer box)."""
    margin_l = 22 * mm
    margin_r = 18 * mm
    body_w = page_w - margin_l - margin_r

    enr = str(stu.get('enrollmentno') or '').strip()
    fullname = xml_escape(str(stu.get('fullname') or '').strip())
    fname = xml_escape(str(stu.get('fname') or '').strip())
    mname = xml_escape(str(stu.get('mname') or '').strip())
    deg_desc = xml_escape(str(stu.get('degree_desc') or stu.get('degreename') or '').strip())
    branch = xml_escape(str(stu.get('Branchname') or '').strip())
    my_clean = xml_escape(str(month_year or stu.get('log_month_year') or '').strip().rstrip('.'))

    gw = _gender_words(stu.get('gender'))
    ogpa_t = _trunc2(_effective_ogpa(stu))
    obt_marks = stu.get('overall_obt_marks')
    max_marks = stu.get('overall_max_marks')

    # Top row: Serial No. & Admission No.
    top_y = page_h - 13 * mm
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 11.0)
    c.drawString(margin_l, top_y, f'Serial No.   {serial_str}')
    c.drawRightString(page_w - margin_r - 5 * mm, top_y, f'Admission No.   {enr}')

    # University Green Header + Centered Emblem
    logo_bottom_y = _draw_pg_branded_header(c, page_w, page_h - 27 * mm, logo_reader)

    # Title
    title_y = logo_bottom_y - 12 * mm
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 14.0)
    c.drawCentredString(page_w / 2.0, title_y, 'PROVISIONAL DEGREE CERTIFICATE')

    # Faded circular watermark centered behind the body paragraphs
    _draw_center_watermark(c, page_w, title_y - 44 * mm, wm_reader, size_mm=78)

    # Body Paragraph 1 & 2 (Times-Italic prose with upright Times-Bold variables)
    body_style = ParagraphStyle(
        'PGPdcBody',
        fontName='Times-Italic',
        fontSize=12.5,
        leading=22.5,
        alignment=TA_JUSTIFY,
        textColor=colors.black,
    )
    disc_clause = f' in the discipline of <font name="Times-Bold">{branch}</font>' if branch else ''
    in_month = f' in <font name="Times-Bold">{my_clean}</font>.' if my_clean else ' in .'

    p1_html = (
        f'It is certified that <font name="Times-Bold">{fullname}</font> {gw["child"]} of Shri '
        f'<font name="Times-Bold">{fname}</font> and Smt. <font name="Times-Bold">{mname}</font> '
        f'has successfully completed the requirements of course work and thesis for the Degree of '
        f'<font name="Times-Bold">{deg_desc}</font>{disc_clause}{in_month}'
    )
    y_after_p1 = _draw_paragraph(c, p1_html, body_style, margin_l, title_y - 13 * mm, body_w)

    if ogpa_t > 0:
        pct_t = ogpa_t * 10.0
        div_html = _pg_division_html(ogpa_t, is_ogpa=True)
        p2_html = (
            f'{gw["Poss"]} Overall Grade Point Average is <font name="Times-Bold">{ogpa_t:.2f}</font> '
            f'(10.00 basis), which is equivalent to <font name="Times-Bold">{pct_t:.2f} %</font> '
            f'marks <font name="Times-Bold">({div_html}).</font>'
        )
    elif obt_marks and max_marks:
        pct_m = (float(obt_marks) / float(max_marks)) * 100.0 if float(max_marks) > 0 else 0.0
        div_html = _pg_division_html(pct_m, is_ogpa=False)
        p2_html = (
            f'{gw["Poss"]} total marks obtained are <font name="Times-Bold">{int(round(float(obt_marks)))}</font> '
            f'out of <font name="Times-Bold">{int(round(float(max_marks)))}</font>, which is equivalent to '
            f'<font name="Times-Bold">{pct_m:.2f} %</font> marks <font name="Times-Bold">({div_html}).</font>'
        )
    else:
        p2_html = (
            f'{gw["Poss"]} Overall Grade Point Average is <font name="Times-Bold">0.00</font> '
            f'(10.00 basis), which is equivalent to <font name="Times-Bold">0.00 %</font> '
            f'marks <font name="Times-Bold">(2<super>nd</super> Division).</font>'
        )
    y_after_p2 = _draw_paragraph(c, p2_html, body_style, margin_l, y_after_p1 - 3.5 * mm, body_w)

    # Footer: Place / Dated (left) & Assistant Registrar (PGS) (right)
    foot_y = min(y_after_p2 - 28 * mm, page_h - 170 * mm)
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 11.2)
    c.drawString(margin_l + 2 * mm, foot_y, 'Place:')
    c.drawString(margin_l + 20 * mm, foot_y, 'Hisar (India)')
    c.drawString(margin_l + 2 * mm, foot_y - 7.5 * mm, 'Dated :')
    c.drawString(margin_l + 20 * mm, foot_y - 7.5 * mm, date_str)
    c.drawRightString(page_w - margin_r - 12 * mm, foot_y - 7.5 * mm, 'Assistant Registrar (PGS)')

    # Bottom-left blue disclaimer box
    box_w = 92 * mm
    box_h = 8.8 * mm
    box_x = margin_l + 2 * mm
    box_y = foot_y - 18.5 * mm
    c.saveState()
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    c.rect(box_x, box_y, box_w, box_h, stroke=1, fill=0)
    c.restoreState()

    disc_style = ParagraphStyle(
        'PGPdcDisc',
        fontName='Times-Roman',
        fontSize=7.2,
        leading=9.2,
        alignment=TA_JUSTIFY,
        textColor=DISCLAIMER_BLUE,
    )
    disc_text = (
        '"Valid only upto the award of Degree at convocation.Please insist upon production of '
        'Degree after one year of the date of issue of this Provisional Degree Certificate."'
    )
    _draw_paragraph(c, disc_text, disc_style, box_x + 1.4 * mm, box_y + box_h - 1.2 * mm, box_w - 2.8 * mm)


def generate_provisional_degree_cert_pdf(students, level='UG', month_year='', start_serial='', issue_date=None, include_header=True):
    """Generate Official UG or PG Provisional Degree Certificate PDF (1 student per A4 page)."""
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    is_pg = (str(level or 'UG').upper() == 'PG')
    c.setTitle(f'CCS HAU - Provisional Degree Certificate ({level})')

    need_brand = is_pg or include_header
    logo_reader = _load_logo_reader() if need_brand else None
    wm_reader = _load_watermark_reader(opacity=0.22) if need_brand else None

    for idx, stu in enumerate(students):
        if idx > 0:
            c.showPage()
        date_str = _fmt_dot_date(issue_date, student=stu, prefer_log_date=False)
        ser = _next_serial(start_serial, idx, pad_width=(5 if is_pg else 4), fallback=stu.get('log_serial_no') or '')
        if is_pg:
            _draw_pg_pdc_page(c, page_w, page_h, stu, ser, month_year, date_str, logo_reader, wm_reader)
        else:
            _draw_ug_pdc_page(c, page_w, page_h, stu, ser, month_year, date_str,
                              logo_reader=logo_reader, wm_reader=wm_reader, include_header=include_header)

    c.save()
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# 4 & 5. CHARACTER CERTIFICATE (UG & PG)
# ---------------------------------------------------------------------------

def _draw_ug_char_page(c, page_w, page_h, stu, logo_reader=None, wm_reader=None, include_header=True):
    """Replicate live UG Character Certificate (with optional university header/logo/watermark for plain paper)."""
    margin_l = 15 * mm
    margin_r = 15 * mm
    body_w = page_w - margin_l - margin_r

    enr = xml_escape(str(stu.get('enrollmentno') or '').strip())
    fullname = xml_escape(str(stu.get('fullname') or '').strip())
    fname = xml_escape(str(stu.get('fname') or '').strip())
    mname = xml_escape(str(stu.get('mname') or '').strip())
    deg_desc = xml_escape(str(stu.get('degree_desc') or stu.get('degreename') or '').strip())

    gw = _gender_words(stu.get('gender'))
    ogpa_t = _trunc2(_effective_ogpa(stu))
    pct_t = ogpa_t * 10.0
    division = _ug_char_division(ogpa_t)
    behavior = _behavior_rating(ogpa_t, is_ogpa=True)

    if include_header:
        logo_bottom_y = _draw_pg_branded_header(c, page_w, page_h - 24 * mm, logo_reader)
        ref_y = logo_bottom_y - 10 * mm
        _draw_center_watermark(c, page_w, ref_y - 52 * mm, wm_reader, size_mm=76)
    else:
        # Top letter reference & Dated: (leaves upper ~70mm open for college letterhead)
        ref_y = page_h - 72 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 10.0)
    c.drawString(margin_l - 1 * mm, ref_y, 'No. CAH/A-6/')
    c.drawString(page_w - margin_r - 36 * mm, ref_y, 'Dated:')

    # Centered underlined title
    title_y = ref_y - 14 * mm
    title_text = 'CHARACTER CERTIFICATE'
    c.setFont('Helvetica-Bold', 11.2)
    c.drawCentredString(page_w / 2.0, title_y, title_text)
    tw = c.stringWidth(title_text, 'Helvetica-Bold', 11.2)
    c.setLineWidth(0.9)
    c.line((page_w - tw) / 2.0, title_y - 1.4, (page_w + tw) / 2.0, title_y - 1.4)

    # Body Paragraph 1 & 2
    body_style = ParagraphStyle(
        'UGCharBody',
        fontName='Helvetica',
        fontSize=10.3,
        leading=21.5,
        alignment=TA_JUSTIFY,
        firstLineIndent=25 * mm,
        textColor=colors.black,
    )
    p1_html = (
        f'It is certified that <b>{gw["title"]} {fullname}</b> {gw["child"]} of '
        f'<b>Sh. {fname} and Smt. {mname} Admission No.{enr}</b> has successfully '
        f'completed the {deg_desc} and obtained an Overall Grade Point Average (OGPA) '
        f'<b>{ogpa_t:.2f}</b> (10.00 basis) which is equivalent to <b>{pct_t:.2f} %</b> '
        f'marks <b>({division}).</b>'
    )
    y_after_p1 = _draw_paragraph(c, p1_html, body_style, margin_l, title_y - 12 * mm, body_w)

    p2_html = (
        f'{gw["Poss"]} inter personal/social behavior during stay in the institution remained '
        f'<b>{behavior}.</b> I extend my best wishes for success in future endeavor.'
    )
    y_after_p2 = _draw_paragraph(c, p2_html, body_style, margin_l, y_after_p1 - 4.0 * mm, body_w)

    # Footer
    foot_y = y_after_p2 - 25 * mm
    c.setFont('Helvetica', 10.3)
    c.drawString(margin_l + 9 * mm, foot_y, 'Place:')
    c.drawString(margin_l + 21 * mm, foot_y, 'Hisar')
    c.drawString(margin_l + 9 * mm, foot_y - 7.5 * mm, 'Dated:')

    sig_cx = page_w - margin_r - 30 * mm
    c.setFont('Helvetica-Bold', 10.3)
    c.drawCentredString(sig_cx, foot_y, 'Dean')
    c.setFont('Helvetica', 10.3)
    c.drawCentredString(sig_cx, foot_y - 7.5 * mm, '(With Signature & Stamp)')


def _draw_pg_char_page(c, page_w, page_h, stu, date_str, logo_reader, wm_reader):
    """Replicate live PG Character Certificate bit-by-bit (green header, emblem, watermark, OGPA & MBA marks support)."""
    margin_l = 22 * mm
    margin_r = 20 * mm
    body_w = page_w - margin_l - margin_r

    enr = xml_escape(str(stu.get('enrollmentno') or '').strip())
    fullname = xml_escape(str(stu.get('fullname') or '').strip())
    fname = xml_escape(str(stu.get('fname') or '').strip())
    mname = xml_escape(str(stu.get('mname') or '').strip())
    deg_desc = xml_escape(str(stu.get('degree_desc') or stu.get('degreename') or '').strip())

    gw = _gender_words(stu.get('gender'))
    ogpa_t = _trunc2(_effective_ogpa(stu))
    obt_marks = stu.get('overall_obt_marks')
    max_marks = stu.get('overall_max_marks')

    # University Green Header + Centered Emblem
    logo_bottom_y = _draw_pg_branded_header(c, page_w, page_h - 26 * mm, logo_reader)

    # Title
    title_y = logo_bottom_y - 12 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 16.5)
    c.drawCentredString(page_w / 2.0, title_y, 'CHARACTER CERTIFICATE')

    # Faded circular watermark centered behind the body
    _draw_center_watermark(c, page_w, title_y - 46 * mm, wm_reader, size_mm=78)

    # Body Paragraph 1 & 2 (Times-Italic prose with upright Times-Bold values)
    body_style = ParagraphStyle(
        'PGCharBody',
        fontName='Times-Italic',
        fontSize=13.5,
        leading=25.5,
        alignment=TA_JUSTIFY,
        textColor=colors.black,
    )

    if obt_marks and max_marks and float(max_marks) > 0 and ogpa_t <= 0:
        pct_val = (float(obt_marks) / float(max_marks)) * 100.0
        div_html = _pg_division_html(pct_val, is_ogpa=False)
        behavior = _behavior_rating(pct_val, is_ogpa=False)
        perf_clause = (
            f'obtained <font name="Times-Bold">{int(round(float(obt_marks)))}</font> '
            f'marks out of <font name="Times-Bold">{int(round(float(max_marks)))}</font> '
            f'in <font name="Times-Bold">({div_html}).</font>'
        )
    else:
        pct_val = ogpa_t * 10.0
        div_html = _pg_division_html(ogpa_t, is_ogpa=True)
        behavior = _behavior_rating(ogpa_t, is_ogpa=True)
        perf_clause = (
            f'obtained an Overall Grade Point Average (OGPA) '
            f'<font name="Times-Bold">{ogpa_t:.2f}</font> (10.00 basis) which is equivalent to '
            f'<font name="Times-Bold">{pct_val:.2f} %</font> marks in '
            f'<font name="Times-Bold">({div_html}).</font>'
        )

    p1_html = (
        f'It is certified that <font name="Times-Bold">{fullname}</font> {gw["child"]} of Shri. '
        f'<font name="Times-Bold">{fname}</font> and Smt. <font name="Times-Bold">{mname},</font> '
        f'Admission No. <font name="Times-Bold">{enr}</font> has successfully completed the '
        f'<font name="Times-Bold">{deg_desc}</font> programme and {perf_clause}'
    )
    y_after_p1 = _draw_paragraph(c, p1_html, body_style, margin_l, title_y - 12 * mm, body_w)

    p2_html = (
        f'{gw["Poss"]} inter personal/social behavior during stay in the institution remained as '
        f'<font name="Times-Bold">{behavior}.</font> I extend my best wishes for success in future endeavor.'
    )
    y_after_p2 = _draw_paragraph(c, p2_html, body_style, margin_l, y_after_p1 - 4.0 * mm, body_w)

    # Footer
    foot_y = min(y_after_p2 - 28 * mm, page_h - 190 * mm)
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 11.2)
    c.drawString(margin_l + 1 * mm, foot_y, 'Place:')
    c.drawString(margin_l + 16 * mm, foot_y, 'Hisar (India)')
    c.drawString(margin_l + 1 * mm, foot_y - 7.0 * mm, 'Dated:')
    c.drawString(margin_l + 16 * mm, foot_y - 7.0 * mm, date_str)
    c.drawRightString(page_w - margin_r - 2 * mm, foot_y - 5.5 * mm, 'Dean, Postgraduate Studies')


def generate_character_cert_pdf(students, level='UG', issue_date=None, include_header=True):
    """Generate Official UG or PG Character Certificate PDF (1 student per A4 page)."""
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    is_pg = (str(level or 'UG').upper() == 'PG')
    c.setTitle(f'CCS HAU - Character Certificate ({level})')

    need_brand = is_pg or include_header
    logo_reader = _load_logo_reader() if need_brand else None
    wm_reader = _load_watermark_reader(opacity=0.22) if need_brand else None

    for idx, stu in enumerate(students):
        if idx > 0:
            c.showPage()
        if is_pg:
            date_str = _fmt_dot_date(issue_date, student=stu, prefer_log_date=False)
            _draw_pg_char_page(c, page_w, page_h, stu, date_str, logo_reader, wm_reader)
        else:
            _draw_ug_char_page(c, page_w, page_h, stu,
                               logo_reader=logo_reader, wm_reader=wm_reader, include_header=include_header)

    c.save()
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# 6. MIGRATION CERTIFICATE (UG & PG)
# ---------------------------------------------------------------------------

def generate_migration_cert_pdf(students, level='UG', month_year='', start_serial='', issue_date=None, include_header=True):
    """Generate Official UG or PG Migration Certificate PDF (1 student per A4 page)."""
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    is_pg = (str(level or 'UG').upper() == 'PG')
    c.setTitle(f'CCS HAU - Migration Certificate ({level})')

    margin_l = 16 * mm
    margin_r = 16 * mm
    body_w = page_w - margin_l - margin_r
    signatory = 'Assistant Registrar (PGS)' if is_pg else 'Assistant Registrar (Acad.)'
    logo_reader = _load_logo_reader() if include_header else None
    wm_reader = _load_watermark_reader(opacity=0.22) if include_header else None

    body_style = ParagraphStyle(
        'MigrationBody',
        fontName='Times-Roman',
        fontSize=12.5,
        leading=25.0,
        alignment=TA_JUSTIFY,
        textColor=colors.black,
    )

    for idx, stu in enumerate(students):
        if idx > 0:
            c.showPage()

        date_str = _fmt_dot_date(issue_date, student=stu, prefer_log_date=True)
        ser = _next_serial(start_serial, idx, pad_width=4, fallback=stu.get('log_serial_no') or '')
        enr = xml_escape(str(stu.get('enrollmentno') or '').strip())
        fullname = xml_escape(str(stu.get('fullname') or '').strip())
        fname = xml_escape(str(stu.get('fname') or '').strip())
        mname = xml_escape(str(stu.get('mname') or '').strip())
        deg_desc = xml_escape(str(stu.get('degree_desc') or stu.get('degreename') or '').strip())
        my_clean = xml_escape(str(month_year or stu.get('log_month_year') or '').strip().rstrip('.'))
        gw = _gender_words(stu.get('gender'))

        # Top-Left Serial No.
        c.setFillColor(colors.black)
        c.setFont('Times-Bold', 11.0)
        c.drawString(margin_l, page_h - 11 * mm, 'Serial No.')
        c.drawString(margin_l + 18 * mm, page_h - 11 * mm, ser)

        if include_header:
            logo_bottom_y = _draw_pg_branded_header(c, page_w, page_h - 24 * mm, logo_reader)
            title_y = logo_bottom_y - 12 * mm
            _draw_center_watermark(c, page_w, title_y - 36 * mm, wm_reader, size_mm=76)
        else:
            title_y = page_h - 60 * mm

        # Centered Title
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 14.5)
        c.drawCentredString(page_w / 2.0, title_y, 'MIGRATION CERTIFICATE')

        # Body Paragraph
        held_part = f'<b>{my_clean}.</b>' if my_clean else '<b>__________.</b>'
        body_html = (
            f'<b>{fullname}</b> {gw["child"]} of Sh. <b>{fname}</b> and Smt. <b>{mname}</b> '
            f'Admission No. <b>{enr}</b> is informed that this University has no objection to '
            f'{gw["poss"]} continuing studies at another University. The Examination last passed '
            f'by {gw["obj"]} was <b>{deg_desc}</b> held in {held_part}'
        )
        y_after = _draw_paragraph(c, body_html, body_style, margin_l, title_y - 16 * mm, body_w)

        # Footer
        foot_y = y_after - 34 * mm
        c.setFont('Helvetica-Bold', 10.8)
        c.drawString(margin_l + 5 * mm, foot_y, 'Place:')
        c.drawString(margin_l + 20 * mm, foot_y, 'Hisar')
        c.drawString(margin_l + 5 * mm, foot_y - 7.5 * mm, 'Dated:')
        c.drawString(margin_l + 20 * mm, foot_y - 7.5 * mm, date_str)
        c.drawRightString(page_w - margin_r - 3 * mm, foot_y, signatory)

    c.save()
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# 7. OFFICIAL TRANSCRIPT OF ACADEMIC RECORDS (PG & UG)
# ---------------------------------------------------------------------------

def _load_student_photo_reader(photo_bytes):
    """Safely convert raw SQL Server image/varbinary photo bytes into a ReportLab ImageReader."""
    if not photo_bytes:
        return None
    try:
        raw = bytes(photo_bytes)
        if len(raw) < 32:
            return None
        img = Image.open(io.BytesIO(raw))
        if img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGB')
        out = io.BytesIO()
        img.save(out, format='JPEG', quality=90)
        out.seek(0)
        return ImageReader(out)
    except Exception:
        return None


def _draw_transcript_page_header(c, page_w, page_h, stu, serial_str, logo_reader, wm_reader, photo_reader, compact=False):
    """
    Draw the repeated header block for every page of the Official Transcript of Academic Records.
    When compact=True (auto-selected when student has <= 28 courses), tightens vertical rhythm so
    M.Sc./Ph.D. transcripts fit cleanly on ONE single A4 page with zero overlap.
    """
    # Top-left Sr. No.
    c.setFillColor(colors.black)
    c.setFont('Times-Roman', 9.5)
    sr_y = page_h - (8.5 * mm if compact else 11.5 * mm)
    c.drawString(14 * mm, sr_y, 'Sr. No.')
    c.setFont('Times-Bold', 10.0)
    c.drawString(26 * mm, sr_y, serial_str)

    # Green University Header + Emblem
    cx = page_w / 2.0
    hdr_y = page_h - (14.5 * mm if compact else 20.5 * mm)
    c.setFillColor(HAU_GREEN)
    c.setFont('Helvetica-Bold', 14.5 if compact else 15.5)
    c.drawCentredString(cx, hdr_y, 'CHAUDHARY CHARAN SINGH')
    c.drawCentredString(cx, hdr_y - (5.6 * mm if compact else 6.6 * mm), 'HARYANA AGRICULTURAL UNIVERSITY, HISAR')

    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 9.5 if compact else 10.0)
    c.drawCentredString(cx, hdr_y - (10.2 * mm if compact else 12.2 * mm), '(Established by Parliament Act No. 16 of 1970)')

    logo_size = 19.5 * mm if compact else 25 * mm
    logo_top = hdr_y - (12.2 * mm if compact else 15.5 * mm)
    if logo_reader:
        try:
            c.drawImage(
                logo_reader,
                cx - logo_size / 2.0,
                logo_top - logo_size,
                width=logo_size,
                height=logo_size,
                mask='auto',
                preserveAspectRatio=True,
            )
        except Exception:
            pass

    # Top-Right Student Photo (or 'NO IMAGE AVAILABLE' box)
    ph_w = 22.5 * mm if compact else 28 * mm
    ph_h = 26.5 * mm if compact else 33 * mm
    ph_x = page_w - (31 * mm if compact else 38 * mm)
    ph_y = logo_top - ph_h + (2.0 * mm if compact else 1.0 * mm)
    if photo_reader:
        try:
            c.drawImage(photo_reader, ph_x, ph_y, width=ph_w, height=ph_h, preserveAspectRatio=False)
        except Exception:
            photo_reader = None
    if not photo_reader:
        c.saveState()
        c.setStrokeColor(colors.HexColor('#5F8FA3'))
        c.setLineWidth(1.0)
        c.rect(ph_x, ph_y, ph_w, ph_h, stroke=1, fill=0)
        c.setFillColor(colors.HexColor('#666666'))
        c.setFont('Helvetica-BoldOblique', 8.8 if compact else 10.5)
        c.drawCentredString(ph_x + ph_w / 2.0, ph_y + ph_h / 2.0 + 2.0 * mm, 'NO IMAGE')
        c.drawCentredString(ph_x + ph_w / 2.0, ph_y + ph_h / 2.0 - 3.2 * mm, 'AVAILABLE')
        c.restoreState()

    # Subtitle
    sub_y = logo_top - logo_size - (5.5 * mm if compact else 9.5 * mm)
    c.setFillColor(colors.black)
    c.setFont('Times-Bold', 12.2 if compact else 13.0)
    c.drawCentredString(cx, sub_y, 'Transcript of Academic Records')

    # Student Metadata Grid (2 columns)
    enr = str(stu.get('enrollmentno') or '').strip()
    fullname = str(stu.get('fullname') or '').strip()
    g_raw = str(stu.get('gender') or '').strip().upper()
    gender_disp = 'Female' if g_raw in ('F', 'FEMALE') else 'Male'
    fname = str(stu.get('fname') or '').strip()
    mname = str(stu.get('mname') or '').strip()
    college = str(stu.get('collegename') or '').strip()
    programme = str(stu.get('degree_desc') or stu.get('degreename') or '').strip()
    dept = str(stu.get('department_name') or stu.get('Branchname') or '').strip()
    major = str(stu.get('major_field') or stu.get('Branchname') or '').strip()
    minor = str(stu.get('minor_field') or '').strip()
    thesis = str(stu.get('thesis_title') or '').strip()

    left_rows = [
        ('Admission No.', enr),
        ('Name', fullname),
        ('Gender', gender_disp),
        ("Father 's Name", f'Sh. {fname}' if fname else ''),
        ("Mother 's Name", f'Smt. {mname}' if mname else ''),
    ]
    right_rows = [
        ('College', college),
        ('Programme', programme),
        ('Department', dept),
        ('Major Field', major),
        ('Minor Field', minor),
    ]

    y = sub_y - (5.8 * mm if compact else 8.5 * mm)
    row_h = 4.0 * mm if compact else 4.9 * mm
    lbl_fs = 8.4 if compact else 9.0
    val_fs = 8.0 if compact else 8.5
    for (llbl, lval), (rlbl, rval) in zip(left_rows, right_rows):
        c.setFont('Times-Roman', lbl_fs)
        c.drawString(12 * mm, y, llbl)
        c.drawString(39 * mm, y, ':')
        c.setFont('Helvetica-Bold', val_fs)
        c.drawString(42 * mm, y, lval[:45])

        c.setFont('Times-Roman', lbl_fs)
        c.drawString(101 * mm, y, rlbl)
        c.drawString(120 * mm, y, ':')
        c.setFont('Helvetica-Bold', val_fs)
        c.drawString(122.5 * mm, y, rval[:48])
        y -= row_h

    # Title of Thesis row
    y -= (0.8 * mm if compact else 1.8 * mm)
    c.setFont('Helvetica-Bold', 8.1 if compact else 8.6)
    c.drawString(12 * mm, y, 'Title of Thesis')
    if thesis:
        th_style = ParagraphStyle(
            'TranscriptThesis',
            fontName='Helvetica-Bold',
            fontSize=7.9 if compact else 8.4,
            leading=9.4 if compact else 10.5,
            alignment=TA_LEFT,
            textColor=colors.black,
        )
        thesis_bottom = _draw_paragraph(c, xml_escape(thesis), th_style, 42 * mm, y + 2.6 * mm, 158 * mm) - 1.5 * mm
    else:
        thesis_bottom = y - 2.0 * mm

    # Table Header Bar
    hdr_top = thesis_bottom - (1.2 * mm if compact else 2.5 * mm)
    hdr_bot = hdr_top - (8.8 * mm if compact else 10.5 * mm)
    c.saveState()
    c.setStrokeColor(colors.black)
    c.setLineWidth(1.0)
    c.line(8 * mm, hdr_top, page_w - 8 * mm, hdr_top)
    c.line(8 * mm, hdr_bot, page_w - 8 * mm, hdr_bot)
    c.restoreState()

    th_y1 = hdr_top - (3.4 * mm if compact else 4.0 * mm)
    th_y2 = hdr_top - (7.0 * mm if compact else 8.2 * mm)
    c.setFont('Times-Bold', 8.5 if compact else 9.0)
    c.drawCentredString(20.5 * mm, th_y1, 'Semester')
    c.drawCentredString(20.5 * mm, th_y2, 'and Session')
    c.drawCentredString(72.0 * mm, th_y1, 'Title of Course')
    c.drawCentredString(125.0 * mm, th_y1, 'Course No.')
    c.drawCentredString(147.0 * mm, th_y1, 'Credit')
    c.drawCentredString(147.0 * mm, th_y2, 'Hours')
    c.drawCentredString(163.0 * mm, th_y1, 'Grade')
    c.drawCentredString(179.5 * mm, th_y1, 'Credit')
    c.drawCentredString(179.5 * mm, th_y2, 'Points')
    c.drawCentredString(194.5 * mm, th_y1, 'Standing')

    # Faded circular watermark centered behind the table body
    _draw_center_watermark(c, page_w, hdr_bot - 52 * mm, wm_reader, size_mm=78)

    return hdr_bot - (2.4 * mm if compact else 3.5 * mm)


def generate_transcript_pdf(students_with_courses, level='PG', start_serial='', issue_date=None):
    """
    Generate Official CCS HAU Transcript of Academic Records PDF.
    Matches live PG Transcript PDFs (2023A23M & 2019A46D) bit-by-bit, and auto-compacts
    vertical rhythm so standard PG transcripts (<= 26 courses) fit cleanly on ONE single A4 page.
    """
    buf = io.BytesIO()
    page_w, page_h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    is_pg = (str(level or 'PG').upper() == 'PG')
    c.setTitle(f'CCS HAU - Transcript of Academic Records ({level})')

    logo_reader = _load_logo_reader()
    wm_reader = _load_watermark_reader(opacity=0.22)
    signatory = 'Assistant Registrar (PGS)' if is_pg else 'Assistant Registrar (Acad.)'

    for stu_idx, stu in enumerate(students_with_courses):
        if stu_idx > 0:
            c.showPage()

        courses = stu.get('courses') or []
        # Auto-fit onto 1 single A4 page when <= 28 courses (standard M.Sc./Ph.D. transcripts)
        compact = (len(courses) <= 28)
        ultra = (len(courses) >= 20 and len(courses) <= 28)

        row_fs = 7.2 if ultra else (7.6 if compact else 8.0)
        row_lead = 8.4 if ultra else (9.1 if compact else 10.0)
        row_pad = 1.0 * mm if ultra else (1.4 * mm if compact else 2.2 * mm)
        min_row_h = 3.5 * mm if ultra else (3.9 * mm if compact else 4.2 * mm)
        bottom_limit = 11 * mm if compact else 20 * mm

        title_style = ParagraphStyle(
            'TransCourseTitle',
            fontName='Helvetica-Bold',
            fontSize=row_fs,
            leading=row_lead,
            alignment=TA_LEFT,
            textColor=colors.black,
        )
        code_style = ParagraphStyle(
            'TransCourseCode',
            fontName='Helvetica-Bold',
            fontSize=row_fs,
            leading=row_lead,
            alignment=TA_LEFT,
            textColor=colors.black,
        )
        summary_style = ParagraphStyle(
            'TransSummary',
            fontName='Times-Roman',
            fontSize=9.0 if compact else 9.6,
            leading=11.8 if compact else 13.2,
            alignment=TA_LEFT,
            textColor=colors.black,
        )

        ser = _next_serial(start_serial, stu_idx, pad_width=4, fallback=stu.get('log_serial_no') or '')
        date_str = _fmt_dot_date(issue_date, student=stu, prefer_log_date=False)
        photo_reader = _load_student_photo_reader(stu.get('photoimage'))

        y = _draw_transcript_page_header(c, page_w, page_h, stu, ser, logo_reader, wm_reader, photo_reader, compact=compact)

        # Group courses by (session_order, session_name) -> (semester_order, semester_roman)
        sessions_ordered = []
        sess_map = {}
        for cr in courses:
            s_name = str(cr.get('sessionname') or '').strip()
            s_ord = int(cr.get('sessionorder') or 0)
            s_key = (s_ord, s_name)
            if s_key not in sess_map:
                sess_map[s_key] = {}
                sessions_ordered.append(s_key)
            sem_ord = int(cr.get('semesterorder') or 0)
            if is_pg:
                sem_label = 'I' if (sem_ord % 2 == 1) else 'II'
            else:
                sem_label = str(cr.get('semester_roman') or '').strip() or ('I' if sem_ord % 2 == 1 else 'II')
            sem_key = (sem_ord, sem_label)
            sess_map[s_key].setdefault(sem_key, []).append(cr)

        # Render grouped rows
        for s_key in sessions_ordered:
            _, s_name = s_key
            if y < bottom_limit + 12 * mm:
                c.showPage()
                y = _draw_transcript_page_header(c, page_w, page_h, stu, ser, logo_reader, wm_reader, photo_reader, compact=compact)

            # Academic Session heading (underlined bold)
            c.setFillColor(colors.black)
            c.setFont('Helvetica-Bold', 7.8 if compact else 8.4)
            c.drawString(12 * mm, y - 1.5 * mm, s_name)
            sw = c.stringWidth(s_name, 'Helvetica-Bold', 7.8 if compact else 8.4)
            c.setLineWidth(0.7)
            c.line(12 * mm, y - 2.3 * mm, 12 * mm + sw, y - 2.3 * mm)
            y -= (4.0 * mm if ultra else (4.6 * mm if compact else 5.2 * mm))

            for sem_key in sorted(sess_map[s_key].keys()):
                _, sem_label = sem_key
                sem_courses = sess_map[s_key][sem_key]
                sem_passed = all((cr.get('ispassed') is not False) for cr in sem_courses)
                standing_str = 'GOOD' if sem_passed else 'PROBATION'

                for c_idx, cr in enumerate(sem_courses):
                    cname = xml_escape(str(cr.get('coursename') or '').strip())
                    ccode = xml_escape(str(cr.get('coursecode') or '').strip())
                    cr_th = int(cr.get('crhrth') or 0)
                    cr_pr = int(cr.get('crhrpr') or 0)
                    crhr_str = f'{cr_th}+{cr_pr}'

                    grade_str = str(cr.get('marksgrade') or '').strip()
                    cp_val = cr.get('CP')
                    gp_val = cr.get('gp')
                    if grade_str:
                        disp_grade = grade_str
                        disp_cp = '-'
                    elif cp_val is None:
                        disp_grade = 'S' if (cr.get('ispassed') is not False) else 'US'
                        disp_cp = '-'
                    else:
                        disp_grade = f'{float(gp_val or 0.0):.1f}'
                        disp_cp = f'{float(cp_val):.1f}'

                    p_title = Paragraph(cname, title_style)
                    _, h_title = p_title.wrap(79 * mm, 80 * mm)
                    p_code = Paragraph(ccode, code_style)
                    _, h_code = p_code.wrap(24 * mm, 80 * mm)
                    row_height = max(h_title, h_code, min_row_h) + row_pad

                    if y - row_height < bottom_limit:
                        c.showPage()
                        y = _draw_transcript_page_header(c, page_w, page_h, stu, ser, logo_reader, wm_reader, photo_reader, compact=compact)

                    baseline_y = y - (2.6 * mm if compact else 3.0 * mm)
                    if c_idx == 0:
                        c.setFont('Helvetica-Bold', row_fs)
                        c.drawCentredString(20.5 * mm, baseline_y, sem_label)

                    p_title.drawOn(c, 33 * mm, y - h_title)
                    p_code.drawOn(c, 114 * mm, y - h_code)

                    c.setFont('Helvetica-Bold', row_fs)
                    c.drawCentredString(147.0 * mm, baseline_y, crhr_str)
                    c.drawCentredString(163.0 * mm, baseline_y, disp_grade)
                    c.drawCentredString(179.5 * mm, baseline_y, disp_cp)

                    if c_idx == 0:
                        c.drawCentredString(194.5 * mm, baseline_y, standing_str)

                    y -= row_height

                y -= (1.4 * mm if ultra else (2.0 * mm if compact else 2.8 * mm))
            y -= (1.0 * mm if ultra else (1.5 * mm if compact else 2.2 * mm))

        # Compute totals (prefer final-semester Overall_CrHr / Overall_CreditPoint / Overall_CrHr_Research from DB; fallback to sum)
        total_crhr = int(stu.get('overall_crhr') or 0)
        total_cp = float(stu.get('overall_cp') or 0.0)
        total_res_crhr = int(stu.get('overall_research_crhr') or 0)
        if total_crhr <= 0 and courses:
            for cr in courses:
                if cr.get('CP') is not None:
                    total_crhr += int(cr.get('crhrth') or 0) + int(cr.get('crhrpr') or 0)
                    total_cp += float(cr.get('CP') or 0.0)
                elif cr.get('marksgrade') == 'S' or (cr.get('ithgradeid') == 1):
                    total_res_crhr += int(cr.get('crhrth') or 0) + int(cr.get('crhrpr') or 0)

        ogpa_raw = _effective_ogpa(stu)
        if ogpa_raw <= 0 and total_crhr > 0:
            ogpa_raw = total_cp / float(total_crhr)
        ogpa_disp = round(ogpa_raw, 2)
        pct_disp = ogpa_disp * 10.0
        div_html = _pg_division_html(ogpa_disp, is_ogpa=True)

        # Ensure enough room for Totals + OGPA + Footer (~34mm compact, ~44mm standard)
        need_footer_h = 33 * mm if compact else 44 * mm
        if y < bottom_limit + need_footer_h:
            c.showPage()
            y = _draw_transcript_page_header(c, page_w, page_h, stu, ser, logo_reader, wm_reader, photo_reader, compact=compact)

        # Totals block (right half rules starting at x=107mm)
        rule_x1 = 107 * mm
        rule_x2 = page_w - 6 * mm
        tot_fs = 9.0 if compact else 9.8
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.9)
        c.line(rule_x1, y, rule_x2, y)
        y -= (3.8 * mm if compact else 4.5 * mm)

        c.setFont('Times-Roman', tot_fs)
        c.drawString(rule_x1, y, 'Total')
        c.setFont('Times-Bold', tot_fs)
        c.drawCentredString(147.0 * mm, y, str(total_crhr))
        c.drawCentredString(179.5 * mm, y, f'{total_cp:.1f}')

        y -= (1.6 * mm if compact else 2.0 * mm)
        c.line(rule_x1, y, rule_x2, y)

        if total_res_crhr > 0:
            y -= (3.8 * mm if compact else 4.5 * mm)
            c.setFont('Times-Roman', tot_fs)
            c.drawString(rule_x1, y, 'Total Research Credit Hours')
            c.setFont('Times-Bold', tot_fs)
            c.drawCentredString(163.0 * mm, y, str(total_res_crhr))
            y -= (1.6 * mm if compact else 2.0 * mm)
            c.line(rule_x1, y, rule_x2, y)
        c.restoreState()

        # OVERALL GRADE POINT AVERAGE summary
        y -= (1.8 * mm if compact else 2.5 * mm)
        sum_html = (
            f'OVERALL GRADE POINT AVERAGE = <b>{ogpa_disp:.2f}</b> &nbsp; (10.00) basis,<br/>'
            f'which is equivalent to <u><b>{pct_disp:.2f}</b></u> &nbsp; per cent marks. '
            f'<b>({div_html}).</b>'
        )
        y_after_sum = _draw_paragraph(c, sum_html, summary_style, rule_x1 + 2 * mm, y, rule_x2 - rule_x1)

        # Footer: Place / Dated / NB (left) & Assistant Registrar (PGS) (right)
        foot_y = y_after_sum - (6.5 * mm if compact else 10.5 * mm)
        c.setFillColor(colors.black)
        c.setFont('Times-Bold', 9.5 if compact else 10.0)
        c.drawString(16 * mm, foot_y, 'Place :')
        c.drawString(30 * mm, foot_y, 'Hisar (India)')
        c.drawString(16 * mm, foot_y - 4.4 * mm, 'Dated:')
        c.drawString(30 * mm, foot_y - 4.4 * mm, date_str)
        c.setFont('Times-Roman', 7.8)
        c.drawString(16 * mm, foot_y - 8.2 * mm, 'N B - Mode of Grading (see reverse)')

        c.setFont('Times-Bold', 10.0 if compact else 10.5)
        c.drawRightString(page_w - 12 * mm, foot_y - 6.8 * mm, signatory)

    c.save()
    buf.seek(0)
    return buf
