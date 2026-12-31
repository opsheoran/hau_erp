from flask import render_template, request, redirect, url_for, flash, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.utils import get_pagination, get_pagination_range
from app.db import DB


def _get_sessions():
    return DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)


def _get_degrees():
    return DB.fetch_all("""
        SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
        FROM SMS_Degree_Mst
        WHERE degreename NOT LIKE '%---%'
        ORDER BY LTRIM(RTRIM(degreename)) ASC
    """)


@examination_bp.route('/degree_exam_wise_weightage', methods=['GET', 'POST'])
@permission_required('Degree Exam Wise Weightage')
def degree_exam_wise_weightage():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            pk_id = request.form.get('id')
            try:
                if ExaminationModel.delete_weightage(pk_id):
                    flash('Weightage deleted successfully!', 'success')
                else:
                    flash('Error deleting weightage.', 'danger')
            except Exception:
                flash("Cannot delete this weightage because dependent records exist.", 'danger')
        else:
            is_update = bool((request.form.get('pk_id') or '').strip())
            try:
                if ExaminationModel.save_weightage(request.form):
                    flash('Weightage updated successfully!' if is_update else 'Weightage saved successfully!', 'success')
                else:
                    flash('Error saving weightage.', 'danger')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to save exam weightage. Please verify your inputs and try again.', 'danger')
        return redirect(url_for('examination.degree_exam_wise_weightage'))

    base_query = """
        SMS_DgExamWeightage W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        INNER JOIN SMS_AcademicSession_Mst S1 ON W.fk_sessionid_from = S1.pk_sessionid
    """
    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination(
        base_query,
        page,
        per_page=15,
        order_by="ORDER BY S1.sessionorder DESC, M.fk_degreeid ASC, W.pk_dgexamweid ASC",
    )

    weightages = DB.fetch_all(f"""
        SELECT W.pk_dgexamweid, W.fk_dgexammapid, W.fk_sessionid_from, W.iscoursebasedwei,
               W.cwp, W.cwop, W.cop,
               M.fk_degreeid, M.fk_examid,
               LTRIM(RTRIM(D.degreename)) AS degreename,
               LTRIM(RTRIM(E.exam)) AS exam,
               E.istheory, E.ispractical,
               LTRIM(RTRIM(S1.sessionname)) AS session_from_name
        FROM {base_query}
        {sql_limit}
    """)

    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])
    lookups = {
        'degrees': _get_degrees(),
        'sessions': _get_sessions(),
    }
    return render_template(
        'examination/degree_exam_wise_weightage.html',
        weightages=weightages,
        lookups=lookups,
        pagination=pagination,
        page_range=page_range,
    )


