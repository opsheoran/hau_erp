from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_degrees


NCC_NSS_GRADES = [
    {'id': 1, 'name': 'Good'},
    {'id': 2, 'name': 'Very Good'},
    {'id': 4, 'name': 'Excellent'},
]
GRADE_ID_TO_NAME = {1: 'Good', 2: 'Very Good', 3: 'Satisfactory', 4: 'Excellent'}


def _get_ncc_nss_exam_columns(course_id, session_id, degree_id, exam_type='1'):
    """Fetch exam column(s) for NCC/NSS grading matching live SMS_StudentGrading.aspx."""
    if str(exam_type) not in ('1', ''):
        # External (2) / ExternalForReport (9) / AfterExamCodingReport (10) -> only non-internal exams with max > 0
        exams = DB.fetch_all("""
            SELECT DISTINCT M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam,
                   ISNULL(W.maxmarks_th, 0) as maxmarks_th, ISNULL(W.maxmarks_pr, 0) as maxmarks_pr,
                   E.istheory, E.ispractical, E.examorder
            FROM SMS_DgExamWei_WithCourse W
            INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
              AND ISNULL(E.isinternal, 0) = 0
              AND (ISNULL(W.maxmarks_th, 0) > 0 OR ISNULL(W.maxmarks_pr, 0) > 0)
            ORDER BY E.examorder, M.pk_dgexammapid
        """, [course_id, session_id, degree_id])
    else:
        exams = DB.fetch_all("""
            SELECT DISTINCT M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam,
                   ISNULL(W.maxmarks_th, 0) as maxmarks_th, ISNULL(W.maxmarks_pr, 0) as maxmarks_pr,
                   E.istheory, E.ispractical, E.examorder
            FROM SMS_DgExamWei_WithCourse W
            INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
              AND ISNULL(E.isinternal, 0) = 1
              AND (ISNULL(W.maxmarks_th, 0) > 0 OR ISNULL(W.maxmarks_pr, 0) > 0)
            ORDER BY E.examorder, M.pk_dgexammapid
        """, [course_id, session_id, degree_id])

        # Fallback to degree's Internal Practical dgexammapid if course weightage wasn't copied for this session
        if not exams:
            fallback = DB.fetch_one("""
                SELECT TOP 1 M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam,
                       0 as maxmarks_th, 200 as maxmarks_pr, E.istheory, E.ispractical, E.examorder
                FROM SMS_DgExam_Mst M
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
                  AND ISNULL(E.isinternal, 0) = 1 AND ISNULL(E.ispractical, 0) = 1
                ORDER BY E.examorder, M.pk_dgexammapid
            """, [session_id, degree_id])
            if fallback:
                exams = [fallback]

    cols = []
    map_ids = []
    for ex in exams:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        mv = int(max_val) if float(max_val or 0).is_integer() else float(max_val or 0)
        cols.append({
            'id': ex['pk_dgexammapid'],
            'name': ex['exam'],
            'max_val': mv
        })
        map_ids.append(ex['pk_dgexammapid'])
    return cols, map_ids


