import io
import os
from datetime import datetime
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.db import DB
from app.security import safe_str

LOGO_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'static', 'images', 'logo.png'))


class _NumberedLandscapeCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(num_pages)
            super().showPage()
        super().save()

    def _draw_page_number(self, page_count):
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.black)
        self.drawCentredString(self._pagesize[0] / 2.0, 22, f"Page {self._pageNumber} of {page_count}")


def _p(text, style):
    return Paragraph(escape(str(text or '')).replace('\n', '<br/>'), style)


def _fetch_apr_extra(emp_id):
    eid = safe_str(emp_id, 20)
    other = DB.fetch_one("""
        SELECT TOP 1 ISNULL(permanentAddress, '') AS perm_addr, ISNULL(corresAddress, '') AS corr_addr
        FROM SAL_EmployeeOther_Details WHERE fk_empid = ?
    """, [eid]) or {}
    emp_m = DB.fetch_one("""
        SELECT TOP 1 ISNULL(permanentAddress, '') AS perm_addr
        FROM SAL_Employee_Mst WHERE pk_empid = ?
    """, [eid]) or {}

    addr = (other.get('perm_addr') or '').strip()
    if not addr or addr == '_':
        addr = (other.get('corr_addr') or '').strip()
    if not addr or addr == '_':
        addr = (emp_m.get('perm_addr') or '').strip()
    if addr == '_':
        addr = ''

    family = DB.fetch_all("""
        SELECT LTRIM(RTRIM(ISNULL(F.membername, ''))) AS membername,
               LTRIM(RTRIM(COALESCE(NULLIF(ISNULL(R.Relation_name, ''), ''), NULLIF(ISNULL(F.relation, ''), ''), '-'))) AS relation_name
        FROM SAL_EmployeeFamily_Details F
        LEFT JOIN Relation_MST R ON F.fk_relid = R.Pk_Relid
        WHERE F.fk_empid = ? AND ISNULL(F.membername, '') <> ''
        ORDER BY F.membername ASC
    """, [eid]) or []

    return addr, family


