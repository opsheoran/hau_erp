from flask import render_template, session, redirect, url_for, flash, send_file
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_filename


def _get_attendance_summary(student_id):
    student = DB.fetch_one("""
        SELECT S.pk_sid, S.fullname, S.enrollmentno, S.fk_curr_session, S.fk_degreecycleidcurrent,
               D.degreename, SM.semester_roman, DC.fk_semesterid, SESS.sessionname
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_AcademicSession_Mst SESS ON S.fk_curr_session = SESS.pk_sessionid
        WHERE S.pk_sid = ?
    """, [student_id])
    if not student:
        return None, [], {}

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

    att_rows = DB.fetch_all("""
        SELECT MST.Fk_courseid AS course_id,
               UPPER(LTRIM(RTRIM(ISNULL(MST.theorypractical, 'T')))) AS tp,
               COUNT(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(DTL.Attandance, '')))) IN ('P', 'A', 'OD', 'B') THEN 1 END) AS total_cls,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(DTL.Attandance, '')))) = 'P' THEN 1 ELSE 0 END) AS attended,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(DTL.Attandance, '')))) = 'A' THEN 1 ELSE 0 END) AS absent,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(DTL.Attandance, '')))) IN ('OD', 'B') THEN 1 ELSE 0 END) AS benefits
        FROM FMS_StudentAttendance_Dtls DTL
        INNER JOIN FMS_StudentAttendance_Mst MST ON DTL.Fk_Attid = MST.Pk_AttId
        WHERE DTL.Fk_Stuid = ?
          AND (? IS NULL OR MST.Fk_SessionId = ?)
          AND (? IS NULL OR MST.Fk_SemesterId = ?)
        GROUP BY MST.Fk_courseid, UPPER(LTRIM(RTRIM(ISNULL(MST.theorypractical, 'T'))))
    """, [student_id, student['fk_curr_session'], student['fk_curr_session'], student['fk_semesterid'], student['fk_semesterid']])

    att_map = {}
    for r in att_rows:
        tp_key = 'P' if r['tp'].startswith('P') else 'T'
        att_map[(r['course_id'], tp_key)] = {
            'total': int(r['total_cls'] or 0),
            'att': int(r['attended'] or 0),
            'abs': int(r['absent'] or 0),
            'ben': int(r['benefits'] or 0),
        }

    rows = []
    tot = {'th_tot': 0, 'th_att': 0, 'th_abs': 0, 'th_ben': 0, 'pr_tot': 0, 'pr_att': 0, 'pr_abs': 0, 'pr_ben': 0}
    for c in courses:
        th = att_map.get((c['pk_courseid'], 'T'), {'total': 0, 'att': 0, 'abs': 0, 'ben': 0})
        pr = att_map.get((c['pk_courseid'], 'P'), {'total': 0, 'att': 0, 'abs': 0, 'ben': 0})
        th_pct = ((th['att'] + th['ben']) / th['total'] * 100.0) if th['total'] > 0 else 0.0
        pr_pct = ((pr['att'] + pr['ben']) / pr['total'] * 100.0) if pr['total'] > 0 else 0.0
        tot['th_tot'] += th['total']; tot['th_att'] += th['att']; tot['th_abs'] += th['abs']; tot['th_ben'] += th['ben']
        tot['pr_tot'] += pr['total']; tot['pr_att'] += pr['att']; tot['pr_abs'] += pr['abs']; tot['pr_ben'] += pr['ben']
        rows.append({
            'course_id': c['pk_courseid'],
            'course_label': f"{c['coursename']} [{c['coursecode']}]",
            'th_tot': th['total'], 'th_att': th['att'], 'th_abs': th['abs'], 'th_ben': th['ben'], 'th_pct': th_pct,
            'pr_tot': pr['total'], 'pr_att': pr['att'], 'pr_abs': pr['abs'], 'pr_ben': pr['ben'], 'pr_pct': pr_pct,
        })

    tot['th_pct'] = ((tot['th_att'] + tot['th_ben']) / tot['th_tot'] * 100.0) if tot['th_tot'] > 0 else 0.0
    tot['pr_pct'] = ((tot['pr_att'] + tot['pr_ben']) / tot['pr_tot'] * 100.0) if tot['pr_tot'] > 0 else 0.0
    return student, rows, tot


@student_portal_bp.route('/attendance')
@student_login_required
def attendance():
    student_id = session.get('student_id')
    student, rows, totals = _get_attendance_summary(student_id)
    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    return render_template('student_portal/attendance.html', student=student, rows=rows, totals=totals)


@student_portal_bp.route('/attendance/pdf')
@student_login_required
def attendance_pdf():
    student_id = session.get('student_id')
    student, rows, totals = _get_attendance_summary(student_id)
    if not student:
        return redirect(url_for('student_portal.attendance'))
    pdf_rows = [
        [str(i), r['course_label'],
         str(r['th_tot']), str(r['th_att']), str(r['th_abs']), str(r['th_ben']), f"{r['th_pct']:.2f}",
         str(r['pr_tot']), str(r['pr_att']), str(r['pr_abs']), str(r['pr_ben']), f"{r['pr_pct']:.2f}"]
        for i, r in enumerate(rows, 1)
    ]
    pdf_rows.append([
        '', 'Total',
        str(totals['th_tot']), str(totals['th_att']), str(totals['th_abs']), str(totals['th_ben']), f"{totals['th_pct']:.2f}",
        str(totals['pr_tot']), str(totals['pr_att']), str(totals['pr_abs']), str(totals['pr_ben']), f"{totals['pr_pct']:.2f}",
    ])
    buf = generate_crystal_pdf(
        title="CONSOLIDATED ATTENDANCE REPORT",
        subtitle=f"{student.get('enrollmentno', '')} — {student.get('fullname', '')} | {student.get('degreename', '')} | Session: {student.get('sessionname', '')}",
        headers=["S.No.", "Course Name", "Tot Th", "Att Th", "Abs Th", "Ben Th", "% Th", "Tot Pr", "Att Pr", "Abs Pr", "Ben Pr", "% Pr"],
        rows=pdf_rows,
        landscape_mode=True,
        show_logo=True,
    )
    fname = safe_filename(f"Attendance_{student.get('enrollmentno', student_id)}", ext='.pdf')
    return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name=fname)
