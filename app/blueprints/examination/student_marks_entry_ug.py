from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
from app.security import is_portal_admin
import json
from .marks_report import generate_internal_marks_report_pdf
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_degrees, _get_coe_branches


def _get_scoped_teacher_emp_id():
    """Return emp_id for employee teacher accounts; empty string for portal admins / non-employee Exam office accounts."""
    user_id = session.get('user_id')
    if not user_id or is_portal_admin(user_id):
        return ''
    emp_id = (session.get('emp_id') or '').strip()
    if not emp_id:
        row = DB.fetch_one("SELECT TOP 1 fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
        emp_id = (row['fk_empId'] or '').strip() if row and row.get('fk_empId') else ''
    return emp_id


def _is_ug_course_assigned_to_teacher(emp_id, college_id, session_id, degree_id, class_id, course_id,
                                      exam_config_id='', th_pr='', batch_id=''):
    """Verify an employee teacher is assigned to this UG/MBA course in SMS_TCourseAlloc_Mst/Dtl (OWASP A01)."""
    if not emp_id:
        return True
    conds = [
        "tcam.fk_employeeid = ?",
        "tcam.fk_sessionid = ?",
        "tcam.fk_collegeid = ?",
        "tcam.fk_degreeid = ?",
        "tcam.fk_semesterid = ?",
        "tcad.fk_courseid = ?",
        "ISNULL(tcad.Isactive, 1) = 1",
    ]
    params = [emp_id, session_id, college_id, degree_id, class_id, course_id]
    if exam_config_id and str(exam_config_id).isdigit():
        conds.append("(tcam.fk_exconfigid IS NULL OR tcam.fk_exconfigid = 0 OR tcam.fk_exconfigid = ?)")
        params.append(exam_config_id)
    if th_pr and th_pr.upper() in ('T', 'P'):
        conds.append("(NULLIF(LTRIM(RTRIM(ISNULL(tcam.coursetype, ''))), '') IS NULL OR UPPER(LTRIM(RTRIM(tcam.coursetype))) = ?)")
        params.append(th_pr.upper())
    if batch_id and str(batch_id).isdigit():
        conds.append("(tcam.fk_batchdtlid IS NULL OR tcam.fk_batchdtlid = 0 OR tcam.fk_batchdtlid = ?)")
        params.append(batch_id)
    row = DB.fetch_one(f"""
        SELECT TOP 1 1 AS ok
        FROM SMS_TCourseAlloc_Mst tcam
        INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
        WHERE {' AND '.join(conds)}
    """, params)
    return bool(row)


def _are_ug_allocs_assigned_to_teacher(emp_id, alloc_ids):
    """Verify every submitted student allocation belongs to a course assigned to this teacher (OWASP A01)."""
    if not emp_id or not alloc_ids:
        return True
    clean_ids = [int(a) for a in alloc_ids if str(a).strip().isdigit()]
    if not clean_ids:
        return False
    ph = ','.join(['?'] * len(clean_ids))
    unauth = DB.fetch_one(f"""
        SELECT TOP 1 A.Pk_stucourseallocid
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        WHERE A.Pk_stucourseallocid IN ({ph})
          AND NOT EXISTS (
              SELECT 1 FROM SMS_TCourseAlloc_Mst tcam
              INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
              WHERE tcam.fk_employeeid = ?
                AND tcam.fk_sessionid = A.fk_dgacasessionid
                AND tcam.fk_collegeid = S.fk_collegeid
                AND tcam.fk_degreeid = DC.fk_degreeid
                AND tcam.fk_semesterid = DC.fk_semesterid
                AND tcad.fk_courseid = A.fk_courseid
                AND ISNULL(tcad.Isactive, 1) = 1
          )
    """, clean_ids + [emp_id])
    return unauth is None


def _get_ug_students_and_marks(college_id, session_id, degree_id, class_id, year_id, course_id,
                               exam_config_id='', branch_id=''):
    # On live @College (UG and MBA), Exam Type is strictly Internal (1) and shows ALL internal components
    exams = DB.fetch_all("""
        SELECT DISTINCT M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) as exam,
               W.maxmarks_th, W.maxmarks_pr, E.istheory, E.ispractical, E.isinternal, E.examorder
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
          AND ISNULL(E.isinternal, 0) = 1
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [course_id, session_id, degree_id])

    rn_mst = None
    if exam_config_id:
        rn_mst = DB.fetch_one("""
            SELECT TOP 1 Pk_rollnoid
            FROM SMS_RollNumber_Mst
            WHERE fk_collegeid = ? AND fk_sessionid = ? AND pk_semesterid = ?
              AND fk_degreeyearid = ? AND fk_exconfigid = ?
            ORDER BY Pk_rollnoid DESC
        """, [college_id, session_id, class_id, year_id, exam_config_id])

    branch_sql = " AND S.fk_branchid = ?" if branch_id else ""
    branch_params = [branch_id] if branch_id else []

    if rn_mst:
        # Live @College orders by RollNumber / pk_rollnodtlid (A4-1 AARZOO first, not encrypted order)
        all_rows = DB.fetch_all(f"""
            SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
                   RND.originalRollNo, RND.encryptuniv, RND.RollNumber, RND.pk_rollnodtlid
            FROM SMS_RollNumber_Dtl RND
            INNER JOIN SMS_Student_Mst S ON RND.fk_sturegid = S.pk_sid
            INNER JOIN SMS_StuCourseAllocation A ON A.fk_sturegid = S.pk_sid
                AND A.fk_courseid = ? AND A.fk_dgacasessionid = ?
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                AND DC.fk_degreeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
            WHERE RND.fk_RollNoid = ? AND S.fk_collegeid = ?
            {branch_sql}
            ORDER BY RND.RollNumber, RND.pk_rollnodtlid, S.enrollmentno
        """, [course_id, session_id, degree_id, class_id, year_id, rn_mst['Pk_rollnoid'], college_id] + branch_params)

        total_student_count = len(all_rows)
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
                SELECT TOP 1 originalRollNo, encryptuniv, RollNumber, pk_rollnodtlid
                FROM SMS_RollNumber_Dtl
                WHERE fk_sturegid = S.pk_sid
                ORDER BY pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
              AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
              AND ISNULL(A.fk_packageId, 0) = 0
              {branch_sql}
            ORDER BY RND.RollNumber, S.enrollmentno, S.fullname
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
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    return exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked


@examination_bp.route('/student_marks_entry_ug', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(UG and MBA)')
def student_marks_entry_ug():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()

        if action in ['SAVE', 'SUBMIT']:
            try:
                user_id = session.get('user_id')
                emp_id = _get_scoped_teacher_emp_id()
                alloc_ids_str = request.form.get('alloc_ids')
                if alloc_ids_str:
                    alloc_ids = json.loads(alloc_ids_str)
                    if emp_id and not _are_ug_allocs_assigned_to_teacher(emp_id, alloc_ids):
                        flash('Forbidden: You are not assigned to enter marks for one or more selected students.', 'danger')
                        return redirect(url_for('examination.student_marks_entry_ug'))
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
            'examination.student_marks_entry_ug',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            class_id=request.form.get('class_id', ''),
            department_id=request.form.get('department_id', ''),
            year_id=request.form.get('year_id', ''),
            exam_config_id=request.form.get('exam_config_id', ''),
            th_pr=request.form.get('th_pr', ''),
            batch_id=request.form.get('batch_id', ''),
            course_id=request.form.get('course_id', '')
        ))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'class_id': request.args.get('class_id', ''),
        'department_id': request.args.get('department_id', ''),
        'year_id': request.args.get('year_id', ''),
        'exam_config_id': request.args.get('exam_config_id', ''),
        'th_pr': request.args.get('th_pr', ''),
        'batch_id': request.args.get('batch_id', ''),
        'course_id': request.args.get('course_id', '')
    }

    colleges = _get_coe_colleges(session.get('selected_loc'), filters.get('college_id'))
    if len(colleges) == 1 and not filters['college_id']:
        filters['college_id'] = str(colleges[0]['id'])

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
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'departments': branches,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_ug.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_batches_for_marks_ug')
def get_batches_for_marks_ug():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    th_pr = request.args.get('th_pr', '').strip()

    if not all([college_id, session_id, degree_id, class_id, th_pr]):
        return jsonify([])

    batches = DB.fetch_all("""
        SELECT BD.pk_batchdtl as id, LTRIM(RTRIM(BD.name_of_batch)) as name
        FROM SMS_Batch_Mst B
        INNER JOIN SMS_Batch_Dtl BD ON B.pk_batchid = BD.fk_batchid
        WHERE B.fk_collegeid = ? AND B.fk_sessionid = ? AND B.fk_degreeid = ?
          AND B.fk_semesterid = ? AND LTRIM(RTRIM(B.theory_Practical)) = ?
        ORDER BY BD.pk_batchdtl
    """, [college_id, session_id, degree_id, class_id, th_pr])
    return jsonify(batches)


@examination_bp.route('/api/get_courses_for_marks_entry_ug')
def get_courses_for_marks_entry_ug():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    department_id = request.args.get('department_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    th_pr = request.args.get('th_pr', '').strip()
    batch_id = request.args.get('batch_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id, th_pr]):
        return jsonify({'error': 'Missing required parameters.'})
    if not batch_id:
        return jsonify({'error': 'Batch is required!'})

    branch_sql = " AND S.fk_branchid = ?" if department_id else ""
    branch_params = [department_id] if department_id else []

    emp_id = _get_scoped_teacher_emp_id()
    teacher_sql = ""
    teacher_params = []
    if emp_id:
        t_conds = [
            "tcam.fk_employeeid = ?",
            "tcam.fk_sessionid = A.fk_dgacasessionid",
            "tcam.fk_collegeid = S.fk_collegeid",
            "tcam.fk_degreeid = DC.fk_degreeid",
            "tcam.fk_semesterid = DC.fk_semesterid",
            "tcad.fk_courseid = C.pk_courseid",
            "ISNULL(tcad.Isactive, 1) = 1",
        ]
        teacher_params.append(emp_id)
        if exam_config_id and str(exam_config_id).isdigit():
            t_conds.append("(tcam.fk_exconfigid IS NULL OR tcam.fk_exconfigid = 0 OR tcam.fk_exconfigid = ?)")
            teacher_params.append(exam_config_id)
        if th_pr and th_pr.upper() in ('T', 'P'):
            t_conds.append("(NULLIF(LTRIM(RTRIM(ISNULL(tcam.coursetype, ''))), '') IS NULL OR UPPER(LTRIM(RTRIM(tcam.coursetype))) = ?)")
            teacher_params.append(th_pr.upper())
        if batch_id and str(batch_id).isdigit():
            t_conds.append("(tcam.fk_batchdtlid IS NULL OR tcam.fk_batchdtlid = 0 OR tcam.fk_batchdtlid = ?)")
            teacher_params.append(batch_id)
        teacher_sql = f"""
            AND EXISTS (
                SELECT 1 FROM SMS_TCourseAlloc_Mst tcam
                INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
                WHERE {' AND '.join(t_conds)}
            )
        """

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
        INNER JOIN SMS_AcademicSession_Mst CUR ON CUR.pk_sessionid = A.fk_dgacasessionid
        INNER JOIN SMS_Course_Mst_Dtl CMD ON CMD.fk_courseid = C.pk_courseid
            AND CMD.fk_degreeid = DC.fk_degreeid
            AND CMD.fk_semesterid = DC.fk_semesterid
            AND ISNULL(CMD.isactive, 1) = 1
        INNER JOIN SMS_AcademicSession_Mst SF ON CMD.fk_sessionid_from = SF.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst ST ON CMD.fk_sessionid_upto = ST.pk_sessionid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND SF.sessionorder <= CUR.sessionorder
          AND (ST.pk_sessionid IS NULL OR ST.sessionorder >= CUR.sessionorder)
          {branch_sql}
          {teacher_sql}
        ORDER BY C.pk_courseid
    """, [session_id, degree_id, college_id, class_id, year_id] + branch_params + teacher_params)

    if not courses:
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
              {teacher_sql}
            ORDER BY C.pk_courseid
        """, [session_id, degree_id, college_id, class_id, year_id] + branch_params + teacher_params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_marks_entry_ug')
def get_students_for_marks_entry_ug():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    emp_id = _get_scoped_teacher_emp_id()
    if emp_id and not _is_ug_course_assigned_to_teacher(
        emp_id, college_id, session_id, degree_id, class_id, course_id, exam_config_id=exam_config_id
    ):
        return jsonify({'error': 'Forbidden: You are not assigned to this course.'}), 403

    exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked = _get_ug_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id,
        exam_config_id=exam_config_id, branch_id=department_id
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


@examination_bp.route('/api/generate_marks_report_ug')
def generate_marks_report_ug():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return "Missing parameters", 400

    emp_id = _get_scoped_teacher_emp_id()
    if emp_id and not _is_ug_course_assigned_to_teacher(
        emp_id, college_id, session_id, degree_id, class_id, course_id, exam_config_id=exam_config_id
    ):
        return "Forbidden: You are not assigned to this course.", 403

    exam_columns, _, formatted_students, _, _, all_locked = _get_ug_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id,
        exam_config_id=exam_config_id, branch_id=department_id
    )

    total_max = sum(float(c['max_val'] or 0) for c in exam_columns)
    report_students = [{
        'originalRollNo': s['roll_no'],
        'enrollmentno': s['enrollmentno'],
        'fullname': s['fullname'],
        'marks': s['marks']
    } for s in formatted_students]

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
    if department_id:
        br = DB.fetch_one("SELECT Branchname FROM SMS_BranchMst WHERE Pk_BranchId = ?", [department_id])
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

    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, all_locked)
