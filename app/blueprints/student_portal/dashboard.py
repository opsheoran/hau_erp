from flask import render_template, session
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/dashboard')
@student_login_required
def dashboard():
    sid = session.get('student_id')
    last_login = session.get('last_login', '')
    stu = DB.fetch_one("SELECT fk_collegeid FROM SMS_Student_Mst WHERE pk_sid = ?", [sid]) or {}
    col_id = stu.get('fk_collegeid') or 0

    notices = DB.fetch_all("""
        SELECT TOP 15 N.Pk_Noticid,
               ISNULL(N.NoticSubject, 'Notice') AS Title,
               ISNULL(CAST(N.Contant AS NVARCHAR(MAX)), '') AS Message,
               ISNULL(CONVERT(VARCHAR(10), N.sentdate, 103), '') AS CreatedDate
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
    """, [col_id, col_id, sid])

    polls = DB.fetch_all("""
        SELECT TOP 3 pk_pollid, pollname, question
        FROM poll_master
        WHERE ISNULL(active, 0) = 1 AND ISNULL(Currentpoll, 0) = 1
          AND UPPER(LTRIM(RTRIM(ISNULL(pollfor, 'S')))) IN ('S', 'A', 'B', '')
        ORDER BY pollcreationdate DESC
    """)

    return render_template(
        'student_portal/dashboard.html',
        last_login=last_login,
        notices=notices,
        polls=polls,
    )
