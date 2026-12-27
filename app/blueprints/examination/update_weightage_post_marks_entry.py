from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.db import DB


@examination_bp.route('/update_weightage_post_marks_entry', methods=['GET', 'POST'])
@permission_required('Update Weightage Post Marks Entry')
def update_weightage_post_marks_entry():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'SAVE':
            dgexammapid = (request.form.get('dgexammapid') or '').strip()
            course_id = (request.form.get('course_id') or '').strip()
            new_max = (request.form.get('txtMaxMarks') or '').strip()
            user_id = session.get('user_id')
            try:
                if not dgexammapid or not course_id or not new_max:
                    flash('Please load student marks and enter valid Maximum Marks.', 'danger')
                elif ExaminationModel.update_weightage_post_marks(dgexammapid, course_id, new_max, user_id):
                    flash('Maximum marks and weightage updated successfully!', 'success')
            except Exception:
                flash("Unable to update maximum marks and weightage. Please verify inputs and try again.", 'danger')
        return redirect(url_for('examination.update_weightage_post_marks_entry'))

    degrees = DB.fetch_all("""
        SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
        FROM SMS_Degree_Mst
        WHERE degreename NOT LIKE '%---%'
        ORDER BY LTRIM(RTRIM(degreename)) ASC
    """)
    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    return render_template(
        'examination/update_weightage_post_marks_entry.html',
        lookups={'degrees': degrees, 'sessions': sessions},
    )


@examination_bp.route('/api/get_post_marks_lookups')
def get_post_marks_lookups():
    """Exact live cascade: Degree + Session -> Courses -> Exam Configs -> Degree Exams (pk_dgexammapid)."""
    degree_id = (request.args.get('degree_id') or '').strip()
    session_id = (request.args.get('session_id') or '').strip()
    if not degree_id or not session_id:
        return jsonify({'courses': [], 'configs': [], 'exams': []})

    courses = DB.fetch_all("""
        SELECT DISTINCT C.pk_courseid AS id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) AS name
        FROM SMS_Course_Mst C
        INNER JOIN SMS_Course_Mst_Dtl D ON C.pk_courseid = D.fk_courseid
        WHERE D.fk_degreeid = ?
        ORDER BY name
    """, [int(degree_id)])

    configs = ExaminationModel.get_formatted_exam_configs(int(degree_id), int(session_id))

    # Return pk_dgexammapid directly (matching live D_ddlExam values: 2857, 2860, 2856, 2853, 2858)
    exams = DB.fetch_all("""
        SELECT M.pk_dgexammapid AS id,
               LTRIM(RTRIM(E.exam)) AS name
        FROM SMS_DgExam_Mst M
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE M.fk_degreeid = ? AND M.fk_acasessionid_from = ?
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [int(degree_id), int(session_id)])

    return jsonify({'courses': courses, 'configs': configs, 'exams': exams})


@examination_bp.route('/api/get_students_for_weightage_update')
def get_students_for_weightage_update():
    dgmap_id = (request.args.get('dgexammapid') or '').strip()
    course_id = (request.args.get('course_id') or '').strip()
    config_id = (request.args.get('config_id') or '').strip()

    if not dgmap_id or not course_id:
        return jsonify({'error': 'Please select Degree, Academic Session, Course, Exam Config, and Degree Exam.'})

    where = ["D.fk_dgexammapid = ?", "A.fk_courseid = ?"]
    params = [int(dgmap_id), int(course_id)]
    if config_id and config_id.isdigit():
        where.append("A.fk_exconfigid = ?")
        params.append(int(config_id))

    # Scope by logged-in college location when mapped in SMS_College_Mst (matching live COA VC-49 behavior)
    sel_loc = (session.get('selected_loc') or '').strip()
    if sel_loc:
        col_row = DB.fetch_one("SELECT TOP 1 pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [sel_loc])
        if col_row:
            where.append("S.fk_collegeid = ?")
            params.append(int(col_row['pk_collegeid']))

    students = DB.fetch_all(f"""
        SELECT LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
               LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), ''))) AS adm_no,
               D.marks_obt,
               D.maxmarks
        FROM SMS_StuExamMarks_Dtl D
        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        WHERE {' AND '.join(where)}
        ORDER BY D.Pk_Stumarksdtlid ASC
    """, params)

    wei = DB.fetch_one("""
        SELECT W.maxmarks_th, W.maxmarks_pr, E.istheory, E.ispractical
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_dgexammapid = ? AND W.fk_courseid = ?
    """, [int(dgmap_id), int(course_id)])

    current_max = ''
    if wei:
        val = wei['maxmarks_pr'] if (wei['ispractical'] and not wei['istheory']) else wei['maxmarks_th']
        if val is not None:
            current_max = int(val) if float(val).is_integer() else float(val)
    if current_max == '' and students and students[0].get('maxmarks') is not None:
        v = students[0]['maxmarks']
        current_max = int(v) if float(v).is_integer() else float(v)

    return jsonify({
        'dgexammapid': int(dgmap_id),
        'current_max': current_max,
        'students': [
            {
                'student_display': f"{s['fullname']} || {s['adm_no']}",
                'marks_obt': f"{float(s['marks_obt']):.2f}" if s['marks_obt'] is not None else '',
                'maxmarks': str(int(s['maxmarks'])) if (s['maxmarks'] is not None and float(s['maxmarks']).is_integer()) else str(s['maxmarks'] or ''),
            }
            for s in students
        ],
    })
