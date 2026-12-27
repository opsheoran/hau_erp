import io
import os
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from app.db import DB
from app.security import safe_str

PAGE_W, PAGE_H = A4  # 595.27 x 841.89 pt
LOGO_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'static', 'images', 'logo.png'))


def _fmt_amt(val):
    try:
        v = float(val or 0)
        return f"{v:,.2f}"
    except Exception:
        return "0.00"


def _fmt_dt(val, fmt='%d/%m/%Y'):
    if not val:
        return ''
    if isinstance(val, datetime):
        return val.strftime(fmt)
    s = str(val).strip()
    return s[:10] if len(s) >= 10 else s


def _draw_wrapped(c, text, x, y, max_w, font='Helvetica', size=10, leading=14, align='left', first_indent=0):
    """Simple word-wrap renderer supporting left/justify alignment; returns final y."""
    c.setFont(font, size)
    words = (text or '').split()
    if not words:
        return y
    lines = []
    cur = []
    avail = max_w - first_indent
    for w in words:
        test = (' '.join(cur + [w])) if cur else w
        if c.stringWidth(test, font, size) <= avail:
            cur.append(w)
        else:
            if cur:
                lines.append(cur)
            cur = [w]
            avail = max_w
    if cur:
        lines.append(cur)

    for idx, line_words in enumerate(lines):
        lx = x + (first_indent if idx == 0 else 0)
        line_w = max_w - (first_indent if idx == 0 else 0)
        if align == 'justify' and idx < len(lines) - 1 and len(line_words) > 1:
            words_w = sum(c.stringWidth(w, font, size) for w in line_words)
            gap = (line_w - words_w) / (len(line_words) - 1)
            cx = lx
            for w in line_words:
                c.drawString(cx, y, w)
                cx += c.stringWidth(w, font, size) + gap
        else:
            c.drawString(lx, y, ' '.join(line_words))
        y -= leading
    return y


def _draw_multiline(c, lines, x, y, font='Helvetica', size=10, leading=13, center_w=None):
    c.setFont(font, size)
    for ln in lines:
        if center_w is not None:
            c.drawCentredString(x + center_w / 2.0, y, ln)
        else:
            c.drawString(x, y, ln)
        y -= leading
    return y


def _draw_cell_text(c, text, x, y_top, w, h, font='Helvetica', size=9, leading=11.5, align='left', valign='top', pad_x=4, pad_y=4):
    """Draw wrapped text clipped neatly inside a table cell."""
    c.setFont(font, size)
    raw_lines = []
    for para in str(text or '').split('\n'):
        words = para.split()
        if not words:
            raw_lines.append('')
            continue
        cur = words[0]
        for wd in words[1:]:
            if c.stringWidth(cur + ' ' + wd, font, size) <= (w - 2 * pad_x):
                cur += ' ' + wd
            else:
                raw_lines.append(cur)
                cur = wd
        raw_lines.append(cur)
    total_h = len(raw_lines) * leading
    if valign == 'middle':
        cy = y_top - (h - total_h) / 2.0 - size + 1.5
    elif valign == 'bottom':
        cy = (y_top - h) + pad_y + (len(raw_lines) - 1) * leading
    else:
        cy = y_top - pad_y - size
    for ln in raw_lines:
        if align == 'center':
            c.drawCentredString(x + w / 2.0, cy, ln)
        elif align == 'right':
            c.drawRightString(x + w - pad_x, cy, ln)
        else:
            c.drawString(x + pad_x, cy, ln)
        cy -= leading


def _draw_photo_box(c, x, y_bottom, w, h, img_bytes=None):
    c.setStrokeColor(colors.black)
    c.setLineWidth(1.0)
    c.rect(x, y_bottom, w, h, stroke=1, fill=0)
    if img_bytes:
        try:
            ir = ImageReader(io.BytesIO(img_bytes))
            c.drawImage(ir, x + 2, y_bottom + 2, width=w - 4, height=h - 4, preserveAspectRatio=True, anchor='c')
        except Exception:
            pass


def fetch_ppo_bundle(emp_id):
    """Fetch complete pensioner, bank, family, revision, salary, and photo records for PPO PEN-10."""
    eid = safe_str(emp_id, 15)
    emp = DB.fetch_one("""
        SELECT E.*,
               ISNULL(DP.description, '') AS dept_name,
               ISNULL(DS.designation, '') AS desg_name,
               ISNULL(B.bankname, '') AS bank_name,
               ISNULL(B.BranchName, '') AS branch_name,
               ISNULL(B.City, '') AS bank_city,
               ISNULL(CO.description, '') AS co_name
        FROM PEN_Employee_Mst E
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN PEN_Bank_Mst B ON E.fk_bankid = B.pk_bankid
        LEFT JOIN SAL_ControllingOffice_Mst CO ON E.fk_Controllid = CO.pk_Controllid
        WHERE E.pk_penempid = ?
    """, [eid])
    if not emp:
        return None

    fam_app = DB.fetch_one("""
        SELECT TOP 1 F.applicantName, F.applicantAddress, F.pension_amt,
               ISNULL(R.Relation_name, '') AS relation_name
        FROM PEN_FamilyPensioner_Details F
        LEFT JOIN Relation_MST R ON F.fk_guardian_Relid = R.Pk_Relid
        WHERE F.fk_empid = ?
    """, [eid]) or {}

    fam_members = DB.fetch_all("""
        SELECT M.membername, M.dob,
               ISNULL(R.Relation_name, ISNULL(M.relationwithpensioner, '')) AS relation_name,
               ISNULL(M.settled_city, '') AS address,
               ISNULL(M.remarks, '') AS remarks
        FROM PEN_FamilyPensioner_Family_Details M
        LEFT JOIN Relation_MST R ON CAST(R.Pk_Relid AS VARCHAR(20)) = M.relationwithpensioner
        WHERE M.fk_penempid = ?
    """, [eid]) or []

    revisions = DB.fetch_all("""
        SELECT TOP 8 promotioncode, dated, newpension, remarks
        FROM Pen_EmpPromotion_detail
        WHERE fk_penempid = ?
        ORDER BY dated ASC
    """, [eid]) or []

    # Joint Photo (11) or Pensioner Photo (1)
    photo_row = DB.fetch_one("""
        SELECT TOP 1 attachment FROM PEN_EmployeeDocument_Details
        WHERE fk_penempid = ? AND fk_doccatid IN (11, 1) AND DATALENGTH(attachment) > 0
        ORDER BY CASE WHEN fk_doccatid = 11 THEN 0 ELSE 1 END
    """, [eid])
    photo_bytes = photo_row['attachment'] if photo_row else None

    return {
        'emp': emp,
        'fam_app': fam_app,
        'fam_members': fam_members,
        'revisions': revisions,
        'photo_bytes': photo_bytes,
    }


