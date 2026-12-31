from flask import render_template, request, redirect, url_for, flash, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.utils import get_pagination, get_pagination_range
from app.db import DB


def _get_dgexam_sessions():
    return DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)


def _get_dgexam_degrees(session_id=None):
    # Exact live mapped degrees ordered by pk_degreeid ASC (matching live D_ddlDegree)
    return DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid ASC
    """)


@examination_bp.route('/api/dgexam_degrees')
def api_dgexam_degrees():
    session_id = request.args.get('session_id', '').strip()
    if not session_id or session_id == '0':
        return jsonify({'degrees': []})
    return jsonify({'degrees': _get_dgexam_degrees(session_id)})


@examination_bp.route('/degree_exam_master', methods=['GET', 'POST'])
@permission_required('Degree Exam Master')
def degree_exam_master():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        redir_args = {
            'filter_session': request.form.get('filter_session') or '',
            'filter_degree': request.form.get('filter_degree') or '',
            'filter_exam': request.form.get('filter_exam') or '',
        }
        if action == 'DELETE':
            pk_id = request.form.get('id')
            try:
                if ExaminationModel.delete_degree_exam(pk_id):
                    flash('Degree Exam map deleted successfully!', 'success')
                else:
                    flash('Error deleting mapping.', 'danger')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to delete mapping because it is referenced by existing records.', 'danger')
        else:
            is_update = bool((request.form.get('pk_id') or '').strip())
            try:
                if ExaminationModel.save_degree_exam(request.form):
                    flash('Degree Exam map updated successfully!' if is_update else 'Degree Exam map saved successfully!', 'success')
                else:
                    flash('Error saving map.', 'danger')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to save degree exam mapping. Please check your inputs and try again.', 'danger')
        return redirect(url_for('examination.degree_exam_master', **{k: v for k, v in redir_args.items() if v}))

    filter_session = (request.args.get('filter_session') or '').strip()
    filter_degree = (request.args.get('filter_degree') or '').strip()
    filter_exam = (request.args.get('filter_exam') or '').strip()

    where_parts = []
    params = []
    if filter_session and filter_session != '0':
        where_parts.append("M.fk_acasessionid_from = ?")
        params.append(int(filter_session))
    if filter_degree and filter_degree != '0':
        where_parts.append("M.fk_degreeid = ?")
        params.append(int(filter_degree))
    if filter_exam and filter_exam != '0':
        where_parts.append("M.fk_examid = ?")
        params.append(int(filter_exam))
    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    base_query = """
        SMS_DgExam_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        INNER JOIN SMS_AcademicSession_Mst S1 ON M.fk_acasessionid_from = S1.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst S2 ON M.fk_acasessionid_to = S2.pk_sessionid
    """

    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination(
        base_query,
        page,
        per_page=15,
        where=where_clause,
        params=params,
        order_by="ORDER BY S1.sessionorder DESC, M.pk_dgexammapid ASC",
    )

    mappings = DB.fetch_all(f"""
        SELECT M.*,
               LTRIM(RTRIM(D.degreename)) AS degreename,
               LTRIM(RTRIM(E.exam)) AS exam,
               LTRIM(RTRIM(S1.sessionname)) AS session_from_name,
               LTRIM(RTRIM(S2.sessionname)) AS session_to_name
        FROM {base_query}
        {where_clause}
        {sql_limit}
    """, params)

    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])

    lookups = {
        'sessions': _get_dgexam_sessions(),
        'degrees': _get_dgexam_degrees(),
        'exams': ExaminationModel.get_exams(),
    }

    return render_template(
        'examination/degree_exam_master.html',
        mappings=mappings,
        lookups=lookups,
        filter_session=filter_session,
        filter_degree=filter_degree,
        filter_exam=filter_exam,
        search_open=bool(filter_session or filter_degree or filter_exam),
        pagination=pagination,
        page_range=page_range,
    )
