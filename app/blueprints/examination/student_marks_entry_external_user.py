from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models import InfrastructureModel
from app.db import DB
import json
from .marks_report import generate_internal_marks_report_pdf


def _get_logged_in_ext_examiner():
    """Return active SMS_ExtExaminar_Mst row if current session user is an External Examiner, else None."""
    uname = (session.get('username') or '').strip()
    if not uname:
        return None
    return DB.fetch_one("""
        SELECT TOP 1 Pk_Exmid, ExaminarName, UserId, IsActive
        FROM SMS_ExtExaminar_Mst
        WHERE LTRIM(RTRIM(UserId)) = ? AND ISNULL(IsActive, 0) = 1
    """, [uname])


def _get_external_students_and_marks(session_id, course_id, degree_id=None, loc_id=None):
    # Determine matching allocations + encrypted roll numbers for this session & course
    loc_sql = ""
    loc_params = []
    if loc_id:
        col_row = DB.fetch_one("SELECT TOP 1 pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])
        if col_row:
            loc_sql = " AND S.fk_collegeid = ?"
            loc_params = [col_row['pk_collegeid']]

    deg_sql = " AND DC.fk_degreeid = ?" if degree_id else ""
    deg_params = [degree_id] if degree_id else []

    students = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid, S.pk_sid as pk_studentid, S.fullname, S.enrollmentno, S.AdmissionNo,
               DC.fk_degreeid, DC.fk_semesterid, DC.fk_degreeyearid, S.fk_collegeid,
               RND.originalRollNo, RND.encryptuniv
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        OUTER APPLY (
            SELECT TOP 1 D.originalRollNo, D.encryptuniv
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            WHERE D.fk_sturegid = S.pk_sid
              AND M.fk_sessionid = A.fk_dgacasessionid
              AND M.pk_semesterid = DC.fk_semesterid
              AND M.fk_collegeid = S.fk_collegeid
            ORDER BY D.pk_rollnodtlid DESC
        ) RND
        WHERE A.fk_dgacasessionid = ? AND A.fk_courseid = ?
          AND ISNULL(A.fk_packageId, 0) = 0
          {loc_sql} {deg_sql}
        ORDER BY CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(RND.encryptuniv, ''))), '') IS NULL THEN 1 ELSE 0 END,
                 RND.encryptuniv, S.enrollmentno
    """, [session_id, course_id] + loc_params + deg_params)

    # If location filter returned empty (e.g. Comptroller VC-52), retry university-wide
    if not students and loc_sql:
        students = DB.fetch_all(f"""
            SELECT A.Pk_stucourseallocid, S.pk_sid as pk_studentid, S.fullname, S.enrollmentno, S.AdmissionNo,
                   DC.fk_degreeid, DC.fk_semesterid, DC.fk_degreeyearid, S.fk_collegeid,
                   RND.originalRollNo, RND.encryptuniv
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            OUTER APPLY (
                SELECT TOP 1 D.originalRollNo, D.encryptuniv
                FROM SMS_RollNumber_Dtl D
                INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
                WHERE D.fk_sturegid = S.pk_sid
                  AND M.fk_sessionid = A.fk_dgacasessionid
                  AND M.pk_semesterid = DC.fk_semesterid
                  AND M.fk_collegeid = S.fk_collegeid
                ORDER BY D.pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_dgacasessionid = ? AND A.fk_courseid = ?
              AND ISNULL(A.fk_packageId, 0) = 0
              {deg_sql}
            ORDER BY CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(RND.encryptuniv, ''))), '') IS NULL THEN 1 ELSE 0 END,
                     RND.encryptuniv, S.enrollmentno
        """, [session_id, course_id] + deg_params)

    if not students:
        return [], [], [], [], 0, False, '', ''

    # Keep only encrypted rows if encrypted roll numbers exist for this course (matching live blind external sheet)
    total_student_count = len(students)
    enc_rows = [r for r in students if (r.get('encryptuniv') or '').strip() != '']
    if enc_rows:
        students = enc_rows
        total_student_count = len(enc_rows)

    first_deg_id = degree_id or students[0]['fk_degreeid']
    first_sem_id = students[0]['fk_semesterid']

    exams = DB.fetch_all("""
        SELECT DISTINCT M.pk_dgexammapid as id, LTRIM(RTRIM(E.exam)) as name,
               W.maxmarks_th, W.maxmarks_pr, E.istheory, E.ispractical, E.examorder
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
          AND ISNULL(E.isinternal, 0) = 0
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [course_id, session_id, first_deg_id])

    exam_columns = []
    exam_map_ids = []
    for ex in exams:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        if float(max_val or 0) > 0:
            mv = int(max_val) if float(max_val).is_integer() else float(max_val)
            exam_columns.append({'id': ex['id'], 'name': ex['name'], 'max_val': mv})
            exam_map_ids.append(ex['id'])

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

    marks_by_alloc = {}
    for m in marks:
        marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(m['fk_dgexammapid'])] = m

    formatted_students = []
    any_unlocked = False
    has_any_mark_row = False

    for s in students:
        enc_no = (s.get('encryptuniv') or '').strip()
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
            'student_id': s['pk_studentid'],
            'enrollmentno': enr_no,
            'fullname': (s.get('fullname') or '').strip(),
            'roll_no': roll_no,
            'encryptuniv': enc_no,
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    deg_row = DB.fetch_one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [first_deg_id]) if first_deg_id else None
    deg_name = deg_row['degreename'].strip() if deg_row and deg_row['degreename'] else 'N/A'
    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [first_sem_id]) if first_sem_id else None
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else 'N/A'

    return exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked, deg_name, sem_name


