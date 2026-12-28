from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/supplementary', methods=['GET', 'POST'])
@student_login_required
def supplementary():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.fk_degreeid, S.fk_curr_session,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
               ISNULL(D.fk_degreetypeid, 3) AS fk_degreetypeid,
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

    is_pg = student['fk_degreetypeid'] in (2, 4)
    default_type = 'U' if is_pg else 'S'
    selected_type = request.args.get('type', default_type)

    if request.method == 'POST':
        course_ids = request.form.getlist('apply_ids[]')
        suppl_type = request.form.get('suppl_type', default_type)
        if not course_ids:
            flash('Please select at least one course.', 'warning')
            return redirect(url_for('student_portal.supplementary', type=suppl_type))
        inserted = 0
        for cid_raw in course_ids:
            try:
                cid = int(cid_raw)
            except (TypeError, ValueError):
                continue
            exists = DB.fetch_scalar("""
                SELECT COUNT(*) FROM SMS_Suppliment_Mst
                WHERE fk_Stid = ? AND fk_courseid = ? AND fk_sessionid = ?
            """, [student_id, cid, student['fk_curr_session']])
            if exists:
                continue
            cr = DB.fetch_one(
                "SELECT ISNULL(crhr_theory, 0) AS th, ISNULL(crhr_practical, 0) AS pr FROM SMS_Course_Mst WHERE pk_courseid = ?",
                [cid],
            ) or {'th': 0, 'pr': 0}
            DB.execute("""
                INSERT INTO SMS_Suppliment_Mst
                    (fk_courseid, fk_Stid, fk_sessionid, fk_semesterid, fk_degreeid, DateOfApply, Reason, crhr_th, crhr_pr)
                VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?, ?)
            """, [
                cid, student_id, student['fk_curr_session'], student['fk_semesterid'],
                student['fk_degreeid'], 'Summer' if suppl_type == 'U' else 'Supplementary',
                cr['th'], cr['pr'],
            ])
            inserted += 1
        label = 'Summer' if suppl_type == 'U' else 'Supplementary'
        flash(f'{label} examination applied for {inserted} course(s).' if inserted else 'Selected course(s) already applied.', 'success' if inserted else 'info')
        return redirect(url_for('student_portal.supplementary', type=suppl_type))

    applied_courses = DB.fetch_all("""
        SELECT SP.Pk_SuppID, SP.fk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               LTRIM(RTRIM(ISNULL(SESS.sessionname, ''))) AS sessionname,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               CONVERT(VARCHAR(10), SP.DateOfApply, 103) AS apply_date,
               ISNULL(SP.Reason, '') AS app_type,
               LTRIM(RTRIM(ISNULL(SP.Teach_approv, ''))) AS Teach_approv,
               LTRIM(RTRIM(ISNULL(SP.dean_approv, ''))) AS dean_approv,
               'Portal Request' AS source
        FROM SMS_Suppliment_Mst SP
        INNER JOIN SMS_Course_Mst C ON SP.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON SP.fk_sessionid = SESS.pk_sessionid
        LEFT JOIN SMS_Semester_Mst SM ON SP.fk_semesterid = SM.pk_semesterid
        WHERE SP.fk_Stid = ?
        ORDER BY SP.DateOfApply DESC, SP.Pk_SuppID DESC
    """, [student_id])

    # Also include ERP-allocated Supplementary / Summer courses from SMS_StuCourseAllocation
    erp_supp = DB.fetch_all("""
        SELECT SCA.Pk_stucourseallocid AS Pk_SuppID, SCA.fk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               LTRIM(RTRIM(ISNULL(SESS.sessionname, ''))) AS sessionname,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               CONVERT(VARCHAR(10), SCA.AllocDate, 103) AS apply_date,
               CASE WHEN ISNULL(SCA.IsSummer, 0) = 1 THEN 'Summer' ELSE 'Supplementary' END AS app_type,
               'A' AS Teach_approv,
               'A' AS dean_approv,
               'Approved Allocation' AS source
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON SCA.fk_dgacasessionid = SESS.pk_sessionid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE SCA.fk_sturegid = ?
          AND (ISNULL(SCA.IsSupplementary, 0) = 1 OR ISNULL(SCA.IsSummer, 0) = 1)
        ORDER BY SCA.AllocDate DESC, SCA.Pk_stucourseallocid DESC
    """, [student_id])

    seen_applied = {(r['fk_courseid'], r['sessionname']) for r in applied_courses}
    for er in erp_supp:
        if (er['fk_courseid'], er['sessionname']) not in seen_applied:
            applied_courses.append(er)

    applied_cids = {r['fk_courseid'] for r in applied_courses}

    # Only courses failed and NOT subsequently passed in any later attempt
    eligible_raw = DB.fetch_all("""
        SELECT DISTINCT C.pk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               COALESCE(SCA.crhrth1, C.crhr_theory, 0) AS crhr_th,
               COALESCE(SCA.crhrpr1, C.crhr_practical, 0) AS crhr_pr
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        INNER JOIN SMS_StuExamMarks_Cld MC ON SCA.Pk_stucourseallocid = MC.fk_stucourseallocid
        WHERE SCA.fk_sturegid = ?
          AND ISNULL(MC.ispassed, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM SMS_StuCourseAllocation P
              LEFT JOIN SMS_StuExamMarks_Cld PMC ON P.Pk_stucourseallocid = PMC.fk_stucourseallocid
              WHERE P.fk_sturegid = SCA.fk_sturegid
                AND P.fk_courseid = SCA.fk_courseid
                AND (ISNULL(P.ispassed, 0) = 1 OR ISNULL(PMC.ispassed, 0) = 1)
          )
        ORDER BY coursecode ASC
    """, [student_id])
    eligible_courses = [c for c in eligible_raw if c['pk_courseid'] not in applied_cids]

    return render_template(
        'student_portal/supplementary.html',
        student=student,
        is_pg=is_pg,
        selected_type=selected_type,
        eligible_courses=eligible_courses,
        applied_courses=applied_courses,
    )