@examination_bp.route('/api/get_degree_exams_for_weightage')
def get_degree_exams_for_weightage():
    """Exact live D_ddlExam cascade: returns Degree Exams mapped in SMS_DgExam_Mst for Degree + Session."""
    degree_id = (request.args.get('degree_id') or '').strip()
    session_id = (request.args.get('session_id') or '').strip()
    if not degree_id or not session_id:
        return jsonify({'exams': []})
    rows = DB.fetch_all("""
        SELECT M.pk_dgexammapid AS id,
               M.fk_examid AS exam_id,
               LTRIM(RTRIM(E.exam)) AS name,
               ISNULL(E.istheory, 0) AS istheory,
               ISNULL(E.ispractical, 0) AS ispractical
        FROM SMS_DgExam_Mst M
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE M.fk_degreeid = ? AND M.fk_acasessionid_from = ?
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [int(degree_id), int(session_id)])
    return jsonify({'exams': rows})


@examination_bp.route('/api/get_courses_for_exam_weightage')
def get_courses_for_exam_weightage():
    """Exact live Get Course / Copy Previous Course / Edit loader."""
    degree_id = (request.args.get('degree_id') or '').strip()
    dgmap_id = (request.args.get('dgexammapid') or '').strip()
    session_id = (request.args.get('session_id') or '').strip()
    edit_id = (request.args.get('edit_id') or '').strip()
    copy_prev = (request.args.get('copy_prev') or '').strip() == '1'

    if not degree_id or not session_id or not dgmap_id:
        return jsonify({'error': 'Please select Degree, Academic Session, and Degree Exam.', 'courses': []})

    dgmap = DB.fetch_one("""
        SELECT M.pk_dgexammapid, M.fk_examid, LTRIM(RTRIM(E.exam)) AS exam_name,
               ISNULL(E.istheory, 0) AS istheory, ISNULL(E.ispractical, 0) AS ispractical
        FROM SMS_DgExam_Mst M
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE M.pk_dgexammapid = ?
    """, [int(dgmap_id)])
    if not dgmap:
        return jsonify({'error': 'Selected Degree Exam mapping not found.', 'courses': []})

    # Live duplicate check when not editing an existing weightage
    if not edit_id:
        existing = DB.fetch_one("""
            SELECT pk_dgexamweid FROM SMS_DgExamWeightage
            WHERE fk_dgexammapid = ? AND fk_sessionid_from = ?
        """, [int(dgmap_id), int(session_id)])
        if existing:
            return jsonify({
                'already_defined': True,
                'existing_id': existing['pk_dgexamweid'],
                'error': f"Weightage Is Already Defined For {dgmap['exam_name']} Of This Session..Please Edit From Below",
                'courses': [],
            })

    # Exact live session-filtered active courses from SMS_Course_Mst_Dtl
    courses = DB.fetch_all("""
        SELECT DISTINCT
               C.pk_courseid AS fk_courseid,
               LTRIM(RTRIM(C.coursecode)) AS coursecode,
               LTRIM(RTRIM(C.coursename)) AS coursename,
               M.fk_semesterid,
               S.semester_roman,
               S.semesterorder,
               Y.degreeyear_char AS year_name,
               ISNULL(C.crhr_theory, 0) AS crhr_theory,
               ISNULL(C.crhr_practical, 0) AS crhr_practical
        FROM SMS_Course_Mst_Dtl M
        INNER JOIN SMS_Course_Mst C ON M.fk_courseid = C.pk_courseid
        INNER JOIN SMS_Semester_Mst S ON M.fk_semesterid = S.pk_semesterid
        LEFT JOIN SMS_DegreeYear_Mst Y ON S.fk_degreeyearid = Y.pk_degreeyearid
        INNER JOIN SMS_AcademicSession_Mst SF ON M.fk_sessionid_from = SF.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst ST ON M.fk_sessionid_upto = ST.pk_sessionid
        INNER JOIN SMS_AcademicSession_Mst CUR ON CUR.pk_sessionid = ?
        WHERE M.fk_degreeid = ? AND ISNULL(M.isactive, 1) = 1
          AND SF.sessionorder <= CUR.sessionorder
          AND (ST.pk_sessionid IS NULL OR ST.sessionorder >= CUR.sessionorder)
        ORDER BY S.semesterorder, C.pk_courseid
    """, [int(session_id), int(degree_id)])

    # Pre-fill marks either from current edit_id or from most recent previous session (copy_prev=1)
    prefill_map = {}
    if edit_id:
        for r in DB.fetch_all("SELECT fk_courseid, maxmarks_th, maxmarks_pr, minmarks_th, minmarks_pr FROM SMS_DgExamWei_WithCourse WHERE fk_dgexamweid = ?", [int(edit_id)]):
            prefill_map[int(r['fk_courseid'])] = r
    elif copy_prev:
        prev_w = DB.fetch_one("""
            SELECT TOP 1 W.pk_dgexamweid
            FROM SMS_DgExamWeightage W
            INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_AcademicSession_Mst S ON W.fk_sessionid_from = S.pk_sessionid
            INNER JOIN SMS_AcademicSession_Mst CUR ON CUR.pk_sessionid = ?
            WHERE M.fk_degreeid = ? AND M.fk_examid = ? AND S.sessionorder < CUR.sessionorder
            ORDER BY S.sessionorder DESC, W.pk_dgexamweid DESC
        """, [int(session_id), int(degree_id), int(dgmap['fk_examid'])])
        if prev_w:
            for r in DB.fetch_all("SELECT fk_courseid, maxmarks_th, maxmarks_pr, minmarks_th, minmarks_pr FROM SMS_DgExamWei_WithCourse WHERE fk_dgexamweid = ?", [int(prev_w['pk_dgexamweid'])]):
                prefill_map[int(r['fk_courseid'])] = r

    for c in courses:
        pf = prefill_map.get(int(c['fk_courseid']))
        c['maxmarks_th'] = int(pf['maxmarks_th'] or 0) if pf else 0
        c['maxmarks_pr'] = int(pf['maxmarks_pr'] or 0) if pf else 0
        c['minmarks_th'] = int(pf['minmarks_th'] or 0) if pf else 0
        c['minmarks_pr'] = int(pf['minmarks_pr'] or 0) if pf else 0

    return jsonify({
        'dgmapid': dgmap['pk_dgexammapid'],
        'istheory': bool(dgmap['istheory']),
        'ispractical': bool(dgmap['ispractical']),
        'copied_count': len(prefill_map) if copy_prev else 0,
        'courses': courses,
    })
