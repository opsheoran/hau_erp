from flask import render_template, session, redirect, url_for, flash, request, make_response
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.security import safe_filename
import io, datetime, os
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm, mm
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                Paragraph, Spacer, HRFlowable, Image)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

LOGO_PATH = os.path.join(os.path.dirname(__file__), '..', '..', 'static', 'images', 'logo.png')


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _get_student(student_id):
    return DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.CardEntrySubmit,
               COALESCE(S.photoimage, S.photobind) AS photo_blob,
               D.degreename, ISNULL(DT.isug, 'B') AS isug, B.Branchname AS branchname,
               SM.semester_roman, SM.semester_char, SM.pk_semesterid,
               S.fk_curr_session, S.fk_degreeid, DC.fk_semesterid AS cur_semid,
               DC.pk_degreecycleid AS cur_degreecycleid,
               C.collegename
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC
               ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        WHERE S.pk_sid = ?
    """, [student_id])


def _get_semester_courses(student_id, semester_id):
    """
    Courses for a specific semester, identified via fk_degreecycleid_alloc,
    joined with SMS_StuCourseAllocation_Approval_staffwise for real teacher approval status.
    """
    return DB.fetch_all("""
        SELECT C.pk_courseid, C.coursecode, C.coursename,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0)    AS crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) AS crhr_pr,
               ISNULL(C.isNC, 0)                           AS isNC,
               ISNULL(SCA.isstudentApproved, 0)            AS student_approved,
               ISNULL(STF.Teacher_AprrovalStatus, 0)       AS teacher_approved,
               ISNULL(E.empname, '')                       AS approved_by,
               COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_teach, ''))), ''), ISNULL(SCA.Remarks, '')) AS remarks,
               CT.coursetype                               AS course_type_name,
               ISNULL(CT.coursetypeorderid, 99)            AS type_order,
               SESS.sessionname,
               SM.pk_semesterid, SM.semester_roman, SM.semester_char, SM.semesterorder
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C
               ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC
               ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        INNER JOIN SMS_Semester_Mst SM
               ON DC.fk_semesterid = SM.pk_semesterid
        INNER JOIN SMS_AcademicSession_Mst SESS
               ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_CourseType_Mst CT
               ON SCA.fk_coursetypeid = CT.pk_coursetypeid
        OUTER APPLY (
            SELECT TOP 1 S.*
            FROM SMS_StuCourseAllocation_Approval_staffwise S
            WHERE S.fk_stucourseallocid = SCA.Pk_stucourseallocid
               OR (S.fk_sturegid = SCA.fk_sturegid AND S.fk_courseid = SCA.fk_courseid AND S.fk_exconfigid = SCA.fk_exconfigid)
            ORDER BY CASE WHEN S.fk_stucourseallocid = SCA.Pk_stucourseallocid THEN 0 ELSE 1 END,
                     S.Pk_stucoursealloc_staffid DESC
        ) STF
        LEFT JOIN SAL_Employee_Mst E
               ON LTRIM(RTRIM(STF.fk_Teaid)) = E.pk_empid
        WHERE SCA.fk_sturegid = ? AND DC.fk_semesterid = ?
        ORDER BY CT.coursetypeorderid, C.coursecode
    """, [student_id, semester_id])


def _get_submit_date(student_id, semester_id):
    row = DB.fetch_one("""
        SELECT MAX(SCA.stuapprovedDate) AS submit_date
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_DegreeCycle_Mst DC
               ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        WHERE SCA.fk_sturegid = ? AND DC.fk_semesterid = ?
          AND SCA.stuapprovedDate IS NOT NULL
    """, [student_id, semester_id])
    return row['submit_date'] if row else None


def _get_advisory_approval(student_id, session_id=None, degcycle_id=None, is_pg=True):
    """Aggregate multi-authority approval status across ALL allocated courses for the semester."""
    row = DB.fetch_one("""
        SELECT
            COUNT(DISTINCT SCA.Pk_stucourseallocid) AS tot,
            SUM(CASE WHEN ISNULL(STF.Adv_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS adv_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_Adv, ''))), '')) AS adv_rem,
            SUM(CASE WHEN ISNULL(STF.Teacher_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS teach_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_teach, ''))), '')) AS teach_rem,
            SUM(CASE WHEN ISNULL(STF.DSW_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS dsw_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_DSW, ''))), '')) AS dsw_rem,
            SUM(CASE WHEN ISNULL(STF.Lib_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS lib_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_Lib, ''))), '')) AS lib_rem,
            SUM(CASE WHEN ISNULL(STF.fee_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS fee_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_fee, ''))), '')) AS fee_rem,
            SUM(CASE WHEN ISNULL(STF.Dean_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS dean_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_Dean, ''))), '')) AS dean_rem,
            SUM(CASE WHEN ISNULL(STF.Deanpgs_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_Deanpgs, ''))), '')) AS deanpgs_rem,
            SUM(CASE WHEN ISNULL(STF.Registrar_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS reg_ok,
            MAX(NULLIF(LTRIM(RTRIM(ISNULL(STF.Remarks_by_Registrar, ''))), '')) AS reg_rem
        FROM SMS_StuCourseAllocation SCA
        OUTER APPLY (
            SELECT TOP 1 S.*
            FROM SMS_StuCourseAllocation_Approval_staffwise S
            WHERE S.fk_stucourseallocid = SCA.Pk_stucourseallocid
               OR (S.fk_sturegid = SCA.fk_sturegid AND S.fk_courseid = SCA.fk_courseid AND S.fk_exconfigid = SCA.fk_exconfigid)
            ORDER BY CASE WHEN S.fk_stucourseallocid = SCA.Pk_stucourseallocid THEN 0 ELSE 1 END,
                     S.Pk_stucoursealloc_staffid DESC
        ) STF
        WHERE SCA.fk_sturegid = ?
          AND (? IS NULL OR SCA.fk_dgacasessionid = ?)
          AND (? IS NULL OR SCA.fk_degreecycleid_alloc = ?)
    """, [student_id, session_id, session_id, degcycle_id, degcycle_id]) or {}

    tot = int(row.get('tot') or 0)

    def _fmt(ok_cnt, na=False):
        if na:
            return 'N/A'
        if tot > 0 and ok_cnt >= tot:
            return 'Approved'
        if ok_cnt > 0:
            return f'Partial ({ok_cnt}/{tot})'
        return 'Pending'

    return {
        'advisor': _fmt(int(row.get('adv_ok') or 0)), 'advisor_rem': (row.get('adv_rem') or '').strip(),
        'teacher': _fmt(int(row.get('teach_ok') or 0)), 'teacher_rem': (row.get('teach_rem') or '').strip(),
        'dsw': _fmt(int(row.get('dsw_ok') or 0)), 'dsw_rem': (row.get('dsw_rem') or '').strip(),
        'library': _fmt(int(row.get('lib_ok') or 0)), 'library_rem': (row.get('lib_rem') or '').strip(),
        'fee': _fmt(int(row.get('fee_ok') or 0)), 'fee_rem': (row.get('fee_rem') or '').strip(),
        'dean': _fmt(int(row.get('dean_ok') or 0)), 'dean_rem': (row.get('dean_rem') or '').strip(),
        'dean_pgs': _fmt(int(row.get('deanpgs_ok') or 0), na=(not is_pg)), 'dean_pgs_rem': (row.get('deanpgs_rem') or '').strip(),
        'registrar': _fmt(int(row.get('reg_ok') or 0)), 'registrar_rem': (row.get('reg_rem') or '').strip(),
    }


def _get_prev_semesters(student_id, current_semester_id):
    """
    All distinct semesters (I–VIII) for which the student has allocations,
    excluding the current semester.  One row per semester, sorted ascending.
    """
    return DB.fetch_all("""
        SELECT DISTINCT SM.pk_semesterid, SM.semester_roman, SM.semesterorder,
               SESS.sessionname, SESS.pk_sessionid
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_DegreeCycle_Mst DC
               ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        INNER JOIN SMS_Semester_Mst SM
               ON DC.fk_semesterid = SM.pk_semesterid
        INNER JOIN SMS_AcademicSession_Mst SESS
               ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        WHERE SCA.fk_sturegid = ? AND DC.fk_semesterid != ?
        ORDER BY SM.semesterorder ASC
    """, [student_id, current_semester_id])


# ─── Page ────────────────────────────────────────────────────────────────────

@student_portal_bp.route('/course_details')
@student_login_required
def course_details():
    student_id = session.get('student_id')
    student = _get_student(student_id)
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    cur_semid = student['cur_semid']
    is_pg = (student.get('isug') or 'B').strip().upper() in ('M', 'P')
    courses   = _get_semester_courses(student_id, cur_semid)
    approval  = _get_advisory_approval(student_id, student.get('fk_curr_session'), student.get('cur_degreecycleid'), is_pg=is_pg)
    prev_sems = _get_prev_semesters(student_id, cur_semid)

    curr_sess = DB.fetch_one(
        "SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?",
        [student['fk_curr_session']])

    return render_template('student_portal/course_details.html',
                           student=student,
                           courses=courses,
                           approval=approval,
                           curr_sess_name=(curr_sess['sessionname'] or '').strip()
                                          if curr_sess else '',
                           prev_sems=prev_sems)


# ─── PDF download ─────────────────────────────────────────────────────────────

@student_portal_bp.route('/course_details/download_card')
@student_login_required
def download_registration_card():
    student_id = session.get('student_id')
    semester_id = request.args.get('semester_id', type=int)

    student = _get_student(student_id)
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.course_details'))

    # Default to current semester
    if not semester_id:
        semester_id = student['cur_semid']

    courses     = _get_semester_courses(student_id, semester_id)
    submit_date = _get_submit_date(student_id, semester_id)

    pdf_bytes = _build_registration_card(student, semester_id, courses, submit_date)

    enroll   = student['enrollmentno'] or 'student'
    filename = safe_filename(f"{enroll}_Semester_{semester_id}_Report.pdf", default=f"Registration_Card_{semester_id}.pdf", ext=".pdf")

    resp = make_response(pdf_bytes)
    resp.headers['Content-Type']        = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


# ─── PDF builder — exact match to sample ─────────────────────────────────────

def _build_registration_card(student, semester_id, courses, submit_date):
    buf = io.BytesIO()

    # A4: 595.27 x 841.89 pt
    PAGE_W, PAGE_H = A4
    # Margins matching the sample (approx 2.5 cm each side)
    LM = RM = 2.5 * cm
    TM = BM = 2.0 * cm
    USABLE = PAGE_W - LM - RM          # ≈ 450 pt

    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=LM, rightMargin=RM,
        topMargin=TM, bottomMargin=BM,
    )

    BLK = colors.black
    WHT = colors.white

    # ── Paragraph styles ──────────────────────────────────────────────────────
    def ps(name, font='Helvetica', size=10, align=TA_LEFT, leading=None,
           sb=0, sa=0):
        return ParagraphStyle(name, fontName=font, fontSize=size,
                              alignment=align,
                              leading=leading or size + 3,
                              spaceBefore=sb, spaceAfter=sa)

    ST_COL  = ps('col',  'Helvetica-Bold', 14, TA_CENTER)          # College name
    ST_UNI  = ps('uni',  'Helvetica-Bold', 11, TA_CENTER)          # University
    ST_RC   = ps('rc',   'Helvetica-Bold', 11, TA_CENTER)          # "Registration Card"
    ST_SUB  = ps('sub',  'Helvetica-Bold', 11, TA_RIGHT)           # "Submitted"
    ST_LBL  = ps('lbl',  'Helvetica-Bold',  9, TA_LEFT)            # Bold label cell
    ST_VAL  = ps('val',  'Helvetica',       9, TA_LEFT)            # Normal value cell
    ST_VALR = ps('valr', 'Helvetica',       9, TA_RIGHT)           # Right-aligned value
    ST_VALC = ps('valc', 'Helvetica',       9, TA_CENTER)          # Centered value
    ST_HDR  = ps('hdr',  'Helvetica',       9, TA_CENTER)          # Course table header
    ST_TTL  = ps('ttl',  'Helvetica',       9, TA_LEFT)            # Course title cell
    ST_TOT  = ps('tot',  'Helvetica',       9, TA_CENTER)          # Total Credits label
    ST_TOTR = ps('totr', 'Helvetica',       9, TA_RIGHT)           # Total Credits value
    ST_CES  = ps('ces',  'Helvetica-Bold',  9, TA_LEFT)            # Card Entry Submission
    ST_SIGL = ps('sigl', 'Helvetica',       9, TA_LEFT)            # Sig left
    ST_SIGR = ps('sigr', 'Helvetica',       9, TA_RIGHT)           # Sig right

    def P(txt, st): return Paragraph(txt, st)

    story = []

    # ── HEADER with optional logo ──────────────────────────────────────────────
    college_name = (student.get('collegename') or 'COLLEGE OF AGRICULTURE').upper()
    logo_w = 1.8 * cm
    logo_h = 1.8 * cm
    logo_cell = ''
    if os.path.exists(LOGO_PATH):
        logo_cell = Image(LOGO_PATH, width=logo_w, height=logo_h)
    photo_cell = ''
    pblob = student.get('photo_blob')
    if pblob and isinstance(pblob, (bytes, bytearray)) and len(pblob) > 20:
        try:
            photo_cell = Image(io.BytesIO(bytes(pblob)), width=1.65 * cm, height=1.95 * cm)
        except Exception:
            photo_cell = ''

    hdr_tbl = Table(
        [[logo_cell,
          [P(college_name, ST_COL),
           Spacer(1, 2),
           P('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', ST_UNI)],
          photo_cell]],
        colWidths=[logo_w + 4, USABLE - (logo_w + 4) - (logo_w + 4), logo_w + 4],
        rowHeights=[None],
    )
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING',    (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING',   (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 0),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 4))

    # ── "Registration Card" + "Submitted" between two horizontal rules ─────────
    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK,
                             spaceAfter=0, spaceBefore=4))
    submitted = bool(submit_date)
    rc_row = Table(
        [[P('Registration Card', ST_RC),
          P('Submitted' if submitted else '', ST_SUB)]],
        colWidths=[USABLE * 0.75, USABLE * 0.25],
    )
    rc_row.setStyle(TableStyle([
        ('TOPPADDING',    (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING',   (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 0),
    ]))
    story.append(rc_row)
    story.append(HRFlowable(width='100%', thickness=0.75, color=BLK,
                             spaceAfter=0, spaceBefore=0))

    # ── STUDENT INFO TABLE ─────────────────────────────────────────────────────
    # Column widths matching the sample
    #   Col0: label (Admission No. / Semester / Degree)  ~115 pt
    #   Col1: value (enroll / semester no)               ~100 pt
    #   Col2: label (Name / Academic Session)            ~115 pt
    #   Col3: value (name / session)                     ~120 pt
    C0, C1, C2, C3 = 115, 100, 115, USABLE - 115 - 100 - 115  # ≈ 120

    sess_row  = courses[0] if courses else None
    sess_name = (sess_row['sessionname'] or '').strip() if sess_row else ''
    degree_str = (f"{student.get('degreename') or ''}"
                  f"  [ {student.get('branchname') or ''} ]")

    TS_INFO = TableStyle([
        ('BOX',           (0, 0), (-1, -1), 0.75, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.5,  BLK),
        ('TOPPADDING',    (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING',   (0, 0), (-1, -1), 5),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 4),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
    ])

    # Row 1: Admission No. | value | Name | value
    row1 = Table(
        [[P('Admission No.', ST_LBL),
          P(student.get('enrollmentno') or '', ST_VAL),
          P('Name', ST_LBL),
          P(student.get('fullname') or '', ST_VAL)]],
        colWidths=[C0, C1, C2, C3],
    )
    row1.setStyle(TS_INFO)

    # Row 2: Semester | value | Academic Session | value
    row2 = Table(
        [[P('Semester', ST_LBL),
          P(str(semester_id), ST_VALR),
          P('Academic Session', ST_LBL),
          P(sess_name, ST_VAL)]],
        colWidths=[C0, C1, C2, C3],
    )
    row2.setStyle(TS_INFO)

    # Row 3: Degree | value spanning rest
    row3 = Table(
        [[P('Degree', ST_LBL),
          P(degree_str, ST_VAL)]],
        colWidths=[C0, C1 + C2 + C3],
    )
    row3.setStyle(TS_INFO)

    story.extend([row1, row2, row3])

    # ── COURSE TABLE ──────────────────────────────────────────────────────────
    # Col widths: Title(wide) | Course No. | Credit Hours
    TW  = USABLE * 0.65    # Title of Course
    CNW = USABLE * 0.22    # Course No.
    CHW = USABLE - TW - CNW  # Credit Hours

    credit_sum = 0
    nc_sum     = 0

    c_rows = [[
        P('Title of Course', ST_HDR),
        P('Course No.',      ST_HDR),
        P('Credit\nHours',   ST_HDR),
    ]]

    for sno, c in enumerate(courses, 1):
        th    = c['crhr_th'] or 0
        pr    = c['crhr_pr'] or 0
        is_nc = bool(c['isNC'])
        if is_nc:
            nc_sum    += (th + pr)
            code_text  = f"{c['coursecode']}  [Non Credit]"
        else:
            credit_sum += (th + pr)
            code_text   = c['coursecode'] or ''

        c_rows.append([
            P(f"{sno}   {c['coursename']} [ {th} + {pr} ]", ST_TTL),
            P(code_text,         ST_VALC),
            P(f"{th} + {pr}",    ST_VALC),
        ])

    # Total credits footer row — spans cols 0 on left, cols 1-2 on right
    total_val = f"{credit_sum} (Credit) + {nc_sum} (Non Credit)"
    c_rows.append([
        P('Total Credits Offered', ST_TOT),
        P(total_val,               ST_TOTR),
        '',
    ])

    n_data_rows = len(c_rows)   # includes header + data + total
    total_row_idx = n_data_rows - 1

    course_tbl = Table(c_rows, colWidths=[TW, CNW, CHW])
    course_tbl.setStyle(TableStyle([
        ('BOX',           (0, 0), (-1, -1), 0.75, BLK),
        ('INNERGRID',     (0, 0), (-1, -1), 0.5,  BLK),
        ('TOPPADDING',    (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING',   (0, 0), (-1, -1), 5),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 4),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        # Header row: bold
        ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
        # Total row: span col1+col2 for the value
        ('SPAN',          (1, total_row_idx), (2, total_row_idx)),
        ('FONTNAME',      (0, total_row_idx), (-1, total_row_idx), 'Helvetica'),
    ]))
    story.append(course_tbl)

    # ── CARD ENTRY SUBMISSION ─────────────────────────────────────────────────
    story.append(Spacer(1, 10))
    if submit_date and isinstance(submit_date, datetime.datetime):
        date_str = submit_date.strftime('%d-%b-%Y')
    elif isinstance(submit_date, datetime.date):
        date_str = submit_date.strftime('%d-%b-%Y')
    else:
        date_str = str(submit_date) if submit_date else ''

    story.append(P(f'<b>Card Entry Submission :</b>   {date_str}', ST_CES))

    # ── SIGNATURES ────────────────────────────────────────────────────────────
    story.append(Spacer(1, 40))
    sig_tbl = Table(
        [[P('Signature of Student', ST_SIGL),
          P('Dean Office Signature', ST_SIGR)]],
        colWidths=[USABLE * 0.5, USABLE * 0.5],
    )
    sig_tbl.setStyle(TableStyle([
        ('TOPPADDING',    (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING',   (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 0),
    ]))
    story.append(sig_tbl)

    doc.build(story)
    buf.seek(0)
    return buf.read()
