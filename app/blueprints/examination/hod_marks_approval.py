from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models import AcademicsModel, InfrastructureModel
from app.db import DB
from app.security import is_portal_admin
from .student_marks_entry_coe import _get_coe_colleges
from .student_marks_entry_re_evaluation import _get_all_college_degrees


def _get_hod_dept_filter():
    """Return (sql_clause, params, blocked_error) for HOD department scoping (Admin/Exam office sees all)."""
    user_id = session.get('user_id')
    if is_portal_admin(user_id):
        return "", [], None
    emp_id = session.get('emp_id')
    if not emp_id:
        # Non-employee Examination office logins (e.g. Ayush) explicitly granted HOD Marks Approval see all depts (matches live)
        return "", [], None
    dept_ctx = AcademicsModel.get_hod_department_context(emp_id)
    sms_dept_ids = dept_ctx.get('sms_dept_ids', [])
    hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]
    if not sms_dept_ids and not hr_dept_ids:
        return "", [], 'You do not have HOD rights to approve marks for any department.'
    conds = []
    params = []
    if sms_dept_ids:
        ph = ','.join(['?'] * len(sms_dept_ids))
        conds.append(f"C.fk_Deptid IN ({ph})")
        params.extend(sms_dept_ids)
    if hr_dept_ids:
        ph = ','.join(['?'] * len(hr_dept_ids))
        conds.append(f"C.fk_DeptEmpid IN ({ph})")
        params.extend(hr_dept_ids)
    return f" AND ({' OR '.join(conds)})", params, None


def _build_category_sql(exam_category):
    cat = str(exam_category or '1')
    if cat == '2':
        return " AND ISNULL(A.IsSupplementary, 0) = 1"
    if cat == '3':
        return " AND ISNULL(A.IsSummer, 0) = 1"
    if cat == '4':
        return " AND (ISNULL(A.Is_Igrade, 0) = 1 OR EXISTS (SELECT 1 FROM SMS_Igrade_Mst IG WHERE IG.fk_Stid = A.fk_sturegid AND IG.fk_courseid = A.fk_courseid))"
    return " AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0"


@examination_bp.route('/hod_marks_approval', methods=['GET', 'POST'])
@permission_required('HOD Marks Approval')
def hod_marks_approval():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        post_college = request.form.get('college_id', '').strip()
        post_session = request.form.get('session_id', '').strip()
        post_degree = request.form.get('degree_id', '').strip()
        post_sem = request.form.get('semester_type', '').strip()
        post_etype = request.form.get('exam_type', '1').strip()
        post_cat = request.form.get('exam_category', '1').strip()

        if action == 'APPROVE':
            single_item = (request.form.get('approve_course') or '').strip()
            course_data = [single_item] if single_item else request.form.getlist('chkselectCourse')
            dept_sql, dept_params, dept_err = _get_hod_dept_filter()

            if dept_err:
                flash(dept_err, 'danger')
            elif not course_data:
                flash('Please select at least one course to approve.', 'warning')
            elif not (post_college and post_session and post_degree):
                flash('Please select College, Academic Session, and Degree before approving.', 'warning')
            else:
                cat_sql = _build_category_sql(post_cat)
                approved_cnt, already_cnt, no_rec_cnt = 0, 0, 0
                for item in course_data:
                    parts = item.split('|')
                    if len(parts) < 3:
                        continue
                    cid, sem_id, year_id = parts[0], parts[1], parts[2]
                    excfg_id = parts[3] if len(parts) >= 4 and parts[3] else ''

                    cfg_sql = " AND A.fk_exconfigid = ?" if excfg_id else ""
                    q_params = [post_session, post_degree, sem_id, year_id, cid, post_college]
                    if excfg_id:
                        q_params.append(excfg_id)
                    q_params.extend(dept_params)

                    chk = DB.fetch_one(f"""
                        SELECT COUNT(*) AS total_rows,
                               SUM(CASE WHEN ISNULL(D.IsApprovedByHOD, 0) = 1 AND ISNULL(D.islockedbyHOD, 0) = 1 THEN 1 ELSE 0 END) AS already_rows,
                               SUM(CASE WHEN ISNULL(D.islocked, 0) = 1 AND (ISNULL(D.IsApprovedByHOD, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 0) THEN 1 ELSE 0 END) AS pend_rows
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0
                          AND ISNULL(E.isinternal, 0) = 1
                          {cat_sql} {cfg_sql} {dept_sql}
                    """, q_params) or {}

                    if (chk.get('pend_rows') or 0) > 0:
                        DB.execute(f"""
                            UPDATE D
                            SET D.IsApprovedByHOD = 1, D.islockedbyHOD = 1
                            FROM SMS_StuExamMarks_Dtl D
                            INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                              AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                              AND ISNULL(E.isinternal, 0) = 1
                              AND ISNULL(D.islocked, 0) = 1
                              {cat_sql} {cfg_sql} {dept_sql}
                        """, q_params)
                        approved_cnt += 1
                    elif (chk.get('already_rows') or 0) > 0:
                        already_cnt += 1
                    else:
                        no_rec_cnt += 1

                if approved_cnt > 0:
                    flash(f'Marks approved successfully by HOD for {approved_cnt} course(s).', 'success')
                elif already_cnt > 0:
                    flash(f'Selected {already_cnt} course(s) are already approved by HOD.', 'warning')
                else:
                    flash('No teacher-locked pending marks records found for the selected course(s).', 'warning')

        redir = {
            'college_id': post_college,
            'session_id': post_session,
            'degree_id': post_degree,
            'semester_type': post_sem,
            'exam_type': post_etype,
            'exam_category': post_cat,
            'auto_view': '1'
        }
        return redirect(url_for('examination.hod_marks_approval', **{k: v for k, v in redir.items() if v}))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'semester_type': request.args.get('semester_type', request.args.get('class_id', '')),
        'exam_type': request.args.get('exam_type', '1'),
        'exam_category': request.args.get('exam_category', '1'),
        'auto_view': request.args.get('auto_view', '')
    }

    degrees = _get_all_college_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc'), filters['college_id']),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': [
            {'id': '1', 'name': 'Odd Semester'},
            {'id': '2', 'name': 'Even Semester'}
        ]
    }

    return render_template('examination/hod_marks_approval.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_hod_approval_courses')
