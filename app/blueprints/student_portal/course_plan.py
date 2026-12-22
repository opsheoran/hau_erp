from flask import render_template, session, redirect, url_for, flash, send_file
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_filename

@student_portal_bp.route('/course_plan')
@student_login_required
def course_plan():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno,
               D.degreename, B.Branchname as branchname, SM.semester_roman,
               S.fk_curr_session, S.fk_collegeid, S.fk_degreeid, DC.fk_semesterid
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

    # Advisory committee members
    advisory = DB.fetch_all("""
        SELECT ADVS.statusname as advisory_role,
               E.empname as advisory_name,
               DEPT.description as department,
               (SELECT TOP 1 B.Branchname FROM SMS_BranchMst B
                WHERE B.fk_deptidDdo = E.fk_deptid) as specialization
        FROM SMS_Advisory_Committee_Mst M
        INNER JOIN SMS_Advisory_Committee_Dtl D ON M.pk_adcid = D.fk_adcid
        INNER JOIN SMS_AdvisoryStatus_Mst ADVS ON D.fk_statusid = ADVS.pk_stid
        INNER JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
        INNER JOIN Department_Mst DEPT ON D.fk_deptid = DEPT.pk_deptid
        WHERE M.fk_stid = ?
        ORDER BY ADVS.pk_stid
    """, [student_id])

    # Overall advisory/POW approval status
    adv_status = DB.fetch_one("""
        SELECT issubmitted, approvalstatus, app_advstatus,
               hod_approval, college_deanapproval
        FROM SMS_Advisory_Committee_Mst
        WHERE fk_stid = ?
    """, [student_id])

    # Course plan (POW) ordered by course type order
    pow_courses = DB.fetch_all("""
        SELECT C.coursecode, C.coursename,
               ISNULL(SCA.crhrth, 0) as th, ISNULL(SCA.crhrpr, 0) as pr,
               ISNULL(SCA.courseplan, '') as courseplan,
               ISNULL(SCA.fk_coursetypeid, 0) as fk_coursetypeid,
               ISNULL(CT.coursetypeorderid, 99) as type_order
        FROM Sms_course_Approval SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_CourseType_Mst CT ON SCA.fk_coursetypeid = CT.pk_coursetypeid
        WHERE SCA.fk_sturegid = ?
        ORDER BY CT.coursetypeorderid, C.coursecode
    """, [student_id])

    # Map courseplan + fk_coursetypeid to display label
    # Non-credit (9) and Common PGS (43) show blank per live template
    NON_DISPLAY_TYPES = {9, 43}
    cp_labels = {'MA': 'Major', 'MI': 'Minor', 'SU': 'Supporting'}

    for c in pow_courses:
        if c['fk_coursetypeid'] in NON_DISPLAY_TYPES:
            c['coursetype_display'] = ''
        else:
            c['coursetype_display'] = cp_labels.get(c['courseplan'].strip().upper(), '')

    # Previous sessions for download cards
    prev_sessions = DB.fetch_all("""
        SELECT DISTINCT SESS.pk_sessionid, SESS.sessionname, SESS.sessionorder
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        WHERE SCA.fk_sturegid = ?
        ORDER BY SESS.sessionorder DESC
    """, [student_id])

    return render_template('student_portal/course_plan.html',
                           student=student,
                           advisory=advisory,
                           adv_status=adv_status,
                           pow_courses=pow_courses,
                           prev_sessions=prev_sessions)


@student_portal_bp.route('/course_plan/pdf')
@student_login_required
def course_plan_pdf():
    student_id = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, D.degreename, B.Branchname as branchname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        WHERE S.pk_sid = ?
    """, [student_id]) or {}
    pow_courses = DB.fetch_all("""
        SELECT C.coursecode, C.coursename,
               ISNULL(SCA.crhrth, 0) as th, ISNULL(SCA.crhrpr, 0) as pr,
               ISNULL(SCA.courseplan, '') as courseplan, ISNULL(SCA.fk_coursetypeid, 0) as fk_coursetypeid
        FROM Sms_course_Approval SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_CourseType_Mst CT ON SCA.fk_coursetypeid = CT.pk_coursetypeid
        WHERE SCA.fk_sturegid = ?
        ORDER BY CT.coursetypeorderid, C.coursecode
    """, [student_id])
    cp_labels = {'MA': 'Major', 'MI': 'Minor', 'SU': 'Supporting'}
    rows = []
    for i, c in enumerate(pow_courses, 1):
        ct = '' if c['fk_coursetypeid'] in {9, 43} else cp_labels.get((c['courseplan'] or '').strip().upper(), '')
        rows.append([str(i), c['coursecode'] or '', c['coursename'] or '', f"{c['th']}+{c['pr']}", ct])
    buf = generate_crystal_pdf(
        title="PROGRAMME OF WORK (COURSE PLAN)",
        subtitle=f"{student.get('enrollmentno', '')} — {student.get('fullname', '')} | {student.get('degreename', '')}",
        headers=["S.No.", "Course Code", "Course Title", "Cr.Hr (Th+Pr)", "Course Type"],
        rows=rows,
        landscape_mode=False,
        show_logo=True,
    )
    fname = safe_filename(f"Course_Plan_{student.get('enrollmentno', student_id)}", ext='.pdf')
    return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name=fname)
