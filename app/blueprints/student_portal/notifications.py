from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/notifications')
@student_login_required
def notifications():
    student_id = session.get('student_id')
    student = DB.fetch_one("SELECT fullname, enrollmentno, fk_collegeid, fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?", [student_id])
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    notices = DB.fetch_all("""
        SELECT DISTINCT N.Pk_Noticid,
               ISNULL(N.NoticSubject, 'Notice') AS Title,
               ISNULL(N.Contant, '') AS Message,
               ISNULL(N.Attachment, '') AS Attachment,
               CONVERT(VARCHAR(10), N.sentdate, 103) AS CreatedDate,
               N.sentdate
        FROM SSSP_Notice_dtls N
        LEFT JOIN SSSP_Notice_DDO_Mapping M ON N.Pk_Noticid = M.fk_Noticid
        WHERE ISNULL(N.isDactive, 0) = 0
          AND (
              N.fk_collegeid = ?
              OR M.fk_collegeid = ?
              OR (N.fk_collegeid IS NULL AND ISNULL(N.Noticefor, 'S') IN ('S', 'A', 'B', ''))
          )
        ORDER BY N.sentdate DESC, N.Pk_Noticid DESC
    """, [student['fk_collegeid'], student['fk_collegeid']])
    return render_template('student_portal/notifications.html', student=student, notices=notices)