def get_hod_approval_courses():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    semester_type = request.args.get('semester_type', request.args.get('class_id', '')).strip().lower()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, semester_type]):
        return jsonify({'error': 'Please fill all mandatory fields.'})

    dept_sql, dept_params, dept_err = _get_hod_dept_filter()
    if dept_err:
        return jsonify({'pending': [], 'approved': [], 'error': dept_err})

    if semester_type in ('1', 'odd'):
        sem_sql = " AND SM.semesterorder % 2 = 1"
    elif semester_type in ('2', 'even'):
        sem_sql = " AND SM.semesterorder % 2 = 0"
    else:
        return jsonify({'error': 'Invalid semester selection.'})

    cat_sql = _build_category_sql(exam_category)
    params = [session_id, degree_id, college_id] + dept_params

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
               MIN(CAST(CASE WHEN ISNULL(D.IsApprovedByHOD, 0) = 1 AND ISNULL(D.islockedbyHOD, 0) = 1 THEN 1 ELSE 0 END AS INT)) as is_approved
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
          AND ISNULL(D.islocked, 0) = 1
          AND ISNULL(E.isinternal, 0) = 1
          {sem_sql}
          {cat_sql}
          {dept_sql}
        GROUP BY C.pk_courseid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical,
                 SM.pk_semesterid, SM.semester_roman, SM.semesterorder,
                 Y.pk_degreeyearid, Y.degreeyear_char, A.fk_exconfigid,
                 ISNULL(ECD.ExamType, CASE WHEN ISNULL(A.isbacklog, 0) = 1 THEN 'C' ELSE 'R' END)
        ORDER BY SM.semesterorder, C.coursecode, reg_back DESC
    """, params)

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


@examination_bp.route('/api/get_hod_course_marks_sheet')
def get_hod_course_marks_sheet():
    """Return read-only course marks filling sheet for the HOD View popup (matching SMS_HOD_ApprovalForm.aspx)."""
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    semester_id = request.args.get('semester_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, semester_id, year_id, course_id]):
        return jsonify({'error': 'Missing parameters'})

    dept_sql, dept_params, dept_err = _get_hod_dept_filter()
    if dept_err:
        return jsonify({'error': dept_err})

    cat_sql = _build_category_sql(exam_category)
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
            ISNULL(C.isNC, 0) as is_nc,
            ISNULL(C.IsResearch, 0) as is_research
        FROM SMS_Course_Mst C
        WHERE C.pk_courseid = ?
    """, [college_id, session_id, degree_id, semester_id, year_id, course_id])

    params = [session_id, degree_id, college_id, semester_id, year_id, course_id]
    if exam_config_id:
        params.append(exam_config_id)
    params.extend(dept_params)

    alloc_rows = DB.fetch_all(f"""
        SELECT DISTINCT A.Pk_stucourseallocid, S.pk_sid,
               LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) as enrollmentno,
               LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) as AdmissionNo,
               UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) as fullname
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ? AND A.fk_courseid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(D.islocked, 0) = 1 AND ISNULL(E.isinternal, 0) = 1
          {cat_sql} {cfg_sql} {dept_sql}
        ORDER BY UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))), LTRIM(RTRIM(ISNULL(S.enrollmentno, '')))
    """, params)

    alloc_ids = [r['Pk_stucourseallocid'] for r in alloc_rows]
    columns = []
    marks_by_alloc = {}

    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        raw_marks = DB.fetch_all(f"""
            SELECT D.fk_stucourseallocid, D.fk_dgexammapid,
                   LTRIM(RTRIM(E.exam)) as exam_name, E.examorder,
                   D.marks_obt, D.maxmarks, D.fk_gradeid, D.ResearchGradePoints,
                   D.isabsentt, LTRIM(RTRIM(ISNULL(D.absentt, ''))) as absentt,
                   ISNULL(D.IsApprovedByHOD, 0) as IsApprovedByHOD,
                   ISNULL(D.islockedbyHOD, 0) as islockedbyHOD,
                   LTRIM(RTRIM(ISNULL(MG.marksgrade, ''))) as grade_name
            FROM SMS_StuExamMarks_Dtl D
            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            LEFT JOIN SMS_MarksGrade_Mst MG ON D.fk_gradeid = MG.pk_marksgradeid
            WHERE D.fk_stucourseallocid IN ({ph}) AND ISNULL(E.isinternal, 0) = 1
            ORDER BY E.examorder, D.fk_dgexammapid
        """, alloc_ids)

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
            if m['maxmarks'] and float(m['maxmarks']) > 0:
                if m['marks_obt'] is not None:
                    f = float(m['marks_obt'])
                    val_str = str(int(f)) if f.is_integer() else f"{f:g}"
            else:
                # Grade/Research course
                rgp = m.get('ResearchGradePoints')
                gn = m.get('grade_name') or ''
                val_str = f"{rgp} ({gn})" if rgp is not None and gn else (gn or (str(rgp) if rgp is not None else ''))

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
            'marks': marks_by_alloc.get(a['Pk_stucourseallocid'], {})
        })

    return jsonify({
        'meta': meta or {},
        'columns': columns,
        'students': students
    })
