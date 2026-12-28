from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_degrees


def _build_coe_category_sql(exam_category):
    cat = str(exam_category or '1')
    if cat == '2':
        return " AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"
    if cat == '3':
        return " AND ISNULL(A.IsRevised, 0) = 1"
    return " AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0"


@examination_bp.route('/coe_marks_approval', methods=['GET', 'POST'])
@permission_required('COE Marks Approval')
def coe_marks_approval():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        post_college = request.form.get('college_id', '').strip()
        post_session = request.form.get('session_id', '').strip()
        post_degree = request.form.get('degree_id', '').strip()
        post_sem = request.form.get('semester_type', request.form.get('class_id', '')).strip()
        post_etype = request.form.get('exam_type', '1').strip()
        post_cat = request.form.get('exam_category', '1').strip()

        if action == 'APPROVE':
            course_data = request.form.getlist('chkselectCourse')
            if not course_data:
                flash('Please select at least one course to approve.', 'warning')
            elif not (post_college and post_session and post_degree):
                flash('Please select College, Academic Session, and Degree before approving.', 'warning')
            else:
                approved_cnt, already_cnt = 0, 0
                is_internal = 1 if str(post_etype) == '1' else 0
                cat_sql = _build_coe_category_sql(post_cat)
                hod_req_sql = " AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)" if is_internal == 1 else ""

                for item in course_data:
                    parts = item.split('|')
                    if len(parts) < 3:
                        continue
                    cid, sem_id, year_id = parts[0], parts[1], parts[2]
                    excfg_id = parts[3] if len(parts) >= 4 and parts[3] else ''
                    cfg_sql = " AND A.fk_exconfigid = ?" if excfg_id else ""

                    u_params = [post_session, post_degree, sem_id, year_id, cid, is_internal, post_college]
                    if excfg_id:
                        u_params.append(excfg_id)

                    chk = DB.fetch_one(f"""
                        SELECT SUM(CASE WHEN ISNULL(D.IsApprovedByCOE, 0) = 1 THEN 1 ELSE 0 END) AS already_rows,
                               SUM(CASE WHEN ISNULL(D.IsApprovedByCOE, 0) = 0 AND ISNULL(D.islocked, 0) = 1 {hod_req_sql} THEN 1 ELSE 0 END) AS pend_rows
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND ISNULL(E.isinternal, 0) = ?
                          AND S.fk_collegeid = ? AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(C.isNC, 0) = 0
                          AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                          {cat_sql} {cfg_sql}
                    """, u_params) or {}

                    if (chk.get('pend_rows') or 0) > 0:
                        DB.execute(f"""
                            UPDATE D
                            SET D.IsApprovedByCOE = 1, D.islockedbyCOE = 1
                            FROM SMS_StuExamMarks_Dtl D
                            INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                              AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND ISNULL(E.isinternal, 0) = ?
                              AND S.fk_collegeid = ? AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(C.isNC, 0) = 0
                              AND ISNULL(D.islocked, 0) = 1
                              AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                              {hod_req_sql} {cat_sql} {cfg_sql}
                        """, u_params)
                        approved_cnt += 1
                    elif (chk.get('already_rows') or 0) > 0:
                        already_cnt += 1

                if approved_cnt > 0:
                    extra = f' ({already_cnt} already approved.)' if already_cnt else ''
                    flash(f'Successfully approved marks by COE for {approved_cnt} course(s).{extra}', 'success')
                elif already_cnt > 0:
                    flash(f'Selected {already_cnt} course(s) are already approved by COE.', 'warning')
                else:
                    flash('No eligible pending marks records found for the selected course(s).', 'warning')

        redir = {
            'college_id': post_college,
            'session_id': post_session,
            'degree_id': post_degree,
            'semester_type': post_sem,
            'exam_type': post_etype,
            'exam_category': post_cat,
            'auto_view': '1'
        }
        return redirect(url_for('examination.coe_marks_approval', **{k: v for k, v in redir.items() if v}))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'semester_type': request.args.get('semester_type', request.args.get('class_id', '')),
        'exam_type': request.args.get('exam_type', '1'),
        'exam_category': request.args.get('exam_category', '1'),
        'auto_view': request.args.get('auto_view', '')
    }

    degrees = _get_coe_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc'), filters['college_id']),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': [
            {'id': '1', 'name': 'Odd Semester'},
            {'id': '2', 'name': 'Even Semester'}
        ]
    }

    return render_template('examination/coe_marks_approval.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_coe_approval_courses')
