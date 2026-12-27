from flask import current_app, render_template, session, redirect, url_for, flash, request, make_response
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.security import safe_filename
import io, os
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                Paragraph, Spacer, HRFlowable, Image)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

LOGO_PATH = os.path.join(os.path.dirname(__file__), '..', '..', 'static', 'images', 'logo.png')

# ─── Number → Words ───────────────────────────────────────────────────────────

def _num_to_words(n):
    n = int(round(n))
    if n == 0:
        return 'Zero'
    ones = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven',
            'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen',
            'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
    tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty',
            'Sixty', 'Seventy', 'Eighty', 'Ninety']

    def _below_1000(x):
        if x == 0:
            return ''
        elif x < 20:
            return ones[x]
        elif x < 100:
            return tens[x // 10] + ((' ' + ones[x % 10]) if x % 10 else '')
        else:
            rest = _below_1000(x % 100)
            return ones[x // 100] + ' Hundred' + ((' ' + rest) if rest else '')

    parts = []
    if n >= 10000000:
        parts.append(_below_1000(n // 10000000) + ' Crore')
        n %= 10000000
    if n >= 100000:
        parts.append(_below_1000(n // 100000) + ' Lakh')
        n %= 100000
    if n >= 1000:
        parts.append(_below_1000(n // 1000) + ' Thousand')
        n %= 1000
    if n > 0:
        parts.append(_below_1000(n))
    return ' '.join(parts)


# ─── Shared PDF header builder ────────────────────────────────────────────────

def _make_header(story, college_name, usable_w, logo_w=1.8*cm):
    def ps(name, font='Helvetica', size=10, align=TA_LEFT, leading=None):
        return ParagraphStyle(name, fontName=font, fontSize=size,
                              alignment=align, leading=leading or size + 3)

    ST_COL = ps('col', 'Helvetica-Bold', 13, TA_CENTER)
    ST_UNI = ps('uni', 'Helvetica-Bold', 10, TA_CENTER)

    logo_cell = ''
    if os.path.exists(LOGO_PATH):
        logo_cell = Image(LOGO_PATH, width=logo_w, height=logo_w)

    mid_w = usable_w - (logo_w + 4) * 2
    hdr = Table(
        [[logo_cell,
          [Paragraph(college_name.upper(), ST_COL),
           Spacer(1, 2),
           Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', ST_UNI)],
          '']],
        colWidths=[logo_w + 4, mid_w, logo_w + 4],
    )
    hdr.setStyle(TableStyle([
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING',    (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING',   (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 0),
    ]))
    story.append(hdr)
    story.append(Spacer(1, 4))


# ─── Fee Structure PDF (landscape, pivot: one row per fee head × semesters) ───

def _build_fee_structure_pdf(student, pivot_heads, sem_list, category_label, extra_fee=0.0):
    """
    pivot_heads : list of dicts {HeadName, FeeType, sem_amounts: {sem_roman: amount}, total}
    sem_list    : ordered list of semester roman numerals (e.g. ['I','II','III','IV'])
    category_label : e.g. 'Open Fee Structure'
    """
    buf = io.BytesIO()
    PAGE_W, PAGE_H = landscape(A4)
    LM = RM = 1.8 * cm
    USABLE = PAGE_W - LM - RM  # ~25.7cm landscape

    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=LM, rightMargin=RM,
                            topMargin=1.8*cm, bottomMargin=1.8*cm)
    BLK = colors.black
    GRN = colors.HexColor('#2d5a27')
    LGRY = colors.HexColor('#f5f5f5')

    def ps(name, font='Helvetica', size=9, align=TA_LEFT):
        return ParagraphStyle(name, fontName=font, fontSize=size,
                              alignment=align, leading=size + 3)

    story = []
    college_name = student.get('collegename') or 'COLLEGE'
    _make_header(story, college_name, USABLE, logo_w=2.0*cm)

    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK, spaceBefore=4, spaceAfter=0))
    story.append(Table([[Paragraph('FEE STRUCTURE REPORT',
                                   ps('fs', 'Helvetica-Bold', 11, TA_CENTER))]],
                       colWidths=[USABLE]))
    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK, spaceBefore=0, spaceAfter=6))

    # Student info block
    LA = USABLE * 0.18
    VA = USABLE * 0.30
    LB = USABLE * 0.16
    VB = USABLE - LA - VA - LB
    LBL = ps('lbl', 'Helvetica-Bold', 8, TA_LEFT)
    VAL = ps('val', 'Helvetica',      8, TA_LEFT)
    info_data = [
        [Paragraph('Student Name :', LBL), Paragraph(student.get('fullname') or '', VAL),
         Paragraph('Enrollment No. :', LBL), Paragraph(student.get('enrollmentno') or '', VAL)],
        [Paragraph('Degree :', LBL), Paragraph(student.get('degreename') or '', VAL),
         Paragraph('Session :', LBL), Paragraph(student.get('sessionname') or '', VAL)],
        [Paragraph('Category :', LBL), Paragraph(category_label, VAL),
         Paragraph('', LBL), Paragraph('', VAL)],
    ]
    info_tbl = Table(info_data, colWidths=[LA, VA, LB, VB])
    info_tbl.setStyle(TableStyle([
        ('TOPPADDING',    (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING',   (0, 0), (-1, -1), 5),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 5),
        ('BOX',           (0, 0), (-1, -1), 0.5, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.25, colors.HexColor('#dddddd')),
        ('ROWBACKGROUNDS',(0, 0), (-1, -1), [colors.white, LGRY]),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1, 8))

    # ── Pivot table: rows = fee heads, cols = semesters ──
    n_sems = len(sem_list)
    SNW = 0.65 * cm    # S.No.
    HNW = 5.0 * cm     # Fee Head Name
    # Distribute remaining width across semester columns + total column
    AMW = 2.0 * cm     # Total column
    sem_col_w = (USABLE - SNW - HNW - AMW) / max(n_sems, 1)
    sem_col_w = max(sem_col_w, 1.4 * cm)

    # Header row
    header = [
        Paragraph('S.No.', ps('h', 'Helvetica-Bold', 8, TA_CENTER)),
        Paragraph('Fee Head Name', ps('h', 'Helvetica-Bold', 8, TA_LEFT)),
    ]
    for sem in sem_list:
        header.append(Paragraph(f'Sem {sem}', ps('h', 'Helvetica-Bold', 8, TA_CENTER)))
    header.append(Paragraph('Total (Rs.)', ps('h', 'Helvetica-Bold', 8, TA_RIGHT)))

    tbl_data = [header]

    # Data rows
    sem_totals = {s: 0.0 for s in sem_list}
    grand_total = 0.0
    for i, head in enumerate(pivot_heads, 1):
        row = [
            Paragraph(str(i), ps('v', 'Helvetica', 8, TA_CENTER)),
            Paragraph(head['HeadName'], ps('v', 'Helvetica', 8, TA_LEFT)),
        ]
        for sem in sem_list:
            amt = head['sem_amounts'].get(sem, 0.0)
            sem_totals[sem] += amt
            row.append(Paragraph(f'{amt:,.0f}' if amt else '-', ps('vr', 'Helvetica', 8, TA_RIGHT)))
        row.append(Paragraph(f'{head["total"]:,.0f}', ps('vt', 'Helvetica-Bold', 8, TA_RIGHT)))
        grand_total += head['total']
        tbl_data.append(row)

    # Total row
    total_row = [
        Paragraph('', ps('t')),
        Paragraph('TOTAL', ps('tb', 'Helvetica-Bold', 9, TA_RIGHT)),
    ]
    for sem in sem_list:
        total_row.append(Paragraph(f'{sem_totals[sem]:,.0f}', ps('tr', 'Helvetica-Bold', 8, TA_RIGHT)))
    total_row.append(Paragraph(f'{grand_total:,.0f}', ps('tg', 'Helvetica-Bold', 9, TA_RIGHT)))
    tbl_data.append(total_row)

    col_widths = [SNW, HNW] + [sem_col_w] * n_sems + [AMW]
    ts = TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0), GRN),
        ('TEXTCOLOR',     (0, 0), (-1, 0), colors.white),
        ('ROWBACKGROUNDS',(0, 1), (-1, -2), [colors.white, LGRY]),
        ('BACKGROUND',    (0, -1), (-1, -1), colors.HexColor('#e8f5e9')),
        ('FONTNAME',      (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('BOX',           (0, 0), (-1, -1), 0.5, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.25, colors.HexColor('#cccccc')),
        ('TOPPADDING',    (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING',   (0, 0), (-1, -1), 4),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 4),
    ])
    ft = Table(tbl_data, colWidths=col_widths)
    ft.setStyle(ts)
    story.append(ft)
    story.append(Spacer(1, 6))

    # Extra fee (exemption/deduction)
    if extra_fee != 0:
        label = 'Exemption / Deduction' if extra_fee < 0 else 'Extra Fee'
        ex_tbl = Table(
            [[Paragraph(label, ps('el', 'Helvetica-Bold', 8, TA_RIGHT)),
              Paragraph(f'{extra_fee:,.0f}', ps('er', 'Helvetica-Bold', 8, TA_RIGHT))]],
            colWidths=[USABLE - AMW, AMW]
        )
        ex_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0,0),(-1,-1), 3), ('BOTTOMPADDING', (0,0),(-1,-1), 3),
            ('LEFTPADDING',(0,0),(-1,-1), 4), ('RIGHTPADDING',  (0,0),(-1,-1), 4),
        ]))
        story.append(ex_tbl)
        grand_total += extra_fee

    # Grand total bar
    gt_tbl = Table(
        [[Paragraph('TOTAL FEE', ps('gl', 'Helvetica-Bold', 10, TA_RIGHT)),
          Paragraph(f'Rs. {grand_total:,.0f}', ps('gr', 'Helvetica-Bold', 10, TA_RIGHT))]],
        colWidths=[USABLE - AMW, AMW]
    )
    gt_tbl.setStyle(TableStyle([
        ('BACKGROUND',    (0,0),(-1,-1), GRN),
        ('TEXTCOLOR',     (0,0),(-1,-1), colors.white),
        ('BOX',           (0,0),(-1,-1), 0.5, BLK),
        ('TOPPADDING',    (0,0),(-1,-1), 5), ('BOTTOMPADDING',(0,0),(-1,-1), 5),
        ('LEFTPADDING',   (0,0),(-1,-1), 5), ('RIGHTPADDING', (0,0),(-1,-1), 5),
    ]))
    story.append(gt_tbl)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f'Amount in Words: {_num_to_words(grand_total)} Only',
        ps('wrd', 'Helvetica-Oblique', 8, TA_LEFT)))

    doc.build(story)
    return buf.getvalue()


