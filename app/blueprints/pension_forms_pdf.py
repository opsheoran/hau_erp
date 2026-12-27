import io
import os
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from app.db import DB
from app.security import safe_str
from app.blueprints.pension_ppo_pdf import (
    PAGE_W, PAGE_H, LOGO_PATH, _fmt_amt, _fmt_dt,
    _draw_wrapped, _draw_multiline, _draw_cell_text, _draw_photo_box,
)


def _calc_service_ymd(d_start, d_end):
    """Exact calendar (years, months, days) difference between joining and retirement dates."""
    if not (isinstance(d_start, datetime) and isinstance(d_end, datetime) and d_end >= d_start):
        return 0, 0, 0
    y = d_end.year - d_start.year
    m = d_end.month - d_start.month
    d = d_end.day - d_start.day
    if d < 0:
        m -= 1
        d += 30
    if m < 0:
        y -= 1
        m += 12
    return max(0, y), max(0, m), max(0, d)


def _clean_addr(val):
    return ' '.join((val or '').replace('\t', ' ').split())


def _fetch_form_bundle(emp_id):
    eid = safe_str(emp_id, 15)
    emp = DB.fetch_one("""
        SELECT E.*,
               ISNULL(DP.description, '') AS dept_name,
               ISNULL(DS.designation, '') AS desg_name,
               ISNULL(B.bankname, '') AS bank_name,
               ISNULL(B.BranchName, '') AS branch_name,
               ISNULL(B.address, '') AS bank_addr,
               ISNULL(B.MICRnumber, '') AS bank_micr,
               ISNULL(R.religiontype, '') AS religion_name,
               ISNULL(CO.description, '') AS co_name,
               ISNULL(GD.gradedetails, '') AS grade_name,
               ISNULL(DD.Description, '') AS ddo_name,
               ISNULL(PED.panno, '') AS pan_no_ped,
               ISNULL(PED.email, '') AS email_ped,
               ISNULL(SS.Salutation_Name, '') AS salutation_name
        FROM PEN_Employee_Mst E
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN PEN_Bank_Mst B ON E.fk_bankid = B.pk_bankid
        LEFT JOIN Religion_Mst R ON E.fk_religionid = R.pk_religionid
        LEFT JOIN SAL_ControllingOffice_Mst CO ON E.fk_Controllid = CO.pk_Controllid
        LEFT JOIN SAL_Grade_Mst GD ON E.fk_gradeid = GD.pk_gradeid
        LEFT JOIN DDO_Mst DD ON E.fk_ddoid = DD.pk_ddoid
        LEFT JOIN Pen_Emp_Details PED ON E.fk_empid = PED.pk_penemployeeid
        LEFT JOIN SAL_Salutation_Mst SS ON PED.fK_Salutation_ID = SS.PK_Salutation_ID
        WHERE E.pk_penempid = ?
    """, [eid])
    if not emp:
        return None

    pran = DB.fetch_one("SELECT TOP 1 * FROM PEN_PRANForm_Mst WHERE fk_empid IN (?, ?)", [eid, emp.get('fk_empid') or '']) or {}
    nominees = DB.fetch_all("""
        SELECT membername, dob, relationwithemp, percentshare, guardianname
        FROM PEN_PRANForm_Nominee_Details WHERE fk_empid IN (?, ?)
    """, [eid, emp.get('fk_empid') or '']) or []
    schemes = DB.fetch_all("""
        SELECT managercode, schemeid, percentageshare
        FROM PEN_PRANForm_Scheme_Details WHERE fk_empid IN (?, ?)
    """, [eid, emp.get('fk_empid') or '']) or []
    fam_members = DB.fetch_all("""
        SELECT M.membername, M.dob,
               ISNULL(R.Relation_name, ISNULL(M.relationwithpensioner, '')) AS relation_name
        FROM PEN_FamilyPensioner_Family_Details M
        LEFT JOIN Relation_MST R ON CAST(R.Pk_Relid AS VARCHAR(20)) = M.relationwithpensioner
        WHERE M.fk_penempid = ?
    """, [eid]) or []
    photo_row = DB.fetch_one("""
        SELECT TOP 1 attachment FROM PEN_EmployeeDocument_Details
        WHERE fk_penempid = ? AND fk_doccatid IN (1, 11) AND DATALENGTH(attachment) > 0
        ORDER BY CASE WHEN fk_doccatid = 1 THEN 0 ELSE 1 END
    """, [eid])
    return {
        'emp': emp, 'pran': pran, 'nominees': nominees, 'schemes': schemes,
        'fam_members': fam_members, 'photo_bytes': photo_row['attachment'] if photo_row else None,
    }


def _draw_bordered_rows(c, x, y_top, col_ws, rows_spec, font='Helvetica', size=9.5, leading=12.5):
    """
    Draw a contiguous bordered table where each item in rows_spec is:
    (row_height, [(col_idx, colspan, text, align, valign, bold), ...])
    Returns bottom y coordinate.
    """
    tot_w = sum(col_ws)
    cy = y_top
    c.setLineWidth(0.85)
    c.setStrokeColor(colors.black)
    for rh, cells in rows_spec:
        c.rect(x, cy - rh, tot_w, rh, stroke=1, fill=0)
        # internal verticals honoring colspan
        covered = set()
        for ci, cspan, txt, align, valign, is_bold in cells:
            for k in range(ci + 1, ci + cspan):
                covered.add(k)
        cx = x
        for i in range(len(col_ws) - 1):
            cx += col_ws[i]
            if (i + 1) not in covered:
                c.line(cx, cy, cx, cy - rh)
        for ci, cspan, txt, align, valign, is_bold in cells:
            cell_x = x + sum(col_ws[:ci])
            cell_w = sum(col_ws[ci:ci + cspan])
            if txt:
                _draw_cell_text(
                    c, txt, cell_x, cy, cell_w, rh,
                    font='Helvetica-Bold' if is_bold else font,
                    size=size, leading=leading, align=align, valign=valign, pad_x=5, pad_y=4,
                )
        cy -= rh
    return cy


