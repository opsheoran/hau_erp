from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.utils import get_pagination, get_pagination_range
from app.db import DB


def _get_lookups():
    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    degrees = DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid ASC
    """)
    months = DB.fetch_all("""
        SELECT pk_MonthId AS id, UPPER(LTRIM(RTRIM(descriptiion))) AS name
        FROM Month_Mst
        ORDER BY pk_MonthId ASC
    """)
    years = DB.fetch_all("""
        SELECT pk_yearID AS id,
               COALESCE(NULLIF(LTRIM(RTRIM(description)), ''), CAST(pk_yearID AS varchar)) AS name
        FROM Year_Mst
        ORDER BY pk_yearID ASC
    """)
    semesters = DB.fetch_all("""
        SELECT pk_semesterid AS id, LTRIM(RTRIM(semester_roman)) AS name, semesterorder
        FROM SMS_Semester_Mst
        ORDER BY semesterorder ASC
    """)
    return {
        'sessions': sessions,
        'degrees': degrees,
        'months': months,
        'years': years,
        'semesters': semesters,
    }


@examination_bp.route('/exam_config_master', methods=['GET', 'POST'])
@permission_required('Exam Config Master')
def exam_config_master():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        redir_args = {
            'filter_session': request.form.get('filter_session') or '',
            'filter_degree': request.form.get('filter_degree') or '',
        }
        if action == 'DELETE':
            pk_id = request.form.get('id')
            try:
                if ExaminationModel.delete_exam_config(pk_id):
                    flash('Exam config deleted successfully!', 'success')
                else:
                    flash('Error deleting config.', 'danger')
            except Exception:
                flash('Unable to delete exam configuration because dependent records exist.', 'danger')
        else:
            is_update = bool((request.form.get('pk_id') or '').strip())
            try:
                user_id = session.get('user_id')
                if ExaminationModel.save_exam_config(request.form, user_id):
                    flash('Exam config updated successfully!' if is_update else 'Exam config saved successfully!', 'success')
                else:
                    flash('Error saving config.', 'danger')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to save exam configuration. Please verify your inputs and try again.', 'danger')
        return redirect(url_for('examination.exam_config_master', **{k: v for k, v in redir_args.items() if v}))

    filter_session = (request.args.get('filter_session') or '').strip()
    filter_degree = (request.args.get('filter_degree') or '').strip()

    # Exact live behavior: List of Exam Configuration displays active configs (isactive = 1), excluding placeholder degrees
    where_parts = ["ISNULL(C.isactive, 0) = 1", "D.degreename NOT LIKE '%---%'"]
    params = []
    if filter_session and filter_session != '0':
        where_parts.append("C.fk_sessionid = ?")
        params.append(int(filter_session))
    if filter_degree and filter_degree != '0':
        where_parts.append("C.fk_degreeid = ?")
        params.append(int(filter_degree))
    where_clause = "WHERE " + " AND ".join(where_parts)

    base_query = """
        SMS_ExamConfig_Mst C
        INNER JOIN SMS_AcademicSession_Mst S ON C.fk_sessionid = S.pk_sessionid
        INNER JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
        LEFT JOIN Month_Mst M1 ON C.fk_monthid_from = M1.pk_MonthId
        LEFT JOIN Month_Mst M2 ON C.fk_monthid_to = M2.pk_MonthId
        LEFT JOIN Year_Mst Y1 ON C.fk_yearid_From = Y1.pk_yearID
        LEFT JOIN Year_Mst Y2 ON C.fk_yearid_To = Y2.pk_yearID
    """

    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination(
        base_query,
        page,
        per_page=10,
        where=where_clause,
        params=params,
        order_by="ORDER BY S.sessionorder DESC, C.pk_exconfigid DESC",
    )

    configs = DB.fetch_all(f"""
        SELECT C.*,
               LTRIM(RTRIM(S.sessionname)) AS sessionname,
               LTRIM(RTRIM(D.degreename)) AS degreename,
               UPPER(LTRIM(RTRIM(ISNULL(M1.descriptiion, '')))) AS month_from_name,
               UPPER(LTRIM(RTRIM(ISNULL(M2.descriptiion, '')))) AS month_to_name,
               COALESCE(NULLIF(LTRIM(RTRIM(Y1.description)), ''), CAST(C.fk_yearid_From AS varchar)) AS year_from_name,
               COALESCE(NULLIF(LTRIM(RTRIM(Y2.description)), ''), CAST(C.fk_yearid_To AS varchar)) AS year_to_name
        FROM {base_query}
        {where_clause}
        {sql_limit}
    """, params)

    for c in configs:
        c['details'] = ExaminationModel.get_exam_config_dtl(c['pk_exconfigid'])

    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])
    lookups = _get_lookups()

    return render_template(
        'examination/exam_config_master.html',
        configs=configs,
        lookups=lookups,
        filter_session=filter_session,
        filter_degree=filter_degree,
        search_open=bool(filter_session or filter_degree),
        pagination=pagination,
        page_range=page_range,
    )


@examination_bp.route('/api/get_semesters_for_degree/<int:degree_id>')
def get_semesters_for_degree(degree_id):
    deg = DB.fetch_one("SELECT maxsem FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
    if not deg or not deg['maxsem']:
        sems = DB.fetch_all("SELECT pk_semesterid AS id, LTRIM(RTRIM(semester_roman)) AS name, semesterorder FROM SMS_Semester_Mst ORDER BY semesterorder")
        return jsonify(sems)
    sem_count = int(deg['maxsem'])
    sems = DB.fetch_all(
        "SELECT pk_semesterid AS id, LTRIM(RTRIM(semester_roman)) AS name, semesterorder FROM SMS_Semester_Mst WHERE semesterorder <= ? ORDER BY semesterorder",
        [sem_count],
    )
    return jsonify(sems)
