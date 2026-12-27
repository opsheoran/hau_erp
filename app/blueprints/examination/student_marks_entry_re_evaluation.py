from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_branches, _get_coe_exams


def _get_all_college_degrees(college_id):
    if not college_id:
        return []
    return DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid as id, LTRIM(RTRIM(D.degreename)) as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE M.fk_CollegeId = ? AND D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid
    """, [college_id])


@examination_bp.route('/api/get_all_degrees_for_college')
def get_all_degrees_for_college():
    college_id = request.args.get('college_id', '').strip()
    if not college_id:
        return jsonify([])
    return jsonify(_get_all_college_degrees(college_id))


@examination_bp.route('/student_marks_entry_re_evaluation', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(Re-Evaluation)')
def student_marks_entry_re_evaluation():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()
        user_id = session.get('user_id')

        if action == 'UNLOCK':
            try:
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                unlocked_cnt = 0
                for alloc_id in alloc_ids:
                    for emap_id in exam_map_ids:
                        existing = DB.fetch_one("""
                            SELECT Pk_Stumarksdtlid, marks_obt, maxmarks, fk_gradeid, isabsentt, absentt, minmarks
                            FROM SMS_StuExamMarks_Dtl
                            WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                        """, [alloc_id, emap_id])
                        if existing:
                            # Archive original marks in sms_stuexammarks_dtl_reval if not already recorded
                            reval_exists = DB.fetch_one("""
                                SELECT Pk_Stumarksdtlid FROM sms_stuexammarks_dtl_reval
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                            if not reval_exists:
                                DB.execute("""
                                    INSERT INTO sms_stuexammarks_dtl_reval
                                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks, fk_gradeid,
                                     isabsentt, absentt, islocked, fk_userid, feeddate, minmarks, Ismarksfeed)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, GETDATE(), ?, 1)
                                """, [
                                    alloc_id, emap_id, existing['marks_obt'], existing['maxmarks'],
                                    existing['fk_gradeid'], existing['isabsentt'], existing['absentt'],
                                    user_id, existing['minmarks']
                                ])
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Dtl
                                SET islocked = 0, isStudentMarksLocked = 0,
                                    islockedbyHOD = 0, islockedbyCOE = 0, islockedbyRegistrar = 0,
                                    IsApprovedByHOD = 0, IsApprovedByCOE = 0, IsApprovedByRegistrar = 0
                                WHERE Pk_Stumarksdtlid = ?
                            """, [existing['Pk_Stumarksdtlid']])
                            unlocked_cnt += 1
                flash(f'Re-Evaluation marks unlocked successfully ({unlocked_cnt} entries). You can now edit and save.', 'success')
            except Exception:
                flash("Unable to unlock marks. Please try again.", 'danger')

        elif action in ['SAVE', 'SUBMIT']:
            try:
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                is_submit = (action == 'SUBMIT')
                saved_cnt = 0

                for alloc_id in alloc_ids:
                    for emap_id in exam_map_ids:
                        mark_val = (request.form.get(f"marks_{alloc_id}_{emap_id}") or '').strip()
                        absent_code = (request.form.get(f"absent_{alloc_id}_{emap_id}") or '0').strip().upper()
                        max_val = (request.form.get(f"max_{alloc_id}_{emap_id}") or '0').strip()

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

                            # Save to sms_stuexammarks_dtl_reval (re-evaluation audit/approval table)
                            rev = DB.fetch_one("""
                                SELECT Pk_Stumarksdtlid FROM sms_stuexammarks_dtl_reval
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                            if rev:
                                DB.execute("""
                                    UPDATE sms_stuexammarks_dtl_reval
                                    SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                                        isStudentMarksLocked = ?, islocked = ?,
                                        lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                        fk_userid = ?, feeddate = GETDATE(), Ismarksfeed = 1
                                    WHERE Pk_Stumarksdtlid = ?
                                """, [
                                    f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0,
                                    user_id, rev['Pk_Stumarksdtlid']
                                ])
                            else:
                                DB.execute("""
                                    INSERT INTO sms_stuexammarks_dtl_reval
                                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks, isabsentt, absentt,
                                     isStudentMarksLocked, islocked, lock_date, fk_userid, feeddate, Ismarksfeed)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, ?, GETDATE(), 1)
                                """, [
                                    alloc_id, emap_id, f_mark, int(round(f_max)),
                                    1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0, user_id
                                ])

                            # Also update main SMS_StuExamMarks_Dtl with IsRe_EvalSaved = 1
                            existing = DB.fetch_one("""
                                SELECT Pk_Stumarksdtlid FROM SMS_StuExamMarks_Dtl
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                            if existing:
                                DB.execute("""
                                    UPDATE SMS_StuExamMarks_Dtl
                                    SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                                        isStudentMarksLocked = ?, islocked = ?,
                                        lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                        IsRe_EvalSaved = 1, fk_userid = ?, feeddate = GETDATE()
                                    WHERE Pk_Stumarksdtlid = ?
                                """, [
                                    f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0,
                                    user_id, existing['Pk_Stumarksdtlid']
                                ])
                            else:
                                DB.execute("""
                                    INSERT INTO SMS_StuExamMarks_Dtl
                                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks, isabsentt, absentt,
                                     isStudentMarksLocked, islocked, lock_date, IsRe_EvalSaved, fk_userid, feeddate)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, ?, GETDATE())
                                """, [
                                    alloc_id, emap_id, f_mark, int(round(f_max)),
                                    1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0, user_id
                                ])
                            saved_cnt += 1

                if saved_cnt > 0:
                    flash(f'Re-Evaluation marks {"submitted and locked" if is_submit else "saved"} successfully ({saved_cnt} entries).', 'success')
                else:
                    flash('No marks were modified.', 'info')
            except Exception:
                flash("Unable to save Re-Evaluation marks. Please verify the entered values and try again.", 'danger')

        return redirect(url_for(
            'examination.student_marks_entry_re_evaluation',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            class_id=request.form.get('class_id', ''),
            department_id=request.form.get('department_id', ''),
            year_id=request.form.get('year_id', ''),
            exam_config_id=request.form.get('exam_config_id', ''),
            course_id=request.form.get('course_id', ''),
            exam_type=request.form.get('ddlExamType', '1')
        ))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'class_id': request.args.get('class_id', ''),
        'department_id': request.args.get('department_id', ''),
        'year_id': request.args.get('year_id', ''),
        'exam_config_id': request.args.get('exam_config_id', ''),
        'course_id': request.args.get('course_id', ''),
        'exam_type': request.args.get('exam_type', '1')
    }

    degrees = _get_all_college_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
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
        'departments': branches,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_re_evaluation.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_courses_for_re_evaluation')
def get_courses_for_re_evaluation():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id]):
        return jsonify({'error': 'Missing required parameters.'})

    branch_sql = " AND S.fk_branchid = ?" if department_id else ""
    branch_params = [department_id] if department_id else []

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
          AND ISNULL(A.IsRe_Evaluation, 0) = 1
          AND SF.sessionorder <= CUR.sessionorder
          AND (ST.pk_sessionid IS NULL OR ST.sessionorder >= CUR.sessionorder)
          {branch_sql}
        ORDER BY C.pk_courseid
    """, [session_id, degree_id, college_id, class_id, year_id] + branch_params)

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
              AND ISNULL(A.IsRe_Evaluation, 0) = 1
              {branch_sql}
            ORDER BY C.pk_courseid
        """, [session_id, degree_id, college_id, class_id, year_id] + branch_params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_re_evaluation')
def get_students_for_re_evaluation():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()
    exam_type = request.args.get('exam_type', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    exams = _get_coe_exams(course_id, session_id, degree_id, exam_type)
    exam_columns = []
    exam_map_ids = []
    for ex in exams:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        if float(max_val or 0) > 0:
            mv = int(max_val) if float(max_val).is_integer() else float(max_val)
            exam_columns.append({'id': ex['pk_dgexammapid'], 'name': ex['exam'], 'max_val': mv})
            exam_map_ids.append(ex['pk_dgexammapid'])

    branch_sql = " AND S.fk_branchid = ?" if department_id else ""
    branch_params = [department_id] if department_id else []
    rn_cfg_sql = "AND M.fk_exconfigid = ?" if exam_config_id else ""
    rn_params = [exam_config_id] if exam_config_id else []

    students = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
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
              AND M.fk_collegeid = S.fk_collegeid
              {rn_cfg_sql}
            ORDER BY D.pk_rollnodtlid DESC
        ) RND
        WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(A.IsRe_Evaluation, 0) = 1
          {branch_sql}
        ORDER BY RND.encryptuniv, RND.originalRollNo, S.enrollmentno
    """, rn_params + [course_id, session_id, degree_id, college_id, class_id, year_id] + branch_params)

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    marks = []
    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        marks = DB.fetch_all(f"""
            SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                   isabsentt, LTRIM(RTRIM(ISNULL(absentt, ''))) as absentt,
                   isStudentMarksLocked, islocked, islockedbyHOD,
                   IsApprovedByHOD, IsApprovedByCOE, IsApprovedByRegistrar
            FROM SMS_StuExamMarks_Dtl
            WHERE fk_stucourseallocid IN ({ph})
        """, alloc_ids)

    marks_by_alloc = {}
    for m in marks:
        marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(m['fk_dgexammapid'])] = m

    formatted_students = []
    any_unlocked = False
    has_any_mark_row = False

    for s in students:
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
                absent_code = 'N' if abs_char == 'N' else ('A' if (abs_char == 'A' or is_abs_bit) else '0')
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
                s_marks[cid_str] = {'val': val_str, 'absent': absent_code != '0', 'absent_code': absent_code, 'locked': col_locked}
            else:
                any_unlocked = True
                s_marks[cid_str] = {'val': '', 'absent': False, 'absent_code': '0', 'locked': False}

        formatted_students.append({
            'alloc_id': s['Pk_stucourseallocid'],
            'enrollmentno': (s.get('enrollmentno') or s.get('AdmissionNo') or '').strip(),
            'fullname': (s.get('fullname') or '').strip(),
            'roll_no': (s.get('originalRollNo') or '').strip(),
            'encryptuniv': (s.get('encryptuniv') or '').strip(),
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'student_count': len(formatted_students),
        'all_locked': all_locked
    })
