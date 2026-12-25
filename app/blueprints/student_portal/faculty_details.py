from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/faculty_details', methods=['GET', 'POST'])
@student_login_required
def faculty_details():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.pk_sid, S.fullname, S.enrollmentno, S.fk_curr_session, S.fk_degreeid,
               S.fk_collegeid, S.fk_degreecycleidcurrent,
               D.degreename, B.Branchname AS branchname, SM.semester_roman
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

    if request.method == 'POST':
        emp_id = (request.form.get('emp_id') or '').strip()
        course_id = request.form.get('course_id')
        msg = (request.form.get('message') or '').strip()
        if emp_id and course_id and msg:
            DB.execute("""
                INSERT INTO SSSP_Messege_mst (fk_empid, fk_Sid, fk_courseid, Contentdetails, isread, Sentdate, Sentby)
                VALUES (?, ?, ?, ?, 0, GETDATE(), 'S')
            """, [emp_id, student_id, int(course_id), msg])
            flash('Message sent to faculty successfully.', 'success')
        else:
            flash('Please enter a message before sending.', 'warning')
        return redirect(url_for('student_portal.faculty_details'))

    # Current semester courses
    courses = DB.fetch_all("""
        SELECT DISTINCT C.pk_courseid,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename
        FROM SMS_StuCourseAllocation SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        WHERE SCA.fk_sturegid = ? AND SCA.fk_dgacasessionid = ?
          AND (? IS NULL OR SCA.fk_degreecycleid_alloc = ?)
        ORDER BY coursecode ASC
    """, [student_id, student['fk_curr_session'], student['fk_degreecycleidcurrent'], student['fk_degreecycleidcurrent']])

    # Assigned teachers per course (SMS_TCourseAlloc_Mst + SMS_TCourseAlloc_Dtl)
    teacher_rows = DB.fetch_all("""
        SELECT DISTINCT D.fk_courseid, E.pk_empid,
               LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
               UPPER(LTRIM(RTRIM(ISNULL(M.coursetype, '')))) AS ctype
        FROM SMS_TCourseAlloc_Mst M
        INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
        INNER JOIN SAL_Employee_Mst E ON M.fk_employeeid = E.pk_empid
        WHERE M.fk_sessionid = ? AND M.fk_degreeid = ?
          AND ISNULL(D.Isactive, 1) = 1
        ORDER BY empname ASC, ctype ASC
    """, [student['fk_curr_session'], student['fk_degreeid']])

    tmap = {}
    for tr in teacher_rows:
        ct = tr['ctype']
        ct_lbl = 'PR' if ct.startswith('P') else ('TH' if ct.startswith('T') else ct)
        tmap.setdefault(tr['fk_courseid'], []).append({
            'emp_id': tr['pk_empid'],
            'empname': tr['empname'],
            'ctype_lbl': ct_lbl,
        })

    course_faculty = []
    for c in courses:
        course_faculty.append({
            'course_id': c['pk_courseid'],
            'coursecode': c['coursecode'],
            'coursename': c['coursename'],
            'teachers': tmap.get(c['pk_courseid'], []),
        })

    return render_template(
        'student_portal/faculty_details.html',
        student=student,
        course_faculty=course_faculty,
    )
