from flask import current_app, render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/certificate_request', methods=['GET', 'POST'])
@student_login_required
def certificate_request():
    student_id = session.get('student_id')
    student = DB.fetch_one(
        "SELECT fullname, enrollmentno, AdmissionNo, fk_collegeid, fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?",
        [student_id],
    )
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    cert_types_raw = DB.fetch_all("""
        SELECT MIN(pk_certificateid) AS id, LTRIM(RTRIM(certificatename)) AS name
        FROM SMS_Certificate_Mst
        WHERE ISNULL(LTRIM(RTRIM(certificatename)), '') <> ''
        GROUP BY LTRIM(RTRIM(certificatename))
        ORDER BY LTRIM(RTRIM(certificatename)) ASC
    """)
    cert_types = [{'id': c['id'], 'name': c['name'], 'fee': 0} for c in cert_types_raw]

    if request.method == 'POST':
        cert_id = request.form.get('certificate_id')
        note = (request.form.get('note') or '').strip()
        if cert_id and cert_id != '0':
            try:
                loc_id = DB.fetch_scalar(
                    "SELECT TOP 1 fk_locid FROM SMS_College_Mst WHERE pk_collegeid = ?",
                    [student['fk_collegeid']],
                )
                DB.execute("""
                    INSERT INTO SSSP_Certificates_Request
                        (Certificateid, Fk_Sid, ReceiptNo, Rnote, Status, SentDate, Fk_locid, Amount)
                    VALUES (?, ?, '0', ?, 0, GETDATE(), ?, 0)
                """, [int(cert_id), student_id, note, loc_id])
                flash('Document request submitted successfully!', 'success')
            except Exception:
                current_app.logger.exception('Student portal certificate request failed for sid=%s', student_id)
                flash('Unable to submit document request right now. Please try again later.', 'danger')
        else:
            flash('Please select a Document.', 'warning')
        return redirect(url_for('student_portal.certificate_request'))

    all_requests = DB.fetch_all("""
        SELECT R.Pk_Reqid, R.Certificateid, ISNULL(R.ReceiptNo, '') AS ReceiptNo,
               ISNULL(R.Rnote, '') AS Note,
               ISNULL(R.Replamsg, '') AS Replamsg,
               ISNULL(R.Amount, 0) AS Amount,
               ISNULL(CONVERT(VARCHAR(10), R.SentDate, 103), '') AS RequestDate,
               ISNULL(CONVERT(VARCHAR(10), R.replaydate, 103), '') AS ReplyDate,
               ISNULL(R.Status, 0) AS is_closed,
               ISNULL(C.certificatename, 'Document #' + CAST(R.Certificateid AS VARCHAR(20))) AS certificatename
        FROM SSSP_Certificates_Request R
        LEFT JOIN SMS_Certificate_Mst C ON R.Certificateid = C.pk_certificateid
        WHERE R.Fk_Sid = ?
        ORDER BY R.SentDate DESC, R.Pk_Reqid DESC
    """, [student_id])

    under_process = [r for r in all_requests if not r['is_closed']]
    closed_requests = [r for r in all_requests if r['is_closed']]

    return render_template(
        'student_portal/certificate_request.html',
        student=student,
        cert_types=cert_types,
        under_process=under_process,
        closed_requests=closed_requests,
    )
