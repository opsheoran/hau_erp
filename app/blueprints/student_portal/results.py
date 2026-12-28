from collections import OrderedDict
from flask import render_template, session, redirect, url_for, flash, send_file
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_filename

_PG_MANDATE_NAMES = [
    (1, 'Thesis Seminar'),
    (2, 'Synopsis Seminar'),
    (3, 'Comprehensive Exam'),
    (4, 'Final Thesis Viva'),
]


def _fmt_mark(val):
    if val is None:
        return '0'
    f = float(val)
    return str(int(f)) if f == int(f) else f"{f:.2f}".rstrip('0').rstrip('.')


def _get_marks_rows(student_id):
    raw = DB.fetch_all("""
        SELECT SCA.Pk_stucourseallocid AS alloc_id,
               ISNULL(LTRIM(RTRIM(SM.semester_roman)), '') AS semester_roman,
               ISNULL(SM.semesterorder, 99) AS semesterorder,
               LTRIM(RTRIM(ISNULL(SESS.sessionname, ''))) AS sessionname,
               ISNULL(SESS.sessionorder, 0) AS sess_order,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0) AS crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) AS crhr_pr,
               LTRIM(RTRIM(ISNULL(E.exam, ''))) AS exam_name,
               ISNULL(E.istheory, 0) AS istheory,
               ISNULL(E.ispractical, 0) AS ispractical,
               ISNULL(E.isinternal, 0) AS isinternal,
               M.marks_obt,
               M.ResearchGradePoints,
               ISNULL(M.isabsentt, 0) AS is_abs
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        INNER JOIN SMS_StuExamMarks_Dtl M ON M.fk_stucourseallocid = SCA.Pk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst DE ON M.fk_dgexammapid = DE.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON DE.fk_examid = E.pk_examid
        WHERE SCA.fk_sturegid = ?
          AND (
              ISNULL(M.IsApprovedByHOD, 0) = 1
              OR ISNULL(M.IsApprovedByCOE, 0) = 1
              OR ISNULL(M.IsApprovedByRegistrar, 0) = 1
          )
        ORDER BY ISNULL(SM.semesterorder, 99), ISNULL(SESS.sessionorder, 0), SCA.Pk_stucourseallocid, E.examorder
    """, [student_id])

    grouped = OrderedDict()
    for r in raw:
        aid = r['alloc_id']
        if aid not in grouped:
            grouped[aid] = {
                'semester': r['semester_roman'],
                'sem_order': int(r['semesterorder'] or 0),
                'coursename': r['coursename'],
                'coursecode': r['coursecode'],
                'sessionname': r['sessionname'],
                'credit_hours': f"({int(r['crhr_th'] or 0)}+{int(r['crhr_pr'] or 0)})",
                'midterm': None,
                'final_th': None,
                'practical': None,
                'research_gp': '',
            }
        rec = grouped[aid]
        ename = (r['exam_name'] or '').lower()
        val = 'A' if r['is_abs'] else _fmt_mark(r['marks_obt'])
        if 'mid' in ename or 'internal' in ename and not r['ispractical'] and 'final' not in ename:
            rec['midterm'] = val
        elif r['ispractical'] or 'pract' in ename:
            rec['practical'] = val
        elif 'final' in ename or r['istheory']:
            rec['final_th'] = val
        if r.get('ResearchGradePoints') not in (None, ''):
            rec['research_gp'] = str(r['ResearchGradePoints']).strip()

    rows = []
    for rec in grouped.values():
        rec['midterm'] = rec['midterm'] if rec['midterm'] is not None else '0'
        rec['final_th'] = rec['final_th'] if rec['final_th'] is not None else '0'
        rec['practical'] = rec['practical'] if rec['practical'] is not None else '0'
        rows.append(rec)
    return rows


def _get_pg_mandates(student_id):
    db_rows = DB.fetch_all("""
        SELECT fk_Coursetypeid,
               LTRIM(RTRIM(ISNULL(submission_date, ''))) AS sub_date,
               LTRIM(RTRIM(ISNULL(Remarks, ''))) AS remarks,
               ISNULL(issubmitted, 0) AS issub
        FROM SMS_ResearchPaperSub_dtl
        WHERE fk_sid = ? AND ISNULL(issubmitted, 0) = 1
        ORDER BY pk_Resdtl_id DESC
    """, [student_id])
    by_type = {}
    for r in db_rows:
        tid = int(r['fk_Coursetypeid'] or 0)
        if tid not in by_type:
            by_type[tid] = {'date': r['sub_date'], 'remarks': r['remarks']}
    mandates = []
    for idx, (tid, title) in enumerate(_PG_MANDATE_NAMES, 1):
        info = by_type.get(tid, {})
        mandates.append({
            'sno': idx,
            'name': title,
            'date': info.get('date', ''),
            'remarks': info.get('remarks', ''),
        })
    return mandates


@student_portal_bp.route('/results')
@student_login_required
def results():
    student_id = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno,
               D.degreename, ISNULL(D.fk_degreetypeid, 3) AS fk_degreetypeid,
               B.Branchname AS branchname, SM.semester_roman
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE S.pk_sid = ?
    """, [student_id])
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    marks_rows = _get_marks_rows(student_id)
    is_pg = student['fk_degreetypeid'] in (2, 4)
    pg_mandates = _get_pg_mandates(student_id) if is_pg else []

    return render_template(
        'student_portal/results.html',
        student=student,
        marks_rows=marks_rows,
        is_pg=is_pg,
        pg_mandates=pg_mandates,
    )


@student_portal_bp.route('/results/pdf')
@student_login_required
def results_pdf():
    student_id = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, D.degreename, B.Branchname AS branchname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        WHERE S.pk_sid = ?
    """, [student_id]) or {}
    marks_rows = _get_marks_rows(student_id)
    rows = [
        [r['semester'], r['coursename'], r['coursecode'], r['sessionname'],
         r['credit_hours'], r['midterm'], r['final_th'], r['practical'], r['research_gp']]
        for r in marks_rows
    ]
    buf = generate_crystal_pdf(
        title="SEMESTER WISE MARKS LIST",
        subtitle=f"{student.get('enrollmentno', '')} — {student.get('fullname', '')} | {student.get('degreename', '')}",
        headers=["Semester", "Course Name", "Course Code", "Session", "Credit Hours", "MidTerm Theory", "Final Theory", "Practical", "Research GP"],
        rows=rows,
        landscape_mode=True,
        show_logo=True,
    )
    fname = safe_filename(f"View_Marks_{student.get('enrollmentno', student_id)}", ext='.pdf')
    return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name=fname)