def get_coe_approval_courses():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    semester_type = request.args.get('semester_type', request.args.get('class_id', '')).strip().lower()
    exam_type = request.args.get('exam_type', '1').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, semester_type]):
        return jsonify({'error': 'Please select College, Academic Session, Degree, and Semester.'})

    if semester_type in ('1', 'odd'):
        sem_sql = " AND SM.semesterorder % 2 = 1"
    elif semester_type in ('2', 'even'):
        sem_sql = " AND SM.semesterorder % 2 = 0"
    else:
        return jsonify({'error': 'Invalid semester selection.'})

    is_internal = 1 if str(exam_type) == '1' else 0
    cat_sql = _build_coe_category_sql(exam_category)
    hod_sql = " AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)" if is_internal == 1 else ""

    rows = DB.fetch_all(f"""
        SELECT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename))
                 + '(' + CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) + ')' as name,
               ISNULL(C.crhr_theory, 0) as crhr_theory,
               ISNULL(C.crhr_practical, 0) as crhr_practical,
               SM.pk_semesterid as semester_id,
               LTRIM(RTRIM(SM.semester_roman)) as semester_name,
               SM.semesterorder,
               Y.pk_degreeyearid as degreeyear_id,
               LTRIM(RTRIM(Y.degreeyear_char)) as year_name,
               A.fk_exconfigid as exam_config_id,
               ISNULL(ECD.ExamType, CASE WHEN ISNULL(A.isbacklog, 0) = 1 THEN 'C' ELSE 'R' END) as reg_back,
               COUNT(DISTINCT A.fk_sturegid) as student_count,
               MIN(CAST(ISNULL(D.IsApprovedByCOE, 0) AS INT)) as is_approved
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeYear_Mst Y ON DC.fk_degreeyearid = Y.pk_degreeyearid
        INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        LEFT JOIN SMS_ExamConfig_Dtl ECD ON ECD.fk_exconfigid = A.fk_exconfigid AND ECD.fk_semesterid = DC.fk_semesterid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(C.isNC, 0) = 0
          AND ISNULL(D.islocked, 0) = 1
          AND ISNULL(E.isinternal, 0) = ?
          {hod_sql}
          {sem_sql}
          {cat_sql}
        GROUP BY C.pk_courseid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical,
                 SM.pk_semesterid, SM.semester_roman, SM.semesterorder,
                 Y.pk_degreeyearid, Y.degreeyear_char, A.fk_exconfigid,
                 ISNULL(ECD.ExamType, CASE WHEN ISNULL(A.isbacklog, 0) = 1 THEN 'C' ELSE 'R' END)
        HAVING MAX(CAST(ISNULL(D.IsApprovedByRegistrar, 0) AS INT)) = 0
        ORDER BY SM.semesterorder, C.coursecode, reg_back DESC
    """, [session_id, degree_id, college_id, is_internal])

    sess_row = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) as sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'] if sess_row else ''

    pending = []
    approved = []
    for c in rows:
        c['session_name'] = sess_name
        if c['is_approved'] == 1:
            approved.append(c)
        else:
            pending.append(c)

    return jsonify({'pending': pending, 'approved': approved})