@examination_bp.route('/student_marks_entry_external_user', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(ExternalUser)')
def student_marks_entry_external_user():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()

        if action in ['SAVE', 'SUBMIT']:
            try:
                user_id = session.get('user_id')
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                is_submit = (action == 'SUBMIT')
                saved_cnt = 0

                for aid in alloc_ids:
                    for emap_id in exam_map_ids:
                        mark_val = (request.form.get(f'marks_{aid}_{emap_id}') or '').strip()
                        absent_code = (request.form.get(f'absent_{aid}_{emap_id}') or '0').strip().upper()
                        max_val = (request.form.get(f'max_{aid}_{emap_id}') or '100').strip()

                        is_absent = absent_code in ('A', 'N', '1')
                        absent_str = 'N' if absent_code == 'N' else ('A' if is_absent else None)

                        if is_absent:
                            mark_val = '0'

                        if mark_val != '':
                            try:
                                f_mark = float(mark_val)
                                f_max = float(max_val)
                                if f_mark < 0 or f_mark > f_max:
                                    flash(f"Marks ({mark_val}) cannot exceed {max_val} for allocation {aid}.", "danger")
                                    continue
                            except ValueError:
                                flash(f"Invalid marks format for allocation {aid}.", "danger")
                                continue

                            existing = DB.fetch_one("""
                                SELECT Pk_Stumarksdtlid, islocked, isStudentMarksLocked,
                                       islockedbyHOD, IsApprovedByHOD, IsApprovedByCOE, IsApprovedByRegistrar
                                FROM SMS_StuExamMarks_Dtl
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [aid, emap_id])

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
                                    aid, emap_id, f_mark, int(round(f_max)),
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
                flash("Unable to save external marks. Please verify the entered values and try again.", "danger")

            return redirect(url_for(
                'examination.student_marks_entry_external_user',
                session_id=request.form.get('session_id', ''),
                course_id=request.form.get('course_id', '')
            ))

    filters = {
        'session_id': request.args.get('session_id', ''),
        'course_id': request.args.get('course_id', '')
    }

    ext_user = _get_logged_in_ext_examiner()
    lookups = {
        'sessions': InfrastructureModel.get_sessions()
    }

    return render_template(
        'examination/student_marks_entry_external_user.html',
        lookups=lookups,
        filters=filters,
        ext_user=ext_user
    )


@examination_bp.route('/api/get_courses_for_external_user')
def get_courses_for_external_user():
    session_id = request.args.get('session_id', '').strip()
    if not session_id:
        return jsonify({'error': 'Please select Academic Session.'})

    ext_user = _get_logged_in_ext_examiner()
    if ext_user:
        # Strictly scoped to courses assigned to this External Examiner in SMS_ExtExaminar_Dtl
        courses = DB.fetch_all("""
            SELECT DISTINCT C.pk_courseid as id,
                   LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
                   ISNULL(C.crhr_theory, 0) as crhr_theory,
                   ISNULL(C.crhr_practical, 0) as crhr_practical,
                   ISNULL(C.isNC, 0) as is_nc
            FROM SMS_ExtExaminar_Dtl D
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            WHERE D.Fk_Exmid = ? AND D.fk_Sessionid = ? AND ISNULL(D.CourseActive, 0) = 1
            ORDER BY C.pk_courseid
        """, [ext_user['Pk_Exmid'], session_id])
    else:
        # Admin/COE mode: list courses in this session that have external exam weightage configured
        courses = DB.fetch_all("""
            SELECT DISTINCT C.pk_courseid as id,
                   LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
                   ISNULL(C.crhr_theory, 0) as crhr_theory,
                   ISNULL(C.crhr_practical, 0) as crhr_practical,
                   ISNULL(C.isNC, 0) as is_nc
            FROM SMS_Course_Mst C
            INNER JOIN SMS_DgExamWei_WithCourse W ON W.fk_courseid = C.pk_courseid
            INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            WHERE ISNULL(C.isobsolete, 0) = 0
              AND M.fk_acasessionid_from = ?
              AND ISNULL(E.isinternal, 0) = 0
              AND (ISNULL(W.maxmarks_th, 0) > 0 OR ISNULL(W.maxmarks_pr, 0) > 0)
              AND EXISTS (
                  SELECT 1 FROM SMS_StuCourseAllocation A
                  WHERE A.fk_courseid = C.pk_courseid AND A.fk_dgacasessionid = ?
              )
            ORDER BY C.pk_courseid
        """, [session_id, session_id])

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_external_user')
def get_students_for_external_user():
    session_id = request.args.get('session_id', '').strip()
    course_id = request.args.get('course_id', '').strip()

    if not session_id or not course_id:
        return jsonify({'error': 'Missing parameters'})

    ext_user = _get_logged_in_ext_examiner()
    exam_columns, exam_map_ids, formatted_students, alloc_ids, total_student_count, all_locked, deg_name, sem_name = _get_external_students_and_marks(
        session_id, course_id, loc_id=None if ext_user else session.get('selected_loc')
    )

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'degree_name': deg_name,
        'semester_name': sem_name,
        'student_count': total_student_count,
        'all_locked': all_locked,
        'is_blind': bool(ext_user)
    })


@examination_bp.route('/api/generate_marks_report_external_user')
def generate_marks_report_external_user():
    session_id = request.args.get('session_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    if not session_id or not course_id:
        return "Missing parameters", 400

    ext_user = _get_logged_in_ext_examiner()
    exam_columns, _, formatted_students, _, _, all_locked, deg_name, sem_name = _get_external_students_and_marks(
        session_id, course_id, loc_id=None if ext_user else session.get('selected_loc')
    )
    total_max = sum(float(c['max_val'] or 0) for c in exam_columns)
    report_students = [{
        'originalRollNo': s['encryptuniv'] or s['roll_no'],
        'enrollmentno': '' if ext_user else s['enrollmentno'],
        'fullname': (s['encryptuniv'] or 'Encrypted') if ext_user else s['fullname'],
        'marks': s['marks']
    } for s in formatted_students]

    sess_row = DB.fetch_one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'].strip() if sess_row and sess_row['sessionname'] else ''
    c_row = DB.fetch_one("SELECT coursecode, coursename, crhr_theory, crhr_practical FROM SMS_Course_Mst WHERE pk_courseid = ?", [course_id])

    course_info = {
        'session_name': sess_name,
        'semester_name': sem_name,
        'degree_name': deg_name,
        'dept_name': 'Controller of Examination',
        'instructor_name': ext_user['ExaminarName'] if ext_user else 'External Examiner',
        'course_code': c_row['coursecode'].strip() if c_row and c_row['coursecode'] else '',
        'course_name': c_row['coursename'].strip() if c_row and c_row['coursename'] else '',
        'crhr_theory': c_row['crhr_theory'] if c_row else 0,
        'crhr_practical': c_row['crhr_practical'] if c_row else 0,
        'total_max_marks': int(total_max) if float(total_max).is_integer() else total_max
    }
    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, all_locked)
