from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/igrade', methods=['GET', 'POST'])
@student_login_required
def igrade():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.fk_degreeid, S.fk_curr_session,
               S.fk_degreecycleidcurrent,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
               LTRIM(RTRIM(ISNULL(SM.semester_char, ISNULL(SM.semester_roman, '')))) AS semester_char,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               DC.fk_semesterid
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE S.pk_sid = ?
    """, [student_id])

    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    curr_ses = student['fk_curr_session']
    curr_sem = student['fk_semesterid']
    curr_dc = student['fk_degreecycleidcurrent']

    if request.method == 'POST':
        course_ids = request.form.getlist('chkcourse')
        reason = (request.form.get('reason') or '').strip()[:500]
        if not course_ids:
            flash('Please select at least one course to apply for I-Grade.', 'warning')
            return redirect(url_for('student_portal.igrade'))
        inserted = 0
        for cid_raw in course_ids:
            try:
                cid = int(cid_raw)
            except (TypeError, ValueError):
                continue
            exists = DB.fetch_scalar("""
                SELECT COUNT(*) FROM SMS_Igrade_Mst
                WHERE fk_Stid = ? AND fk_courseid = ? AND fk_sessionid = ? AND fk_semesterid = ?
                  AND LTRIM(RTRIM(ISNULL(app_type, 'I'))) = 'I'
            """, [student_id, cid, curr_ses, curr_sem])
            if exists:
                continue
            cr = DB.fetch_one("""
                SELECT TOP 1 COALESCE(SCA.crhrth1, C.crhr_theory, 0) AS th,
                             COALESCE(SCA.crhrpr1, C.crhr_practical, 0) AS pr
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                WHERE SCA.fk_sturegid = ? AND SCA.fk_courseid = ? AND SCA.fk_dgacasessionid = ?
            """, [student_id, cid, curr_ses]) or {'th': 0, 'pr': 0}
            DB.execute("""
                INSERT INTO SMS_Igrade_Mst
                    (fk_courseid, fk_Stid, fk_sessionid, fk_semesterid, fk_degreeid,
                     DateOfApply, Reason, crhr_th, crhr_pr, app_type)
                VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, 'I ')
            """, [cid, student_id, curr_ses, curr_sem, student['fk_degreeid'], reason, cr['th'] or 0, cr['pr'] or 0])
            inserted += 1
        if inserted:
            flash(f'I-Grade applied successfully for {inserted} course(s)! Routed to Course Teacher and Dean PGS for approval.', 'success')
        else:
            flash('Selected course(s) were already applied for I-Grade.', 'info')
        return redirect(url_for('student_portal.igrade'))

    # All applied I-Grade requests (strictly app_type = 'I', excluding Rechecking 'RE')
    applied_courses = DB.fetch_all("""
        SELECT IG.Pk_Ig, IG.fk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               LTRIM(RTRIM(ISNULL(SESS.sessionname, ''))) AS sessionname,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               CONVERT(VARCHAR(10), IG.DateOfApply, 103) AS apply_date,
               IG.fk_sessionid, IG.fk_semesterid,
               ISNULL(IG.Reason, '') AS Reason,
               LTRIM(RTRIM(ISNULL(IG.Teach_approv, ''))) AS Teach_approv,
               LTRIM(RTRIM(ISNULL(IG.Hod_approv, ''))) AS Hod_approv,
               LTRIM(RTRIM(ISNULL(IG.dean_approv, ''))) AS dean_approv,
               ISNULL(IG.Remarks_By_Teach, '') AS Remarks_By_Teach,
               ISNULL(IG.Remarks_By_Dean, '') AS Remarks_By_Dean,
               ISNULL(IG.Is_finalApproved, 0) AS Is_finalApproved
        FROM SMS_Igrade_Mst IG
        INNER JOIN SMS_Course_Mst C ON IG.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON IG.fk_sessionid = SESS.pk_sessionid
        LEFT JOIN SMS_Semester_Mst SM ON IG.fk_semesterid = SM.pk_semesterid
        WHERE IG.fk_Stid = ?
          AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
        ORDER BY IG.DateOfApply DESC, IG.Pk_Ig DESC
    """, [student_id])

    applied_curr_cids = {
        r['fk_courseid'] for r in applied_courses
        if r.get('fk_sessionid') == curr_ses and r.get('fk_semesterid') == curr_sem
    }

    # Current semester enrolled courses (matching live gvDetails)
    current_courses = DB.fetch_all("""
        SELECT DISTINCT C.pk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        WHERE SCA.fk_sturegid = ? AND SCA.fk_dgacasessionid = ?
          AND (? IS NULL OR SCA.fk_degreecycleid_alloc = ?)
        ORDER BY coursecode ASC
    """, [student_id, curr_ses, curr_dc, curr_dc])

    for c in current_courses:
        c['is_applied'] = c['pk_courseid'] in applied_curr_cids

    return render_template(
        'student_portal/igrade.html',
        student=student,
        current_courses=current_courses,
        applied_courses=applied_courses,
    )