# =========================================================================
# 1. RETIREMENT REPORT PDF (4 PAGES — EXACT LIVE FORMAT)
# =========================================================================
def generate_retirement_report_pdf(emp_id):
    bundle = _fetch_form_bundle(emp_id)
    if not bundle:
        return None
    emp = bundle['emp']
    name = (emp.get('empname') or '').strip()
    sal = (emp.get('salutation_name') or 'Dr.').strip()
    sal_name = f"{sal}   {name}" if sal else name
    desg = (emp.get('desg_name') or '').strip()
    dept = (emp.get('dept_name') or '').strip()
    fname = (emp.get('fathername') or '').strip()
    dob = _fmt_dt(emp.get('dateofbirth'))
    doj = _fmt_dt(emp.get('dateofjoining') or emp.get('dateofappointment'))
    dor = _fmt_dt(emp.get('dateofretirement'))
    pen_start = _fmt_dt(emp.get('pensionstartdate'))
    gpf = (emp.get('gpf_no') or '').strip()
    today_dmy = datetime.now().strftime('%d-%b-%Y')

    sy, sm, sd = _calc_service_ymd(emp.get('dateofjoining') or emp.get('dateofappointment'), emp.get('dateofretirement'))
    qs_yy = int(emp.get('Qualifyingserviceyy') or 0)
    qs_mm = int(emp.get('Qualifyingservicemm') or 0)
    qs_dd = int(emp.get('Qualifyingservicedays') or 0)
    avg_emol = float(emp.get('avgemoluments') or 0)
    basic_pen = float(emp.get('pension') or 0)
    res_pen = float(emp.get('residualpension') or 0)
    mon_comm = float(emp.get('monthlycommutedamt') or 0)
    age_nb = float(emp.get('ageonnextbirthday') or 0)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Retirement Report - {name}")

    # --- PAGE 1 ---
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(52, 796, "Sub :")
    sub_bold = "Superannuation/Voluntary Retirement/Invalid/Compensatory/ Family"
    c.drawString(105, 796, sub_bold)
    c.setFont('Helvetica', 9.5)
    c.drawString(105 + c.stringWidth(sub_bold, 'Helvetica-Bold', 9.5) + 4, 796, "pension case in respect of")
    c.drawString(105, 783, f"Dr./Sh./Smt  {name}")
    c.drawString(245, 783, f"Dept./Office : {dept}")

    c.drawString(98, 742, f"The above cited pension case has been received from          {name}")
    c.drawString(445, 742, f"on   {today_dmy}")
    c.drawString(98, 729, "and found that the case is complete in all respects and following pension benefits are proposed for")
    c.drawString(98, 716, "favour of sanction :-")

    c.drawString(369, 690, f"GPF A/c No. : {gpf}")
    c.drawString(334, 677, "Previous CPF A/c No.")

    col_ws = [34, 200, 255]  # total 489
    rows_p1 = [
        (24, [(0, 1, "1.", 'left', 'middle', False), (1, 1, "Name of retiree", 'left', 'middle', False), (2, 1, sal_name, 'left', 'middle', False)]),
        (22, [(0, 1, "2.", 'left', 'middle', False), (1, 1, "Designation", 'left', 'middle', False), (2, 1, desg, 'left', 'middle', False)]),
        (22, [(0, 1, "3.", 'left', 'middle', False), (1, 1, "Father's Name", 'left', 'middle', False), (2, 1, fname, 'left', 'middle', False)]),
        (22, [(0, 1, "4.", 'left', 'middle', False), (1, 1, "Date of birth", 'left', 'middle', False), (2, 1, dob, 'left', 'middle', False)]),
        (22, [(0, 1, "5.", 'left', 'middle', False), (1, 1, "Date of joining Univ. service", 'left', 'middle', False), (2, 1, doj, 'left', 'middle', False)]),
        (34, [(0, 1, "6.", 'left', 'top', False), (1, 1, "Date of superannuation/Vol. retirement/\ndeath", 'left', 'top', False), (2, 1, dor, 'left', 'top', False)]),
        (22, [(0, 1, "7.", 'left', 'middle', False), (1, 1, "Name of the beneficiary of the family pension", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (32, [(0, 1, "8.", 'left', 'top', False), (1, 1, "Consolidated No. dues certificate entry in the\nService Book.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (32, [(0, 1, "9.", 'left', 'top', False), (1, 1, "Copy of option pasted in the service book as\nper standing instructions", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (32, [(0, 1, "10.", 'left', 'top', False), (1, 1, "Copy of option for pension attached with the\ncase.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (32, [(0, 1, "11.", 'left', 'top', False), (1, 1, "Entry of option for pension made in the\nservice-book.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (32, [(0, 1, "12.", 'left', 'top', False), (1, 1, "Service verification is done in the\nservice-book.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (22, [(0, 1, "13.", 'left', 'middle', False), (1, 1, "Pay scale of the last post held", 'left', 'middle', False), (2, 1, emp.get('grade_name') or '', 'left', 'middle', False)]),
        (32, [(0, 1, "14.", 'left', 'top', False), (1, 1, "Service verification chart added with the\ncase.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (46, [(0, 1, "15.", 'left', 'top', False), (1, 1, "Certificate for no judicial proceedings/\ndepartmental proceedings pending attached\nwith the case", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (22, [(0, 1, "16.", 'left', 'middle', False), (1, 1, "Detail of family added", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (34, [(0, 1, "17.", 'left', 'top', False), (1, 1, "Certificates of no advance/Bank loan\npending", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (34, [(0, 1, "18.", 'left', 'top', False), (1, 1, "Identification marks slips/ particulars of\nheight, attached with the case", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
    ]
    _draw_bordered_rows(c, 53, 648, col_ws, rows_p1, size=9, leading=12)
    c.showPage()

    # --- PAGE 2 ---
    # Use 4 cols so row 21 splits right column cleanly into From | To
    c2_ws = [34, 200, 125, 130]  # total 489
    rows_p2 = [
        (32, [(0, 1, "19.", 'left', 'top', False), (1, 1, "Specimen signatures/thumb impression slips\nattached", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (20, [(0, 1, "20.", 'left', 'middle', False), (1, 1, "Place of payment of pension", 'left', 'middle', False), (2, 2, emp.get('bank_name') or '', 'left', 'middle', False)]),
        (32, [(0, 1, "21.", 'left', 'top', False), (1, 1, "Total Service", 'left', 'top', False), (2, 1, "From", 'center', 'middle', False), (3, 1, "To", 'center', 'middle', False)]),
        (20, [(0, 1, "(i)", 'left', 'middle', False), (1, 1, "Prior to HAU", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (22, [(0, 1, "(ii)", 'left', 'middle', False), (1, 1, "In HAU", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (38, [(0, 1, "", 'left', 'top', False), (1, 1, "", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (32, [(0, 1, "(iii)", 'left', 'top', False), (1, 1, "Weightage of voluntary retirement/ under\nclause 3.2 of statues", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (20, [(0, 1, "(iv)", 'left', 'middle', False), (1, 1, "Total", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (20, [(0, 1, "22. (i)", 'left', 'middle', False), (1, 1, "Period of suspension, if any", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (20, [(0, 1, "(ii)", 'left', 'middle', False), (1, 1, "EOL period", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (20, [(0, 1, "", 'left', 'middle', False), (1, 1, "Total Of Col. 22", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (20, [(0, 1, "23.", 'left', 'middle', False), (1, 1, "Net qualifying service", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (30, [(0, 1, "24.", 'left', 'top', False), (1, 1, "Period of higher studies with officiating\ncertificate", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (20, [(0, 1, "25.", 'left', 'middle', False), (1, 1, "Last pay drawn as on", 'left', 'middle', False), (2, 2, _fmt_amt(emp.get('paylastdraw')) if float(emp.get('paylastdraw') or 0) > 0 else "", 'left', 'middle', False)]),
        (50, [(0, 1, "26.", 'left', 'top', False), (1, 1, "Average emoluments for pension", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (34, [(0, 1, "27.", 'left', 'middle', False), (1, 1, "Emoluments reckoning for family pension", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (22, [(0, 1, "28.", 'left', 'middle', False), (1, 1, "Pension admissible", 'left', 'middle', False), (2, 2, "", 'left', 'middle', False)]),
        (46, [(0, 1, "29.", 'left', 'top', False), (1, 1, "Enhanced Family pension admissible if\ndeath takes place before attaining the age of\n65 years", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (32, [(0, 1, "30.", 'left', 'top', False), (1, 1, "Normal family pension after attaining the age\nof 65 years", 'left', 'top', False), (2, 2, "", 'left', 'top', False)]),
        (24, [(0, 1, "31.", 'left', 'middle', False), (1, 1, "Date of start of pension", 'left', 'middle', False), (2, 2, pen_start, 'left', 'middle', False)]),
    ]
    _draw_bordered_rows(c, 53, 768, c2_ws, rows_p2, size=9, leading=11.5)
    # Exact spaced multi-column values inside Page 2 cells
    c.setFont('Helvetica', 9)
    # Row (ii) In HAU: y_top = 768 - (32+20+32+20) = 664 -> mid ~ 650
    c.drawString(300, 650, doj)
    c.drawString(434, 650, dor)
    # Row D. M. Y.: y_top = 642 -> top ~ 630
    c.drawString(301, 629, "D.")
    c.drawString(386, 629, "M.")
    c.drawString(464, 629, "Y.")
    # Row (iv) Total: y_top = 572 -> mid ~ 559
    c.drawString(312, 559, str(sd))
    c.drawString(396, 559, str(sm))
    c.drawString(475, 559, str(sy))
    # Row 23 Net qualifying service: y_top = 492 -> mid ~ 479
    c.drawString(312, 479, str(qs_dd))
    c.drawString(396, 479, str(qs_mm))
    c.drawString(475, 479, str(qs_yy))
    # Row 26 Average emoluments: y_top = 422 -> top ~ 409
    if avg_emol > 0:
        c.drawString(358, 409, _fmt_amt(avg_emol))
    c.showPage()

    # --- PAGE 3 ---
    c3_ws = [34, 200, 255]  # total 489
    rows_p3 = [
        (36, [(0, 1, "32.", 'left', 'top', False), (1, 2, "", 'left', 'top', False)]),
        (34, [(0, 3, "", 'left', 'top', False)]),
        (354, [(0, 3, "", 'left', 'top', False)]),
        (38, [(0, 1, "33.", 'left', 'top', False), (1, 2, f"The retiree has also applied for commutation of pension. The same is proposed as under :\nBy taking his age on next birthday as {age_nb:.2f} years.", 'left', 'top', False)]),
        (22, [(0, 1, "34.", 'left', 'middle', False), (1, 1, "Portion of pension to be commuted", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (24, [(0, 1, "35.", 'left', 'middle', False), (1, 1, "Residue Pension", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (24, [(0, 1, "36.", 'left', 'middle', False), (1, 1, "Commuted value of pension", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (34, [(0, 1, "37.", 'left', 'top', False), (1, 1, "Effective date of commutation", 'left', 'top', False), (2, 1, "From actual date of payment of CVP or after 3 months\nfrom issue of authority whichever is earlier", 'left', 'top', False)]),
        (24, [(0, 1, "38.", 'left', 'middle', False), (1, 1, "Years purchased", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False)]),
        (48, [(0, 1, "39.", 'left', 'top', False), (1, 1, "Restoration of commuted pension", 'left', 'top', False), (2, 1, "On completion of 15 years from the date of retirement or\n15 years from actual receipt of commutation value\nwhichever is later.", 'left', 'top', False)]),
    ]
    _draw_bordered_rows(c, 53, 708, c3_ws, rows_p3, size=9, leading=12)
    c.setFont('Helvetica', 9)
    c.drawString(92, 694, "Arrear of pension payable from                                         to                                              subject to the")
    c.drawString(92, 682, "condition that the employee was not re-employed after superannuation.")
    # Exact spaced 6-column arrear header inside row 2 (y_top = 672)
    for hx, l1, l2 in [
        (56, "Period", ""), (126, "Pension", "p.m."), (214, "Dearness", "Relief @"),
        (318, "Dearness", "Relief p.m."), (423, "Total", "p.m."), (493, "Grand", "Total"),
    ]:
        c.drawString(hx, 659, l1)
        if l2:
            c.drawString(hx, 647, l2)
    if res_pen > 0:
        c.drawString(358, 211, _fmt_amt(res_pen))
    if mon_comm > 0:
        c.drawString(358, 187, _fmt_amt(mon_comm))
    c.showPage()

    # --- PAGE 4 ---
    c.setFont('Helvetica', 9.5)
    c.drawString(121, 754, "The case stands entered in the P.A.R. at Sr. No.                                          on page")
    c.drawString(86, 741, "A new file No.                                        is proposed to be opened for proper identification of the case. Before")
    c.drawString(86, 728, "this caseis sent to the Audit for verification, the Comptroller may be requsted to sanction the above")
    c.drawString(86, 715, f"retirement benefits to Dr./Sh./Smt. {name}")
    c.drawString(121, 690, "Submitted please")
    c.save()
    buf.seek(0)
    return buf


# =========================================================================
# 2. PRAN FORM PDF (3 PAGES — EXACT LIVE FORMAT)
# =========================================================================
def generate_pran_form_pdf(emp_id):
    bundle = _fetch_form_bundle(emp_id)
    if not bundle:
        return None
    emp = bundle['emp']
    pran = bundle['pran']
    nominees = bundle['nominees']
    schemes = bundle['schemes']
    photo_bytes = bundle['photo_bytes']

    name = (pran.get('empname') or emp.get('empname') or '').strip()
    g_raw = (pran.get('gender') or emp.get('gender') or '').strip().upper()
    gender = 'MALE' if g_raw.startswith('M') else ('FEMALE' if g_raw.startswith('F') else g_raw)
    dob = _fmt_dt(pran.get('dob') or emp.get('dateofbirth'))
    pan = (pran.get('pan_no') or emp.get('pan_no_ped') or '').strip()
    fname = (pran.get('fathername') or emp.get('fathername') or '').strip()
    pres_addr = _clean_addr(pran.get('present_add') or emp.get('corresAddress') or emp.get('permanentAddress'))
    perm_addr = _clean_addr(pran.get('premanent_add') or emp.get('permanentAddress') or emp.get('corresAddress'))
    phone = (pran.get('phone_no') or '').strip()
    mobile = (pran.get('mobile_no') or emp.get('permanentContactNo') or emp.get('corresContactNo') or '').strip()
    email = (pran.get('email_id') or emp.get('email_ped') or '').strip()
    acno = (pran.get('account_no') or emp.get('bankacno') or '').strip()
    bname = (emp.get('bank_name') or '').strip()
    bbranch = (emp.get('branch_name') or '').strip()
    baddr = (emp.get('bank_addr') or '').strip()
    bmicr = (pran.get('micr_code') or emp.get('bank_micr') or '').strip()
    doj = _fmt_dt(pran.get('dateofjoin') or emp.get('dateofjoining') or emp.get('dateofappointment'))
    dor = _fmt_dt(pran.get('dateofretire') or emp.get('dateofretirement'))
    ppan = (pran.get('ppan_no') or '').strip()
    today_dmy = datetime.now().strftime('%d-%b-%Y')

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"PRAN Form - {name}")

    # --- PAGE 1 ---
    if os.path.exists(LOGO_PATH):
        try:
            c.drawImage(ImageReader(LOGO_PATH), 29, 744, width=64, height=64, mask='auto')
        except Exception:
            pass
    c.setFont('Helvetica-Bold', 11)
    c.drawCentredString(325, 800, "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL")
    c.drawCentredString(325, 786, "UNIVERSITY HISSAR")
    c.drawCentredString(325, 770, "FORM OF APPLICATION FOR PRAN")
    c.drawCentredString(325, 755, "(Permanent Retirement Account Number)")

    # Outer header box (x=24..565, y=476..715)
    bx, by_top, bw, bh = 24, 715, 541, 239
    split_x = 405
    mid_y = 579
    sig_y = 510
    c.setLineWidth(0.95)
    c.rect(bx, by_top - bh, bw, bh)
    c.line(split_x, by_top, split_x, by_top - bh)
    c.line(bx, mid_y, bx + bw, mid_y)
    c.line(split_x, sig_y, bx + bw, sig_y)

    # Left-top inside box
    c.setFont('Helvetica-Bold', 9.5)
    t_title = "Application for Allotment of Permanent Retirement Account Number(PRAN)"
    c.drawString(39, 699, t_title)
    c.line(39, 697, 39 + c.stringWidth(t_title, 'Helvetica-Bold', 9.5), 697)
    c.setFont('Helvetica', 9)
    _draw_multiline(c, ["Ackowledgement No.", "(To be filled by FC)"], 38, 658, size=9, leading=11.5)
    _draw_multiline(c, ["Permanent Retirement Account Number", "(To be filled by FC after PRAN generation)"], 38, 619, size=9, leading=11.5)

    # Photo inner box (x=430..545, y=590..715)
    _draw_photo_box(c, 430, 590, 115, 125, img_bytes=photo_bytes)
    if not photo_bytes:
        _draw_cell_text(c, "To affix recent\nColoured photograph\n(3.5 cm * 2.5 cm)", 430, 715, 115, 125, size=8, leading=10.5, align='center', valign='middle')

    # Left-bottom inside box
    c.setFont('Helvetica-Oblique', 9)
    c.drawString(38, 562, "Sir/Madam,")
    c.setFont('Helvetica', 8)
    c.drawString(55, 537, "I hereby request that a permanent retirement account number be alloted to me.")
    c.drawString(55, 517, "I give below necessary particulars :")
    c.setFont('Helvetica-Bold', 10)
    c.drawString(37, 483, "Section A - Subscriber Personal Details")

    # Right-bottom label
    _draw_cell_text(c, "Signature/Left Thumb Impression\nof Subscriber in black ink", split_x, sig_y, bx + bw - split_x, sig_y - (by_top - bh), size=8, leading=10, align='center', valign='middle')

    # Section A items 1..12
    sec_a = [
        ("1.", "Name", name, 458),
        ("2.", "Gender", gender, 434),
        ("3.", "Date of Birth", dob, 409),
        ("4.", "PAN", pan, 388),
        ("5.", "Father's Name", fname, 367),
        ("6.", "Present Address", pres_addr, 345),
        ("7.", "Permanent Address", perm_addr, 314),
        ("8.", "Phone No.", phone, 288),
        ("9.", "Mobile No.", mobile, 267),
        ("10.", "Email ID", email, 242),
        ("11.", "Bank Details", "", 221),
    ]
    for num, lbl, val, yy in sec_a:
        c.setFont('Helvetica', 9)
        c.drawString(37, yy, num)
        c.drawString(54, yy, lbl)
        if val:
            _draw_wrapped(c, val, 194, yy, 355, size=9, leading=11.5)

    bank_subs = [
        ("Bank A/c Number", acno, 201),
        ("Bank Name", bname, 179),
        ("Bank Branch", bbranch, 158),
        ("Bank Address", baddr, 134),
        ("Bank MICR Code", bmicr, 113),
    ]
    for lbl, val, yy in bank_subs:
        c.setFont('Helvetica', 9)
        c.drawString(64, yy, lbl)
        if val:
            c.drawString(194, yy, val)

    c.setFont('Helvetica', 9)
    c.drawString(37, 94, "12.")
    c.drawString(54, 94, "Value Added Services")

    # Horizontal rule + Bottom declaration & signature box
    c.line(23, 77, 576, 77)
    c.setFont('Helvetica', 9)
    c.drawString(37, 64, "I                                                                     ,the applicant, do hereby declare that")
    c.drawString(37, 52, "what is stated above is true to the best of my information & belief.")
    c.rect(438, 20, 128, 56, stroke=1, fill=0)
    c.showPage()

    # --- PAGE 2 ---
    c.setFont('Helvetica', 9)
    c.drawString(37, 800, f"Date :     {today_dmy}")
    c.rect(438, 783, 128, 25, stroke=1, fill=0)
    c.line(438, 805, 566, 805)
    _draw_cell_text(c, "Signature/Left Thumb Impression\nof Subscriber", 438, 805, 128, 22, size=8, leading=9.5, align='center', valign='middle')

    c.setFont('Helvetica-Bold', 10)
    c.drawString(37, 714, "Section B - Subscriber Employment Details to be filled and attested by DDO")

    c.setFont('Helvetica', 9)
    c.drawString(37, 671, "1.    Date of Joining")
    c.drawString(192, 671, doj)
    c.drawString(327, 673, "2.    Date of Retirement")
    c.drawString(460, 673, dor)

    sec_b = [
        ("3.", "PPAN", ppan, 647),
        ("4.", "Group of the Employee", "", 624),
        ("5.", "Office", emp.get('co_name') or '', 601),
        ("6.", "Department", emp.get('dept_name') or '', 578),
        ("7.", "Ministry", "", 555),
        ("8.", "DDO Registration Number", "", 531),
        ("9.", "PAO/CDDO Registration Number", "", 507),
        ("10.", "Basic Salary", _fmt_amt(emp.get('paylastdraw')) if float(emp.get('paylastdraw') or 0) > 0 else "", 484),
        ("11.", "Pay Scale", emp.get('grade_name') or '', 462),
    ]
    for num, lbl, val, yy in sec_b:
        c.drawString(37, yy, num)
        c.drawString(54, yy, lbl)
        if val:
            c.drawString(192, yy, val)

    c.line(19, 388, 577, 388)
    _draw_multiline(c, [
        "Certified that the above declaration has been signed / thumb impressed before me by",
        "after he / she has read the entries / entries have been read over to him / her by me and got confirmed by him/her. Also certified",
        "that the date of birth and employment details is as per employee records available with the Department.",
    ], 37, 364, size=8.5, leading=11.5)

    c.rect(65, 268, 187, 48, stroke=1, fill=0)
    c.setFont('Helvetica', 8.5)
    c.drawString(51, 250, "Signature of the Authorised Person")
    c.drawString(51, 239, "Designation of the Authorised Person :")

    c.rect(326, 252, 168, 64, stroke=1, fill=0)
    c.line(326, 268, 494, 268)
    _draw_cell_text(c, "Rubber stamp of the DDO", 326, 268, 168, 16, size=8.5, align='center', valign='middle')
    c.drawString(312, 231, "Name of the DDO")
    c.showPage()

    # --- PAGE 3 ---
    c.setFont('Helvetica-Bold', 10)
    c.drawString(37, 755, "Section C - Subscriber Nomination Details")
    if nominees:
        c.setFont('Helvetica', 8.5)
        ny = 735
        for i, n in enumerate(nominees, 1):
            c.drawString(45, ny, f"{i}. {n.get('membername') or ''}  |  Relation: {n.get('relationwithemp') or ''}  |  Share: {n.get('percentshare') or 0}%")
            ny -= 14

    c.setFont('Helvetica-Bold', 10)
    c.drawString(37, 566, "Section D - Subscriber Scheme Details")
    if schemes:
        c.setFont('Helvetica', 8.5)
        sy = 546
        for i, sc in enumerate(schemes, 1):
            c.drawString(45, sy, f"{i}. Manager: {sc.get('managercode') or ''}  |  Scheme: {sc.get('schemeid') or ''}  |  Share: {sc.get('percentageshare') or 0}%")
            sy -= 14

    c.setFont('Helvetica-Bold', 10)
    c.drawString(37, 354, "Section E - Declaration")
    _draw_multiline(c, [
        "I understand that there would be PFRDA approved Terms and Conditions for Subscribers on the CRA website governing I - Pin",
        "(to access CRA/NPSCAN and view details) & T - Pin. I agree to be bounded by the said terms and conditions and understand",
        "that CRA may, as approved by PFRDA, amend any of the services completely or partially without any new Declaration /",
        "undertaking being signed.",
    ], 37, 329, size=8.5, leading=11.5)

    # Bottom declaration & signature box
    c.rect(31, 187, 541, 69, stroke=1, fill=0)
    c.line(445, 256, 445, 187)
    c.line(445, 209, 572, 209)
    c.setFont('Helvetica', 8.5)
    c.drawString(37, 240, "                                                                          , the applicant, do hereby declare that what is")
    c.drawString(37, 229, "stated above is true to the best of my information & belief.")
    c.drawString(37, 199, f"Date :       {today_dmy}")
    _draw_cell_text(c, "Signature/Left Thumb Impression\nof Subscriber", 445, 209, 127, 22, size=8, leading=9.5, align='center', valign='middle')

    c.save()
    buf.seek(0)
    return buf


# =========================================================================
# 3. PENSION FILE PDF (29 PAGES — EXACT LIVE CCS HAU PENSION DOCKET)
# =========================================================================
def generate_pension_file_pdf(emp_id):
    bundle = _fetch_form_bundle(emp_id)
    if not bundle:
        return None
    emp = bundle['emp']
    fam_members = bundle['fam_members']

    name = (emp.get('empname') or '').strip()
    sal = (emp.get('salutation_name') or 'Dr.').strip()
    sal_name = f"{sal}   {name}" if sal else name
    desg = (emp.get('desg_name') or '').strip()
    dept = (emp.get('dept_name') or '').strip()
    fname = (emp.get('fathername') or '').strip()
    dob = _fmt_dt(emp.get('dateofbirth'))
    doj = _fmt_dt(emp.get('dateofjoining') or emp.get('dateofappointment'))
    dor = _fmt_dt(emp.get('dateofretirement'))
    pen_start = _fmt_dt(emp.get('pensionstartdate'))
    gpf = (emp.get('gpf_no') or '').strip()
    pres_addr = _clean_addr(emp.get('corresAddress') or emp.get('permanentAddress'))
    perm_addr = _clean_addr(emp.get('permanentAddress') or emp.get('corresAddress'))
    rel_name = (emp.get('religion_name') or '').strip()
    ptype_lbl = 'Family Pension' if (emp.get('pensiontype') or 'M').upper() == 'F' else 'Monthly Pension'
    height = (emp.get('height') or '').strip()
    id_mark = (emp.get('identificationmark') or '').strip()
    today_dmy = datetime.now().strftime('%d-%b-%Y')

    sy, sm, sd = _calc_service_ymd(emp.get('dateofjoining') or emp.get('dateofappointment'), emp.get('dateofretirement'))
    qs_yy = int(emp.get('Qualifyingserviceyy') or 0)
    qs_mm = int(emp.get('Qualifyingservicemm') or 0)
    qs_dd = int(emp.get('Qualifyingservicedays') or 0)
    nqs_yy = int(emp.get('NonQualifyingserviceyy') or 0)
    nqs_mm = int(emp.get('NonQualifyingservicemm') or 0)
    nqs_dd = int(emp.get('NonQualifyingservicedays') or 0)
    avg_emol = float(emp.get('avgemoluments') or 0)
    basic_pen = float(emp.get('pension') or 0)
    comm_pct = float(emp.get('commutedpersentage') or 0)
    mon_comm = float(emp.get('monthlycommutedamt') or 0)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Pension File - {name}")

    # --- PAGE 1: PENSION FILE COVER ---
    if os.path.exists(LOGO_PATH):
        try:
            c.drawImage(ImageReader(LOGO_PATH), 29, 748, width=64, height=64, mask='auto')
        except Exception:
            pass
    c.setFont('Helvetica-Bold', 11)
    c.drawCentredString(330, 796, "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR")
    c.drawCentredString(339, 773, "PENSION FILE")
    c.setFont('Helvetica', 9.5)
    c.drawString(413, 741, "Office")
    c.drawString(413, 722, f"Department    :  {dept}")

    # Bordered 8-item box (x=20..575, y=296..677)
    x0, y0, w0 = 20, 677, 555
    row_hs = [46, 26, 26, 26, 30, 42, 48, 60, 77]
    tot_h = sum(row_hs)
    c.setLineWidth(0.95)
    c.rect(x0, y0 - tot_h, w0, tot_h)
    cy = y0
    for rh in row_hs[:-1]:
        cy -= rh
        c.line(x0, cy, x0 + w0, cy)

    c.setFont('Helvetica', 9.5)
    p1_entries = [
        (655, "1.", "Name & Designation", ":", f"{sal_name}" + (f", {desg}" if desg else "")),
        (615, "2.", "Father's/Husband's Name", ":", fname),
        (589, "3.", "Date of birth", ":", dob),
        (563, "4.(i)", "GPF No.", ":", gpf),
        (536, "  (ii)", "Previous CPF No. (if any)", ":", ""),
        (497, "5.", "Date of retirement/Voluntary retirement", "", f":       {dor}"),
        (459, "6.", "Class of Pension", ":", f"                                                                      {ptype_lbl}"),
        (408, "7.", "Present Address", ":", pres_addr),
        (347, "8.", "Address after retirement", ":", perm_addr),
    ]
    for yy, num, lbl, col, val in p1_entries:
        c.drawString(33, yy, num)
        c.drawString(69, yy, lbl)
        if col:
            c.drawString(218, yy, col)
        if val:
            _draw_wrapped(c, val, 248 if col else 258, yy, 315, size=9.5, leading=12.5)
    c.drawString(348, 444, "SUPERANNUATION / RETIRING")

    c.drawString(445, 187, "Signatures of Pensioner")
    c.drawString(465, 128, "Signatures of HOD")
    c.showPage()

    # --- PAGE 2: FORM PEN 16 (PART 1) ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(321, 778, "(FORM PEN 16)")
    c.drawCentredString(305, 751, "FORM OF LETTER TO THE COMPTROLLER FORWARDING THE")
    c.drawCentredString(305, 736, "PENSION PAPERS OF A UNIVERSITY EMPLOYEE")
    c.setFont('Helvetica', 9.5)
    c.drawString(58, 701, "From")
    _draw_multiline(c, ["The", "(Concerned HOD/Office)"], 93, 689, size=9.5, leading=12.5)
    c.drawString(114, 665, "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR")
    c.drawString(58, 634, "To")
    _draw_multiline(c, [
        "The                                       (Controlling Officer)",
        "(Concerned HOD/Office)",
        "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR",
    ], 93, 622, size=9.5, leading=12.5)
    c.drawString(95, 567, "Memo No.                                           Dated")
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(58, 540, "Sub. :   Pension papers of Sh./Smt./Kumari/Dr")
    c.setFont('Helvetica', 9.5)
    c.drawString(280, 540, sal_name)
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(90, 526, "for authorization of pension.")
    c.setFont('Helvetica', 9.5)
    c.drawString(93, 486, f"Enclosed please find herewith the pension papers of Sh./Smt./Kumari/Dr {sal_name}")
    c.drawString(58, 473, "of this department/office                    further necessary action.")
    c.drawString(93, 437, "2. It is certified that the applicant has not taken any non-refundable advance out of CPF (U: Share) for")
    c.drawString(58, 424, "purchase of plot/construction.")
    c.drawCentredString(312, 400, "OR")
    c.drawString(93, 376, "The details of non-refundable advance drawn out of Univ.contribution for the said purpose are under :-")
    c.showPage()

    # --- PAGE 3: FORM PEN 16 (PART 2) + ENCLOSURES 1..13 ---
    _draw_multiline(c, [
        "              It is certified that the Principal amount alongwith interest of the advances drawn as per details given at",
        "pre page has been recovered from the official.",
        "",
        f"              3. It is further certified that nothing is due against Sh./Smt./Dr. {sal_name}",
        "in respect of any other item as also ascertained from other offices of the University for which a circular was",
        "issued vide this office letter No................................................ dated................................ No dues cetificate",
        "as have received from DEO , Nehru Library, Secy. Faculty Club & Secy. Community Centre are also enclosed.",
        "The income tax as became due has also been recovered at source.",
        "",
        "              4. It is certified that no audit requistion/audit para or minor objection is pending against him/her.",
        "",
        "              5. Your attention is invited to the list of enclosures which is forwarded herewith.",
        "",
        "              6. The receipt of this letter may be acknowledged and this department/office informed that necessary",
        "instructions for the disburesement of the pension have been issued to disbursing authority concerned.",
    ], 58, 773, size=9.5, leading=12.5)
    c.drawRightString(546, 567, "Yours faithfully,")
    c.drawString(58, 519, "List of Enclosures :-")
    c.drawRightString(542, 519, "Head of office/Deptt.")

    enc_ws = [41, 63, 384]  # total 488
    enc_p3 = [
        (32, "1.", "PEN 9", "Particulars to be obtained by the HOD from the retiring employee before eight months\nof retirement(Rule 9.2)."),
        (32, "2.", "PEN 1", "Application from pensioner(To be submitted in duplicate), Rule 9.4, 9.6, 9.7(1), (3)\nand 9.11(1)."),
        (20, "3.", "", "Medical certificate of incapacity. (if the claim is for invalid pension)"),
        (30, "4.", "", "Statement of savings effected and reasons why employment could not be found\nelsewhere (if claim is for compensation pension)"),
        (20, "5.", "", "Service-book (Date of retirement to be indicated in the service book)."),
        (46, "6.", "", "Two specimen signatures (in duplicate) duly attested by D&DO or in case of pensioner\nnot literate enough to sign his name two slips bearing the left hand thumb and finger\nimpression duly attested by D&DO."),
        (32, "7.", "", "Three copies of joint photograph of the employee and his spouse duly attested by the\nhead of office."),
        (30, "8.", "", "Two slips showing the particulars of Height/Identification Marks duly attested by\nD&DO."),
        (30, "9.", "", "Statement indicating reasons for delay for not forwarding application within prescribed\ntime of six months of retirement."),
        (20, "10.", "", "Written statement of employee under rule 9.5(1)(a)(iv)."),
        (46, "11.", "", "No complaint/Enquiry Certficate. In case of suspension etc. brief statement leading to\nreinstatement alongwith a copy of reinstatement order. In case any judicial\n/departmental proceedings are pending, detail thereof."),
        (44, "12.", "", "No demand certificate in respect of long term and other advances outstanding /\npending againstSh./Smt./Dr                                                by HOD and also from Librarian,\nDEO, Secy. Faculty Club and Secy. Community Centre."),
        (20, "13.", "", "Affidavit in respect of long term advances to be submitted by the applicant."),
        (20, "", "", ""),
    ]
    _draw_bordered_rows(c, 56, 452, enc_ws, [
        (rh, [(0, 1, n, 'left', 'top', False), (1, 1, cd, 'center', 'top', False), (2, 1, txt, 'left', 'top', False)])
        for rh, n, cd, txt in enc_p3
    ], size=9, leading=11.5)
    c.showPage()

    # --- PAGE 4: ENCLOSURES 14..25 + CONTROLLING OFFICER ENDORSEMENT ---
    enc_p4 = [
        (30, "14.", 'Form "G"', "Declaration to be furnished by a person to whom an Anticipatory\nDeath-cum-Retirement Gratuity/Pension is sanctioned (P-19)."),
        (24, "15.", "", "Calculation sheet of pension."),
        (22, "16.", "PEN 1G", "Nomination for family pension (P-287 of CSR Vol. II)."),
        (22, "17.", "", "Average emoluments calculation proforma."),
        (20, "18.", "", "L. P. C."),
        (30, "19.", "", "Annexure 'A' to rule 9.15 of CSR Vol. I and Appendix to be signed by the retiring\nemployee."),
        (22, "20.", "", "Copy of option of the employee duly attested."),
        (20, "21.", "", "Qualifying service chart as attached with application form."),
        (20, "22.", "", "Copy of retirement order specifying date of retirement."),
        (28, "23.", "PEN-12A", "Form of application for commutataion of a fraction of pension (Rule 11.2, 11.11,\n11.18, 11.19,11.20) without medical examination."),
        (20, "24.", "", "Certificate of correctness of particulars/calculations by A&AOs of Controlling Officers."),
        (30, "25.", "", "Certificate for foregin service/deputation and receipt of leave salary and pensionary\ncontribution therefore."),
    ]
    _draw_bordered_rows(c, 56, 801, enc_ws, [
        (rh, [(0, 1, n, 'left', 'top', False), (1, 1, cd, 'center', 'top', False), (2, 1, txt, 'left', 'top', False)])
        for rh, n, cd, txt in enc_p4
    ], size=9, leading=11.5)

    c.setFont('Helvetica', 9.5)
    c.drawString(58, 421, "OFFICE OF THE")
    c.drawString(374, 421, "(CONTROLLING OFFICER)")
    c.drawString(58, 357, "Endst. No.")
    c.drawString(374, 357, f"Date :    {today_dmy}")
    _draw_wrapped(
        c,
        f"Forwarded herewith the pension papers in respect of {sal_name} of the Department of {dept} to the Comptroller, CCS HAU, Hisar. It is certified that the particulars furnished in the application and its enclosures including commutation application are in order. Further necessary action to release the PPO may be taken at his end.",
        58, 286, 488, size=9.5, leading=12.5, first_indent=36,
    )
    c.drawCentredString(418, 178, "(Signature)")
    c.drawCentredString(418, 165, "(Designation of Controlling Officer)")
    c.showPage()

    # --- PAGE 5: FORM PEN 9 ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(302, 706, "(FORM PEN 9)")
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(302, 684, "See Rule 9.2")
    _draw_wrapped(c, "Particulars to be obtained by the Head of Office from the retiring University employee before eight months of date of retirement.", 58, 652, 488, size=9.5, leading=12.5, first_indent=34)

    p9_ws = [37, 240, 211]  # total 488
    p9_rows = [
        (26, "1.", "Name of University employee", sal_name),
        (34, "2.", "(i)  Date of birth\n(ii) Date of Retirement/Voluntary Retirement", f"{dob}\n{dor}"),
        (34, "3.", "Two specimen signatures duly attested\n(to be furnished in a seprate sheet)", ""),
        (34, "4.", "Three copies of passport size joint photographs of the\nUnivesity employee with his/her wife/husband.", ""),
        (34, "5.", "Two slips showing the particulars of height and\npersonal identification marks duly attested.", ""),
        (44, "6.", "Present address", pres_addr),
        (44, "7.", "Address after retirement", perm_addr),
        (34, "8.", "Name of the Public Sector Bank Branch through which\nthe University employee wants to draw his pension.", emp.get('bank_name') or ''),
        (34, "9.", "Details of ther family as defined in Appendix of the\nPunjab C. S. R. Vol. II", ""),
    ]
    _draw_bordered_rows(c, 56, 616, p9_ws, [
        (rh, [(0, 1, n, 'center', 'top', False), (1, 1, lbl, 'left', 'top', False), (2, 1, val, 'left', 'top', False)])
        for rh, n, lbl, val in p9_rows
    ], size=9, leading=11.5)

    c.setFont('Helvetica', 9.5)
    c.drawString(58, 276, f"Dated, the   {today_dmy}")
    _draw_multiline(c, ["Signature", "Designation", "Deptt./office"], 408, 276, size=9.5, leading=12.5)

    fn_notes = [
        ("*", "Two slips each bearing the left hand thumb and finger impression attested, may be furnished by a person who is not literate enough to sign his name. If such a University employee on account of Physical disability is unable to give left hand thumb and finger impressions, he may give the thumb and finger impressions of the right hand. Where a University employee has lost both the hands, he may give his toe impression. Impression should be duly attested."),
        ("**", "Only two copies of passport size photographs of self need to be furnished if the University employee is governed by Appendix I of Punjab C. S. R. Vol. II and is unmarried or widower or widow (in case of family pension)."),
        ("***", "Any subsequent change of address should be notified to the head of Office/Comptroller Office."),
        ("****", "Where it is not possible for a University employee to submit a photograph with his/her wife/husband, he/she may submit separate photograph. The photographs shall be attested by Head of office."),
        ("*****", "Applicable only where Appendix I of the Punjab CSR Vol.II is applied to the University employee."),
    ]
    fy = 230
    for star, txt in fn_notes:
        c.setFont('Helvetica', 8.5)
        c.drawString(58, fy, star)
        fy = _draw_wrapped(c, txt, 93, fy, 452, size=8.5, leading=11.5) - 6
    c.showPage()

    # --- PAGE 6: FORM PEN-1 (PART I — ITEMS 1..13) ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(293, 761, "FORM PEN-1(AS CONTAINED IN PSCR VOL. II)")
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(293, 748, "(See Rule 9.4, 9.6, 9.7(1)(3) AND 9.11(1))")
    c.drawCentredString(293, 735, "(To be sent in duplicate)")
    c.drawCentredString(293, 722, "PART - I")

    pen1_ws = [37, 241, 210]  # total 488
    p6_rows = [
        (44, "1.", "Name of University employee", sal_name),
        (32, "2.", "Father's name (and also husband's name in the case\nof a female University employee)", fname),
        (30, "3.", "Date of birth (By christian era)", dob),
        (26, "4.", "Religion and Nationality", rel_name),
        (38, "5.", "Permanent residential address showing village, District\nand state.", perm_addr),
        (72, "6.", "Present and last employment including name of\nestablishment/present office\n\n(i)      Substantive\n(ii)     Officiating, if any", desg),
        (36, "7.", "Date of beginning of service", doj),
        (36, "8.", "Date of ending of service", dor),
        (56, "9.", "(i)      Total of military service for which pension or\n          gratuity was sanctioned.\n(ii)     Amount and nature of any pension/gratuity\n          received for the military service.", ""),
        (36, "10.", "Amount and nature of any pension/gratuity received\nfor previous civil service", ""),
        (58, "11.", "Govt./Univesity Office under which service has been\nrendered in order of employment.\nYear             Months          Days", ""),
        (28, "12.", "Class of pension applicable.", ptype_lbl),
        (160, "13.", 'The date on which action initiated to\n\n(i)  obtain the "No Demand Certificate" from the HOD,\n     Deputy Estate Officer, Librarian, Faculty Club,\n     Community Centre and Deptt. concerned.\n\n(ii) Assess the service and emoluments qualifying for\n     pension as provided in the rule 9.5 and\n\n(iii) Assess the University dues other than the dues\n     relating to the allotment of University accomodation as', ""),
    ]
    _draw_bordered_rows(c, 56, 675, pen1_ws, [
        (rh, [(0, 1, n, 'center', 'top', False), (1, 1, lbl, 'left', 'top', False), (2, 1, val, 'left', 'top', False)])
        for rh, n, lbl, val in p6_rows
    ], size=9, leading=11.5)
    c.showPage()

    # --- PAGE 7: FORM PEN-1 (ITEMS 14..22) ---
    p7_rows = [
        (44, [(0, 1, "14.", 'center', 'top', False), (1, 1, "Details of omissions, imperfections or deficiencies in\nthe service book which have been ignored under rule\n9.5(1)(b)(ii).", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (44, [(0, 1, "15.", 'center', 'top', False), (1, 1, "Total length of qualifying service (for the purpose of\nadding towards broken periods, a month is reckoned\nas thirty days).", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (60, [(0, 1, "15(a).", 'center', 'top', False), (1, 1, "Details of study leave granted to employee with\nofficiating certificate and whether the period counted\ntowards increments ?", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (170, [(0, 1, "16.", 'center', 'top', False), (1, 1, "Period of non-qualifying service.\n\n(i)   Interruption in service condoned under rule 3.17\n       (A) of CSR Vol. II.\n\n(ii)  Extraordinary leave not treated as qualifying for\n       pension.\n\n(iii) Period of suspension not treated as qualifying for\n       pension.\n\n(iv)  Any other service not treated as qualifying for\n       pension.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (160, [(0, 1, "17.", 'center', 'top', False), (1, 2, "Last Emoluments\n\nEmoluments drawn during the last ten months of service\n\n\n\n\n(i)  In case where the last ten months include some period not to be reckoned for calculating average\n     emoluments an equal period backward has to be taken for calculating average emoluments.\n\n(ii) The calculation of average emoluments should be based on actual number of days contained in\n     each month.", 'left', 'top', False)]),
        (46, [(0, 1, "18.", 'center', 'top', False), (1, 1, "Date on which FORM PEN 9 has been obtained from\nthe University employee (to be obtained eight months\nbefore the date of retirement of University employees).", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (48, [(0, 1, "19.", 'center', 'top', False), (1, 1, "(i)   Proposed pension\n\n(ii)  Proposed graded relief", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (24, [(0, 1, "20.", 'center', 'middle', False), (1, 1, "Date from which pension is to be commence", 'left', 'middle', False), (2, 1, pen_start, 'left', 'middle', False)]),
        (44, [(0, 1, "21.", 'center', 'top', False), (1, 1, "Proposed amount of provisional pension, if\ndepartmental or judicial proceeding is instituted\nagainst University employee before retirement.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
        (92, [(0, 1, "22.", 'center', 'top', False), (1, 1, "The amount of family pension becoming payable to\nthe family of University employee, if death takes place\nafter retirement.\n\n(a)  before attaining the age of 65 years.\n\n(b)  after attaining the age of 65 years.", 'left', 'top', False), (2, 1, "", 'left', 'top', False)]),
    ]
    _draw_bordered_rows(c, 56, 801, pen1_ws, p7_rows, size=9, leading=11.5)
    c.showPage()

    # --- PAGE 8: FORM PEN-1 (ITEMS 23..26) ---
    p8_rows = [
        (40, "23.", "Height", height),
        (50, "24.", "Identification Marks", id_mark),
        (36, "25.", "Head of payment of pension", ""),
        (60, "26.", "Head of account to which pension is debitable", ""),
    ]
    _draw_bordered_rows(c, 56, 731, pen1_ws, [
        (rh, [(0, 1, n, 'center', 'top', False), (1, 1, lbl, 'left', 'top', False), (2, 1, val, 'left', 'top', False)])
        for rh, n, lbl, val in p8_rows
    ], size=9, leading=11.5)
    c.setFont('Helvetica', 9.5)
    c.drawString(374, 458, "Signature of Head of Office")
    c.showPage()

    # --- PAGE 9: SPECIMEN SIGNATURES (DUPLICATE TOP & BOTTOM) ---
    def _draw_specimen_half(y_start):
        c.setFont('Helvetica-Bold', 10)
        c.drawCentredString(308, y_start, "SPECIMEN SIGNATURES AND PARTICULARS OF HEIGHT &")
        c.drawCentredString(308, y_start - 14, "IDENTIFICATION MARKS")
        c.setFont('Helvetica', 9.5)
        c.drawString(56, y_start - 30, f"Specimen Signatures of Sh./Smt./Dr. {sal_name}")
        c.drawString(56, y_start - 54, f"Designation : {desg}")
        c.drawString(92, y_start - 78, "1.")
        c.drawString(92, y_start - 90, "2.")
        c.drawCentredString(450, y_start - 110, "Attested")
        c.drawCentredString(450, y_start - 147, "(Signature)")
        c.drawCentredString(450, y_start - 159, "Designation with Stamp")
        c.drawString(56, y_start - 183, f"Signatures of Sh./Smt./Dr. {sal_name}        Designation : {desg}")
        c.drawString(56, y_start - 207, f"Particulars of Height : {height}")
        c.drawString(56, y_start - 231, f"Personal marks of identification : {id_mark}")

    _draw_specimen_half(741)
    c.drawCentredString(450, 472, "Attested")
    c.drawCentredString(450, 435, "(Signature)")
    c.drawCentredString(450, 423, "Designation with Stamp")
    c.setLineWidth(1.2)
    c.line(54, 408, 538, 408)
    _draw_specimen_half(392)
    c.showPage()

    # --- PAGE 10: WRITTEN STATEMENT UNDER RULE 9.5 (I) (IV) ---
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(448, 792, "Attested")
    c.drawCentredString(448, 756, "(Signature)")
    c.drawCentredString(448, 743, "Designation with Stamp")
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 643, "WRITTEN STATEMENT UNDER RULE 9.5 (I) (IV)")
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 591, f"I {name}                                              Designation {desg}")
    c.drawString(56, 579, f"am retiring on {dor}                               file here with a Written Statement giving the total length of qualifying")
    c.drawString(56, 567, "service including details of emoluments drawn during the last ten months but excluding the breaks and other")
    c.drawString(56, 555, "non-qualifying periods of the service as under:")

    c.drawString(56, 507, "1.    Qualifying Services")
    c.drawString(143, 458, "From")
    c.drawString(231, 458, "To")
    c.drawString(301, 458, "Total")
    c.drawString(301, 446, "Year             Month          Days")
    c.drawString(326, 422, f"{qs_yy}                  {qs_mm}                      {qs_dd}")

    c.drawString(56, 385, "2.    Non-qualifying Services")
    c.drawString(90, 350, "(a)                From                           To                        Year             Month          Days")
    c.drawString(321, 322, f"{nqs_yy}                    {nqs_mm}                      {nqs_dd}")
    c.drawString(90, 287, f"(b)                Average emoluments                              {_fmt_amt(avg_emol)}")
    c.drawString(56, 214, f"Dated : {today_dmy}")
    c.drawString(406, 202, "(Signature of retiring official)")
    c.showPage()

    # --- PAGE 11: NO COMPLAINT / ENQUIRY CERTIFICATE ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 648, "NO COMPLAINT / ENQUIRY CERTIFICATE")
    nc_items = [
        ("1.", "Name of retiring employee", sal_name, 610),
        ("2.", "Designation", desg, 574),
        ("3.", "Date of retirement", dor, 538),
        ("4.", "Class of retirement", ptype_lbl, 502),
        ("5.", "Is there is any pending complaint ?", "", 466),
        ("6.", "If there is any pending complaint give the\nlatest position", "", 430),
        ("7", "(i)   Is there is any departmental enquiry pending\n       against the retiring official?", "", 382),
        ("", "(ii)  If yes give latest position", "", 334),
        ("8.", "(i)   Was the official suspended anytime?", "", 298),
        ("", "(ii)  If yes, give brief statement leading to\n       reinstatement after been either suspended\n       or compulsory retired or removed or\n       dismissed from service", "", 262),
    ]
    for num, lbl, val, yy in nc_items:
        c.setFont('Helvetica', 9.5)
        c.drawString(56, yy, num)
        _draw_multiline(c, lbl.split('\n'), 91, yy, size=9.5, leading=12.5)
        c.drawString(303, yy, ":")
        if val:
            c.drawString(316, yy, val)
    c.drawString(362, 115, "Signature of Head of Deptt./ Office")
    c.drawString(362, 90, f"Date : {today_dmy}")
    c.showPage()

    # --- PAGE 12: NO DUES CERTIFICATE ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 646, "NO DUES CERTIFICATE")
    c.setFont('Helvetica', 9.5)
    c.drawString(127, 601, "Certified that there is no long term advance and any other advance outstanding/pending against")
    c.drawString(56, 588, f"Sh. {name}                                                                                      Designation {desg}")
    c.drawString(56, 576, f"whose date of Retirement is {dor}        and his date of birth is {dob}.")
    c.setFont('Helvetica-Bold', 9.5)
    l1 = "No dues certificates from University Librarian, D. E. O., Faculty Club/Community Centre and all"
    l2 = "concerned of this department/office have been obtained and nothing is due against him."
    c.drawString(56, 479, l1)
    c.line(161, 477, 444, 477)
    c.drawString(56, 466, l2)
    c.line(56, 464, 204, 464)
    c.setFont('Helvetica', 9.5)
    c.drawString(362, 324, "Signature of Head of Office/Deptt.")
    c.drawString(362, 298, f"Dated : {today_dmy}")
    c.showPage()

    # --- PAGE 13: DECLARATION NON-RECEIPT + AFFIDAVIT ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 619, "DECLARATION REGARDING NON-RECEIPT OF PENSION")
    _draw_wrapped(
        c,
        "I hereby declare that I have neither applied for nor received any pension in respect of any portion of the service included in this application for pension and in respect of which pension is claimed herein nor shall I submit an application hereafter without quoting a reference to this application and the orders which may be passed thereon.",
        56, 571, 488, size=9.5, leading=12.5, first_indent=70,
    )
    c.setFont('Helvetica', 9.5)
    c.drawString(127, 499, f"Date : {today_dmy}")
    c.drawString(372, 499, "(Signature of officer/official)")
    c.drawString(56, 463, "Attested")
    c.drawString(56, 439, "Head of office")
    c.setLineWidth(1.2)
    c.line(56, 405, 538, 405)

    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 371, "AFFIDAVIT")
    c.setFont('Helvetica', 9.5)
    c.drawString(127, 340, f"I {name}                          S/o/W/o Sh {fname}")
    c.drawString(56, 327, "Resident of house No.                                          (Haryana) employed as")
    c.drawString(56, 314, f"in the {dept}                                      Department, CCS HAU, Hisar do hereby solemnly affirm and declare as under:-")
    c.drawString(56, 290, "1.           that during my whole service I have taken the following loans from University:-")
    for idx, ch in enumerate(['(a)', '(b)', '(c)', '(d)']):
        c.drawString(91, 266 - idx * 12, ch)
    c.drawString(56, 206, "2.           that the principal of all the above loans alongwith interest thereon have been fully paid by me and nothing")
    c.drawString(91, 194, "is outstanding against me.")
    c.drawString(406, 146, "Deponent")
    c.drawString(56, 134, "VERIFICATION")
    c.drawString(91, 109, "Verified that the contents of the above affidavit of mine are true and correct, nothing is concealed there")
    c.drawString(91, 97, "from.")
    c.drawString(406, 61, "Deponent")
    c.showPage()

    # --- PAGE 14: DETAILS OF MEMBERS OF FAMILY + CALCULATION SHEET TITLE ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 622, "DETAILS OF MEMBERS OF FAMILY")
    c.setFont('Helvetica', 9.5)
    c.drawString(127, 594, f"Of Shri  {name}")
    f_ws = [44, 139, 133, 142]
    f_rows = [(20, [(0, 1, "Sr. No.", 'left', 'middle', False), (1, 1, "Name", 'left', 'middle', False), (2, 1, "Relationship with employee", 'left', 'middle', False), (3, 1, "Date of birth", 'left', 'middle', False)])]
    if fam_members:
        for idx, fm in enumerate(fam_members, 1):
            f_rows.append((22, [(0, 1, str(idx), 'center', 'middle', False), (1, 1, fm.get('membername') or '', 'left', 'middle', False), (2, 1, fm.get('relation_name') or '', 'left', 'middle', False), (3, 1, _fmt_dt(fm.get('dob')), 'center', 'middle', False)]))
    else:
        f_rows.append((25, [(0, 1, "1", 'center', 'middle', False), (1, 1, "", 'left', 'middle', False), (2, 1, "", 'left', 'middle', False), (3, 1, "", 'left', 'middle', False)]))
    _draw_bordered_rows(c, 71, 581, f_ws, f_rows, size=9)
    c.setFont('Helvetica', 10)
    c.drawCentredString(297, 415, "CALCULATION SHEET OF PENSION")
    c.showPage()

    # --- PAGE 15: CALCULATION SHEET OF PENSION (ITEMS 1..17) + FORM PEN 12-A HEADER ---
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 792, f"Dr./Shri/Smt. {name}              S/o Shri {fname}")
    calc_items = [
        ("1.", f"Designation of the post from which retired : {desg}"),
        ("2.", f"Office last served                                           : {dept}"),
        ("3.", f"Date of birth                                                   : {dob}"),
        ("4.", f"Date of entry into Govt. service                      : {doj}"),
        ("5.", f"Date of retirement/Superannuation                : {dor}"),
        ("6.", "Rules under which pensionary benefits were settled"),
        ("7.", f"Total period of service                                   : {sy:.2f} Years {sm:.2f} Months {sd:.2f} Days"),
        ("8.", "Period not recognized as service"),
        ("9.", "Period recognized as service"),
        ("10.", f"Average emoluments on which pension fixed : {_fmt_amt(avg_emol)}"),
        ("11.", f"Amount of pension sanctioned Rs. {_fmt_amt(basic_pen)}                      and family pension Rs."),
        ("12.", "Average emoluments for last ten months"),
        ("13.", f"Percentage amount of monthly pension commuted : {comm_pct:.2f}"),
        ("14.", f"Amount of commuted value of pension authorized : {_fmt_amt(mon_comm)}"),
        ("15.", "Death/Retirement Gratuity"),
        ("16.", "Amount of Death/Retirement Gratuity sanctioned"),
        ("17.", "Remarks"),
    ]
    cy = 767
    for num, txt in calc_items:
        c.drawString(56, cy, num)
        c.drawString(91, cy, txt)
        cy -= 24
    c.drawString(372, 344, "(Signature of Head of Deptt./Office)")
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 245, "(FORM PEN 12-A)")
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(297, 232, "(See rules 11.1, 11.11, 11.18, 11.19, 11.20, 11.21)")
    c.drawCentredString(297, 208, "FORM OF A APPLICATION FOR COMMUTATION OF FRACTION OF PENSION WITHOUT")
    c.drawCentredString(297, 195, "MEDICAL EXAMINATION")
    c.showPage()

    # --- PAGE 16: FORM PEN 12-A PART-I ---
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 792, "(to be submitted in duplicate after retirement but within 6 months of the date of retirement)")
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(297, 767, "PART-I")
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 743, "To")
    _draw_multiline(c, [
        "The                                                  ) Here indicate the Designation",
        "                                                        ) & full address of the Head of",
        "                                                        ) Office",
    ], 91, 731, size=9.5, leading=12.5)
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(91, 682, "Sub : Commutation of pension without medical examination")
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 646, "Sir")
    c.drawString(91, 634, "I furnish below the relevant particulars and request that may be permitted to commute a part of my")
    c.drawString(56, 621, "pension indicated below :-")

    p16_items = [
        ("1.", "Name (in Block letters)", name, 585),
        ("2.", "Father's Name\n(also husband's name is case of female\nUniversity employee)", fname, 561),
        ("3.", "Designation at the time of retirement", desg, 513),
        ("4.", "Name of officer/Deptt. in which employed at\nthe time of retirement", dept, 489),
        ("5.", "Date of birth (by Christian era)", dob, 452),
        ("6.", "Date of retirement", dor, 428),
        ("7.", "Class of pension on which retired", ptype_lbl, 404),
        ("8.", "Amount of pension authorized (in case final\namount of pension has not been authorized,\nindicate the amount of provisional pension)", _fmt_amt(basic_pen), 379),
        ("9.", "Fraction of pension proposed to be commuted", f"{comm_pct:.2f}%", 331),
        ("10.", "Designation of the officer who authorized the\nPension and no. and date of the Payment\nOrder, if issued.", "", 307),
        ("11.", "Disbursing authority for payment of pension", "", 258),
    ]
    for num, lbl, val, yy in p16_items:
        c.drawString(91, yy, num)
        _draw_multiline(c, lbl.split('\n'), 108, yy, size=9.5, leading=12)
        if val:
            c.drawString(326, yy, val)
    _draw_multiline(c, [
        "**(a)   (i)   Branch of the Nationalized Bank with",
        "               complete postal address",
        "         (ii)  Bank Account No. to which monthly pension",
        "               is being credited/to be credited each month",
    ], 81, 246, size=9.5, leading=12)
    c.drawString(56, 173, "Place")
    c.drawString(354, 173, "Signature")
    c.drawString(56, 149, "Date")
    c.drawString(354, 149, "Postal Address")
    c.showPage()

    # --- PAGE 17: FORM PEN 12-A PART-II & PART-III ---
    c.setFont('Helvetica-Oblique', 9.5)
    c.drawString(55, 792, "Note")
    c.setFont('Helvetica', 9.5)
    _draw_multiline(c, [
        "(i)   The payment of commuted value of pension shall be made through the disbursing authority from",
        "      which pension is being drawn. It is not open to applicant to draw the commuted value of pension",
        "      from disbursing authority other than the disbursing authority from which pension is being drawn.",
        "",
        "(ii)  The applicant should indicate the fraction of the amount of monthly pension (subject to the",
        "      maximum of 40% of the pension thereof) which he desired to commute and not the amount in",
        "      rupees.",
    ], 90, 792, size=9.5, leading=12)
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(297, 695, "PART-II")
    c.setFont('Helvetica', 9.5)
    c.drawString(55, 670, "No.")
    c.drawString(423, 670, "Dated.")
    _draw_multiline(c, [
        "Forwarded to the Comptroller, CCS HAU, Hisar with the remarks that",
        "",
        "(i)   the particulars furnished by the applicant in part-I have been verified and correct.",
        "",
        "(ii)  the applicant is eligible to get a fraction of his pension commuted without medical examination.",
        "",
        "(iii) the commuted value of pension determined with reference to the table applicable at present comes",
        "      to Rs.",
        "",
        "(iv) The amount of residue Pension after commutation will be Rs.",
    ], 90, 646, size=9.5, leading=12)
    _draw_multiline(c, [
        "2.    It is requested that further action to authorize the payment of the amount of commuted",
        "      value of pension may be taken in accordance with rule 11.21 of these rules.",
        "",
        "3.    The receipt of para I of the Form has been acknowledged in Para III which has been forwarded",
        "      separately to the application on",
        "",
        "4.    The commuted value of Pension is debitable to CCS HAU Pension fund Account.",
    ], 72, 513, size=9.5, leading=12)
    c.drawString(55, 404, "Place")
    c.drawString(353, 404, "Signature")
    c.drawString(55, 380, "Dated")
    c.drawString(353, 380, "Head of Deptt./Office")
    c.setFont('Helvetica-Bold', 9.5)
    c.drawCentredString(297, 343, "PART-III")
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(297, 319, "ACKNOWLEDGEMENT")
    c.drawString(108, 294, f"Received from Sh. {name} Application in Part-I of form 12 for the commutation of a fraction of")
    c.drawString(55, 282, "pension without medical examination.")
    c.drawString(55, 246, "Place")
    c.drawString(353, 246, "Signature")
    c.drawString(55, 222, "Dated")
    c.drawString(353, 222, "Head of Deptt./Office")
    c.setFont('Helvetica-Oblique', 9.5)
    c.drawString(55, 185, "Note:")
    c.setFont('Helvetica', 9.5)
    _draw_multiline(c, [
        "This acknowledgement is to be signed, stamped, and dated and is to be detached from the form and",
        "handed over to the applicant. If the form has been received by post, has to be acknowledged on the",
        "same day and the acknowledgement sent under registered cover.",
    ], 90, 185, size=9.5, leading=12)
    c.showPage()

    # --- PAGE 18: FORM "G" ---
    c.setFont('Helvetica-Bold', 10.5)
    c.drawCentredString(297, 788, 'FORM "G"')
    _draw_multiline(c, [
        "       Declaration to be furnished by a pensioner to whom Anticipated Death-cum-Retirement Gratuity is",
        "sanctioned.",
        "",
        "       Whereas the                                                              (here state the designation of the officer",
        "sanctioning the advance) has consented provisionally to advance to me the sum of Rs.",
        "                                          in anticipation of the completion of the enquiries necessary to enable the Govt. to fix",
        "the amount of gratuity/pension/Death-cum-retirement gratuity/family pension payable to me as the",
        "nominee/legal heir of Sh./Smt",
        "",
        "       I hereby acknowledge that in accepting this advance I fully understand that any gratuity/pension/Death-",
        "cum-retirement gratuity/family pension payable to me is subject to revision on the completion of the",
        "necessary formal enquiries and I promise to raise, no objection to such revision on the ground that the",
        "provisional gratuity/pension/Death-cum-retirement gratuity/family pension which may be finally sanctioned to",
        "me in excess of gratuity/pension/Death-cum-retirement gratuity/family pension that may be finally sanctioned",
        "to me.",
    ], 72, 758, size=9.5, leading=12.5)
    _draw_multiline(c, ["Signature", "", "Designation (of University employee)", "", "Station", "", "Date"], 317, 493, size=9.5, leading=12.5)
    c.drawString(72, 396, "Witness (with address)")
    c.drawString(72, 371, "1.")
    c.drawString(72, 359, "2.")
    c.drawString(370, 310, "Attested")
    c.showPage()

    # --- PAGE 19: FORM PEN 1 G (NOMINATION FOR FAMILY PENSION) ---
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(297, 773, "FORM PEN 1 G")
    c.drawCentredString(297, 743, "NOMINATION FOR FAMILY PENSION")
    _draw_wrapped(
        c,
        "I hereby nominate the persons mentioned below who are members of my family, to receive in the order shown below the family pension which may be granted by University in the event of my death after completion of 10 years of qualifying service.",
        55, 706, 488, size=9.5, leading=12.5, first_indent=36,
    )
    c.setFont('Helvetica', 9.5)
    c.drawString(90, 476, "This nomination supersedes the nomination made by me on")
    c.drawString(55, 463, "which stands cancelled.")
    c.drawString(55, 439, "N. B. :        The officer should draw lines across the blank space but the last entry to prevent the insertion of")
    c.drawString(108, 427, "any name after he signed.")
    c.drawString(108, 403, "Dated this                                        day of                     Month                          Year                          at")
    c.drawString(353, 354, "Signature of employee")
    c.drawString(72, 294, "Witness to signature")
    c.drawString(72, 270, "1.")
    c.drawString(72, 258, "2.")
    c.drawCentredString(297, 209, "(To be filled by the Head of office in the case of a Non-gazatted Officer)")
    c.drawString(72, 185, "Nominated by")
    c.drawString(317, 185, "Signature of Head of office")
    c.drawString(72, 161, "Designation")
    c.drawString(317, 161, "Date")
    c.drawString(72, 137, "Office")
    c.drawString(317, 137, "Designation")
    c.showPage()

    # --- PAGE 20: CALCULATION SHEET ON BASIS OF AVERAGE EMOLUMENTS ---
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(297, 792, "CALCULATION SHEET OF PENSION AND FAMILY PENSION ON THE BASIS OF AVERAGE")
    c.drawCentredString(297, 780, "EMOLUMENTS")
    c.drawString(91, 743, "A.           Average emoluments              From                   To                        Rate                     Amount")
    c.drawString(126, 731, "For last 10 months")
    c.drawString(91, 682, "B.           PENSION CALCULATION")
    c.drawString(91, 634, "C.           Family pension")
    c.drawString(126, 621, "(See relevant rules)")
    c.setFont('Helvetica-Oblique', 9.5)
    c.drawString(126, 585, "Enhanced family pension : Rs.")
    c.drawString(126, 573, "Normal family pension : Rs.")
    c.setFont('Helvetica', 9.5)
    c.drawString(91, 524, "Date :")
    c.drawCentredString(446, 524, "Signature")
    c.drawCentredString(446, 512, "Head of Office/Deptt.")
    c.drawString(56, 463, "For Controlling Officer")
    c.line(56, 461, 148, 461)
    c.drawString(91, 439, "It is certified that the average emoluments/pension/family pension as have been worked out above the")
    c.drawString(56, 427, "department have been duly checked and found correct.")
    c.drawString(56, 378, "Date :")
    c.drawString(406, 378, "Controlling Officer")
    c.drawString(56, 305, "*(Formula)")
    c.drawString(126, 281, "Average Emoluments")
    c.line(126, 279, 212, 279)
    c.drawString(161, 268, "2")
    c.drawString(248, 281, "X")
    c.drawString(283, 281, "No. of six monthly period (Max. 66)")
    c.line(283, 279, 418, 279)
    c.drawString(337, 268, "66")
    c.drawString(56, 232, "(Pensions fixed in rupees shall be rounded off to the next higher rupee. In other words the fraction of a rupee")
    c.drawString(56, 220, "shall be rounded off to next higher rupee).")
    c.showPage()

    # --- PAGE 21: LAST PAY CERTIFICATE (FRONT) ---
    c.setFont('Helvetica', 9.5)
    c.drawString(55, 792, "1.")
    _draw_multiline(c, [
        "Office of the",
        "No",
        "Office Case",
        f"LAST PAY CERTIFICATE OF Mr./Mrs. {name}",
        "of the                                                                    Proceeding on",
        "                                          RETIREMENT (Nature of retirement) w.e.f",
    ], 90, 792, size=9.5, leading=12)
    c.drawString(55, 706, "2.           He has been paid upto                                                                      at following rate :")
    c.drawString(160, 670, "Particulars                                                                  Rs.                       P.")
    earns = ["1.   PAY+D.P.", "2.   SP/PP", "3.   DA/ADA", "4.   HRA", "5.   CCA", "6.   FIXED MEDICAL ALLOWANCE", "1.   Conveyance Allow./Medical Reimbursement"]
    yy = 646
    for e in earns:
        c.drawString(90, yy, e); yy -= 24
    c.drawString(107, yy, "DEDUCTIONS"); yy -= 24
    deds = ["1.   GPF Monthly Subscription", "2.   GPF ADVANCE", "3.   HRA", "4.   CAR/Scooter advance", "5.   G.S.L.I.S", "6.   HOUSE RENT DUES", "7.   PII"]
    for d in deds:
        c.drawString(90, yy, d); yy -= 24
    c.drawString(55, 282, "3.           He has made over charge of the office of                                                                                           on the")
    c.drawString(230, 270, "noon of the")
    c.drawString(55, 246, "4.           Recoveries are to be made from the pay of the University employee as detailed on the reverse.")
    c.drawString(55, 222, "5.           He has been paid leave salary as detailed below. Deduction has been made as noted on the reverse:")
    c.drawString(90, 198, "From                           to                         at                         Rs.")
    c.drawString(90, 186, "Amount")
    c.setFont('Helvetica-Oblique', 9.5)
    c.drawString(55, 161, "Note :")
    c.setFont('Helvetica', 9.5)
    c.drawString(90, 161, "Details of recoveries are given on the back side. Increment accrues on                                      Every year.")
    c.drawString(405, 137, "Signature (with stamp)")
    c.drawString(405, 125, "Head of Department")
    c.showPage()

    # --- PAGE 22: DETAILS OF RECOVERIES (REVERSE OF LPC) ---
    c.setFont('Helvetica-Bold', 10)
    c.drawCentredString(297, 782, "DETAILS OF RECOVERIES")
    c.setFont('Helvetica', 9.5)
    c.drawString(72, 753, "Name of recovery")
    c.drawString(72, 728, "Amount : Rupees")
    c.drawString(72, 704, "To be recovered in                                                                      Instalments")
    c.drawCentredString(297, 667, "SALARY DEDUCTIONS MADE FROM LEAVE SALARY")
    for yy in (643, 619, 595):
        c.drawString(72, yy, "From                                         to                                       on account of                                          Rs")
    c.drawString(405, 558, "Head of office/Deptt.")
    c.drawString(405, 534, "Signature with stamp")
    c.drawString(72, 485, "Name of               Pay         Gratuity       Fee        Funds and other                 Amount of Income              Remarks")
    c.drawString(72, 473, "Months                                                                       Deductions                        tax recovered")
    for idx, mn in enumerate(["April 20", "May 20", "June 20", "July 20", "August 20", "September 20", "October 20", "November 20", "December 20", "January 20", "February 20", "March 20"]):
        c.drawString(72, 437 - idx * 24, mn)
    c.drawString(90, 146, "He took over/assumed charge of the office of")
    c.drawString(72, 134, "on the                                                                    noon at")
    c.drawString(370, 110, "Signature")
    c.drawString(370, 86, "Designation")
    c.showPage()

    # --- PAGE 23: ANNEXURE 'A' + AUTHORITY LETTER ---
    c.setFont('Helvetica', 9.5)
    c.drawString(90, 780, "Declaration/Undertaking to refund pension if paid in excess (ANNEXURE'A' To Rule 9.15 of Punjab Civil")
    c.drawString(55, 768, "Services Rules Volume II to be signed by the Retiring University employee )")
    _draw_multiline(c, [
        "          Whereas the                                                          CCS HAU, Hisar",
        f"has consented to grant me the sum of Rs. {_fmt_amt(basic_pen)}                                                                         as the amount of my",
        f"pension w.e.f. {pen_start}                      subject to revision of the same being found to be in excess of that to which",
        "I am entitled under the rules and I promise to raise no objection to revision. I further promise to refund any",
        "amount paid to me in excess of that to which I may be eventually found entitled.",
    ], 55, 743, size=9.5, leading=12)
    c.drawString(370, 658, "Signature of University employee")
    c.drawString(90, 634, "1.           Signature")
    c.drawString(125, 610, "Address & Occupation of witness")
    c.drawString(90, 585, "2.           Signature")
    c.drawString(125, 561, "Address & Occupation of witness")
    c.drawString(90, 524, "The declaration should be witnessed by two persons of the respective town, village or Pargana in which")
    c.drawString(55, 512, "the applicant resides.")
    c.drawString(55, 463, "Attested")
    c.drawString(55, 439, "(Head Of Deptt./Office)")
    c.setFont('Helvetica-Bold', 9.5)
    auth_t = "AUTHORITY LETTER TO RECOVER UNIVERSITY DUES FROM PENSION"
    c.drawCentredString(308, 415, auth_t)
    c.line(148, 413, 468, 413)
    _draw_wrapped(
        c,
        "I hereby authorize Comptroller, CCS HAU, Hisar to recover any University dues such as; over payment of pay, allowances, leave salary or to be admitted any obvious dues such as; house rent, postal life insurance premium, outstanding house building advance, travelling allowances and other advances or any amount, if any discrepancy, is found recoverable from me at any stage from my pension.",
        55, 391, 488, size=9.5, leading=12, first_indent=36,
    )
    c.setFont('Helvetica', 9.5)
    c.drawString(55, 318, "Attested")
    c.drawString(370, 318, "(Signature of Officer/official)")
    c.drawString(55, 294, "(Head of office)")
    c.showPage()

    # --- PAGE 24: DETAILS OF QUALIFYING SERVICE + FORM PEN-15 CERTIFICATE ---
    c.setFont('Helvetica', 10)
    c.drawCentredString(297, 768, "DETAILS OF QUALIFYING SERVICE")
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(297, 755, "(as defined to in Col. 15 of Form Pen 1)")
    c.drawString(54, 710, "(To be filled up department-wise/designation-wise where the official worked from time to time)")
    c.drawString(54, 686, "Serial No. of service                  Period            Total              Less Non-             Reasons for non-                Net qualifying")
    c.drawString(54, 674, "verification certificate              from    to         period           qualifying             qualifying service                    service")
    c.drawString(54, 662, "as per service book                                      Y      M   D     service                                                                 Y    M   D")
    c.drawString(54, 650, "(give page no. and                                                             Y    M   D")
    c.drawString(54, 638, "part of the service")
    c.drawString(54, 626, "book)")
    c.drawCentredString(479, 370, "Signatures")
    c.drawCentredString(479, 358, "Head of Deptt./office")
    c.setFont('Helvetica-Bold', 9.5)
    t_ver = "FORM OR CERTIFICATE OF VERIFICATION OF SERVICE FOR PENSION"
    c.drawCentredString(297, 333, t_ver)
    c.line(150, 331, 444, 331)
    c.setFont('Helvetica', 9.5)
    c.drawCentredString(297, 320, "(as given in Form PEN-15)")
    c.drawCentredString(297, 308, "CERTIFICATE")
    c.drawString(90, 284, f"It is certified that Sh     {name}                            has completed a qualifying service of")
    c.drawString(90, 272, f"{qs_yy:.2f} years, {qs_mm:.2f} months and {qs_dd:.2f}")
    _draw_wrapped(
        c,
        "days as on the basis of his service documents and in accordance with the rules regarding qualifying service in force at present. The verification done under sub-rules (1) and (2) of rule 5.34-A shall be treated as final and shall not be re-opened except when necessitated by a subsequent change in the rules and orders governing the condition under which the service qualified for pension.",
        54, 260, 488, size=9.5, leading=12,
    )
    c.drawCentredString(479, 187, "Signatures")
    c.drawCentredString(479, 175, "Head of Deptt./office")
    c.showPage()

    # --- PAGE 25: PERIOD OF QUALIFYING SERVICE (i)-(viii) ---
    c.setFont('Helvetica', 9.5)
    c.drawString(55, 792, "Period of qualifying service here as under :-")
    p25_items = [
        ("(i)", "Period and details of earlier/past service other than CCS HAU proposed to be counted after\nobtaining information from previous employer as per statutory provisions."),
        ("(ii)", "Amount and nature of pension/gratuity or any other terminal benefits received for service of the\nabove period."),
        ("(iii)", "Period of war/military service."),
        ("(iv)", "Amount and nature of pension/gratuity and other terminal benefits received for above service."),
        ("(v)", "Details of break in service, if any."),
        ("(vi)", "Details of extra-ordinary leave or any other non-qualifying service not counted for pension."),
        ("(vii)", "Details of service on deputation/foreign service."),
        ("(viii)", "Certified that the leave salary and pension contribution of the above service have been received by\nthe University and deposited in University account and the entries thereof have been made in the\nservice book."),
    ]
    yy = 755
    for num, txt in p25_items:
        c.drawString(72, yy, num)
        yy = _draw_multiline(c, txt.split('\n'), 108, yy, size=9.5, leading=12) - 14
    c.drawString(370, 330, "Signature of Head of Deptt./office")
    c.showPage()

    # --- PAGE 26: CERTIFICATE FOR FOREIGN/DEPUTATION SERVICE ---
    c.setFont('Helvetica', 10)
    c.drawCentredString(297, 769, "CERTIFICATE FOR FOREIGN/DEPUTATION SERVICE")
    c.setFont('Helvetica', 9.5)
    c.drawString(90, 732, f"Certified that Shri {name}              Designation {desg}")
    c.drawString(160, 720, "was on deputation/foreign service in the following Deptt.(s) and during the period noted")
    c.drawString(54, 708, "against them.")
    c.drawString(54, 671, "S. No.                   Name of the Deptt.                                   Designation                                                      Period")
    c.drawString(422, 659, "From                    To")
    _draw_wrapped(
        c,
        "Also certified that the pension, gratuity and leave contributions from the above Deptt.(s) for above period have been duly recovered from the said Deptt.(s) and deposited in the University account and entries thereof have been duly made in the Service Book of the official concerned.",
        54, 417, 488, size=9.5, leading=12, first_indent=36,
    )
    c.drawCentredString(426, 331, "Signature")
    c.drawCentredString(426, 319, "Head of Deptt./office")
    c.showPage()

    # --- PAGE 27: NON-EMPLOYMENT AFFIDAVIT ---
    c.setFont('Helvetica', 10)
    c.drawCentredString(297, 792, "AFFIDAVIT")
    _draw_wrapped(
        c,
        f"I {name} hereby solemnly declare and affirm that I am not employed/re-employed anywhere viz. in Govt./Public Undertaking/Universities/in the establishment paid by Local Bodies/in any type of commercial institutions nor my case for any type of employment in process. I further undertake to inform the University with full facts, if I seek employment anywhere.",
        55, 755, 488, size=9.5, leading=12, first_indent=36,
    )
    c.setFont('Helvetica', 9.5)
    c.drawString(370, 622, "DEPONENT")
    c.drawString(55, 452, "Verification")
    c.line(55, 450, 100, 450)
    _draw_wrapped(c, "Verified that the above contents are true and correct to the best of my knowledge and belief and that nothing there is has been concealed.", 55, 379, 488, size=9.5, leading=12, first_indent=36)
    c.drawString(370, 294, "DEPONENT")
    c.showPage()

    # --- PAGE 28: CHECK LIST (ITEMS 1..8c) ---
    c.setFont('Helvetica', 10)
    c.drawCentredString(297, 792, "CHECK LIST")
    c.setFont('Helvetica', 9.5)
    c.drawString(56, 767, "Sr. No          Question                                                                                                                   Answer")
    c.drawString(423, 755, "Yes                      No")

    chk_p28 = [
        ("1.   (a)", "Has the employee/teacher refunded the amount of non-\nrefundable advance drawn by him out of Univ. share along\nwith interest and has no other advance pending against him ?"),
        ("     (b)", "Whether entry to this effect has also been made in the S.\nBook and get verified from the Audit."),
        ("     (c)", "In case no advance has been drawn has a certificate been\nrecorded in the service book."),
        ("2.   (a)", "Has a list of family members been pasted in the Service\nBook ?"),
        ("     (b)", "Has the proof of age of children been added in the Service\nBook ?"),
        ("3.   (a)", "Has a copy of option been added with the pension case ?"),
        ("     (b)", "Has a copy of option been pasted with the Service Book ?"),
        ("     (c)", "Has an entry of option for pension been made in the\nService Book ?"),
        ("4.   (a)", "Has a copy of retirement orders been added with the\npension case ?"),
        ("     (b)", "Has an entry of retirement made in the S.Book ?"),
        ("5.", "Has an entry of 'Consolidated No Dues Certificate'\nbeen made in the Service Book to the effect that No dues\nfrom all concerned have been obtained and nothing is\ndue against the employee ?"),
        ("6.   (a)", "Has the designation-wise/year-wise service verification\nbeen done in the service book ?"),
        ("     (b)", "Has any benefit under Clause 3.2, 3.3 or 3.4 been claimed,\nif any so, whether a copy of orders of the competent\nauthority attached ?"),
        ("     (c)", "Has the approval of competent authority for the training\nperiod/ad hoc period to be counted as qualifying service\nfor pension been obtained and an entry to this effect made\nin Service Book ?"),
        ("7.   (a)", "Has the calculation sheet for average emoluments been\ngot signed from the HOD/A&AO ?"),
        ("     (b)", "Has the average pay been calculated in accordance with\nthe note below rule 6.23 of CSR Vol II in case of the\nemployee remained on earned leave from                 to\n               before his retirement and his annual increment\nfell due during the leave period ?"),
        ("     (c)", "Has a certificate to the effect that the emoluments of the\nemployee during the preceding 24 months remained\nunchanged except normal increments / ADA etc. been\nrecorded in the service Book ?"),
        ("     (d)", "Has a certificate to the effect that the employee has not\nbeen on deputation been recorded in the Service Book ?\nIf gone on deputation whether his leave salary and pensionary\ncontribution received and such a certificate recorded in\nService Book and ticked from Audit ?"),
        ("8.   (a)", "Has form PEN 12-A for commutation of pension been got\nverified from the A&AO of the Controlling Officer? Has\nthe commuted value been rounded off to the nearest rupee?"),
        ("     (b)", "Has the pension case/commutation pension form (PEN-12 A)\nsubmitted by the employee been diarised in your office?"),
        ("     (c)", "Has the proper commutation table point as given in"),
    ]
    yy = 742
    for num, txt in chk_p28:
        c.setFont('Helvetica', 9)
        c.drawString(56, yy, num)
        yy = _draw_multiline(c, txt.split('\n'), 109, yy, size=9, leading=11.5) - 3
    c.showPage()

    # --- PAGE 29: CHECK LIST (ITEMS 8c cont .. 17) ---
    chk_p29 = [
        ("", "Chapter-II of CSR Vol. II been applied while working out\nthe commutation amount ?"),
        ("9.", "Has the fraction of amount of pension been rounded off to\nthe next higher rupee ?"),
        ("10.", "Has the A&AO of Controlling Officer recorded a\ncertificate that the particulars/calculations as given in\nthe forms are correct, while forwarding the pension case."),
        ("11.", "Has the personal files of the employee been added ?"),
        ("12.", "Has three copies of joint photograph of the employee/his\nspouse duly attested been added with the personal case."),
        ("13", "Has a certificate to the effect that no audit objection/audit\nrequisition is outstanding against the official been recorded\nin the Service Book?"),
        ("14.  (a)", "Has a certificate to the effect that enquiry is pending\nagainst the employee been recorded in the Service Book?"),
        ("     (b)", "Has an affidavit (in respect of Gazetted Officer only) that no\nvigilance enquiry is pending against him been furnished?"),
        ("     (c)", "Has a certificate to the effect that no judicial proceedings are\npending against the employee been recorded in the Service\nBook?"),
        ("15.", "Has a certificate to the effect that no bank loan is outstanding\nagainst the employee, been recorded in the Service Book?"),
        ("16.", "Has a certificate been recorded in the service book to the\neffect that all kinds of leaves have been entered in Service-\nBook ?"),
        ("17.", "Has the affidavit for employment/re-employment after\nretirement in the proforma as per the instructions issued on\n1.8.95 been furnished ?"),
    ]
    yy = 792
    for num, txt in chk_p29:
        c.setFont('Helvetica', 9)
        c.drawString(56, yy, num)
        yy = _draw_multiline(c, txt.split('\n'), 109, yy, size=9, leading=12) - 8

    c.save()
    buf.seek(0)
    return buf
