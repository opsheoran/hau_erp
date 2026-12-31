from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json


def _get_coe_colleges(loc_id, include_college_id=None):
    if loc_id:
        rows = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(collegecode, ''))), '') IS NOT NULL
                       THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END as name
            FROM SMS_College_Mst
            WHERE fk_locid = ?
            ORDER BY collegename
        """, [loc_id])
        if include_college_id and str(include_college_id).isdigit():
            cid_int = int(include_college_id)
            if not any(int(r['id']) == cid_int for r in rows):
                extra = DB.fetch_one("""
                    SELECT pk_collegeid as id,
                           LTRIM(RTRIM(collegename)) + CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(collegecode, ''))), '') IS NOT NULL
                               THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END as name
                    FROM SMS_College_Mst
                    WHERE pk_collegeid = ?
                """, [cid_int])
                if extra:
                    rows.append(extra)
        if rows:
            return rows
    return DB.fetch_all("""
        SELECT pk_collegeid as id,
               LTRIM(RTRIM(collegename)) + CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(collegecode, ''))), '') IS NOT NULL
                   THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END as name
        FROM SMS_College_Mst
        ORDER BY collegename
    """)


def _get_coe_degrees(college_id):
    if not college_id:
        return []
    return DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid as id, LTRIM(RTRIM(D.degreename)) as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE M.fk_CollegeId = ?
          AND (D.fk_degreetypeid = 3 OR D.degreename LIKE '%MBA%')
          AND D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid
    """, [college_id])


def _get_coe_branches(college_id, degree_id):
    if not college_id or not degree_id:
        return []
    from app.models.academics import AcademicsModel
    rows = DB.fetch_all("""
        SELECT DISTINCT B.Pk_BranchId as id, LTRIM(RTRIM(B.Branchname)) as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_CollegeDegreeBranchMap_dtl D ON M.PK_Coldgbrid = D.fk_Coldgbrmapid
        INNER JOIN SMS_BranchMst B ON D.fk_branchid = B.Pk_BranchId
        WHERE M.fk_CollegeId = ? AND M.fk_Degreeid = ?
          AND NULLIF(LTRIM(RTRIM(ISNULL(B.Branchname, ''))), '') IS NOT NULL
        ORDER BY name
    """, [college_id, degree_id])
    return AcademicsModel.filter_branches_for_current_user(rows)