# ─── Receipt PDF (Duplicate Receipt format) ───────────────────────────────────

def _build_receipt_pdf(student, receipt, heads):
    buf = io.BytesIO()
    PAGE_W, _ = A4
    LM = RM = 2.2 * cm
    USABLE = PAGE_W - LM - RM

    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=LM, rightMargin=RM,
                            topMargin=2.0*cm, bottomMargin=2.0*cm)
    BLK = colors.black
    GRN = colors.HexColor('#2d5a27')
    LGRY = colors.HexColor('#f5f5f5')

    def ps(name, font='Helvetica', size=10, align=TA_LEFT):
        return ParagraphStyle(name, fontName=font, fontSize=size,
                              alignment=align, leading=size + 4)

    story = []
    college_name = student.get('collegename') or 'COLLEGE'
    _make_header(story, college_name, USABLE)

    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK, spaceBefore=4, spaceAfter=0))
    story.append(Table([[Paragraph('DUPLICATE RECEIPT', ps('dr', 'Helvetica-Bold', 12, TA_CENTER))]],
                       colWidths=[USABLE]))
    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK, spaceBefore=0, spaceAfter=8))

    # Info section
    pay_date   = receipt.get('date') or 'N/A'
    receipt_no = receipt.get('receipt_no') or 'N/A'
    paid_amt   = float(receipt.get('paid') or 0)
    mode       = receipt.get('mode') or 'N/A'
    urn        = receipt.get('urn') or 'N/A'
    pay_id     = receipt.get('payment_id') or 'N/A'
    degree     = student.get('degreename') or ''
    semester   = (student.get('semester_roman') or '').strip()

    # 4-column layout: [label :] [value] [label2 :] [value2]
    # Labels include ":" to avoid tiny separator columns
    LBL = ps('lbl', 'Helvetica-Bold', 9, TA_LEFT)
    VAL = ps('val', 'Helvetica',      9, TA_LEFT)

    LA = USABLE * 0.27   # label col 1
    VA = USABLE * 0.23   # value col 1
    LB = USABLE * 0.22   # label col 2
    VB = USABLE - LA - VA - LB  # value col 2  ≈ 28%

    def ir(lbl, val, lbl2='', val2=''):
        """One info row: 4 cells; lbl2/val2 optional."""
        return [
            Paragraph(f'{lbl} :', LBL),
            Paragraph(str(val), VAL),
            Paragraph(f'{lbl2} :' if lbl2 else '', LBL if lbl2 else VAL),
            Paragraph(str(val2) if lbl2 else '', VAL),
        ]

    info_data = [
        ir('Payment Date', pay_date, 'Receipt No.', receipt_no),
        ir('Received with thanks from', f"{student.get('fullname','')} // {student.get('enrollmentno','')}"),
        ir('a Sum of Rs.', f'{paid_amt:,.0f}'),
        ir('By Cash / Draft / Online', mode, 'URN', urn),
        ir('Payment Id', pay_id),
        ir('Rupees (in Words)', f'{_num_to_words(paid_amt)} Only'),
        ir('Degree', f'{semester} {degree}' if semester else degree),
    ]

    # Rows where value spans both value columns (no second label)
    full_val_rows = [1, 2, 4, 5, 6]

    span_cmds = [('SPAN', (1, r), (3, r)) for r in full_val_rows]

    info_tbl = Table(info_data, colWidths=[LA, VA, LB, VB])
    info_tbl.setStyle(TableStyle([
        ('BOX',           (0, 0), (-1, -1), 0.5, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.25, colors.HexColor('#dddddd')),
        ('ROWBACKGROUNDS',(0, 0), (-1, -1), [colors.white, LGRY]),
        ('TOPPADDING',    (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING',   (0, 0), (-1, -1), 6),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 6),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
    ] + span_cmds))
    story.append(info_tbl)
    story.append(Spacer(1, 10))
    story.append(Paragraph('as details given below :', ps('ag', 'Helvetica-Oblique', 8, TA_LEFT)))
    story.append(Spacer(1, 5))

    # Fee head breakdown table
    SNW = 0.9 * cm
    AMW = 2.5 * cm
    HNW = USABLE - SNW - AMW

    tbl_data = [[Paragraph('S.No.', ps('h', 'Helvetica-Bold', 9, TA_CENTER)),
                 Paragraph('Fee Head Name', ps('h', 'Helvetica-Bold', 9, TA_LEFT)),
                 Paragraph('Amount', ps('h', 'Helvetica-Bold', 9, TA_RIGHT))]]

    total_amt = 0.0
    for i, h in enumerate(heads, 1):
        amt = float(h.get('Payamt') or h.get('payamt') or 0)
        total_amt += amt
        tbl_data.append([
            Paragraph(str(i), ps('v', 'Helvetica', 9, TA_CENTER)),
            Paragraph(str(h.get('HeadName') or ''), ps('v', 'Helvetica', 9, TA_LEFT)),
            Paragraph(f'{amt:,.0f}', ps('vr', 'Helvetica', 9, TA_RIGHT)),
        ])

    # Total row
    tbl_data.append([
        Paragraph('', ps('t', 'Helvetica', 9)),
        Paragraph('Total', ps('tb', 'Helvetica-Bold', 9, TA_RIGHT)),
        Paragraph(f'Rs. {total_amt:,.2f}', ps('tr', 'Helvetica-Bold', 9, TA_RIGHT)),
    ])

    ts = TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0), GRN),
        ('TEXTCOLOR',     (0, 0), (-1, 0), colors.white),
        ('ROWBACKGROUNDS',(0, 1), (-1, -2), [colors.white, LGRY]),
        ('BACKGROUND',    (0, -1), (-1, -1), colors.HexColor('#e8f5e9')),
        ('BOX',           (0, 0), (-1, -1), 0.5, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.25, colors.HexColor('#cccccc')),
        ('TOPPADDING',    (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING',   (0, 0), (-1, -1), 5),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 5),
        ('FONTNAME',      (0, -1), (-1, -1), 'Helvetica-Bold'),
    ])
    fee_tbl = Table(tbl_data, colWidths=[SNW, HNW, AMW])
    fee_tbl.setStyle(ts)
    story.append(fee_tbl)

    story.append(Spacer(1, 30))

    # Signature
    sig_tbl = Table(
        [[Paragraph('', ps('sl', 'Helvetica', 9, TA_LEFT)),
          Paragraph('CASHIER', ps('sr', 'Helvetica-Bold', 10, TA_CENTER))]],
        colWidths=[USABLE * 0.5, USABLE * 0.5]
    )
    sig_tbl.setStyle(TableStyle([
        ('TOPPADDING',    (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING',   (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 0),
    ]))
    story.append(sig_tbl)

    doc.build(story)
    return buf.getvalue()


# ─── Helper: full student query ───────────────────────────────────────────────

def _get_full_student(student_id):
    return DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.AdmissionNo,
               S.fk_collegeid, S.fk_degreeid, S.fk_curr_session,
               ISNULL(S.fk_seattypeid, 2) AS fk_seattypeid,
               D.degreename,
               C.collegename,
               SM.semester_roman,
               ISNULL(SESS.sessionname,'') AS sessionname,
               ISNULL(ST.seatype, 'Open') AS seatype_name
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON S.fk_curr_session = SESS.pk_sessionid
        LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
        WHERE S.pk_sid = ?
    """, [student_id])


# ─── Main page ────────────────────────────────────────────────────────────────

@student_portal_bp.route('/fee_details')
@student_login_required
def fee_details():
    student_id = session.get('student_id')
    student = _get_full_student(student_id)
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    receipts = []
    online_txns = []
    total_due = total_paid = total_exemp = total_fine = extra_fee = 0.0

    try:
        rows = DB.fetch_all("""
            SELECT
                FC.Pk_colId,
                FC.ReceptNo,
                FC.Paydate,
                ISNULL(FC.Dueamt,  0) AS Dueamt,
                ISNULL(FC.Payamt,  0) AS Payamt,
                ISNULL(FC.ExempAmt,0) AS ExempAmt,
                ISNULL(FC.AdjestAmt,0) AS AdjestAmt,
                ISNULL(FC.TotalLateFine,0) AS TotalLateFine,
                FC.PayMode,
                ISNULL(FC.CollorRefund, 'C') AS CollorRefund,
                ISNULL(FC.Iscancel,0) AS Iscancel,
                FC.DraftNo,
                FC.Fk_onlinePaymentId,
                FC.Remark,
                ISNULL(SESS.sessionname,'') AS sessionname,
                ISNULL(SEM.semester_roman,'') AS semester
            FROM FMS_Feecollection_Mst FC
            LEFT JOIN SMS_AcademicSession_Mst SESS ON FC.CsessionId = SESS.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SEM ON FC.SemesterId = SEM.pk_semesterid
            WHERE FC.Fk_Sid = ?
            ORDER BY FC.Pk_colId ASC
        """, [student_id])

        pay_mode_map = {'O': 'Online', 'D': 'Draft / DD', 'C': 'Cash', 'N': 'NEFT'}

        for r in rows:
            is_cancelled = bool(r['Iscancel'])
            is_refund = (str(r.get('CollorRefund') or 'C').strip().upper() == 'R')
            due   = float(r['Dueamt'])
            paid  = 0.0 if is_cancelled else float(r['Payamt'])
            exemp = float(r['ExempAmt'])
            fine  = float(r['TotalLateFine'])
            extra_fee += float(r.get('AdjestAmt') or 0)

            if not is_cancelled:
                total_due   += due
                total_paid  += (-paid if is_refund else paid)
                total_exemp += exemp
                total_fine  += fine

            heads = []
            try:
                heads = DB.fetch_all("""
                    SELECT FH.HeadName, ISNULL(FT.FeeType,'') AS FeeType,
                           ISNULL(DTL.Dueamt,0) AS Dueamt,
                           ISNULL(DTL.Payamt,0) AS Payamt,
                           ISNULL(DTL.ExempAmt,0) AS ExempAmt,
                           ISNULL(DTL.LateFine,0) AS LateFine
                    FROM FMS_Feecollection_Dtls DTL
                    INNER JOIN FMS_FeeHead_Mst FH ON DTL.Fk_Headid = FH.Pk_headid
                    LEFT JOIN FMS_FeeType_Mst FT ON FH.fk_FeeTypeid = FT.Pk_FeeTypeid
                    WHERE DTL.Fk_colId = ?
                      AND (DTL.Dueamt > 0 OR DTL.Payamt > 0 OR DTL.ExempAmt > 0)
                    ORDER BY FH.ReportOrder, FH.HeadName
                """, [r['Pk_colId']])
            except Exception:
                pass

            mode_key = (r['PayMode'] or '').strip()
            rno_disp = (r['ReceptNo'] or 'N/A').strip()
            if is_cancelled:
                rno_disp = f"{rno_disp} (C)"
            elif is_refund:
                rno_disp = f"{rno_disp} (R)"

            pdt = r.get('Paydate')
            date_disp = pdt.strftime('%m/%d/%Y %I:%M:%S %p').lstrip('0').replace('/0', '/').replace(' 0', ' ') if pdt else ''

            receipts.append({
                'id':         r['Pk_colId'],
                'receipt_no': rno_disp,
                'date':       date_disp,
                'session':    r['sessionname'],
                'semester':   (r['semester'] or '').strip(),
                'due':        due,
                'paid':       paid,
                'exemp':      exemp,
                'fine':       fine,
                'mode':       pay_mode_map.get(mode_key, mode_key or 'N/A'),
                'mode_key':   mode_key,
                'urn':        r['DraftNo'] or '',
                'payment_id': str(r['Fk_onlinePaymentId'] or ''),
                'cancelled':  is_cancelled,
                'refunded':   is_refund,
                'remark':     r['Remark'] or '',
                'heads':      heads,
            })

        raw_txns = DB.fetch_all("""
            SELECT Pk_onlinePaymentId AS urn,
                   InitiateTime,
                   COALESCE(Amount, ProceedAmount, 0) AS amt,
                   ISNULL(ResponseMessage, '') AS status,
                   RespondTime,
                   ISNULL(PaymentId, '') AS payment_id
            FROM PA_OnlinePayment_Detail
            WHERE Fk_regId = ?
            ORDER BY Pk_onlinePaymentId ASC
        """, [student_id])
        for t in raw_txns:
            it = t.get('InitiateTime')
            rt = t.get('RespondTime')
            online_txns.append({
                'urn': t['urn'],
                'init_time': it.strftime('%m/%d/%Y %I:%M:%S %p').lstrip('0').replace('/0', '/').replace(' 0', ' ') if it else '',
                'amt': float(t['amt'] or 0),
                'status': t['status'],
                'resp_time': rt.strftime('%m/%d/%Y %I:%M:%S %p').lstrip('0').replace('/0', '/').replace(' 0', ' ') if rt else '',
                'payment_id': t['payment_id'],
            })
    except Exception:
        current_app.logger.exception('Student portal fee data load failed for sid=%s', student_id)
        flash('Could not load fee details right now. Please try again later.', 'danger')

    summary = {
        'total_due':   total_due,
        'total_paid':  total_paid,
        'total_exemp': total_exemp,
        'total_fine':  total_fine,
        'extra_fee':   extra_fee,
        'balance':     max(0.0, total_due - total_paid - total_exemp),
    }

    has_structure = False
    try:
        if student.get('fk_degreeid') and student.get('fk_curr_session'):
            cnt = DB.fetch_one("""
                SELECT COUNT(*) AS cnt FROM FMS_FeeStructure_Mst FS
                WHERE FS.DegreeId = ? AND FS.SsessionId = ?
            """, [student['fk_degreeid'], student['fk_curr_session']])
            has_structure = (cnt and cnt['cnt'] > 0)
    except Exception:
        pass

    return render_template('student_portal/fee_details.html',
                           student=student,
                           receipts=receipts,
                           online_txns=online_txns,
                           summary=summary,
                           has_structure=has_structure)


# ─── Download: Fee Structure PDF ──────────────────────────────────────────────

@student_portal_bp.route('/fee_details/download_structure')
@student_login_required
def download_fee_structure():
    student_id = session.get('student_id')
    student = _get_full_student(student_id)
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.fee_details'))

    seat_id = student.get('fk_seattypeid') or 2
    category_label = f"{student.get('seatype_name', 'Open')} Fee Structure"

    fee_rows = []
    extra_fee = 0.0
    try:
        fee_rows = DB.fetch_all("""
            SELECT FH.HeadName, FH.ReportOrder,
                   ISNULL(FT.FeeType,'') AS FeeType,
                   ISNULL(SD.Amount, 0) AS Amount,
                   RTRIM(ISNULL(SEM.semester_roman,'')) AS semester,
                   ISNULL(SEM.semesterorder, 0) AS semesterorder
            FROM FMS_FeeStructure_Mst FS
            INNER JOIN FMS_FeeStructure_Dtls SD ON FS.Pk_stid = SD.Fk_stId
            INNER JOIN FMS_FeeHead_Mst FH ON SD.Headid = FH.Pk_headid
            LEFT JOIN FMS_FeeType_Mst FT ON FH.fk_FeeTypeid = FT.Pk_FeeTypeid
            LEFT JOIN SMS_Semester_Mst SEM ON SD.SemestereId = SEM.pk_semesterid
            WHERE FS.DegreeId = ? AND FS.SsessionId = ? AND FS.Fk_Seatid = ?
              AND SD.Amount > 0
            ORDER BY FH.ReportOrder, FH.HeadName, SEM.semesterorder
        """, [student['fk_degreeid'], student['fk_curr_session'], seat_id])

        # Extra fee = Exemption/adjustment applied on the collection side
        ex = DB.fetch_one("""
            SELECT ISNULL(SUM(FC.ExempAmt + FC.AdjestAmt), 0) AS extra
            FROM FMS_Feecollection_Mst FC
            WHERE FC.Fk_Sid = ? AND ISNULL(FC.Iscancel,0) = 0
        """, [student_id])
        if ex and ex['extra']:
            exemp_total = float(ex['extra'])
            if exemp_total > 0:
                extra_fee = -exemp_total   # negative = deduction
    except Exception:
        current_app.logger.exception('Student portal fee structure load failed for sid=%s', student_id)
        flash('Could not fetch fee structure right now. Please try again later.', 'danger')
        return redirect(url_for('student_portal.fee_details'))

    # If no rows found with specific seat type, try without seat filter
    if not fee_rows:
        try:
            fee_rows = DB.fetch_all("""
                SELECT FH.HeadName, FH.ReportOrder,
                       ISNULL(FT.FeeType,'') AS FeeType,
                       ISNULL(SD.Amount, 0) AS Amount,
                       RTRIM(ISNULL(SEM.semester_roman,'')) AS semester,
                       ISNULL(SEM.semesterorder, 0) AS semesterorder
                FROM FMS_FeeStructure_Mst FS
                INNER JOIN FMS_FeeStructure_Dtls SD ON FS.Pk_stid = SD.Fk_stId
                INNER JOIN FMS_FeeHead_Mst FH ON SD.Headid = FH.Pk_headid
                LEFT JOIN FMS_FeeType_Mst FT ON FH.fk_FeeTypeid = FT.Pk_FeeTypeid
                LEFT JOIN SMS_Semester_Mst SEM ON SD.SemestereId = SEM.pk_semesterid
                WHERE FS.DegreeId = ? AND FS.SsessionId = ?
                  AND SD.Amount > 0
                ORDER BY FH.ReportOrder, FH.HeadName, SEM.semesterorder
            """, [student['fk_degreeid'], student['fk_curr_session']])
        except Exception:
            pass

    if not fee_rows:
        flash('No fee structure found for your degree and session.', 'warning')
        return redirect(url_for('student_portal.fee_details'))

    # Build pivot: one entry per fee head, amounts keyed by semester roman
    # Collect ordered semesters
    seen_sems = {}
    for r in fee_rows:
        sem = (r.get('semester') or '').strip()
        so = r.get('semesterorder') or 0
        if sem and sem not in seen_sems:
            seen_sems[sem] = so
    sem_list = sorted(seen_sems.keys(), key=lambda s: seen_sems[s])

    # Build pivot dict: {head_name: {sem: amount, 'FeeType': ..., 'ReportOrder': ...}}
    pivot = {}
    order_map = {}
    for r in fee_rows:
        head = r['HeadName']
        sem  = (r.get('semester') or '').strip()
        amt  = float(r.get('Amount') or 0)
        if head not in pivot:
            pivot[head] = {'HeadName': head, 'FeeType': r.get('FeeType', ''),
                           'sem_amounts': {}, 'total': 0.0}
            order_map[head] = (r.get('ReportOrder') or 999, head)
        pivot[head]['sem_amounts'][sem] = amt
        pivot[head]['total'] += amt

    pivot_heads = sorted(pivot.values(), key=lambda h: order_map[h['HeadName']])

    pdf_bytes = _build_fee_structure_pdf(student, pivot_heads, sem_list, category_label, extra_fee)
    enroll = student['enrollmentno'] or 'student'
    fname = safe_filename(f"{enroll}_Fee_Structure.pdf", default="Fee_Structure.pdf", ext=".pdf")
    resp = make_response(pdf_bytes)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


# ─── Download: Receipt PDF ────────────────────────────────────────────────────

@student_portal_bp.route('/fee_details/download_receipt/<int:col_id>')
@student_login_required
def download_receipt(col_id):
    student_id = session.get('student_id')
    owned = DB.fetch_one(
        "SELECT Pk_colId, ReceptNo FROM FMS_Feecollection_Mst WHERE Pk_colId = ? AND Fk_Sid = ?",
        [col_id, student_id],
    )
    if not owned:
        flash('Receipt not found.', 'danger')
        return redirect(url_for('student_portal.fee_details'))

    from app.models.fee_management import FeeManagementModel
    from app.fee_receipt_pdf import generate_fee_receipt_pdf
    full = FeeManagementModel.get_receipt_full_details(col_id)
    if not full:
        flash('Receipt details not found.', 'danger')
        return redirect(url_for('student_portal.fee_details'))

    buf = generate_fee_receipt_pdf(full)
    enroll = full.get('enrollment_no') or session.get('student_enrollment') or 'student'
    receipt_no_clean = (full.get('receipt_no') or str(col_id)).replace('/', '-')
    fname = safe_filename(f"{enroll}_Receipt_{receipt_no_clean}.pdf", default=f"Receipt_{col_id}.pdf", ext=".pdf")
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp
