from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/notifications')
@student_login_required
def notifications():
    student_id = session.get('student_id')
    student = DB.fetch_one(
        "SELECT fullname, enrollmentno, fk_collegeid, fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?",
        [student_id],
    )
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    col_id = student.get('fk_collegeid') or 0
    notices = DB.fetch_all("""
        SELECT N.Pk_Noticid,
               ISNULL(N.NoticSubject, 'Notice') AS Title,
               ISNULL(CAST(N.Contant AS NVARCHAR(MAX)), '') AS Message,
               ISNULL(CAST(N.Attachment AS NVARCHAR(MAX)), '') AS Attachment,
               ISNULL(CONVERT(VARCHAR(10), N.sentdate, 103), '') AS CreatedDate,
               N.sentdate
        FROM SSSP_Notice_dtls N
        WHERE ISNULL(N.isDactive, 0) = 0
          AND UPPER(LTRIM(RTRIM(ISNULL(N.Noticefor, 'S')))) IN ('S', 'A', 'B', '')
          AND (
              N.fk_collegeid = ?
              OR EXISTS (SELECT 1 FROM SSSP_Notice_DDO_Mapping M WHERE M.fk_Noticid = N.Pk_Noticid AND M.fk_collegeid = ?)
              OR EXISTS (SELECT 1 FROM SSSP_Notice_Student_Mapping SM WHERE SM.fk_Noticid = N.Pk_Noticid AND SM.fk_stuid = ?)
              OR (N.fk_collegeid IS NULL AND ISNULL(N.IsSpecific, 0) = 0)
          )
        ORDER BY N.sentdate DESC, N.Pk_Noticid DESC
    """, [col_id, col_id, student_id])
    return render_template('student_portal/notifications.html', student=student, notices=notices)