def _get_coe_exams(course_id, session_id, degree_id, exam_type='1'):
    et = str(exam_type or '1').strip()
    is_internal = (et == '1')
    internal_cond = "ISNULL(E.isinternal, 0) = 1" if is_internal else "ISNULL(E.isinternal, 0) = 0"
    exams = DB.fetch_all(f"""
        SELECT DISTINCT M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam,
               W.maxmarks_th, W.maxmarks_pr, E.istheory, E.ispractical, E.isinternal, E.examorder
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
          AND {internal_cond}
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [course_id, session_id, degree_id])
    return exams


def _get_coe_students_and_marks(college_id, session_id, degree_id, class_id, year_id, course_id,
                                exam_config_id='', branch_id='', exam_type='1'):
    exams = _get_coe_exams(course_id, session_id, degree_id, exam_type)

    # Check if RollNumber_Mst exists for this exam_config + college + session + semester + year
    rn_mst = None
    if exam_config_id:
        rn_mst = DB.fetch_one("""
            SELECT TOP 1 Pk_rollnoid
            FROM SMS_RollNumber_Mst
            WHERE fk_collegeid = ? AND fk_sessionid = ? AND pk_semesterid = ?
              AND fk_degreeyearid = ? AND fk_exconfigid = ?
            ORDER BY Pk_rollnoid DESC
        """, [college_id, session_id, class_id, year_id, exam_config_id])

    branch_sql = ""
    branch_params = []
    if branch_id:
        branch_sql = " AND S.fk_branchid = ?"
        branch_params = [branch_id]

    if rn_mst:
        # Exact live query matching RollNumber_Mst/Dtl for the selected Exam Config
        all_rows = DB.fetch_all(f"""
            SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
                   RND.originalRollNo, RND.encryptuniv
            FROM SMS_RollNumber_Dtl RND
            INNER JOIN SMS_Student_Mst S ON RND.fk_sturegid = S.pk_sid
            INNER JOIN SMS_StuCourseAllocation A ON A.fk_sturegid = S.pk_sid
                AND A.fk_courseid = ? AND A.fk_dgacasessionid = ?
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                AND DC.fk_degreeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
            WHERE RND.fk_RollNoid = ? AND S.fk_collegeid = ?
            {branch_sql}
            ORDER BY RND.encryptuniv, RND.originalRollNo, S.enrollmentno
        """, [course_id, session_id, degree_id, class_id, year_id, rn_mst['Pk_rollnoid'], college_id] + branch_params)

        total_student_count = len(all_rows)
        # Live grid displays rows that have an encrypted roll number assigned (e.g. 144 of 145)
        enc_rows = [r for r in all_rows if (r.get('encryptuniv') or '').strip() != '']
        students = enc_rows if enc_rows else all_rows
    else:
        students = DB.fetch_all(f"""
            SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
                   RND.originalRollNo, RND.encryptuniv
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            OUTER APPLY (
                SELECT TOP 1 originalRollNo, encryptuniv
                FROM SMS_RollNumber_Dtl
                WHERE fk_sturegid = S.pk_sid
                ORDER BY pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
              AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
              AND ISNULL(A.fk_packageId, 0) = 0
              {branch_sql}
            ORDER BY RND.encryptuniv, RND.originalRollNo, S.enrollmentno
        """, [course_id, session_id, degree_id, college_id, class_id, year_id] + branch_params)
        total_student_count = len(students)

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    marks = []
    if alloc_ids:
        placeholders = ','.join(['?'] * len(alloc_ids))
        marks = DB.fetch_all(f"""
            SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                   isabsentt, LTRIM(RTRIM(ISNULL(absentt, ''))) as absentt,
                   isStudentMarksLocked, islocked, islockedbyHOD,
                   IsApprovedByHOD, IsApprovedByCOE, IsApprovedByRegistrar
            FROM SMS_StuExamMarks_Dtl
            WHERE fk_stucourseallocid IN ({placeholders})
        """, alloc_ids)

    exam_columns = []
    exam_map_ids = []
    for ex in exams:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        if float(max_val or 0) > 0:
            mv = int(max_val) if float(max_val).is_integer() else float(max_val)
            exam_columns.append({
                'id': ex['pk_dgexammapid'],
                'name': ex['exam'],
                'max_val': mv
            })
            exam_map_ids.append(ex['pk_dgexammapid'])

    marks_by_alloc = {}
    for m in marks:
        marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(m['fk_dgexammapid'])] = m

    formatted_students = []
    any_unlocked = False
    has_any_mark_row = False

    for s in students:
        roll_no = (s.get('originalRollNo') or '').strip()
        enr_no = (s.get('enrollmentno') or s.get('AdmissionNo') or '').strip()
        enc_no = (s.get('encryptuniv') or '').strip()

        s_marks = {}
        s_locked = False
        alloc_m = marks_by_alloc.get(s['Pk_stucourseallocid'], {})

        for col in exam_columns:
            cid_str = str(col['id'])
            m = alloc_m.get(cid_str)
            if m:
                has_any_mark_row = True
                abs_char = (m.get('absentt') or '').strip().upper()
                is_abs_bit = bool(m.get('isabsentt'))
                if abs_char == 'N':
                    absent_code = 'N'
                elif abs_char == 'A' or is_abs_bit:
                    absent_code = 'A'
                else:
                    absent_code = '0'

                col_locked = bool(
                    m.get('isStudentMarksLocked') or m.get('islocked') or
                    m.get('islockedbyHOD') or m.get('IsApprovedByHOD') or
                    m.get('IsApprovedByCOE') or m.get('IsApprovedByRegistrar')
                )
                if col_locked:
                    s_locked = True
                else:
                    any_unlocked = True

                val_raw = m.get('marks_obt')
                val_str = ''
                if val_raw is not None and absent_code == '0':
                    fv = float(val_raw)
                    val_str = str(int(fv)) if fv.is_integer() else f"{fv:.2f}".rstrip('0').rstrip('.')

                s_marks[cid_str] = {
                    'val': val_str,
                    'absent': absent_code != '0',
                    'absent_code': absent_code,
                    'locked': col_locked
                }
            else:
                any_unlocked = True
                s_marks[cid_str] = {
                    'val': '',
                    'absent': False,
                    'absent_code': '0',
                    'locked': False
                }

        formatted_students.append({
            'alloc_id': s['Pk_stucourseallocid'],
            'enrollmentno': enr_no,
            'fullname': (s.get('fullname') or '').strip(),
            'roll_no': roll_no,
            'encryptuniv': enc_no,
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    return exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked


@examination_bp.route('/student_marks_entry_coe', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(@COE)')
def student_marks_entry_coe():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()

        if action in ['SAVE', 'SUBMIT']:
            try:
                user_id = session.get('user_id')
                alloc_ids_str = request.form.get('alloc_ids')
                if alloc_ids_str:
                    alloc_ids = json.loads(alloc_ids_str)
                    exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                    is_submit = (action == 'SUBMIT')
                    saved_cnt = 0

                    for alloc_id in alloc_ids:
                        for emap_id in exam_map_ids:
                            mark_key = f"marks_{alloc_id}_{emap_id}"
                            absent_key = f"absent_{alloc_id}_{emap_id}"
                            max_key = f"max_{alloc_id}_{emap_id}"

                            mark_val = (request.form.get(mark_key) or '').strip()
                            absent_code = (request.form.get(absent_key) or '0').strip().upper()
                            max_val = (request.form.get(max_key) or '0').strip()

                            is_absent = absent_code in ('A', 'N', '1')
                            absent_str = 'N' if absent_code == 'N' else ('A' if is_absent else None)

                            if is_absent:
                                mark_val = '0'

                            if mark_val != '':
                                try:
                                    f_mark = float(mark_val)
                                    f_max = float(max_val)
                                    if f_mark < 0 or f_mark > f_max:
                                        flash(f"Marks ({mark_val}) cannot exceed {max_val} for allocation {alloc_id}.", "danger")
                                        continue
                                except ValueError:
                                    flash(f"Invalid marks format for allocation {alloc_id}.", "danger")
                                    continue

                                existing = DB.fetch_one("""
                                    SELECT Pk_Stumarksdtlid, islocked, isStudentMarksLocked,
                                           islockedbyHOD, IsApprovedByHOD, IsApprovedByCOE, IsApprovedByRegistrar
                                    FROM SMS_StuExamMarks_Dtl
                                    WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                """, [alloc_id, emap_id])

                                if existing:
                                    if any(bool(existing.get(k)) for k in (
                                        'islocked', 'isStudentMarksLocked', 'islockedbyHOD',
                                        'IsApprovedByHOD', 'IsApprovedByCOE', 'IsApprovedByRegistrar'
                                    )):
                                        continue
                                    DB.execute("""
                                        UPDATE SMS_StuExamMarks_Dtl
                                        SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                                            isStudentMarksLocked = ?, islocked = ?,
                                            lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                            fk_userid = ?, feeddate = GETDATE()
                                        WHERE Pk_Stumarksdtlid = ?
                                    """, [
                                        f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str,
                                        1 if is_submit else 0, 1 if is_submit else 0,
                                        1 if is_submit else 0, user_id, existing['Pk_Stumarksdtlid']
                                    ])
                                else:
                                    DB.execute("""
                                        INSERT INTO SMS_StuExamMarks_Dtl
                                        (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                                         isabsentt, absentt, isStudentMarksLocked, islocked, lock_date,
                                         fk_userid, feeddate)
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, ?, GETDATE())
                                    """, [
                                        alloc_id, emap_id, f_mark, int(round(f_max)),
                                        1 if is_absent else 0, absent_str,
                                        1 if is_submit else 0, 1 if is_submit else 0,
                                        1 if is_submit else 0, user_id
                                    ])
                                saved_cnt += 1

                    if saved_cnt > 0:
                        flash(f'Marks {"submitted and locked" if is_submit else "saved"} successfully ({saved_cnt} entries).', 'success')
                    else:
                        flash('No unlocked marks were modified.', 'info')
            except Exception:
                flash("Unable to save marks. Please verify the entered values and try again.", 'danger')

        return redirect(url_for(
            'examination.student_marks_entry_coe',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            class_id=request.form.get('class_id', ''),
            branch_id=request.form.get('branch_id', ''),
            year_id=request.form.get('year_id', ''),
            exam_config_id=request.form.get('exam_config_id', ''),
            course_id=request.form.get('course_id', ''),
            exam_type=request.form.get('ddlExamType', '1')
        ))

    from app.security import safe_int
    def _opt_pos_int(val):
        n = safe_int(val, 0, 0, 10000000)
        return str(n) if n > 0 else ''

    filters = {
        'college_id': _opt_pos_int(request.args.get('college_id', '')),
        'session_id': _opt_pos_int(request.args.get('session_id', '')),
        'degree_id': _opt_pos_int(request.args.get('degree_id', '')),
        'class_id': _opt_pos_int(request.args.get('class_id', '')),
        'branch_id': _opt_pos_int(request.args.get('branch_id', '')),
        'year_id': _opt_pos_int(request.args.get('year_id', '')),
        'exam_config_id': _opt_pos_int(request.args.get('exam_config_id', '')),
        'course_id': _opt_pos_int(request.args.get('course_id', '')),
        'exam_type': '2' if str(request.args.get('exam_type', '1')).strip() == '2' else '1',
    }

    degrees = _get_coe_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
    branches = _get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else []
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    classes = []
    if filters['degree_id']:
        classes = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid as id, S.semester_roman as name, S.semesterorder, DC.fk_degreeyearid as year_id
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc')),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'branches': branches,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_coe.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_degrees_for_coe')
def get_degrees_for_coe():
    college_id = request.args.get('college_id', '').strip()
    if not college_id:
        return jsonify([])
    return jsonify(_get_coe_degrees(college_id))


@examination_bp.route('/api/get_branches_for_coe')
def get_branches_for_coe():
    college_id = request.args.get('college_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    if not college_id or not degree_id:
        return jsonify([])
    return jsonify(_get_coe_branches(college_id, degree_id))


@examination_bp.route('/api/get_exam_configs_for_marks')
def get_exam_configs_for_marks():
    degree_id = request.args.get('degree_id')
    session_id = request.args.get('session_id')
    if not degree_id or not session_id:
        return jsonify([])
    configs = ExaminationModel.get_formatted_exam_configs(degree_id, session_id)
    return jsonify(configs)


@examination_bp.route('/api/get_courses_for_marks_entry')
def get_courses_for_marks_entry():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    branch_id = request.args.get('branch_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id]):
        return jsonify({'error': 'Missing required parameters (College, Session, Degree, Class, Year, Exam Config).'})

    branch_sql = " AND S.fk_branchid = ?" if branch_id else ""
    branch_params = [branch_id] if branch_id else []

    # Show all courses allocated to active (non-cancelled) students for this college/session/degree/semester.
    # For PG/PhD degrees, syllabus rows in SMS_Course_Mst_Dtl are stored only under canonical Sem I/II while
    # students enroll in Sem III/V/VII, so never drop genuinely allocated courses via a strict CMD.fk_semesterid join.
    courses = DB.fetch_all(f"""
        SELECT DISTINCT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
               ISNULL(C.crhr_theory, 0) as crhr_theory,
               ISNULL(C.crhr_practical, 0) as crhr_practical,
               ISNULL(C.isNC, 0) as is_nc
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND EXISTS (
              SELECT 1 FROM SMS_DgExamWei_WithCourse W
              INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
              WHERE W.fk_courseid = C.pk_courseid
                AND M.fk_acasessionid_from = A.fk_dgacasessionid
                AND M.fk_degreeid = DC.fk_degreeid
          )
          {branch_sql}
        ORDER BY C.pk_courseid
    """, [session_id, degree_id, college_id, class_id, year_id] + branch_params)

    if not courses:
        # Fallback if exam weightage wasn't configured yet
        courses = DB.fetch_all(f"""
            SELECT DISTINCT C.pk_courseid as id,
                   LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
                   ISNULL(C.crhr_theory, 0) as crhr_theory,
                   ISNULL(C.crhr_practical, 0) as crhr_practical,
                   ISNULL(C.isNC, 0) as is_nc
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
              AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              {branch_sql}
            ORDER BY C.pk_courseid
        """, [session_id, degree_id, college_id, class_id, year_id] + branch_params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_marks_entry')
def get_students_for_marks_entry():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    branch_id = request.args.get('branch_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked = _get_coe_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id,
        exam_config_id=exam_config_id, branch_id=branch_id, exam_type=exam_type
    )

    deg_row = DB.fetch_one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
    deg_name = deg_row['degreename'].strip() if deg_row and deg_row['degreename'] else ''
    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else ''

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'degree_name': deg_name,
        'semester_name': sem_name,
        'student_count': total_student_count,
        'all_locked': all_locked
    })


@examination_bp.route('/api/generate_marks_report_internal')
def generate_marks_report_internal():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    branch_id = request.args.get('branch_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return "Missing parameters", 400

    exam_columns, _, formatted_students, _, _, all_locked = _get_coe_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id,
        exam_config_id=exam_config_id, branch_id=branch_id, exam_type=exam_type
    )

    total_max = sum(float(c['max_val'] or 0) for c in exam_columns)

    # Adapt formatted_students keys to match generate_internal_marks_report_pdf expectations
    report_students = []
    for s in formatted_students:
        report_students.append({
            'originalRollNo': s['roll_no'],
            'enrollmentno': s['enrollmentno'],
            'fullname': s['fullname'],
            'marks': s['marks']
        })

    deg_row = DB.fetch_one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
    deg_name = deg_row['degreename'].strip() if deg_row and deg_row['degreename'] else ''
    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else ''
    sess_row = DB.fetch_one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'].strip() if sess_row and sess_row['sessionname'] else ''
    c_row = DB.fetch_one("""
        SELECT TOP 1 C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical, E.empname as instructor_name
        FROM SMS_Course_Mst C
        LEFT JOIN SMS_TCourseAlloc_Dtl TD ON C.pk_courseid = TD.fk_courseid
        LEFT JOIN SMS_TCourseAlloc_Mst TM ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
            AND TM.fk_sessionid = ? AND TM.fk_degreeid = ? AND TM.fk_collegeid = ?
        LEFT JOIN SAL_Employee_Mst E ON TM.fk_employeeid = E.pk_empid
        WHERE C.pk_courseid = ?
    """, [session_id, degree_id, college_id, course_id])

    dept_name = 'Dean Office'
    if branch_id:
        br = DB.fetch_one("SELECT Branchname FROM SMS_BranchMst WHERE Pk_BranchId = ?", [branch_id])
        if br and br['Branchname']:
            dept_name = br['Branchname'].strip()

    course_info = {
        'session_name': sess_name,
        'semester_name': sem_name,
        'degree_name': deg_name,
        'dept_name': dept_name,
        'instructor_name': c_row['instructor_name'] if c_row and c_row['instructor_name'] else '',
        'course_code': c_row['coursecode'].strip() if c_row and c_row['coursecode'] else '',
        'course_name': c_row['coursename'].strip() if c_row and c_row['coursename'] else '',
        'crhr_theory': c_row['crhr_theory'] if c_row else 0,
        'crhr_practical': c_row['crhr_practical'] if c_row else 0,
        'total_max_marks': int(total_max) if float(total_max).is_integer() else total_max
    }

    from .marks_report import generate_internal_marks_report_pdf
    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, all_locked)
