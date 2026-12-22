from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/attendance')
@student_login_required
def attendance():
    student_id = session.get('student_id')

    attendance_data = []
    try:
        rows = DB.fetch_all("""
            SELECT
                C.coursename,
                C.coursecode,
                ISNULL(SESS.sessionname, '') AS sessionname,
                ISNULL(SEM.semester_roman, '') AS semester,
                MST.theorypractical,
                COUNT(CASE WHEN LTRIM(RTRIM(DTL.Attandance)) IN ('P', 'A', 'OD', 'B') THEN 1 END) AS total_classes,
                SUM(CASE WHEN LTRIM(RTRIM(DTL.Attandance)) IN ('P', 'OD', 'B') THEN 1 ELSE 0 END) AS attended,
                SUM(CASE WHEN LTRIM(RTRIM(DTL.Attandance)) = 'A' THEN 1 ELSE 0 END) AS absent
            FROM FMS_StudentAttendance_Dtls DTL
            INNER JOIN FMS_StudentAttendance_Mst MST ON DTL.Fk_Attid = MST.Pk_AttId
            INNER JOIN SMS_Course_Mst C ON MST.Fk_courseid = C.pk_courseid
            LEFT JOIN SMS_AcademicSession_Mst SESS ON MST.Fk_SessionId = SESS.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SEM ON MST.Fk_SemesterId = SEM.pk_semesterid
            WHERE DTL.Fk_Stuid = ?
            GROUP BY C.coursename, C.coursecode, SESS.sessionname, SESS.sessionorder,
                     SEM.semester_roman, SEM.semesterorder, MST.theorypractical
            ORDER BY SESS.sessionorder DESC, SEM.semesterorder, C.coursename, MST.theorypractical
        """, [student_id])

        for r in rows:
            total = r['total_classes'] or 0
            attended = r['attended'] or 0
            pct = round((attended / total * 100), 2) if total > 0 else 0.0
            attendance_data.append({
                'coursename': r['coursename'],
                'coursecode': r['coursecode'],
                'sessionname': r['sessionname'],
                'semester': (r['semester'] or '').strip(),
                'type': 'Theory' if (r['theorypractical'] or '').strip() == 'T' else 'Practical',
                'total': total,
                'attended': attended,
                'absent': r['absent'] or 0,
                'percentage': pct,
            })
    except Exception as e:
        flash(f'Could not load attendance data: {e}', 'danger')

    # Group by session for display
    sessions = []
    seen = {}
    for row in attendance_data:
        key = row['sessionname']
        if key not in seen:
            seen[key] = len(sessions)
            sessions.append({'sessionname': key, 'rows': []})
        sessions[seen[key]]['rows'].append(row)

    return render_template('student_portal/attendance.html',
                           sessions=sessions,
                           total_rows=len(attendance_data))