def _get_ncc_nss_students_and_grades(college_id, session_id, degree_id, class_id, exam_config_id, course_id, exam_type='1'):
    exam_columns, exam_map_ids = _get_ncc_nss_exam_columns(course_id, session_id, degree_id, exam_type)
    if not exam_columns:
        return [], [], [], []

    # Live SMS_StudentGrading.aspx matches students in the selected current session & semester
    # (S.fk_curr_session, DC_curr.fk_semesterid) who took NCC/NSS in sem >= 3 (or same session) and have a RollNumber
    # in that session, UNION any students already graded in SMS_ExamGrading for this exact exam config/semester/course.
    rows = DB.fetch_all("""
        WITH Graded AS (
            SELECT G.PK_GradingID, G.fk_sturegid, G.fk_courseallocationid, G.gradeid,
                   G.fk_dgexamid, G.IsLocked, G.IsHODApproval, G.IsRegistrarApproval
            FROM SMS_ExamGrading G
            INNER JOIN SMS_Student_Mst S ON G.fk_sturegid = S.pk_sid
            WHERE S.fk_collegeid = ? AND G.fk_degreeid = ? AND G.semesterid = ?
              AND G.fk_examconfigid = ? AND G.fk_courseid = ?
        ),
        ActiveCandidates AS (
            SELECT S.pk_sid,
                   A.Pk_stucourseallocid as alloc_id
            FROM SMS_Student_Mst S
            INNER JOIN SMS_DegreeCycle_Mst DC_curr ON S.fk_degreecycleidcurrent = DC_curr.pk_degreecycleid
            CROSS APPLY (
                SELECT TOP 1 A1.Pk_stucourseallocid, DC1.fk_semesterid as alloc_sem, A1.fk_dgacasessionid as alloc_sess
                FROM SMS_StuCourseAllocation A1
                INNER JOIN SMS_DegreeCycle_Mst DC1 ON A1.fk_degreecycleid = DC1.pk_degreecycleid
                WHERE A1.fk_sturegid = S.pk_sid AND A1.fk_courseid = ?
                ORDER BY CASE WHEN DC1.fk_semesterid >= 3 THEN 0 ELSE 1 END, A1.Pk_stucourseallocid DESC
            ) A
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ? AND S.fk_curr_session = ?
              AND DC_curr.fk_semesterid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND (A.alloc_sem >= 3 OR A.alloc_sess = ?)
              AND EXISTS (
                  SELECT 1 FROM SMS_RollNumber_Dtl RD
                  INNER JOIN SMS_RollNumber_Mst RM ON RD.fk_RollNoid = RM.Pk_rollnoid
                  WHERE RD.fk_sturegid = S.pk_sid AND RM.fk_collegeid = S.fk_collegeid AND RM.fk_sessionid = ?
              )
        ),
        Combined AS (
            SELECT pk_sid, alloc_id FROM ActiveCandidates
            UNION
            SELECT G.fk_sturegid as pk_sid, G.fk_courseallocationid as alloc_id
            FROM Graded G
            WHERE NOT EXISTS (SELECT 1 FROM ActiveCandidates AC WHERE AC.pk_sid = G.fk_sturegid)
        )
        SELECT C.pk_sid, C.alloc_id,
               LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) as enrollmentno,
               LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) as AdmissionNo,
               LTRIM(RTRIM(ISNULL(S.fullname, ''))) as fullname,
               G.PK_GradingID, G.gradeid, G.fk_dgexamid,
               ISNULL(G.IsLocked, 0) as IsLocked,
               ISNULL(G.IsHODApproval, 0) as IsHODApproval,
               ISNULL(G.IsRegistrarApproval, 0) as IsRegistrarApproval,
               RND.RollNumber,
               LTRIM(RTRIM(ISNULL(RND.originalRollNo, ''))) as originalRollNo,
               LTRIM(RTRIM(ISNULL(RND.encryptuniv, ''))) as encryptuniv
        FROM Combined C
        INNER JOIN SMS_Student_Mst S ON C.pk_sid = S.pk_sid
        LEFT JOIN Graded G ON C.pk_sid = G.fk_sturegid
        OUTER APPLY (
            SELECT TOP 1 D.RollNumber, D.originalRollNo, D.encryptuniv
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            WHERE D.fk_sturegid = S.pk_sid AND M.fk_collegeid = S.fk_collegeid
            ORDER BY CASE WHEN M.fk_exconfigid = ? AND M.pk_semesterid = ? THEN 0
                          WHEN M.fk_exconfigid = ? THEN 1
                          WHEN M.fk_sessionid = ? THEN 2 ELSE 3 END,
                     D.pk_rollnodtlid DESC
        ) RND
        ORDER BY CASE WHEN G.PK_GradingID IS NOT NULL THEN 0 ELSE 1 END,
                 ISNULL(G.PK_GradingID, 999999999),
                 ISNULL(RND.RollNumber, 999999999),
                 S.enrollmentno
    """, [
        college_id, degree_id, class_id, exam_config_id, course_id,
        course_id, college_id, degree_id, session_id, class_id, session_id, session_id,
        exam_config_id, class_id, exam_config_id, session_id
    ])

    formatted_students = []
    student_ids = []
    for r in rows:
        sid = r['pk_sid']
        student_ids.append(sid)
        is_approved = bool(r['IsHODApproval']) or bool(r['IsRegistrarApproval'])
        marks_map = {}
        for col in exam_columns:
            emap_id = str(col['id'])
            grade_id = str(r['gradeid']) if r['gradeid'] else '1'
            marks_map[emap_id] = {
                'grade_id': grade_id,
                'grade_name': GRADE_ID_TO_NAME.get(r['gradeid'], 'Good') if r['gradeid'] else '',
                'status': '0',  # P
                'saved': r['PK_GradingID'] is not None,
                'locked': bool(r['IsLocked']),
                'approved': is_approved
            }

        formatted_students.append({
            'student_id': sid,
            'alloc_id': r['alloc_id'],
            'enrollmentno': r['enrollmentno'] or r['AdmissionNo'] or '',
            'fullname': (r['fullname'] or '').upper(),
            'roll_no': r['originalRollNo'] or '',
            'encrypt_code': r['encryptuniv'] or '',
            'is_locked': bool(r['IsLocked']),
            'is_approved': is_approved,
            'marks': marks_map
        })

    return exam_columns, exam_map_ids, formatted_students, student_ids


