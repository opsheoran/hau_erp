import io
import os
from xml.sax.saxutils import escape as _esc
from flask import render_template, session, redirect, url_for, flash, send_file
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, HRFlowable
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.security import safe_filename

LOGO_PATH = os.path.join(os.path.dirname(__file__), '..', '..', 'static', 'images', 'logo.png')

_POW_ORDER_SQL = """
    CASE UPPER(LTRIM(RTRIM(ISNULL(SCA.courseplan, ''))))
        WHEN 'MA' THEN 1
        WHEN 'SU' THEN 2
        WHEN 'MI' THEN 3
        WHEN 'DF' THEN 4
        ELSE 5
    END, C.coursecode ASC
"""


def _fetch_course_plan_data(student_id):
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno,
               COALESCE(S.photoimage, S.photobind) AS photo_blob,
               LTRIM(RTRIM(ISNULL(C.collegename, ''))) AS collegename,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
               LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS branchname,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               LTRIM(RTRIM(ISNULL(SS.sessionname, ''))) AS sessionname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_AcademicSession_Mst SS ON S.fk_curr_session = SS.pk_sessionid
        WHERE S.pk_sid = ?
    """, [student_id])
    if not student:
        return None, [], []

    # Exact Major / Minor / Supporting specializations from SMS_stuDiscipline_dtl
    disc = DB.fetch_one("""
        SELECT LTRIM(RTRIM(ISNULL(BMJ.Branchname, ''))) AS major_spec,
               LTRIM(RTRIM(ISNULL(BMI.Branchname, ''))) AS minor_spec,
               LTRIM(RTRIM(ISNULL(BSU.Branchname, ''))) AS supp_spec
        FROM SMS_stuDiscipline_dtl SD
        LEFT JOIN SMS_BranchMst BMJ ON SD.fk_desciplineidMajor = BMJ.Pk_BranchId
        LEFT JOIN SMS_BranchMst BMI ON SD.fk_desciplineidMinor = BMI.Pk_BranchId
        LEFT JOIN SMS_BranchMst BSU ON SD.fk_desciplineidSupporting = BSU.Pk_BranchId
        WHERE SD.fk_sturegid = ?
    """, [student_id]) or {}

    advisory = DB.fetch_all("""
        SELECT ADVS.statusname AS advisory_role,
               LTRIM(RTRIM(ISNULL(E.empname, ''))) AS advisory_name,
               LTRIM(RTRIM(ISNULL(DEPT.description, ''))) AS department,
               COALESCE(
                   (SELECT TOP 1 LTRIM(RTRIM(B.Branchname)) FROM SMS_BranchMst B WHERE B.fk_deptidDdo = D.fk_deptid),
                   (SELECT TOP 1 LTRIM(RTRIM(B.Branchname)) FROM SMS_BranchMst B WHERE B.fk_deptidDdo = E.fk_deptid),
                   LTRIM(RTRIM(ISNULL(DEPT.description, '')))
               ) AS fallback_spec
        FROM SMS_Advisory_Committee_Mst M
        INNER JOIN SMS_Advisory_Committee_Dtl D ON M.pk_adcid = D.fk_adcid
        INNER JOIN SMS_AdvisoryStatus_Mst ADVS ON D.fk_statusid = ADVS.pk_stid
        INNER JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
        LEFT JOIN Department_Mst DEPT ON D.fk_deptid = DEPT.pk_deptid
        WHERE M.fk_stid = ?
        ORDER BY CASE
            WHEN ADVS.statusname LIKE '%Major Advisor%' THEN 1
            WHEN ADVS.statusname LIKE '%Major%' THEN 2
            WHEN ADVS.statusname LIKE '%Minor%' THEN 3
            WHEN ADVS.statusname LIKE '%Supporting%' THEN 4
            ELSE 5
        END, ADVS.pk_stid
    """, [student_id])

    for a in advisory:
        role_l = (a.get('advisory_role') or '').lower()
        if 'major' in role_l and disc.get('major_spec'):
            a['specialization'] = disc['major_spec']
        elif 'minor' in role_l and disc.get('minor_spec'):
            a['specialization'] = disc['minor_spec']
        elif 'supporting' in role_l and disc.get('supp_spec'):
            a['specialization'] = disc['supp_spec']
        else:
            a['specialization'] = a.get('fallback_spec') or ''

    pow_courses = DB.fetch_all(f"""
        SELECT LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               ISNULL(SCA.crhrth, 0) AS th, ISNULL(SCA.crhrpr, 0) AS pr,
               ISNULL(SCA.courseplan, '') AS courseplan,
               ISNULL(SCA.fk_coursetypeid, 0) AS fk_coursetypeid
        FROM Sms_course_Approval SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        WHERE SCA.fk_sturegid = ?
        ORDER BY {_POW_ORDER_SQL}
    """, [student_id])

    NON_DISPLAY_TYPES = {9, 43}
    cp_labels = {'MA': 'Major', 'MI': 'Minor', 'SU': 'Supporting', 'DF': 'Deficiency'}
    for c in pow_courses:
        cp = (c['courseplan'] or '').strip().upper()
        if c['fk_coursetypeid'] in NON_DISPLAY_TYPES or cp == 'CP':
            c['coursetype_display'] = ''
        else:
            c['coursetype_display'] = cp_labels.get(cp, '')

    return student, advisory, pow_courses


def _build_course_plan_pdf(student, advisory, pow_courses):
    """Build clean University-style Course Plan PDF (Advisory Committee + Courses, no signatures)."""
    buf = io.BytesIO()
    page_size = landscape(A4)
    page_w, _ = page_size
    lm = rm = 1.4 * cm
    usable_w = page_w - lm - rm

    doc = SimpleDocTemplate(
        buf, pagesize=page_size,
        leftMargin=lm, rightMargin=rm,
        topMargin=1.1 * cm, bottomMargin=1.1 * cm,
    )

    TEAL = colors.HexColor('#014d4e')
    HDR_BG = colors.HexColor('#eef4f4')
    ALT_BG = colors.HexColor('#fafcfc')
    GRID_CLR = colors.HexColor('#bfc9c9')
    DARK = colors.HexColor('#1a1a1a')

    s_uni = ParagraphStyle('uni', fontName='Helvetica-Bold', fontSize=12.5, alignment=TA_CENTER, leading=15, textColor=DARK)
    s_sub = ParagraphStyle('sub', fontName='Helvetica-Bold', fontSize=10, alignment=TA_CENTER, leading=13, textColor=TEAL)
    s_meta = ParagraphStyle('meta', fontName='Helvetica', fontSize=8.5, alignment=TA_LEFT, leading=11.5, textColor=DARK)
    s_sec = ParagraphStyle('sec', fontName='Helvetica-Bold', fontSize=9.5, alignment=TA_LEFT, leading=13, textColor=TEAL, spaceBefore=6, spaceAfter=4)
    s_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=8.5, alignment=TA_LEFT, leading=11, textColor=DARK)
    s_th_c = ParagraphStyle('thc', fontName='Helvetica-Bold', fontSize=8.5, alignment=TA_CENTER, leading=11, textColor=DARK)
    s_td = ParagraphStyle('td', fontName='Helvetica', fontSize=8.5, alignment=TA_LEFT, leading=11, textColor=DARK)
    s_td_c = ParagraphStyle('tdc', fontName='Helvetica', fontSize=8.5, alignment=TA_CENTER, leading=11, textColor=DARK)

    story = []

    # 1. Official University Header with Logo (Left) + Student Photo (Right)
    logo_w = 1.55 * cm
    logo_cell = Image(LOGO_PATH, width=logo_w, height=logo_w) if os.path.exists(LOGO_PATH) else ''
    stu_photo_cell = ''
    pblob = student.get('photo_blob')
    if pblob and isinstance(pblob, (bytes, bytearray)) and len(pblob) > 20:
        try:
            stu_photo_cell = Image(io.BytesIO(bytes(pblob)), width=1.55 * cm, height=1.80 * cm)
        except Exception:
            stu_photo_cell = ''
    hdr_tbl = Table(
        [[
            logo_cell,
            [
                Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', s_uni),
                Spacer(1, 2),
                Paragraph('PROGRAMME OF WORK (COURSE PLAN)', s_sub),
            ],
            stu_photo_cell,
        ]],
        colWidths=[logo_w + 8, usable_w - (logo_w + 8) * 2, logo_w + 8],
    )
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (2, 0), (2, 0), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(hdr_tbl)
    story.append(HRFlowable(width='100%', thickness=1.0, color=TEAL, spaceBefore=2, spaceAfter=6))

    # 2. Compact Student Information Strip
    meta_data = [[
        Paragraph(f"<b>Student Name :</b> {_esc(student.get('fullname') or '')}", s_meta),
        Paragraph(f"<b>Enrollment No. :</b> {_esc(student.get('enrollmentno') or '')}", s_meta),
        Paragraph(f"<b>Degree :</b> {_esc(student.get('degreename') or '')}", s_meta),
    ], [
        Paragraph(f"<b>College :</b> {_esc(student.get('collegename') or '')}", s_meta),
        Paragraph(f"<b>Department / Discipline :</b> {_esc(student.get('branchname') or '')}", s_meta),
        Paragraph(f"<b>Session :</b> {_esc(student.get('sessionname') or '')}", s_meta),
    ]]
    meta_tbl = Table(meta_data, colWidths=[usable_w * 0.40, usable_w * 0.34, usable_w * 0.26])
    meta_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f6fafa')),
        ('BOX', (0, 0), (-1, -1), 0.6, GRID_CLR),
        ('INNERGRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#dde6e6')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 6))

    # 3. ADVISORY COMMITTEE Table
    story.append(Paragraph('ADVISORY COMMITTEE', s_sec))
    adv_rows = [[
        Paragraph('S.No.', s_th_c),
        Paragraph('Advisory Member', s_th),
        Paragraph('Advisory Name', s_th),
        Paragraph('Department', s_th),
        Paragraph('Specialization', s_th),
    ]]
    for idx, a in enumerate(advisory, 1):
        adv_rows.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(_esc(a.get('advisory_role') or ''), s_td),
            Paragraph(_esc(a.get('advisory_name') or ''), s_td),
            Paragraph(_esc(a.get('department') or ''), s_td),
            Paragraph(_esc(a.get('specialization') or ''), s_td),
        ])
    if len(adv_rows) == 1:
        adv_rows.append([Paragraph('-', s_td_c), Paragraph('No advisory committee recorded.', s_td), '', '', ''])

    adv_tbl = Table(
        adv_rows,
        colWidths=[usable_w * 0.06, usable_w * 0.23, usable_w * 0.24, usable_w * 0.25, usable_w * 0.22],
        repeatRows=1,
    )
    adv_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), HDR_BG),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ALT_BG]),
        ('GRID', (0, 0), (-1, -1), 0.5, GRID_CLR),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(adv_tbl)
    story.append(Spacer(1, 8))

    # 4. COURSES Table
    story.append(Paragraph('COURSES', s_sec))
    crs_rows = [[
        Paragraph('S.No.', s_th_c),
        Paragraph('Course Name', s_th),
        Paragraph('Course Code', s_th),
        Paragraph('Course Type', s_th),
        Paragraph('Credit Hours', s_th_c),
    ]]
    for idx, c in enumerate(pow_courses, 1):
        crs_rows.append([
            Paragraph(str(idx), s_td_c),
            Paragraph(_esc(c.get('coursename') or ''), s_td),
            Paragraph(_esc(c.get('coursecode') or ''), s_td),
            Paragraph(_esc(c.get('coursetype_display') or ''), s_td),
            Paragraph(f"{c.get('th', 0)} + {c.get('pr', 0)}", s_td_c),
        ])
    if len(crs_rows) == 1:
        crs_rows.append([Paragraph('-', s_td_c), Paragraph('No courses recorded.', s_td), '', '', ''])

    crs_tbl = Table(
        crs_rows,
        colWidths=[usable_w * 0.06, usable_w * 0.52, usable_w * 0.16, usable_w * 0.14, usable_w * 0.12],
        repeatRows=1,
    )
    crs_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), HDR_BG),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ALT_BG]),
        ('GRID', (0, 0), (-1, -1), 0.5, GRID_CLR),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(crs_tbl)

    doc.build(story)
    buf.seek(0)
    return buf


@student_portal_bp.route('/course_plan')
@student_login_required
def course_plan():
    student_id = session.get('student_id')
    student, advisory, pow_courses = _fetch_course_plan_data(student_id)
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    return render_template(
        'student_portal/course_plan.html',
        student=student,
        advisory=advisory,
        pow_courses=pow_courses,
    )


@student_portal_bp.route('/course_plan/pdf')
@student_login_required
def course_plan_pdf():
    student_id = session.get('student_id')
    student, advisory, pow_courses = _fetch_course_plan_data(student_id)
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    buf = _build_course_plan_pdf(student, advisory, pow_courses)
    fname = safe_filename(f"Course_Plan_{student.get('enrollmentno', student_id)}", ext='.pdf')
    return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name=fname, max_age=0)
