from flask import render_template, session, redirect, url_for, flash, send_file
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_filename
from collections import OrderedDict

@student_portal_bp.route('/results')
@student_login_required
def results():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno,
               D.degreename, B.Branchname as branchname, SM.semester_roman,
               S.fk_curr_session, S.fk_degreeid, DC.fk_semesterid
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

    all_results = DB.fetch_all("""
        SELECT ISNULL(SM.semester_roman, 'N/A') as semester_roman,
               ISNULL(SM.semesterorder, 99) as semesterorder,
               SESS.sessionname, SESS.sessionorder as sess_order,
               C.coursecode, C.coursename,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0) as crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) as crhr_pr,
               MC.gp, MC.CP as cp_points, MC.gpa, MC.OGPA as ogpa,
               ISNULL(MC.ispassed, 0) as ispassed,
               ISNULL(SCA.Is_Igrade, 0) as is_igrade,
               ISNULL(SCA.IsSupplementary, 0) as is_suppl
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
        WHERE SCA.fk_sturegid = ?
        ORDER BY ISNULL(SM.semesterorder, 99), SESS.sessionorder, C.coursecode
    """, [student_id])

    # Group by semester + session
    semester_results = OrderedDict()
    for row in all_results:
        key = (row['semesterorder'], row['semester_roman'], row['sessionname'])
        if key not in semester_results:
            semester_results[key] = []
        semester_results[key].append(row)

    # GPA summary per semester
    gpa_summary = {}
    try:
        gpa_rows = DB.fetch_all("""
            SELECT ISNULL(SM.semester_roman, 'N/A') as semester_roman,
                   ISNULL(SM.semesterorder, 99) as semesterorder,
                   SESS.sessionname,
                   AVG(CAST(MC.gpa AS FLOAT)) as avg_gpa,
                   AVG(CAST(MC.OGPA AS FLOAT)) as avg_ogpa
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
            WHERE SCA.fk_sturegid = ? AND MC.fk_stucourseallocid IS NOT NULL
            GROUP BY SM.semester_roman, SM.semesterorder, SESS.sessionname
            ORDER BY SM.semesterorder
        """, [student_id])
        for g in gpa_rows:
            gpa_summary[(g['semesterorder'], g['semester_roman'], g['sessionname'])] = g
    except Exception:
        pass

    return render_template('student_portal/results.html',
                           student=student,
                           semester_results=semester_results,
                           gpa_summary=gpa_summary)


@student_portal_bp.route('/results/pdf')
@student_login_required
def results_pdf():
    student_id = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, D.degreename, B.Branchname as branchname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        WHERE S.pk_sid = ?
    """, [student_id]) or {}
    all_results = DB.fetch_all("""
        SELECT ISNULL(SM.semester_roman, 'N/A') as semester_roman,
               SESS.sessionname, C.coursecode, C.coursename,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0) as crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) as crhr_pr,
               MC.gp, MC.CP as cp_points, MC.gpa, MC.OGPA as ogpa,
               ISNULL(MC.ispassed, 0) as ispassed
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
        WHERE SCA.fk_sturegid = ?
        ORDER BY ISNULL(SM.semesterorder, 99), SESS.sessionorder, C.coursecode
    """, [student_id])
    rows = [
        [str(i), r['sessionname'] or '', r['semester_roman'] or '', r['coursecode'] or '',
         r['coursename'] or '', f"{r['crhr_th']}+{r['crhr_pr']}",
         f"{float(r['gp'] or 0):.2f}", f"{float(r['cp_points'] or 0):.2f}",
         f"{float(r['ogpa'] or 0):.2f}", 'PASS' if r['ispassed'] else 'FAIL']
        for i, r in enumerate(all_results, 1)
    ]
    buf = generate_crystal_pdf(
        title="CONSOLIDATED STUDENT RESULT STATEMENT",
        subtitle=f"{student.get('enrollmentno', '')} — {student.get('fullname', '')} | {student.get('degreename', '')}",
        headers=["S.No.", "Session", "Sem", "Code", "Course Title", "Cr(T+P)", "GP", "CP", "OGPA", "Result"],
        rows=rows,
        landscape_mode=True,
        show_logo=True,
    )
    fname = safe_filename(f"Student_Results_{student.get('enrollmentno', student_id)}", ext='.pdf')
    return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name=fname)