@examination_bp.route('/student_marks_entry_ncc_nss', methods=['GET', 'POST'])
@permission_required('Student Grading (NCC/NSS)')
def student_marks_entry_ncc_nss():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()
        college_id = request.form.get('college_id', '').strip()
        session_id = request.form.get('session_id', '').strip()
        degree_id = request.form.get('degree_id', '').strip()
        class_id = request.form.get('class_id', '').strip()
        year_id = request.form.get('year_id', '').strip()
        exam_config_id = request.form.get('exam_config_id', '').strip()
        course_id = request.form.get('course_id', '').strip()

        if action in ['SAVE', 'SUBMIT']:
            try:
                user_id = session.get('user_id')
                entries_str = request.form.get('student_entries', '[]')
                exam_map_ids_str = request.form.get('exam_map_ids', '[]')
                entries = json.loads(entries_str) if entries_str else []
                exam_map_ids = json.loads(exam_map_ids_str) if exam_map_ids_str else []
                is_submit = (action == 'SUBMIT')
                saved_cnt = 0

                for entry in entries:
                    sid = entry.get('student_id')
                    alloc_id = entry.get('alloc_id')
                    if not sid or not alloc_id:
                        continue

                    for emap_id in exam_map_ids:
                        status_val = request.form.get(f"status_{sid}_{emap_id}", '0').strip()
                        grade_val = request.form.get(f"grade_{sid}_{emap_id}", '').strip()

                        if status_val in ('A', 'N'):
                            # Absent / Not Applicable -> do not assign grade
                            continue

                        if not grade_val or not grade_val.isdigit():
                            continue
                        gid = int(grade_val)
                        if gid not in (1, 2, 4):
                            continue

                        existing = DB.fetch_one("""
                            SELECT PK_GradingID, IsHODApproval, IsRegistrarApproval
                            FROM SMS_ExamGrading
                            WHERE fk_sturegid = ? AND fk_degreeid = ? AND fk_courseid = ?
                              AND semesterid = ? AND fk_examconfigid = ?
                        """, [sid, degree_id, course_id, class_id, exam_config_id])

                        if existing:
                            if existing.get('IsHODApproval') or existing.get('IsRegistrarApproval'):
                                continue
                            DB.execute("""
                                UPDATE SMS_ExamGrading
                                SET fk_courseallocationid = ?, gradeid = ?, fk_dgexamid = ?,
                                    IsLocked = ?, fk_modifieduserid = ?, modifieddate = GETDATE()
                                WHERE PK_GradingID = ?
                            """, [alloc_id, gid, emap_id, 1 if is_submit else 0, user_id, existing['PK_GradingID']])
                        else:
                            DB.execute("""
                                INSERT INTO SMS_ExamGrading
                                (fk_sturegid, fk_degreeid, fk_courseid, semesterid, fk_courseallocationid,
                                 fk_examconfigid, gradeid, fk_dgexamid, IsLocked, IsHODApproval, IsRegistrarApproval,
                                 fk_inserteduserid, inserteddate, fk_modifieduserid, modifieddate)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, GETDATE(), ?, GETDATE())
                            """, [
                                sid, degree_id, course_id, class_id, alloc_id,
                                exam_config_id, gid, emap_id, 1 if is_submit else 0,
                                user_id, user_id
                            ])
                        saved_cnt += 1

                if saved_cnt > 0:
                    flash(f'Student grading {"submitted and locked" if is_submit else "saved"} successfully ({saved_cnt} records).', 'success')
                else:
                    flash('No grading records were modified.', 'info')
            except Exception:
                flash("Unable to save student grading. Please try again.", 'danger')

        return redirect(url_for(
            'examination.student_marks_entry_ncc_nss',
            college_id=college_id,
            session_id=session_id,
            degree_id=degree_id,
            class_id=class_id,
            year_id=year_id,
            exam_config_id=exam_config_id,
            course_id=course_id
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

    degrees = _get_coe_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
    classes = []
    if filters['degree_id']:
        classes = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid as id, LTRIM(RTRIM(S.semester_roman)) as name,
                   S.semesterorder, DC.fk_degreeyearid as year_id
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc')),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_ncc_nss.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_courses_for_marks_entry_ncc_nss')
def get_courses_for_marks_entry_ncc_nss():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id]):
        return jsonify({'error': 'Missing required parameters.'})

    # Live returns NCC || National Cadet Corps (12) and NSS || National Service Scheme (1075)
    # whenever NCC/NSS courses are mapped to this degree (via SMS_Course_Mst_Dtl or SMS_StuCourseAllocation).
    # Note: On live, Class II (semester 2) has no active NCC/NSS allocation/grading.
    courses = DB.fetch_all("""
        SELECT DISTINCT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
               ISNULL(C.crhr_theory, 0) as crhr_theory,
               ISNULL(C.crhr_practical, 0) as crhr_practical,
               ISNULL(C.isNC, 0) as is_nc
        FROM SMS_Course_Mst C
        WHERE ISNULL(C.isgrade, 0) = 1
          AND LTRIM(RTRIM(C.coursecode)) IN ('NCC', 'NSS')
          AND (
              EXISTS (
                  SELECT 1 FROM SMS_Course_Mst_Dtl D
                  WHERE D.fk_courseid = C.pk_courseid AND D.fk_degreeid = ?
              )
              OR EXISTS (
                  SELECT 1 FROM SMS_StuCourseAllocation A
                  INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                  WHERE A.fk_courseid = C.pk_courseid AND DC.fk_degreeid = ?
              )
              OR EXISTS (
                  SELECT 1 FROM SMS_ExamGrading G
                  WHERE G.fk_courseid = C.pk_courseid AND G.fk_degreeid = ?
              )
          )
        ORDER BY C.pk_courseid
    """, [degree_id, degree_id, degree_id])

    # Match live behavior: if Class II (sem 2) has neither allocations nor active grading candidates, return empty
    if str(class_id) == '2':
        has_sem2 = DB.fetch_one("""
            SELECT TOP 1 1 as ok
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            WHERE A.fk_courseid IN (12, 1075) AND A.fk_dgacasessionid = ?
              AND DC.fk_degreeid = ? AND S.fk_collegeid = ? AND DC.fk_semesterid = 2
        """, [session_id, degree_id, college_id])
        has_g2 = DB.fetch_one("""
            SELECT TOP 1 1 as ok FROM SMS_ExamGrading G
            INNER JOIN SMS_Student_Mst S ON G.fk_sturegid = S.pk_sid
            WHERE S.fk_collegeid = ? AND G.fk_degreeid = ? AND G.semesterid = 2 AND G.fk_examconfigid = ?
        """, [college_id, degree_id, exam_config_id])
        if not has_sem2 and not has_g2:
            courses = []

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_marks_entry_ncc_nss')
def get_students_for_marks_entry_ncc_nss():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id, exam_config_id]):
        return jsonify({'error': 'Missing parameters'})

    exam_columns, exam_map_ids, formatted_students, student_ids = _get_ncc_nss_students_and_grades(
        college_id, session_id, degree_id, class_id, exam_config_id, course_id, exam_type=exam_type
    )

    if str(exam_type) not in ('1', '') and not exam_columns:
        return jsonify({
            'columns': [],
            'students': [],
            'exam_map_ids': [],
            'grades': NCC_NSS_GRADES,
            'student_count': 0,
            'message': 'No Record Found'
        })

    if not formatted_students:
        return jsonify({
            'columns': exam_columns,
            'students': [],
            'exam_map_ids': exam_map_ids,
            'grades': NCC_NSS_GRADES,
            'student_count': 0,
            'message': 'No Students Found'
        })

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'exam_map_ids': exam_map_ids,
        'grades': NCC_NSS_GRADES,
        'student_count': len(formatted_students),
        'message': ''
    })


