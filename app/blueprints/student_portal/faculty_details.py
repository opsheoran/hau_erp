from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/faculty_details')
@student_login_required
def faculty_details():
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

    # Advisory committee — this is what "Faculty Details" shows for PG students
    advisory = DB.fetch_all("""
        SELECT ADVS.statusname    AS advisory_role,
               E.empname          AS advisory_name,
               ISNULL(DG.designation, '') AS designation,
               DEPT.description   AS department,
               (SELECT TOP 1 B.Branchname
                FROM SMS_BranchMst B
                WHERE B.fk_deptidDdo = E.fk_deptid) AS specialization
        FROM SMS_Advisory_Committee_Mst M
        INNER JOIN SMS_Advisory_Committee_Dtl D  ON M.pk_adcid     = D.fk_adcid
        INNER JOIN SMS_AdvisoryStatus_Mst ADVS   ON D.fk_statusid  = ADVS.pk_stid
        INNER JOIN SAL_Employee_Mst E            ON D.fk_empid     = E.pk_empid
        LEFT  JOIN SAL_Designation_Mst DG        ON E.fk_desgid    = DG.pk_desgid
        INNER JOIN Department_Mst DEPT           ON D.fk_deptid    = DEPT.pk_deptid
        WHERE M.fk_stid = ?
        ORDER BY ADVS.pk_stid
    """, [student_id])

    return render_template('student_portal/faculty_details.html',
                           student=student,
                           advisory=advisory)