@examination_bp.route('/api/get_coe_course_marks_sheet')
def get_coe_course_marks_sheet():
    """Return read-only course marks sheet for the COE View popup (matching SMS_COE_ApprovalForm.aspx)."""
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    semester_id = request.args.get('semester_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, semester_id, year_id, course_id]):
        return jsonify({'error': 'Missing parameters'})

    is_internal = 1 if str(exam_type) == '1' else 0
    cat_sql = _build_coe_category_sql(exam_category)
    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""

    meta = DB.fetch_one("""
        SELECT
            (SELECT TOP 1 LTRIM(RTRIM(collegename)) + CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(collegecode,''))),'') IS NOT NULL THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END FROM SMS_College_Mst WHERE pk_collegeid = ?) as college_name,
            (SELECT TOP 1 LTRIM(RTRIM(sessionname)) FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?) as session_name,
            (SELECT TOP 1 LTRIM(RTRIM(degreename)) FROM SMS_Degree_Mst WHERE pk_degreeid = ?) as degree_name,
            (SELECT TOP 1 LTRIM(RTRIM(semester_roman)) FROM SMS_Semester_Mst WHERE pk_semesterid = ?) as semester_name,
            (SELECT TOP 1 LTRIM(RTRIM(degreeyear_char)) FROM SMS_DegreeYear_Mst WHERE pk_degreeyearid = ?) as year_name,
            LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as course_name,
            ISNULL(C.crhr_theory, 0) as crhr_theory,
            ISNULL(C.crhr_practical, 0) as crhr_practical,
            ISNULL(C.isNC, 0) as is_nc
        FROM SMS_Course_Mst C
        WHERE C.pk_courseid = ?
    """, [college_id, session_id, degree_id, semester_id, year_id, course_id])

    params = [session_id, degree_id, college_id, semester_id, year_id, course_id, is_internal]
    if exam_config_id:
        params.append(exam_config_id)

    order_sql = "ORDER BY CASE WHEN encryptuniv = '' THEN 1 ELSE 0 END, encryptuniv, ISNULL(RollNumber, 999999), enrollmentno" if is_internal == 0 else "ORDER BY ISNULL(RollNumber, 999999), fullname, enrollmentno"

    alloc_rows = DB.fetch_all(f"""
        WITH AllocList AS (
            SELECT DISTINCT A.Pk_stucourseallocid, S.pk_sid,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) as enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) as AdmissionNo,
                   UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) as fullname,
                   RND.RollNumber,
                   LTRIM(RTRIM(ISNULL(RND.originalRollNo, ''))) as originalRollNo,
                   LTRIM(RTRIM(ISNULL(RND.encryptuniv, ''))) as encryptuniv
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            OUTER APPLY (
                SELECT TOP 1 RD.RollNumber, RD.originalRollNo, RD.encryptuniv
                FROM SMS_RollNumber_Dtl RD
                INNER JOIN SMS_RollNumber_Mst RM ON RD.fk_RollNoid = RM.Pk_rollnoid
                WHERE RD.fk_sturegid = S.pk_sid AND RM.fk_collegeid = S.fk_collegeid
                ORDER BY CASE WHEN RM.fk_exconfigid = A.fk_exconfigid AND RM.pk_semesterid = DC.fk_semesterid THEN 0
                              WHEN RM.fk_exconfigid = A.fk_exconfigid THEN 1
                              WHEN RM.fk_sessionid = A.fk_dgacasessionid THEN 2 ELSE 3 END,
                         RD.pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
              AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ? AND A.fk_courseid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND ISNULL(D.islocked, 0) = 1 AND ISNULL(E.isinternal, 0) = ?
              {cat_sql} {cfg_sql}
        )
        SELECT * FROM AllocList
        {order_sql}
    """, params)

    alloc_ids = [r['Pk_stucourseallocid'] for r in alloc_rows]
    columns = []
    marks_by_alloc = {}

    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        raw_marks = DB.fetch_all(f"""
            SELECT D.fk_stucourseallocid, D.fk_dgexammapid,
                   LTRIM(RTRIM(E.exam)) as exam_name, E.examorder,
                   D.marks_obt, D.maxmarks, D.isabsentt,
                   LTRIM(RTRIM(ISNULL(D.absentt, ''))) as absentt
            FROM SMS_StuExamMarks_Dtl D
            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            WHERE D.fk_stucourseallocid IN ({ph}) AND ISNULL(E.isinternal, 0) = ?
            ORDER BY E.examorder, D.fk_dgexammapid
        """, alloc_ids + [is_internal])

        col_seen = {}
        for m in raw_marks:
            cid_key = m['fk_dgexammapid']
            if cid_key not in col_seen:
                col_seen[cid_key] = {
                    'id': cid_key,
                    'name': m['exam_name'],
                    'max_val': int(m['maxmarks']) if m['maxmarks'] is not None else 0
                }
                columns.append(col_seen[cid_key])
            elif (m['maxmarks'] or 0) > (col_seen[cid_key]['max_val'] or 0):
                col_seen[cid_key]['max_val'] = int(m['maxmarks'])

            is_abs = bool(m['isabsentt'])
            ab_str = (m['absentt'] or '').upper()
            status = ab_str if (is_abs and ab_str in ('A', 'N')) else ('A' if is_abs else 'P')

            val_str = ''
            if m['marks_obt'] is not None:
                f = float(m['marks_obt'])
                val_str = str(int(f)) if f.is_integer() else f"{f:g}"

            marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(cid_key)] = {
                'val': val_str,
                'max_val': int(m['maxmarks']) if m['maxmarks'] is not None else 0,
                'status': status
            }

    students = []
    for a in alloc_rows:
        students.append({
            'fullname': a['fullname'],
            'enrollmentno': a['enrollmentno'] or a['AdmissionNo'] or '',
            'roll_no': a['originalRollNo'] or '',
            'encrypt_code': a['encryptuniv'] or '',
            'marks': marks_by_alloc.get(a['Pk_stucourseallocid'], {})
        })

    return jsonify({
        'meta': meta or {},
        'exam_type_label': 'Internal' if is_internal == 1 else 'External',
        'columns': columns,
        'students': students
    })


