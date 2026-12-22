from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/online_fee_payment')
@student_login_required
def online_fee_payment():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.AdmissionNo,
               D.degreename, B.Branchname AS branchname,
               SM.semester_roman, S.fk_curr_session, S.fk_collegeid,
               S.fk_degreeid, ISNULL(S.fk_seattypeid, 0) AS fk_seattypeid,
               SESS.sessionname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D        ON S.fk_degreeid  = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B         ON S.fk_branchid  = B.Pk_BranchId
        LEFT JOIN SMS_Semester_Mst SM     ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON S.fk_curr_session = SESS.pk_sessionid
        WHERE S.pk_sid = ?
    """, [student_id])

    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    # Online payments made (PayMode = 'O')
    online_receipts = []
    try:
        online_receipts = DB.fetch_all("""
            SELECT
                FC.Pk_colId, FC.ReceptNo,
                FC.Paydate, ISNULL(FC.Payamt, 0) AS Payamt,
                ISNULL(FC.Dueamt, 0) AS Dueamt,
                ISNULL(FC.TotalLateFine, 0) AS TotalLateFine,
                ISNULL(SESS.sessionname, '') AS sessionname,
                ISNULL(SEM.semester_roman, '') AS semester
            FROM FMS_Feecollection_Mst FC
            LEFT JOIN SMS_AcademicSession_Mst SESS ON FC.CsessionId = SESS.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SEM ON FC.SemesterId = SEM.pk_semesterid
            WHERE FC.Fk_Sid = ? AND FC.PayMode = 'O' AND ISNULL(FC.Iscancel,0) = 0
            ORDER BY FC.Paydate DESC
        """, [student_id])
    except Exception:
        pass

    # Fee structure for student's degree/session (what they are supposed to pay)
    fee_structure = []
    try:
        if student.get('fk_degreeid') and student.get('fk_curr_session'):
            fee_structure = DB.fetch_all("""
                SELECT
                    FH.HeadName,
                    ISNULL(FT.FeeType,'') AS FeeType,
                    ISNULL(SD.Amount, 0) AS Amount,
                    SEM.semester_roman AS semester
                FROM FMS_FeeStructure_Mst FS
                INNER JOIN FMS_FeeStructure_Dtls SD ON FS.Pk_stid = SD.Fk_stId
                INNER JOIN FMS_FeeHead_Mst FH ON SD.Headid = FH.Pk_headid
                LEFT JOIN FMS_FeeType_Mst FT ON FH.fk_FeeTypeid = FT.Pk_FeeTypeid
                LEFT JOIN SMS_Semester_Mst SEM ON SD.SemestereId = SEM.pk_semesterid
                WHERE FS.DegreeId = ? AND FS.SsessionId = ?
                  AND ISNULL(FH.IsActive, 1) = 1
                  AND SD.Amount > 0
                ORDER BY SEM.semesterorder, FH.ReportOrder, FH.HeadName
            """, [student['fk_degreeid'], student['fk_curr_session']])
    except Exception:
        pass

    # Total paid online so far
    total_online_paid = sum(float(r['Payamt'] or 0) for r in online_receipts)

    return render_template('student_portal/online_fee_payment.html',
                           student=student,
                           online_receipts=online_receipts,
                           fee_structure=fee_structure,
                           total_online_paid=total_online_paid)