def generate_ppo_booklet_pdf(emp_id, portion='PENSIONER'):
    """
    Generate the exact 14-page live CCS HAU PEN-10 Pension Payment Order Booklet PDF.
    portion='PENSIONER' -> PENSIONER'S PORTION (PPO Booklet)
    portion='DISBURSER' -> DISBURSER'S PORTION (PPO Order / Bank Copy)
    """
    bundle = fetch_ppo_bundle(emp_id)
    if not bundle:
        return None
    emp = bundle['emp']
    fam_app = bundle['fam_app']
    fam_members = bundle['fam_members']
    revisions = bundle['revisions']
    photo_bytes = bundle['photo_bytes']

    portion_title = "DISBURSER'S PORTION" if str(portion).upper().startswith('DISB') else "PENSIONER'S PORTION"
    emp_name = (emp.get('empname') or '').strip()
    desg_name = (emp.get('desg_name') or '').strip()
    ppo_no = (emp.get('pension_order_no') or '').strip()
    sr_no = (emp.get('txtPenRegsrno') or '').strip()
    dob_str = _fmt_dt(emp.get('dateofbirth'))
    doj_str = _fmt_dt(emp.get('dateofjoining') or emp.get('dateofappointment'))
    dor_str = _fmt_dt(emp.get('dateofretirement'))
    pen_start_str = _fmt_dt(emp.get('pensionstartdate'))
    today_us = datetime.now().strftime('%m/%d/%Y')

    basic_pen = float(emp.get('pension') or 0)
    res_pen = float(emp.get('residualpension') or 0)
    comm_pct = float(emp.get('commutedpersentage') or 0)
    comm_amt = float(emp.get('commutedamt') or 0)
    avg_emol = float(emp.get('avgemoluments') or 0)
    enh_fp = float(emp.get('familypension') or 0)
    norm_fp = float(emp.get('familypensionafteryears') or 0)
    nqs_yy = float(emp.get('NonQualifyingserviceyy') or 0)
    nqs_mm = float(emp.get('NonQualifyingservicemm') or 0)
    nqs_dd = float(emp.get('NonQualifyingservicedays') or 0)
    qs_yy = int(emp.get('Qualifyingserviceyy') or 0)
    qs_mm = int(emp.get('Qualifyingservicemm') or 0)
    qs_dd = int(emp.get('Qualifyingservicedays') or 0)
    qs_rnd = int(emp.get('QualifyingServiceRound') or 0)

    perm_addr = (emp.get('permanentAddress') or '').strip()
    mobile_no = (emp.get('permanentContactNo') or emp.get('corresContactNo') or '').strip()
    id_mark = (emp.get('identificationmark') or '').strip()
    height = (emp.get('height') or '').strip()
    comm_start_str = _fmt_dt(emp.get('comMaturedStartDate'))
    comm_end_str = _fmt_dt(emp.get('comMaturedDate'))

    bank_name = (emp.get('bank_name') or '').strip()
    branch_name = (emp.get('branch_name') or '').strip()
    if not bank_name or 'SBI' in bank_name.upper():
        bank_line1 = 'STATE BANK OF INDIA'
        bank_line2 = 'H. A. U. Branch, HISAR'
    else:
        bank_line1 = bank_name.upper()
        bank_line2 = branch_name or 'HISAR'

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Pension Payment Order - {emp_name}")
    c.setStrokeColor(colors.black)
    c.setFillColor(colors.black)

    # =====================================================================
    # PAGE 1 — COVER PAGE (PEN-10)
    # =====================================================================
    c.setFont('Helvetica-Bold', 10)
    c.drawString(51, 808, f"Sr. No.   {sr_no}".rstrip())
    c.drawRightString(538, 808, "PEN-10")

    c.setFont('Helvetica-Bold', 12)
    c.drawCentredString(PAGE_W / 2.0 + 6, 780, "CHAUDHARY CHARAN SINGH")
    c.drawCentredString(PAGE_W / 2.0 + 6, 748, "HARYANA AGRICULTURAL UNIVERSITY")
    c.drawCentredString(PAGE_W / 2.0 + 6, 715, "HISAR")

    if os.path.exists(LOGO_PATH):
        try:
            c.drawImage(ImageReader(LOGO_PATH), PAGE_W / 2.0 - 40, 612, width=88, height=88, mask='auto')
        except Exception:
            pass

    c.setFont('Helvetica-Bold', 15.5)
    c.drawCentredString(PAGE_W / 2.0 + 6, 554, "PENSION PAYMENT ORDER")
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(PAGE_W / 2.0 + 6, 524, portion_title)
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(PAGE_W / 2.0 + 6, 496, "(Reference Rule 10, 11 and note there of CRS V.II.)")

    c.setFont('Helvetica-Bold', 10)
    c.drawString(51, 355, f"No.   {ppo_no}".rstrip())
    c.drawString(51, 326, "NAME")
    c.drawString(159, 326, emp_name)
    c.drawString(51, 298, "DESIGNATION")
    c.drawString(159, 298, desg_name)
    c.showPage()

    # =====================================================================
    # PAGE 2 — PAYMENT AUTHORIZATION ORDER
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawString(51, 811, "File No")
    c.drawCentredString(PAGE_W / 2.0 + 4, 743, "(Rubber Stamp of the Office issuing the Pension Payment Order )")

    c.setFont('Helvetica-Bold', 11)
    c.drawCentredString(PAGE_W / 2.0 + 4, 645, "PENSION PAYMENT ORDER")
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(PAGE_W / 2.0 + 4, 630, f"({portion_title})")

    c.setFont('Helvetica', 10)
    c.drawString(51, 545, f"P.P.O No.   {ppo_no}".rstrip())
    c.drawString(375, 545, f"Dated  : {today_us}")
    c.drawCentredString(PAGE_W / 2.0 + 4, 517, "Debit able to CCS HAU Employees Pension Fund")

    body_p2 = (
        f"Until further notice, and on the expiration of every month be pleased to pay "
        f"Shri/Smt./Dr.   {emp_name} the Pension as set out in Part II of this order/Family Pension as set out "
        f"in Part III of this order plus amount of dearness relief as admissible from time to time thereon "
        f"after due identification of the pensioner / family pensioner. The payment should commence "
        f"from {pen_start_str} .The income tax, where deductable should be deducted at source."
    )
    _draw_wrapped(c, body_p2, 51, 463, 502, font='Helvetica', size=10, leading=14.5, align='justify', first_indent=36)
    c.showPage()

    # =====================================================================
    # PAGE 3 — ARREARS, ISSUING AUTHORITY & BANK
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawString(97, 811, f"2.   Arrears of Pension / Family Pension at Rs. {_fmt_amt(basic_pen)}")
    c.drawString(62, 797, "per month (Rupees")
    c.drawString(548, 797, ")")
    c.drawString(62, 783, "from")
    c.drawString(223, 783, "to")
    c.drawString(367, 783, "plus the admissible dearness relief")
    c.drawString(62, 769, f"thereon may also be paid to Shri / Smt. / Dr. {emp_name}")

    c.drawString(493, 535, "Signature")
    c.drawString(493, 509, "Designation")
    c.drawRightString(564, 468, "(Special Seal of the Pension")
    c.drawRightString(564, 454, "Payment Order Issusing Authority)")

    c.setFont('Helvetica', 11)
    c.drawString(98, 355, "To")
    c.setFont('Helvetica', 10)
    c.drawString(134, 326, "(Authority where Pension is to be paid)")
    c.drawString(134, 300, bank_line1)
    c.drawString(134, 272, bank_line2)
    c.showPage()

    # =====================================================================
    # PAGE 4 — PART - I: PARTICULARS OF SERVICE
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 18, 811, "PART - I")
    c.drawCentredString(PAGE_W / 2.0 + 18, 782, "PARTICULARS OF SERVICE OF THE PENSIONER/DECEASED")
    c.drawCentredString(PAGE_W / 2.0 + 18, 768, "UNIVERSITY EMPLOYEE")

    c.drawString(82, 741, "1.")
    c.drawString(118, 741, "Name of the University employee")
    c.drawString(352, 741, emp_name)

    c.drawString(82, 727, "2.")
    _draw_multiline(c, [
        "Post / Grade / Rank last held and",
        "the name of the Department /",
        "Office from which retired under",
        "the University",
    ], 118, 727, size=10, leading=13.5)
    c.drawString(352, 727, desg_name)

    c.drawString(82, 673, "3.")
    c.drawString(118, 673, "Date of Birth")
    c.drawString(352, 673, dob_str)

    c.drawString(82, 659, "4.")
    _draw_multiline(c, ["Date of entry into University", "service"], 118, 659, size=10, leading=13.5)
    c.drawString(352, 659, doj_str)

    c.drawString(82, 631, "5.")
    _draw_multiline(c, ["Date of ending service", "(Last day of the service)"], 118, 631, size=10, leading=13.5)
    c.drawString(352, 631, dor_str)

    c.drawString(82, 603, "6.")
    _draw_multiline(c, ["Details of weightage in service", "allowed, if any"], 118, 603, size=10, leading=13.5)

    c.drawString(82, 576, "7.")
    _draw_multiline(c, ["Period of service not qualifying", "for Pension"], 118, 576, size=10, leading=13.5)
    _draw_multiline(c, [
        f"{nqs_yy:.2f} Years",
        f"{nqs_mm:.2f} Months",
        f"{nqs_dd:.2f} Days",
    ], 352, 576, size=10, leading=13.5)

    c.drawString(82, 452, "8.")
    _draw_multiline(c, ["Total length of qualifying", "service Col. (5-4)+(6-7)"], 118, 452, size=10, leading=13.5)
    c.setFont('Helvetica', 9)
    qs_y_txt = f"{qs_yy} " if qs_yy else ""
    qs_m_txt = f"{qs_mm} " if qs_mm else ""
    qs_d_txt = f"{qs_dd} " if qs_dd else ""
    qs_r_txt = f"{qs_rnd} " if qs_rnd else ""
    c.drawString(290, 452, f"{qs_y_txt}Years")
    c.drawString(348, 452, f"{qs_m_txt}Months")
    c.drawString(402, 452, f"{qs_d_txt}Days")
    c.drawString(458, 452, "=")
    c.drawString(493, 452, f"{qs_r_txt}Half Year")

    # Table 1 under item 8: From | To | Period (Y|M|D) | Reasons
    tx, ty_top = 66, 424
    col_ws = [58, 61, 66, 82, 64, 169]  # total 500
    tot_w = sum(col_ws)
    h_r1, h_r2, h_r3 = 20, 20, 22
    c.setLineWidth(0.9)
    c.rect(tx, ty_top - (h_r1 + h_r2 + h_r3), tot_w, h_r1 + h_r2 + h_r3)
    # horizontal lines
    c.line(tx + col_ws[0] + col_ws[1], ty_top - h_r1, tx + col_ws[0] + col_ws[1] + col_ws[2] + col_ws[3] + col_ws[4], ty_top - h_r1)
    c.line(tx, ty_top - h_r1 - h_r2, tx + tot_w, ty_top - h_r1 - h_r2)
    # vertical lines
    cx = tx
    for i, cw in enumerate(col_ws[:-1]):
        cx += cw
        if i in (2, 3):  # inside Period split only below row 1
            c.line(cx, ty_top - h_r1, cx, ty_top - h_r1 - h_r2 - h_r3)
        else:
            c.line(cx, ty_top, cx, ty_top - h_r1 - h_r2 - h_r3)
    c.setFont('Helvetica', 10)
    c.drawString(tx + 5, ty_top - 32, "From")
    c.drawString(tx + col_ws[0] + 15, ty_top - 32, "To")
    px = tx + col_ws[0] + col_ws[1]
    pw = col_ws[2] + col_ws[3] + col_ws[4]
    c.drawCentredString(px + pw / 2.0, ty_top - 14, "Period")
    c.drawString(px + 25, ty_top - 33, "Y")
    c.drawString(px + col_ws[2] + 25, ty_top - 33, "M")
    c.drawString(px + col_ws[2] + col_ws[3] + 17, ty_top - 33, "D")
    c.drawCentredString(px + pw + col_ws[5] / 2.0, ty_top - 14, "Reasons")

    # Item 9 + 9-column Emoluments Table
    c.setFont('Helvetica-Bold', 9)
    c.drawString(62, 303, "9.  Emoluments drawn during 10 months period and those reckoned for calculation of")
    c.drawString(62, 290, "average emoluments (Clause 1.5(V) of the Statutes)")

    t2x, t2_top = 64, 282
    c2w = [29, 27, 25, 132, 34, 48, 77, 59, 70]  # total 501
    t2w = sum(c2w)
    h_top, h_sub, h_num, h_data = 22, 56, 24, 54
    tot_h2 = h_top + h_sub + h_num + h_data
    c.rect(t2x, t2_top - tot_h2, t2w, tot_h2)
    # Horizontal lines
    # sub-header line only across cols 3..7 (Emoluments drawn & reckoned for)
    x_c3 = t2x + sum(c2w[:3])
    x_c8 = t2x + sum(c2w[:8])
    c.line(x_c3, t2_top - h_top, x_c8, t2_top - h_top)
    c.line(t2x, t2_top - h_top - h_sub, t2x + t2w, t2_top - h_top - h_sub)
    c.line(t2x, t2_top - h_top - h_sub - h_num, t2x + t2w, t2_top - h_top - h_sub - h_num)
    # Vertical lines
    cx = t2x
    for i, cw in enumerate(c2w[:-1]):
        cx += cw
        if i in (3, 5, 6):  # internal sub-columns start below h_top
            c.line(cx, t2_top - h_top, cx, t2_top - tot_h2)
        else:
            c.line(cx, t2_top, cx, t2_top - tot_h2)

    _draw_cell_text(c, "From", t2x, t2_top, c2w[0], h_top + h_sub, size=8.5, valign='top', pad_x=2, pad_y=12)
    _draw_cell_text(c, "To", t2x + c2w[0], t2_top, c2w[1], h_top + h_sub, size=8.5, align='center', valign='top', pad_x=2, pad_y=12)
    _draw_cell_text(c, "Pay", t2x + c2w[0] + c2w[1], t2_top, c2w[2], h_top + h_sub, size=8.5, align='center', valign='top', pad_x=1, pad_y=12)
    _draw_cell_text(c, "Emoluments drawn", x_c3, t2_top, c2w[3] + c2w[4], h_top, size=8.5, pad_x=3, pad_y=6)
    _draw_cell_text(c, "Emoluments reckoned for", t2x + sum(c2w[:5]), t2_top, c2w[5] + c2w[6] + c2w[7], h_top, size=8.5, pad_x=3, pad_y=6)
    _draw_cell_text(c, "Remarks", x_c8, t2_top, c2w[8], h_top + h_sub, size=8.5, align='center', valign='top', pad_x=2, pad_y=28)

    _draw_cell_text(c, "Other items, with details\nviz. Special Pay, Personal\nPay,NPA,Deputation\nAllowance,DA etc.", x_c3, t2_top - h_top, c2w[3], h_sub, size=8.5, leading=11, pad_x=3, pad_y=4)
    _draw_cell_text(c, "Total", t2x + sum(c2w[:4]), t2_top - h_top, c2w[4], h_sub, size=8.5, align='center', pad_x=2, pad_y=4)
    _draw_cell_text(c, "Average\nPay", t2x + sum(c2w[:5]), t2_top - h_top, c2w[5], h_sub, size=8.5, pad_x=3, pad_y=4)
    _draw_cell_text(c, "Other items\nreckoned\nwith details", t2x + sum(c2w[:6]), t2_top - h_top, c2w[6], h_sub, size=8.5, pad_x=4, pad_y=4)
    _draw_cell_text(c, "Total", t2x + sum(c2w[:7]), t2_top - h_top, c2w[7], h_sub, size=8.5, align='center', pad_x=2, pad_y=4)

    cx = t2x
    for idx, cw in enumerate(c2w, 1):
        _draw_cell_text(c, str(idx), cx, t2_top - h_top - h_sub, cw, h_num, size=8.5, align='center', valign='middle')
        cx += cw
    c.showPage()

    # =====================================================================
    # PAGE 5 — ITEMS 10, 11, 12
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawString(76, 796, "10.")
    c.drawString(112, 796, "Average Emoluments for Pension")
    if avg_emol > 0:
        c.drawString(352, 796, _fmt_amt(avg_emol))

    c.drawString(76, 700, "11.")
    c.drawString(112, 700, "Emoluments for family pension")
    if enh_fp > 0:
        c.drawString(352, 700, _fmt_amt(enh_fp))

    c.drawString(76, 576, "12.")
    c.drawString(112, 576, "Fixed Medical Allowence")
    c.showPage()

    # =====================================================================
    # PAGE 6 — PART - II: SECTION - I PARTICULARS OF PENSIONER
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 - 8, 807, "PART - II")
    c.drawCentredString(PAGE_W / 2.0 - 8, 779, "(Applicable on Retirement)")
    c.drawCentredString(PAGE_W / 2.0 - 8, 751, "Section - I Particulars of Pensioner")

    c.drawString(56, 682, "1.")
    c.drawString(92, 682, "Joint Photograph with the Spouse")
    _draw_photo_box(c, 353, 567, 137, 146, img_bytes=photo_bytes)

    c.drawString(56, 530, "2.")
    _draw_multiline(c, ["Name of the retiring University", "employee"], 92, 530, size=10, leading=13.5)
    c.drawString(344, 530, emp_name)

    c.drawString(56, 488, "3.")
    c.drawString(92, 488, "Permanent Address")
    if perm_addr:
        _draw_wrapped(c, perm_addr, 344, 488, 210, size=9.5, leading=12.5)

    c.drawString(56, 461, "4.")
    c.drawString(90, 461, "Mobile No.")
    c.drawString(344, 461, mobile_no)

    c.drawString(56, 433, "5.")
    c.drawString(90, 433, "Adhaar No.(desirable but not mandatory)")

    c.drawString(56, 405, "6.")
    c.drawString(92, 405, "Personal marks of identification")
    c.drawString(344, 405, id_mark)

    c.drawString(56, 364, "7.")
    c.drawString(92, 364, "Height (Ft. Inch)")
    c.drawString(344, 364, height)

    c.drawString(56, 336, "8.")
    _draw_multiline(c, [
        "Signature or the left hand",
        "thumb impression of the",
        "Pensioner (to be obtained",
        "at the time of first payment",
        "of pension)",
    ], 92, 336, size=10, leading=13.5)
    c.showPage()

    # =====================================================================
    # PAGE 7 — SECTION - 2: DETAILS OF PENSION
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 10, 812, "Section - 2")
    c.drawCentredString(PAGE_W / 2.0 + 10, 785, "Details Of Pension")

    items_p7 = [
        ("1.", ["Amount of monthly pension", "before commutation", "", "(in figures as also in words)"], _fmt_amt(basic_pen), 757),
        ("2.", ["Class of pension and date of", "order sanctioning it"], "", 688),
        ("3.", ["Rules under which sanctioned"], "CCS HAU Pension Statutes", 647),
        ("4.", ["Date of commencement of", "pension"], pen_start_str, 619),
        ("5.", ["Fraction amount of pension", "commuted, if any"], f"{comm_pct:.2f}", 578),
        ("6.", ["Commuted value and the date", "of its payment"], (f"{_fmt_amt(comm_amt)} ({comm_start_str})" if comm_start_str and comm_amt > 0 else ""), 537),
        ("7.", ["Reduced monthly pension after", "commutation"], _fmt_amt(res_pen), 495),
        ("8.", ["Date of commencement of", "reduced pension"], comm_start_str, 454),
        ("9.", ["Date (in words) from which", "commuted portion shall stand", "restored (subject to pensioner", "being alive on that date)"], comm_end_str, 412),
        ("10.", ["Whether the Pensioner/family", "pensioner is in receipt of any", "other pension. If so, its particulars", "and source from which being drawn"], "", 344),
    ]
    for num, lbls, val, yy in items_p7:
        c.drawString(71, yy, num)
        _draw_multiline(c, lbls, 107, yy, size=10, leading=13.5)
        if val:
            c.drawString(337 if num in ('3.', '4.', '7.') else 341, yy, val)
    c.showPage()

    # =====================================================================
    # PAGE 8 — SECTION - 3: FAMILY PENSION PAYABLE ON DEATH OF PENSIONER
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 8, 811, "Section - 3")
    c.drawString(105, 784, "Details of family pension payable on the death of the Pensioner")
    c.drawString(105, 743, "1.")
    c.drawString(141, 743, "Rules under which family pension is admissible")
    c.drawString(105, 715, "2.")
    _draw_multiline(c, [
        "Details of family members eligible for pension in the event of the death",
        "of the pensioner",
    ], 141, 715, size=10, leading=13.5)

    # Family members table (6 cols, header + 6 rows)
    ftx, fty = 53, 694
    fcw = [29, 106, 91, 66, 117, 91]  # total 500
    fw = sum(fcw)
    fh_hdr, fh_row = 49, 18
    nrows_fam = 6
    tot_fh = fh_hdr + fh_row * nrows_fam
    c.setLineWidth(0.9)
    c.rect(ftx, fty - tot_fh, fw, tot_fh)
    # Horizontal lines
    c.line(ftx, fty - fh_hdr, ftx + fw, fty - fh_hdr)
    for i in range(1, nrows_fam):
        c.line(ftx, fty - fh_hdr - i * fh_row, ftx + fw, fty - fh_hdr - i * fh_row)
    # Vertical lines
    cx = ftx
    for cw in fcw[:-1]:
        cx += cw
        c.line(cx, fty, cx, fty - tot_fh)

    fheaders = [
        "No.", "Name", "Relationship\nwith the\nemployee",
        "Date of\nbirth(for\nchildren)", "Present Address", "Whether child is\nphysically\nhandicapped",
    ]
    cx = ftx
    for hdr, cw in zip(fheaders, fcw):
        _draw_cell_text(c, hdr, cx, fty, cw, fh_hdr, size=8.5, leading=11, align='center', valign='middle')
        cx += cw

    for ridx in range(nrows_fam):
        ry = fty - fh_hdr - ridx * fh_row
        if ridx < len(fam_members):
            fm = fam_members[ridx]
            vals = [str(ridx + 1), fm.get('membername') or '', fm.get('relation_name') or '', _fmt_dt(fm.get('dob')), fm.get('address') or '', '']
        else:
            vals = ['1' if ridx == 0 else '', '', '', '', '', '']
        cx = ftx
        for ci, (val, cw) in enumerate(zip(vals, fcw)):
            if val:
                _draw_cell_text(c, val, cx, ry, cw, fh_row, size=8.5, align='center' if ci in (0, 3) else 'left', valign='middle')
            cx += cw

    c.setFont('Helvetica', 10)
    c.drawString(105, 495, "Note :")
    _draw_multiline(c, ["Above particulars may be given in the order of eligibility of family", "members."], 159, 495, size=10, leading=13.5)
    c.drawString(105, 453, "3.")
    c.drawString(141, 453, "Amount of family pension")

    # Section 3 Table 2: Amount of family pension
    atx, aty = 50, 443
    acw = [121, 150, 129, 105]  # total 505
    aw = sum(acw)
    ah_hdr, ah_r1, ah_r2 = 22, 48, 42
    tot_ah = ah_hdr + ah_r1 + ah_r2
    c.rect(atx, aty - tot_ah, aw, tot_ah)
    c.line(atx, aty - ah_hdr, atx + aw, aty - ah_hdr)
    c.line(atx, aty - ah_hdr - ah_r1, atx + aw, aty - ah_hdr - ah_r1)
    cx = atx
    for cw in acw[:-1]:
        cx += cw
        c.line(cx, aty, cx, aty - tot_ah)
    _draw_cell_text(c, "Amount Rs.", atx + acw[0], aty, acw[1], ah_hdr, size=8.5, align='center', valign='middle')
    _draw_cell_text(c, "From", atx + acw[0] + acw[1], aty, acw[2], ah_hdr, size=8.5, align='center', valign='middle')
    _draw_cell_text(c, "To", atx + acw[0] + acw[1] + acw[2], aty, acw[3], ah_hdr, size=8.5, align='center', valign='middle')

    enh_txt = _fmt_amt(enh_fp) if enh_fp > 0 else "NA"
    norm_txt = _fmt_amt(norm_fp) if (enh_fp > 0 and norm_fp > 0) else "NA"
    _draw_cell_text(c, "(i)    At Enhanced Rate", atx, aty - ah_hdr, acw[0], ah_r1, size=8.5, valign='middle')
    _draw_cell_text(c, enh_txt, atx + acw[0], aty - ah_hdr, acw[1], ah_r1, size=8.5, align='right', valign='middle', pad_x=5)
    _draw_cell_text(c, "(ii)   At Normal Rate", atx, aty - ah_hdr - ah_r1, acw[0], ah_r2, size=8.5, valign='middle')
    _draw_cell_text(c, norm_txt, atx + acw[0], aty - ah_hdr - ah_r1, acw[1], ah_r2, size=8.5, align='right', valign='middle', pad_x=5)
    c.showPage()

    # =====================================================================
    # PAGE 9 — PART - IV: LAST SANCTION REVISION
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 10, 811, "PART -IV")
    c.drawCentredString(PAGE_W / 2.0 + 10, 783, "Last sanction revision of Pension/Family Pension/Dearness Relief")

    c.drawString(69, 742, "Amount of pension at the time of Retirement Rs.............................................Amount of")
    c.drawString(52, 728, "Dearness Relief @                 % at the time of Retirement Rs.")
    c.drawString(52, 700, "Residue pension @ Rs.                                        P.M.")

    rx, ry_top = 44, 692
    rcw = [57, 50, 60, 66, 68, 88, 67, 58]  # total 514
    rw = sum(rcw)
    rh_hdr, rh_row = 94, 48
    nrows_rev = 8
    tot_rh = rh_hdr + rh_row * nrows_rev
    c.rect(rx, ry_top - tot_rh, rw, tot_rh)
    c.line(rx, ry_top - rh_hdr, rx + rw, ry_top - rh_hdr)
    for i in range(1, nrows_rev):
        c.line(rx, ry_top - rh_hdr - i * rh_row, rx + rw, ry_top - rh_hdr - i * rh_row)
    cx = rx
    for cw in rcw[:-1]:
        cx += cw
        c.line(cx, ry_top, cx, ry_top - tot_rh)

    rheaders = [
        "Letter No.\nand date",
        "Date of\neffect",
        "Amount of\nRevised\nPension\n\n\nRs.",
        "Reason for\nRevision",
        "Amount of\nRevised\nDearness\nRelief\n\nRs.",
        "Total Monthly\nPension plus\nDearness\nRelief\npayable\nRs.",
        "Remarks",
        "Initials of\ndesignated\nofficer",
    ]
    cx = rx
    for ci, (hdr, cw) in enumerate(zip(rheaders, rcw)):
        _draw_cell_text(c, hdr, cx, ry_top, cw, rh_hdr, size=8.5, leading=11.5, align='center' if ci == 6 else 'left', pad_x=4, pad_y=8)
        cx += cw
    c.showPage()

    # =====================================================================
    # PAGE 10 — PART - V: RECORD OF TRANSFER OF PPO
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 4, 811, "PART -V")
    c.drawCentredString(PAGE_W / 2.0 + 4, 783, "Record of transfer of P. P. O. from SBI HAU Branch Hisar to other Branch")

    vx, vy_top = 48, 748
    vcw = [33, 123, 110, 129, 119]  # total 514
    vw = sum(vcw)
    vh_hdr, vh_row = 86, 49
    nrows_tr = 8
    tot_vh = vh_hdr + vh_row * nrows_tr
    c.rect(vx, vy_top - tot_vh, vw, tot_vh)
    c.line(vx, vy_top - vh_hdr, vx + vw, vy_top - vh_hdr)
    for i in range(1, nrows_tr):
        c.line(vx, vy_top - vh_hdr - i * vh_row, vx + vw, vy_top - vh_hdr - i * vh_row)
    cx = vx
    for cw in vcw[:-1]:
        cx += cw
        c.line(cx, vy_top, cx, vy_top - tot_vh)
    vheaders = [
        "Sr.\nNo.",
        "Full Particulars of\nBranch of bank at\nwhich pension is\ndrawn before\ntransfer",
        "Date upto\nwhich pension\nhas paid",
        "Full Particulars of\nBranch of Bank to\nwhich payment is\ndesired",
        "Dated Signature\nof authorised\nofficer",
    ]
    cx = vx
    for hdr, cw in zip(vheaders, vcw):
        _draw_cell_text(c, hdr, cx, vy_top, cw, vh_hdr, size=9.5, leading=13, pad_x=4, pad_y=10)
        cx += cw
    c.showPage()

    # =====================================================================
    # PAGE 11 — PART - VI: PERIODICAL IDENTIFICATION OF PENSIONER
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 8, 811, "PART -VI")
    c.drawCentredString(PAGE_W / 2.0 + 8, 783, "Periodical identification of pensioner")

    ix, iy_top = 46, 752
    icw = [58, 115, 57, 108, 60, 116]  # total 514
    iw = sum(icw)
    ih_hdr, ih_row = 55, 47
    nrows_id = 9
    tot_ih = ih_hdr + ih_row * nrows_id
    c.rect(ix, iy_top - tot_ih, iw, tot_ih)
    c.line(ix, iy_top - ih_hdr, ix + iw, iy_top - ih_hdr)
    for i in range(1, nrows_id):
        c.line(ix, iy_top - ih_hdr - i * ih_row, ix + iw, iy_top - ih_hdr - i * ih_row)
    cx = ix
    for cw in icw[:-1]:
        cx += cw
        c.line(cx, iy_top, cx, iy_top - tot_ih)
    iheaders = [
        "Date", "Initials of\ndesignated\nofficer",
        "Date", "Initials of\ndesignated\nofficer",
        "Date", "Initials of\ndesignated\nofficer",
    ]
    cx = ix
    for hdr, cw in zip(iheaders, icw):
        _draw_cell_text(c, hdr, cx, iy_top, cw, ih_hdr, size=9.5, leading=12.5, pad_x=5, pad_y=12)
        cx += cw
    c.showPage()

    # =====================================================================
    # PAGE 12 — PART - VII: RECORD OF DISBURSEMENT (MARCH TO FEBRUARY)
    # =====================================================================
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(PAGE_W / 2.0 + 8, 811, "PART -VII")
    c.drawCentredString(PAGE_W / 2.0 + 8, 788, "(Record of Disbursement)")

    dx, dy_top = 21, 765
    dcw = [64, 68, 80, 77, 87, 99, 73]  # total 548
    dw = sum(dcw)
    dh_top, dh_sub, dh_row = 22, 78, 36
    months_disb = [
        "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December", "January", "February",
    ]
    tot_dh = dh_top + dh_sub + dh_row * len(months_disb)
    c.rect(dx, dy_top - tot_dh, dw, tot_dh)
    # Horizontal lines
    c.line(dx + dcw[0], dy_top - dh_top, dx + sum(dcw[:4]), dy_top - dh_top)
    c.line(dx, dy_top - dh_top - dh_sub, dx + dw, dy_top - dh_top - dh_sub)
    for i in range(1, len(months_disb)):
        c.line(dx, dy_top - dh_top - dh_sub - i * dh_row, dx + dw, dy_top - dh_top - dh_sub - i * dh_row)
    # Vertical lines
    cx = dx
    for i, cw in enumerate(dcw[:-1]):
        cx += cw
        if i in (1, 2):  # under merged "Amount"
            c.line(cx, dy_top - dh_top, cx, dy_top - tot_dh)
        else:
            c.line(cx, dy_top, cx, dy_top - tot_dh)

    _draw_cell_text(c, "Month for\nwhich\npension is\ndue", dx, dy_top, dcw[0], dh_top + dh_sub, size=8.5, leading=11.5, pad_x=4, pad_y=22)
    _draw_cell_text(c, "Amount", dx + dcw[0], dy_top, dcw[1] + dcw[2] + dcw[3], dh_top, size=9, align='center', valign='middle')
    _draw_cell_text(c, "Pension\nRs.", dx + dcw[0], dy_top - dh_top, dcw[1], dh_sub, size=8.5, align='center', pad_y=8)
    _draw_cell_text(c, "Dearness Relief\nRs", dx + dcw[0] + dcw[1], dy_top - dh_top, dcw[2], dh_sub, size=8.5, align='center', pad_y=8)
    _draw_cell_text(c, "Total\nRs.", dx + sum(dcw[:3]), dy_top - dh_top, dcw[3], dh_sub, size=8.5, align='center', pad_y=8)
    _draw_cell_text(c, "Date of\nPayment", dx + sum(dcw[:4]), dy_top, dcw[4], dh_top + dh_sub, size=8.5, align='center', pad_y=28)
    _draw_cell_text(c, "Disbursing Officer's\nInitials", dx + sum(dcw[:5]), dy_top, dcw[5], dh_top + dh_sub, size=8.5, align='center', pad_y=28)
    _draw_cell_text(c, "Remarks", dx + sum(dcw[:6]), dy_top, dcw[6], dh_top + dh_sub, size=8.5, align='center', pad_y=28)

    for i, mname in enumerate(months_disb):
        ry = dy_top - dh_top - dh_sub - i * dh_row
        _draw_cell_text(c, mname, dx, ry, dcw[0], dh_row, size=8.5, pad_x=5, pad_y=8)

    note_y = dy_top - tot_dh - 14
    c.setFont('Helvetica', 8.5)
    c.drawString(dx + 6, note_y, "Note : Dearness relief is payable with reference to the amount of pension before commutation.")
    c.setLineWidth(1.0)
    c.line(dx, note_y - 22, dx + dw, note_y - 22)
    c.showPage()

    # =====================================================================
    # PAGE 13 — SECTION - 2 (FAMILY PENSION SANCTION DETAILS)
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 - 8, 804, "Section - 2")
    c.drawString(75, 775, "1.")
    _draw_multiline(c, ["Rules under which family pension is sanctioned and date of order", "sanctioning it"], 111, 775, size=10, leading=13.5)
    c.drawString(75, 734, "2.")
    c.drawString(111, 734, "Amount of family pension.")

    s2x, s2y = 37, 714
    s2cw = [120, 150, 129, 105]  # total 504
    s2w = sum(s2cw)
    s2h_hdr, s2h_r1, s2h_r2 = 22, 48, 42
    tot_s2h = s2h_hdr + s2h_r1 + s2h_r2
    c.rect(s2x, s2y - tot_s2h, s2w, tot_s2h)
    c.line(s2x, s2y - s2h_hdr, s2x + s2w, s2y - s2h_hdr)
    c.line(s2x, s2y - s2h_hdr - s2h_r1, s2x + s2w, s2y - s2h_hdr - s2h_r1)
    cx = s2x
    for cw in s2cw[:-1]:
        cx += cw
        c.line(cx, s2y, cx, s2y - tot_s2h)
    _draw_cell_text(c, "Amount Rs.", s2x + s2cw[0], s2y, s2cw[1], s2h_hdr, size=8.5, align='center', valign='middle')
    _draw_cell_text(c, "From", s2x + s2cw[0] + s2cw[1], s2y, s2cw[2], s2h_hdr, size=8.5, align='center', valign='middle')
    _draw_cell_text(c, "To", s2x + s2cw[0] + s2cw[1] + s2cw[2], s2y, s2cw[3], s2h_hdr, size=8.5, align='center', valign='middle')
    _draw_cell_text(c, "(i)    At Enhanced Rate", s2x, s2y - s2h_hdr, s2cw[0], s2h_r1, size=8.5, valign='middle')
    _draw_cell_text(c, "(ii)   At Normal Rate", s2x, s2y - s2h_hdr - s2h_r1, s2cw[0], s2h_r2, size=8.5, valign='middle')
    if fam_app.get('pension_amt'):
        _draw_cell_text(c, _fmt_amt(fam_app['pension_amt']), s2x + s2cw[0], s2y - s2h_hdr, s2cw[1], s2h_r1, size=8.5, align='right', valign='middle', pad_x=5)
    c.showPage()

    # =====================================================================
    # PAGE 14 — PART - III: APPLICABLE ON DEATH WHILE IN SERVICE
    # =====================================================================
    c.setFont('Helvetica', 10)
    c.drawCentredString(PAGE_W / 2.0 + 4, 811, "PART - III")
    c.drawCentredString(PAGE_W / 2.0 + 4, 783, "(Applicable on the death while in service)")
    c.drawCentredString(PAGE_W / 2.0 + 4, 755, "Section - I - Particulars of family Pensioner")

    c.drawString(85, 701, "1.")
    _draw_multiline(c, ["Photograph of the family", "pensioner"], 121, 701, size=10, leading=13.5)
    _draw_photo_box(c, 389, 579, 134, 146)

    p14_items = [
        ("2.", ["Name of the recipient of", "family pension"], fam_app.get('applicantName') or '', 549),
        ("3.", ["Relationship with the deceased", "University employee"], fam_app.get('relation_name') or '', 508),
        ("4.", ["Permanent address"], fam_app.get('applicantAddress') or '', 467),
        ("5.", ["Mobile No."], "", 440),
        ("6.", ["Adhaar No.(desirable but not mandatory)"], "", 412),
        ("7.", ["Personal marks of identification"], "", 384),
        ("8.", ["Height (Ft. Inch)"], "", 356),
        ("9.", ["Signature or the left hand thumb impression of the family", "pensioner (To be obtained", "at the time of first payment", "of family pension)"], "", 328),
        ("10.", ["Whether the pensioner/family", "pensioner is in receipt of any", "other pension. If so, its particulars", "and source from which being drawn"], "", 274),
    ]
    for num, lbls, val, yy in p14_items:
        c.drawString(85, yy, num)
        _draw_multiline(c, lbls, 121, yy, size=10, leading=13.5)
        if val:
            _draw_wrapped(c, val, 360, yy, 195, size=9.5, leading=12.5)

    c.save()
    buf.seek(0)
    return buf