@examination_bp.route('/coe_approval_form', methods=['GET', 'POST'])
@permission_required('COE Approval')
def coe_approval_form():
    if request.method == 'POST':
        action = request.form.get('btnAction', '').strip().upper()
        if action == 'APPROVE & SUBMIT':
            try:
                user_id = session.get('user_id')
                alloc_ids_str = request.form.get('alloc_ids')
                if not alloc_ids_str:
                    flash('No student marks records found to approve.', 'warning')
                else:
                    alloc_ids = json.loads(alloc_ids_str)
                    exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                    if not alloc_ids:
                        flash('No student marks records found to approve.', 'warning')
                    else:
                        for alloc_id in alloc_ids:
                            for emap_id in exam_map_ids:
                                mark_val = request.form.get(f"marks_{alloc_id}_{emap_id}")
                                is_absent = request.form.get(f"absent_{alloc_id}_{emap_id}") == '1'
                                max_val = request.form.get(f"max_{alloc_id}_{emap_id}")
                                if is_absent:
                                    mark_val = '0'
                                if mark_val is not None and mark_val != '':
                                    DB.execute("""
                                        UPDATE SMS_StuExamMarks_Dtl
                                        SET marks_obt = ?, maxmarks = ?, isabsentt = ?,
                                            IsApprovedByCOE = 1, islockedbyCOE = 1, fk_userid = ?, feeddate = GETDATE()
                                        WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                    """, [mark_val, max_val, 1 if is_absent else 0, user_id, alloc_id, emap_id])
                        flash('Marks approved successfully by COE.', 'success')
            except Exception:
                flash("Unable to approve marks. Please verify and try again.", 'danger')
        elif action == 'UNLOCK':
            try:
                alloc_ids_str = request.form.get('alloc_ids')
                if alloc_ids_str:
                    alloc_ids = json.loads(alloc_ids_str)
                    exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                    for alloc_id in alloc_ids:
                        for emap_id in exam_map_ids:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Dtl
                                SET IsApprovedByCOE = NULL, islockedbyCOE = NULL,
                                    IsApprovedByHOD = NULL, islockedbyHOD = NULL, islocked = NULL
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                    flash('Marks unlocked successfully.', 'success')
            except Exception:
                flash("Unable to unlock marks. Please try again.", 'danger')

        return redirect(url_for(
            'examination.coe_approval_form',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            class_id=request.form.get('class_id', ''),
            year_id=request.form.get('year_id', ''),
            exam_config_id=request.form.get('exam_config_id', ''),
            course_id=request.form.get('course_id', '')
        ))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'class_id': request.args.get('class_id', ''),
        'year_id': request.args.get('year_id', ''),
        'exam_config_id': request.args.get('exam_config_id', ''),
        'course_id': request.args.get('course_id', '')
    }
    course_name = ''
    if filters['course_id']:
        c_row = DB.fetch_one("SELECT LTRIM(RTRIM(coursecode)) + ' || ' + LTRIM(RTRIM(coursename)) as name FROM SMS_Course_Mst WHERE pk_courseid = ?", [filters['course_id']])
        if c_row:
            course_name = c_row['name']
    filters['course_name'] = course_name
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc'), filters['college_id']),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': _get_coe_degrees(filters['college_id']) if filters['college_id'] else [],
        'classes': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semesterorder as [order] FROM SMS_Semester_Mst ORDER BY semesterorder"),
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }
    return render_template('examination/coe_approval_form.html', lookups=lookups, filters=filters, course_name=course_name)