def generate_apr_pdf(rec, emp, fy_name):
    """
    Generate the exact live CCS HAU Landscape Annual Property Return Detail PDF
    (Annexure-A Movable Property + Loans + Family Details, Annexure-B Immovable Property).
    """
    owner_emp_id = rec['main'].get('Fk_empid') or emp.get('pk_empid') or ''
    addr, family = _fetch_apr_extra(owner_emp_id)

    emp_name = (emp.get('empname') or '').strip()
    desg = (emp.get('designation') or '').strip()
    emp_with_desg = f"{emp_name}({desg})" if desg else emp_name
    now = datetime.now()
    date_us = now.strftime('%m/%d/%Y')
    time_us = now.strftime('%I:%M:%S%p').lstrip('0')

    st_title = ParagraphStyle('aprTitle', fontName='Helvetica-Bold', fontSize=12, leading=15, alignment=TA_CENTER, textColor=colors.black)
    st_sub = ParagraphStyle('aprSub', fontName='Helvetica-Bold', fontSize=10, leading=13.5, alignment=TA_CENTER, textColor=colors.black)
    st_meta_r = ParagraphStyle('aprMetaR', fontName='Helvetica-BoldOblique', fontSize=7.5, leading=11, alignment=TA_LEFT, textColor=colors.black)
    st_bold = ParagraphStyle('aprBold', fontName='Helvetica-Bold', fontSize=8.8, leading=12.5, alignment=TA_LEFT, textColor=colors.black)
    st_norm = ParagraphStyle('aprNorm', fontName='Helvetica', fontSize=8.8, leading=12, alignment=TA_LEFT, textColor=colors.black)
    st_th = ParagraphStyle('aprTh', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_LEFT, textColor=colors.black)
    st_th_c = ParagraphStyle('aprThC', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_CENTER, textColor=colors.black)
    st_td = ParagraphStyle('aprTd', fontName='Helvetica', fontSize=8.2, leading=10.5, alignment=TA_LEFT, textColor=colors.black)
    st_td_c = ParagraphStyle('aprTdC', fontName='Helvetica', fontSize=8.2, leading=10.5, alignment=TA_CENTER, textColor=colors.black)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=20, rightMargin=20, topMargin=22, bottomMargin=36,
        title=f"Annual Property Return Detail - {emp_name}",
    )
    story = []

    # =====================================================================
    # ANNEXURE - A HEADER
    # =====================================================================
    logo_cell = Image(LOGO_PATH, width=64, height=64) if os.path.exists(LOGO_PATH) else ''
    center_hdr = [
        Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL", st_title),
        Paragraph("UNIVERSITY,HISAR", st_title),
        Spacer(1, 3),
        Paragraph("Annual Property Return Detail", st_sub),
        Spacer(1, 5),
        Paragraph("<u>Annexure-A</u>", st_sub),
    ]
    right_hdr = [
        Spacer(1, 16),
        Paragraph(f"Date : {date_us}", st_meta_r),
        Paragraph(f"Time :  {time_us}", st_meta_r),
    ]
    hdr_tbl = Table([[Spacer(1, 1), logo_cell, center_hdr, right_hdr]], colWidths=[95, 76, 516, 115])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (1, 0), (1, 0), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"Year  {escape(str(fy_name or ''))}", st_sub))
    story.append(Spacer(1, 4))

    story.append(Paragraph("DECLARATION FORM FOR MOVABLE PROPERTY UNDER RULE 18 OF THE GOVERNMENT EMPLOYEES (CONDUCT) RULES (1966).", st_bold))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"Name &amp; Designation of the Govt. Employee :) &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; {escape(emp_with_desg)}", st_bold))
    story.append(Spacer(1, 3))
    story.append(Paragraph(f"Address:- &nbsp;&nbsp;&nbsp;&nbsp; {escape(addr)}", st_bold))
    story.append(Spacer(1, 4))
    story.append(Paragraph("Statement made on", st_bold))
    story.append(Spacer(1, 3))
    for ln in [
        "(1)  Cash, Jewellery, Deposits, Insurance Policies, Share, Securities and Debentures",
        "(2)  Loans &amp; Advances by such Government employee whether secured or not;",
        "(3)  Motor-cars, Motor-cycle, Horses, or any other means of conveyance; and",
        "(4)  Refrigrators, Radiograms and other electronic goods.",
    ]:
        story.append(Paragraph(f"&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{ln}", st_norm))
    story.append(Spacer(1, 5))
    story.append(Paragraph("Description: a)", st_bold))
    story.append(Spacer(1, 3))
    for lbl, txt in [
        ("(i)", "Cash, Jewellery, Deposits, Insurance Policies, Share, Securities and Debentures"),
        ("(ii)", "Motor-cars, Motor-cycle, Horses, or any other means of conveyance; and"),
        ("(iii)", "Refrigrators, Radiograms and other electronic goods."),
    ]:
        story.append(Paragraph(f"&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{lbl}&nbsp;&nbsp;&nbsp;&nbsp;{txt}", st_norm))
    story.append(Spacer(1, 10))

    # =====================================================================
    # TABLE 1: MOVABLE PROPERTY
    # =====================================================================
    mov_ws = [32, 128, 112, 245, 170, 115]  # 802 pt
    mov_rows = [[
        Paragraph("Sr.<br/>No.", st_th_c),
        Paragraph("Description of Item", st_th),
        Paragraph("Value (Rs in lacs)", st_th),
        Paragraph("Name of member of the Govt. Servants family and<br/>Benamidar (if any in whose name the assets is held)", st_th),
        Paragraph("Date and manner of fresh<br/>acquisition during the year", st_th),
        Paragraph("Remark", st_th),
    ]]
    movable = sorted(rec.get('movable') or [], key=lambda x: (str(x.get('Desc_O_Item') or '').strip().lower()))
    if movable:
        for i, m in enumerate(movable, 1):
            mov_rows.append([
                _p(i, st_td_c),
                _p(m.get('Desc_O_Item') or '', st_td),
                _p(m.get('Valuesinrs') or '', st_td),
                _p(m.get('Benamidar_Name') or '', st_td),
                _p(m.get('DateOfManner') or '', st_td),
                _p(m.get('Remarks') or '', st_td),
            ])
    else:
        mov_rows.append([_p("1", st_td_c), _p("NIL", st_td), _p("", st_td), _p("", st_td), _p("", st_td), _p("", st_td)])

    t_mov = Table(mov_rows, colWidths=mov_ws, repeatRows=0)
    t_mov.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.85, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_mov)
    story.append(Spacer(1, 12))

    # =====================================================================
    # TABLE 2: b) (iv) Details of Loans
    # =====================================================================
    story.append(Paragraph("b) &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; (iv) &nbsp;&nbsp; Details of Loans", st_bold))
    story.append(Spacer(1, 3))
    loan_ws = [32, 82, 146, 200, 134, 112, 96]  # 802 pt
    loan_rows = [[
        Paragraph("Sr.<br/>No.", st_th_c),
        Paragraph("Amount of Loan", st_th),
        Paragraph("If loan is a secured one,<br/>nature of the security with<br/>appropriate value", st_th),
        Paragraph("Name of the member of the Govt. servants<br/>family who has availed loan", st_th),
        Paragraph("Name with description of the<br/>loanee", st_th),
        Paragraph("Date with other<br/>particulars of the loan", st_th),
        Paragraph("Remarks", st_th),
    ]]
    loans = rec.get('loans') or []
    if loans:
        for i, ln in enumerate(loans, 1):
            loan_rows.append([
                _p(i, st_td_c),
                _p(ln.get('AmountOfLoan') or '', st_td),
                _p(ln.get('LoanInSecure') or '', st_td),
                _p(ln.get('NameAvailedLoan') or '', st_td),
                _p(ln.get('NameOfloanee') or '', st_td),
                _p(ln.get('DateParticularLoan') or '', st_td),
                _p(ln.get('LoanRemarks') or '', st_td),
            ])
    else:
        loan_rows.append([_p("1", st_td_c), _p("NIL", st_td), _p("", st_td), _p("", st_td), _p("", st_td), _p("", st_td), _p("", st_td)])

    t_loan = Table(loan_rows, colWidths=loan_ws, repeatRows=0)
    t_loan.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.85, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_loan)
    story.append(PageBreak())

    # =====================================================================
    # PAGE 3: FAMILY MEMBERS TABLE + ANNEXURE-A SIGNATURE
    # =====================================================================
    story.append(Paragraph("Note: &nbsp;&nbsp; Member of a Government Servants family are those mentioned in Rule 2(c) of the Government Employees (Conduct) Rules, 1966.", st_bold))
    story.append(Spacer(1, 6))

    fam_rows = [[Paragraph("Membername", st_th), Paragraph("Relation_name", st_th)]]
    if family:
        for fm in family:
            fam_rows.append([_p(fm.get('membername') or '', st_td), _p(fm.get('relation_name') or '', st_td)])
    else:
        fam_rows.append([_p("-", st_td), _p("-", st_td)])

    t_fam = Table(fam_rows, colWidths=[116, 134], hAlign='LEFT')
    t_fam.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.9, colors.black),
        ('LINEBELOW', (0, 0), (-1, -2), 0.75, colors.black),
        ('LINEAFTER', (0, 1), (0, -1), 0.75, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_fam)
    story.append(Spacer(1, 24))

    sig_a = Table(
        [[Paragraph(f"&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Dated:-{date_us}", st_bold),
          Paragraph("Signature of Applicant", st_bold)]],
        colWidths=[430, 372],
    )
    sig_a.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
    story.append(sig_a)
    story.append(PageBreak())

    # =====================================================================
    # PAGE 4+: ANNEXURE - B (IMMOVABLE PROPERTY)
    # =====================================================================
    story.append(Paragraph("<u>Annexure-B</u>", st_sub))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"Year  : {escape(str(fy_name or ''))}", st_sub))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"DECLARATION BY: &nbsp;&nbsp; {escape(emp_with_desg)} &nbsp; OF THE IMMOVABLE PROPERTY HELD BY HIM/HER AND MEMBERS OF HIS/HER FAMILY UNDER RULE 18 OF THE GOVERNMENT EMPLOYEES (CONDUCT) RULES, 1966",
        st_bold,
    ))
    story.append(Paragraph(escape(emp_with_desg), st_bold))
    story.append(Spacer(1, 3))
    story.append(Paragraph("Note:-", st_bold))
    story.append(Spacer(1, 4))
    story.append(Paragraph("1. &nbsp;&nbsp; All interest in land of a permanent nature whether ownership, mortgage or hereditary occupancy, should be entered also dwelling houses in State, District, Village or City", st_bold))
    story.append(Spacer(1, 4))
    story.append(Paragraph("2. &nbsp;&nbsp; Members of a Government Servants family are those mentioned in rule 2(c) of the Government Employees (Conduct) Rules,1966 and in showing the holding of each, if a holding is Benami, the name of the Benamidar should also be mentioned.", st_bold))
    story.append(Spacer(1, 10))

    imm_ws = [26, 122, 108, 92, 114, 114, 84, 86, 56]  # 802 pt
    imm_rows = [[
        Paragraph("Sr.<br/>No.", st_th_c),
        Paragraph("Type of Property<br/>A. Type of Land area/plot size (Residential / Institutional / Commercial / Agricultural etc.)<br/>B. Building with plot size (Residential / Institutional / Commercial / Agricultural etc.)", st_th),
        Paragraph("Name of State, District, Sub Division &amp; Village or city in which property is located", st_th),
        Paragraph("Plot/ Agriculture Land<br/>(i) Cost of Land<br/>(ii) Year of acquisition", st_th),
        Paragraph("Building<br/>(i) Constructed area<br/>(ii) No. of floors<br/>(iii) Cost of construction/Building", st_th),
        Paragraph("Mode of acquisition<br/>(Whether by purchase /lease/ Mortgage/ inheritance/gift etc.)", st_th),
        Paragraph("Details of person/ authority from whom property required", st_th),
        Paragraph("Whether held in own name of employee or dependent (name &amp; relation) and name of Benamidar (if any)", st_th),
        Paragraph("Annual Income from each property in A &amp; B category", st_th),
    ]]
    immovable = rec.get('immovable') or []
    if immovable:
        for i, im in enumerate(immovable, 1):
            imm_rows.append([
                _p(i, st_td_c),
                _p(im.get('TypeofProperty') or '', st_td),
                _p(im.get('PropertyLocated') or '', st_td),
                _p(im.get('Plot_Agri_Land') or '', st_td),
                _p(im.get('BuildingArea') or '', st_td),
                _p(im.get('ModeAcquisition') or '', st_td),
                _p(im.get('DetailsOfPerson') or '', st_td),
                _p(im.get('ownnameemployee') or '', st_td),
                _p(im.get('AnnualIncome') or '', st_td),
            ])
    else:
        imm_rows.append([_p("1", st_td_c), _p("NIL", st_td)] + [_p("", st_td)] * 7)

    t_imm = Table(imm_rows, colWidths=imm_ws, repeatRows=1)
    t_imm.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.85, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(t_imm)
    story.append(Spacer(1, 14))
    story.append(Paragraph(f"Dated:{date_us}", st_bold))
    story.append(Spacer(1, 36))
    sig_b = Table([[Spacer(1, 1), Paragraph("Signature of Applicant", st_bold)]], colWidths=[640, 162])
    sig_b.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
    story.append(sig_b)

    doc.build(story, canvasmaker=_NumberedLandscapeCanvas)
    buf.seek(0)
    return buf
