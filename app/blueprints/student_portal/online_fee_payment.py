from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/online_fee_payment', methods=['GET', 'POST'])
@student_login_required
def online_fee_payment():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.AdmissionNo,
               D.degreename, B.Branchname AS branchname,
               SM.semester_roman, DC.fk_semesterid, S.fk_curr_session, S.fk_collegeid,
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

    is_hosteller = (request.form.get('ishostel') == '1') or (request.args.get('ishostel') == '1')

    # Calculate unpaid current-semester fees from FMS_FeeStructure_Dtls minus paid in FMS_Feecollection_Mst
    sem_fee = 0.0
    hostel_fee = 0.0
    exam_fee = 0.0
    fee_heads = []
    try:
        if student.get('fk_degreeid') and student.get('fk_curr_session') and student.get('fk_semesterid'):
            paid_curr = DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(Payamt, 0)), 0)
                FROM FMS_Feecollection_Mst
                WHERE Fk_Sid = ? AND CsessionId = ? AND SemesterId = ? AND ISNULL(Iscancel, 0) = 0
            """, [student_id, student['fk_curr_session'], student['fk_semesterid']]) or 0
            rows = DB.fetch_all("""
                SELECT FH.HeadName, ISNULL(FT.FeeType, '') AS FeeType, ISNULL(SD.Amount, 0) AS Amount
                FROM FMS_FeeStructure_Mst FS
                INNER JOIN FMS_FeeStructure_Dtls SD ON FS.Pk_stid = SD.Fk_stId
                INNER JOIN FMS_FeeHead_Mst FH ON SD.Headid = FH.Pk_headid
                LEFT JOIN FMS_FeeType_Mst FT ON FH.fk_FeeTypeid = FT.Pk_FeeTypeid
                WHERE FS.DegreeId = ? AND FS.SsessionId = ? AND SD.SemestereId = ?
                  AND ISNULL(FH.IsActive, 1) = 1 AND SD.Amount > 0
                ORDER BY FH.ReportOrder, FH.HeadName
            """, [student['fk_degreeid'], student['fk_curr_session'], student['fk_semesterid']])
            if float(paid_curr) <= 0 and rows:
                fee_heads = rows
                for r in rows:
                    amt = float(r['Amount'] or 0)
                    hname = (r['HeadName'] or '').lower()
                    if 'hostel' in hname:
                        hostel_fee += amt
                    else:
                        sem_fee += amt
    except Exception:
        pass

    displayed_sem_fee = sem_fee + (hostel_fee if is_hosteller else 0.0)
    total_fees = exam_fee + displayed_sem_fee

    if request.method == 'POST':
        if total_fees <= 0:
            flash('No pending fees due for online payment in the current semester.', 'info')
        else:
            flash(f'Online payment request of Rs. {total_fees:,.0f} is ready. Please complete payment through the University Payment Gateway.', 'info')
        return redirect(url_for('student_portal.online_fee_payment', ishostel='1' if is_hosteller else '0'))

    return render_template(
        'student_portal/online_fee_payment.html',
        student=student,
        is_hosteller=is_hosteller,
        exam_fee=exam_fee,
        sem_fee=sem_fee,
        hostel_fee=hostel_fee,
        displayed_sem_fee=displayed_sem_fee,
        total_fees=total_fees,
        fee_heads=fee_heads,
    )
