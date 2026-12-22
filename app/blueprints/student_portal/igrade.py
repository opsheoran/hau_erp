from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/igrade', methods=['GET', 'POST'])
@student_login_required
def igrade():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno,
               D.degreename, SM.semester_roman, S.fk_curr_session, DC.fk_semesterid
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE S.pk_sid = ?
    """, [student_id])

    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    if request.method == 'POST':
        apply_ids = request.form.getlist('apply_ids[]')
        if apply_ids:
            placeholders = ','.join(['?' for _ in apply_ids])
            DB.execute(
                f"UPDATE SMS_StuCourseAllocation SET Is_Igrade = 1 WHERE Pk_stucourseallocid IN ({placeholders}) AND fk_sturegid = ?",
                apply_ids + [student_id]
            )
            flash(f'I-Grade applied for {len(apply_ids)} course(s).', 'success')
        else:
            flash('Please select at least one course.', 'warning')
        return redirect(url_for('student_portal.igrade'))

    applied_courses = DB.fetch_all("""
        SELECT C.coursecode, C.coursename, SESS.sessionname, ISNULL(SM.semester_roman,'') as semester_roman,
               SCA.Pk_stucourseallocid, ISNULL(MC.gp, 0) as gp
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid_alloc = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
        WHERE SCA.fk_sturegid = ? AND ISNULL(SCA.Is_Igrade, 0) = 1
        ORDER BY SESS.sessionorder DESC
    """, [student_id])

    eligible_courses = DB.fetch_all("""
        SELECT C.coursecode, C.coursename, SCA.Pk_stucourseallocid,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0) as crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) as crhr_pr
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
        WHERE SCA.fk_sturegid = ? AND SCA.fk_dgacasessionid = ?
          AND ISNULL(SCA.Is_Igrade, 0) = 0
          AND (MC.fk_stucourseallocid IS NULL OR ISNULL(MC.ispassed, 0) = 0)
        ORDER BY C.coursecode
    """, [student_id, student['fk_curr_session']])

    return render_template('student_portal/igrade.html',
                           student=student,
                           applied_courses=applied_courses,
                           eligible_courses=eligible_courses)
