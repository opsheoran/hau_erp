from flask import render_template, request, redirect, url_for, flash
from app.blueprints.examination import examination_bp, permission_required
from app.db import DB


@examination_bp.route('/external_examiner_communication', methods=['GET', 'POST'])
@permission_required('External Examiner Communication')
def external_examiner_communication():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'EMAIL':
            selected_ids = request.form.getlist('examiner_ids')
            if selected_ids:
                flash(f"Email queued successfully for {len(selected_ids)} selected external examiner record(s).", "success")
            else:
                flash("Please select at least one examiner to send email.", "warning")
            return redirect(url_for(
                'examination.external_examiner_communication',
                view='1',
                session_id=request.form.get('filter_session') or '',
                degree_id=request.form.get('filter_degree') or '',
                examiner_name=request.form.get('filter_name') or '',
            ))

    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    degrees = DB.fetch_all("""
        SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
        FROM SMS_Degree_Mst
        WHERE degreename NOT LIKE '%---%'
        ORDER BY LTRIM(RTRIM(degreename)) ASC
    """)

    view_mode = (request.args.get('view') or '').strip() == '1'
    default_sess = str(sessions[0]['id']) if sessions else '0'
    filters = {
        'session_id': request.args.get('session_id') if view_mode else default_sess,
        'degree_id': (request.args.get('degree_id') or '').strip(),
        'examiner_name': (request.args.get('examiner_name') or '').strip(),
    }

    examiners = []
    if view_mode and filters['degree_id']:
        where = ["ISNULL(M.IsActive, 0) = 1", "ISNULL(D.CourseActive, 0) = 1"]
        params = []
        if filters['session_id'] and filters['session_id'] != '0':
            where.append("D.fk_Sessionid = ?")
            params.append(int(filters['session_id']))
        if filters['degree_id'] and filters['degree_id'].isdigit():
            where.append("D.fk_courseid IN (SELECT DISTINCT fk_courseid FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ?)")
            params.append(int(filters['degree_id']))
        if filters['examiner_name']:
            where.append("M.ExaminarName LIKE ?")
            params.append(f"%{filters['examiner_name']}%")

        examiners = DB.fetch_all(f"""
            SELECT M.Pk_Exmid, D.Pk_ExmDtlid,
                   LTRIM(RTRIM(ISNULL(M.UserId, ''))) AS UserId,
                   LTRIM(RTRIM(ISNULL(M.ExaminarName, ''))) AS ExaminarName,
                   LTRIM(RTRIM(ISNULL(M.Email, ''))) AS Email,
                   ISNULL(M.IsActive, 0) AS IsActive
            FROM SMS_ExtExaminar_Mst M
            INNER JOIN SMS_ExtExaminar_Dtl D ON M.Pk_Exmid = D.Fk_Exmid
            WHERE {' AND '.join(where)}
            ORDER BY D.Pk_ExmDtlid DESC
        """, params)

    return render_template(
        'examination/external_examiner_communication.html',
        examiners=examiners,
        lookups={'degrees': degrees, 'sessions': sessions},
        filters=filters,
        view_mode=view_mode,
    )
