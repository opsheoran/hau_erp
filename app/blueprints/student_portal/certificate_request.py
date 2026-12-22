from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/certificate_request', methods=['GET', 'POST'])
@student_login_required
def certificate_request():
    student_id = session.get('student_id')
    student = DB.fetch_one("SELECT fullname, enrollmentno, AdmissionNo, fk_collegeid, fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?", [student_id])
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    cert_types_raw = DB.fetch_all("SELECT pk_certificateid as id, certificatename as name FROM SMS_Certificate_Mst ORDER BY certificatename")
    # Deduplicate by certificate name (case-insensitive, strip whitespace)
    seen = set()
    cert_types = []
    for c in cert_types_raw:
        key = (c['name'] or '').strip().lower()
        if key and key not in seen:
            seen.add(key)
            cert_types.append(c)
    existing_requests = DB.fetch_all("""
        SELECT R.Pk_Reqid, R.Certificateid, R.ReceiptNo,
               ISNULL(R.Rnote, '') AS Note,
               ISNULL(R.Replamsg, '') AS Replamsg,
               CONVERT(VARCHAR(10), R.SentDate, 103) AS RequestDate,
               CASE WHEN R.Status = 1 THEN 'Approved' ELSE 'Pending' END AS Status,
               ISNULL(C.certificatename, 'Certificate #' + CAST(R.Certificateid AS VARCHAR(20))) AS certificatename
        FROM SSSP_Certificates_Request R
        LEFT JOIN SMS_Certificate_Mst C ON R.Certificateid = C.pk_certificateid
        WHERE R.Fk_Sid = ?
        ORDER BY R.SentDate DESC, R.Pk_Reqid DESC
    """, [student_id])
    if request.method == 'POST':
        cert_id = request.form.get('certificate_id')
        note = request.form.get('note', '')
        if cert_id:
            try:
                loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM SMS_College_Mst WHERE pk_collegeid = ?", [student['fk_collegeid']])
                DB.execute("""
                    INSERT INTO SSSP_Certificates_Request (Certificateid, Fk_Sid, ReceiptNo, Rnote, Status, SentDate, Fk_locid, Amount)
                    VALUES (?, ?, '0', ?, 0, GETDATE(), ?, 0)
                """, [int(cert_id), student_id, note, loc_id])
                flash('Certificate request submitted successfully!', 'success')
            except Exception as e:
                flash(f'Error submitting certificate request: {e}', 'danger')
        else:
            flash('Please select a certificate type.', 'warning')
        return redirect(url_for('student_portal.certificate_request'))
    return render_template('student_portal/certificate_request.html',
                           student=student, cert_types=cert_types, existing_requests=existing_requests)