@examination_bp.route('/api/get_students_for_coe_approval')
def get_students_for_coe_approval():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    exams = DB.fetch_all("""
        SELECT DISTINCT M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam, W.maxmarks_th, W.maxmarks_pr, E.istheory, E.ispractical, E.examorder
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ? AND ISNULL(E.isinternal, 0) = 1
        ORDER BY E.examorder
    """, [course_id, session_id, degree_id])

    students = DB.fetch_all("""
        SELECT A.Pk_stucourseallocid, S.enrollmentno, S.AdmissionNo, S.fullname, RND.originalRollNo, RND.encryptuniv
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        OUTER APPLY (SELECT TOP 1 originalRollNo, encryptuniv FROM SMS_RollNumber_Dtl WHERE fk_sturegid = S.pk_sid ORDER BY pk_rollnodtlid DESC) RND
        WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
        ORDER BY RND.encryptuniv, S.enrollmentno
    """, [course_id, session_id, degree_id, college_id, class_id, year_id])

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    marks = []
    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        marks = DB.fetch_all(f"""
            SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, isabsentt, IsApprovedByCOE, islockedbyCOE
            FROM SMS_StuExamMarks_Dtl
            WHERE fk_stucourseallocid IN ({ph}) AND ISNULL(islockedbyHOD, 0) = 1
        """, alloc_ids)

    exam_columns, exam_map_ids = [], []
    for ex in exams:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        if float(max_val or 0) > 0:
            exam_columns.append({'id': ex['pk_dgexammapid'], 'name': ex['exam'], 'max_val': max_val})
            exam_map_ids.append(ex['pk_dgexammapid'])

    formatted_students = []
    for s in students:
        s_data = {
            'alloc_id': s['Pk_stucourseallocid'],
            'enrollmentno': s['enrollmentno'] or '',
            'fullname': s['fullname'] or '',
            'roll_no': s.get('originalRollNo') or s.get('AdmissionNo') or '',
            'encryptuniv': s.get('encryptuniv') or '',
            'marks': {},
            'is_approved_by_coe': False
        }
        has_locked = False
        for m in marks:
            if m['fk_stucourseallocid'] == s['Pk_stucourseallocid']:
                has_locked = True
                s_data['marks'][str(m['fk_dgexammapid'])] = {'val': m['marks_obt'], 'absent': m['isabsentt'] == 1}
                if m['IsApprovedByCOE'] == 1 or m.get('islockedbyCOE') == 1:
                    s_data['is_approved_by_coe'] = True
        if has_locked:
            formatted_students.append(s_data)

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'student_count': len(formatted_students)
    })