@examination_bp.route('/api/generate_marks_report_ncc_nss')
def generate_marks_report_ncc_nss():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id, exam_config_id]):
        return "Missing parameters", 400

    exam_columns, _, formatted_students, _ = _get_ncc_nss_students_and_grades(
        college_id, session_id, degree_id, class_id, exam_config_id, course_id, exam_type=exam_type
    )

    deg_row = DB.fetch_one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
    deg_name = deg_row['degreename'].strip() if deg_row and deg_row['degreename'] else ''
    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else ''
    sess_row = DB.fetch_one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'].strip() if sess_row and sess_row['sessionname'] else ''
    col_row = DB.fetch_one("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [college_id])
    col_name = col_row['collegename'].strip() if col_row and col_row['collegename'] else ''

    c_row = DB.fetch_one("""
        SELECT TOP 1 C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical, E.empname as instructor_name
        FROM SMS_Course_Mst C
        LEFT JOIN SMS_TCourseAlloc_Dtl TD ON C.pk_courseid = TD.fk_courseid
        LEFT JOIN SMS_TCourseAlloc_Mst TM ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
            AND TM.fk_sessionid = ? AND TM.fk_degreeid = ? AND TM.fk_collegeid = ?
        LEFT JOIN SAL_Employee_Mst E ON TM.fk_employeeid = E.pk_empid
        WHERE C.pk_courseid = ?
    """, [session_id, degree_id, college_id, course_id])

    is_submitted = bool(formatted_students) and all(s['is_locked'] for s in formatted_students)
    report_students = []
    for s in formatted_students:
        m_out = {}
        for col in exam_columns:
            m = s['marks'].get(str(col['id']), {})
            m_out[str(col['id'])] = {
                'val': m.get('grade_name', '') or GRADE_ID_TO_NAME.get(int(m.get('grade_id', 1)), 'Good'),
                'absent': False
            }
        report_students.append({
            'originalRollNo': s['roll_no'],
            'enrollmentno': s['enrollmentno'],
            'fullname': s['fullname'],
            'marks': m_out
        })

    course_info = {
        'session_name': sess_name,
        'semester_name': sem_name,
        'degree_name': deg_name,
        'dept_name': col_name or 'Dean Office',
        'instructor_name': c_row['instructor_name'] if c_row and c_row.get('instructor_name') else '',
        'course_code': c_row['coursecode'].strip() if c_row and c_row['coursecode'] else '',
        'course_name': c_row['coursename'].strip() if c_row and c_row['coursename'] else '',
        'crhr_theory': c_row['crhr_theory'] if c_row else 0,
        'crhr_practical': c_row['crhr_practical'] if c_row else 0,
        'total_max_marks': 'Grade'
    }

    from .marks_report import generate_internal_marks_report_pdf
    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, is_submitted)
