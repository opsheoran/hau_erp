from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
from app.security import is_portal_admin
import json
from .student_marks_entry_coe import _get_coe_colleges
from .student_marks_entry_pg_phd import (
    _get_pg_degrees, _get_pg_teacher_emp_id,
    _is_pg_course_assigned_to_teacher, _are_pg_allocs_assigned_to_teacher,
)


def _get_igrade_students_and_marks(college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id='', teacher_emp_id=''):
    course_row = DB.fetch_one("""
        SELECT pk_courseid, LTRIM(RTRIM(coursecode)) as coursecode, LTRIM(RTRIM(coursename)) as coursename,
               ISNULL(crhr_theory, 0) as crhr_theory, ISNULL(crhr_practical, 0) as crhr_practical,
               ISNULL(isNC, 0) as is_nc, ISNULL(IsResearch, 0) as is_research,
               ISNULL(Isdeficiency, 0) as is_deficiency
        FROM SMS_Course_Mst
        WHERE pk_courseid = ?
    """, [course_id])
    is_research = bool(course_row and course_row.get('is_research'))

    exams_raw = DB.fetch_all("""
        SELECT DISTINCT M.pk_dgexammapid, E.pk_examid, LTRIM(RTRIM(E.exam)) as exam,
               ISNULL(W.maxmarks_th, 0) as maxmarks_th, ISNULL(W.maxmarks_pr, 0) as maxmarks_pr,
               E.istheory, E.ispractical, E.isinternal, E.examorder
        FROM SMS_DgExamWei_WithCourse W
        INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
          AND ISNULL(E.isinternal, 0) = 1
        ORDER BY E.examorder, M.pk_dgexammapid
    """, [course_id, session_id, degree_id])

    exam_columns = []
    exam_map_ids = []
    for ex in exams_raw:
        max_val = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
        if float(max_val or 0) > 0:
            mv = int(max_val) if float(max_val).is_integer() else float(max_val)
            exam_columns.append({
                'id': ex['pk_dgexammapid'],
                'name': ex['exam'],
                'max_val': mv,
                'is_grade_only': False
            })
            exam_map_ids.append(ex['pk_dgexammapid'])

    is_grade_only_course = is_research or (len(exam_columns) == 0 and len(exams_raw) > 0)
    if is_grade_only_course and len(exam_columns) == 0:
        final_ex = None
        for ex in exams_raw:
            if ex['pk_examid'] == 15 or 'final' in (ex['exam'] or '').lower():
                final_ex = ex
                break
        if not final_ex and exams_raw:
            final_ex = exams_raw[-1]
        if final_ex:
            exam_columns.append({
                'id': final_ex['pk_dgexammapid'],
                'name': final_ex['exam'],
                'max_val': 0,
                'is_grade_only': True
            })
            exam_map_ids.append(final_ex['pk_dgexammapid'])

    grades = DB.fetch_all("SELECT pk_marksgradeid as id, LTRIM(RTRIM(marksgrade)) as name FROM SMS_MarksGrade_Mst ORDER BY gradeorder")

    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
    cfg_params = [exam_config_id] if exam_config_id else []

    students = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
               A.crhrth1, A.crhrpr1,
               RND.originalRollNo
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        OUTER APPLY (
            SELECT TOP 1 D.originalRollNo
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            WHERE D.fk_sturegid = S.pk_sid AND M.fk_collegeid = S.fk_collegeid
            ORDER BY CASE WHEN M.fk_sessionid = A.fk_dgacasessionid AND M.fk_exconfigid = A.fk_exconfigid THEN 0
                          WHEN M.fk_sessionid = A.fk_dgacasessionid THEN 1 ELSE 2 END,
                     D.pk_rollnodtlid DESC
        ) RND
        WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          {cfg_sql}
          AND (
              ISNULL(A.Is_Igrade, 0) = 1
              OR EXISTS (
                  SELECT 1 FROM SMS_Igrade_Mst IG
                  WHERE IG.fk_Stid = A.fk_sturegid AND IG.fk_courseid = A.fk_courseid
                    AND IG.fk_sessionid = A.fk_dgacasessionid
                    AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
                    AND ISNULL(IG.Is_finalApproved, 0) = 1
              )
          )
        ORDER BY S.fullname, S.enrollmentno
    """, [course_id, session_id, degree_id, college_id, class_id, year_id] + cfg_params)

    # For 599 (M.Sc. Research) & 699 (Ph.D. Research), strictly filter to this guide's Major Advisees
    if teacher_emp_id:
        from app.models.smart_desk import SmartDeskModel
        if SmartDeskModel.is_research_guide_course(course_row['coursecode'] if course_row else '', is_research):
            adv_sids = SmartDeskModel.get_advisor_student_ids(teacher_emp_id)
            students = [s for s in students if int(s['pk_sid']) in adv_sids]

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    marks = []
    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        marks = DB.fetch_all(f"""
            SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                   fk_gradeid, ResearchGradePoints,
                   isabsentt, LTRIM(RTRIM(ISNULL(absentt, ''))) as absentt,
                   isStudentMarksLocked, islocked, islockedbyHOD,
                   IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar
            FROM SMS_StuExamMarks_Dtl
            WHERE fk_stucourseallocid IN ({ph})
        """, alloc_ids)

    marks_by_alloc = {}
    for m in marks:
        marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(m['fk_dgexammapid'])] = m

    def_th = int(course_row['crhr_theory']) if course_row else 0
    def_pr = int(course_row['crhr_practical']) if course_row else 0

    formatted_students = []
    any_unlocked = False
    has_any_mark_row = False

    for s in students:
        cr_th = int(s['crhrth1']) if s.get('crhrth1') is not None else def_th
        cr_pr = int(s['crhrpr1']) if s.get('crhrpr1') is not None else def_pr
        enr_no = (s.get('enrollmentno') or s.get('AdmissionNo') or '').strip()
        roll_no = (s.get('originalRollNo') or '').strip()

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
                    m.get('IsApprovedByDeanPGS') or m.get('IsApprovedByCOE') or
                    m.get('IsApprovedByRegistrar')
                )
                if col_locked:
                    s_locked = True
                else:
                    any_unlocked = True

                if col['is_grade_only']:
                    rgp = m.get('ResearchGradePoints')
                    val_str = str(int(rgp)) if rgp is not None else str(cr_th)
                else:
                    val_raw = m.get('marks_obt')
                    val_str = ''
                    if val_raw is not None and absent_code == '0':
                        fv = float(val_raw)
                        val_str = str(int(fv)) if fv.is_integer() else f"{fv:.2f}".rstrip('0').rstrip('.')

                s_marks[cid_str] = {
                    'val': val_str,
                    'absent': absent_code != '0',
                    'absent_code': absent_code,
                    'grade_id': str(m['fk_gradeid']) if m.get('fk_gradeid') else '1',
                    'locked': col_locked
                }
            else:
                any_unlocked = True
                s_marks[cid_str] = {
                    'val': str(cr_th) if col['is_grade_only'] else '',
                    'absent': False,
                    'absent_code': '0',
                    'grade_id': '1',
                    'locked': False
                }

        formatted_students.append({
            'alloc_id': s['Pk_stucourseallocid'],
            'enrollmentno': enr_no,
            'fullname': (s.get('fullname') or '').strip(),
            'roll_no': roll_no,
            'crhr_label': f"({cr_th}+{cr_pr})",
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    return exam_columns, exam_map_ids, formatted_students, alloc_ids, grades, all_locked


@examination_bp.route('/student_marks_entry_igrade', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(Igrade)')
def student_marks_entry_igrade():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()
        user_id = session.get('user_id')

        if action == 'UNLOCK':
            try:
                emp_id = _get_pg_teacher_emp_id()
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                if emp_id and not _are_pg_allocs_assigned_to_teacher(emp_id, alloc_ids):
                    flash('Forbidden: You are not assigned to unlock marks for one or more selected students.', 'danger')
                    return redirect(url_for('examination.student_marks_entry_igrade'))
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                unlocked_cnt = 0
                for alloc_id in alloc_ids:
                    for emap_id in exam_map_ids:
                        existing = DB.fetch_one("""
                            SELECT Pk_Stumarksdtlid FROM SMS_StuExamMarks_Dtl
                            WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                        """, [alloc_id, emap_id])
                        if existing:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Dtl
                                SET islocked = 0, isStudentMarksLocked = 0,
                                    islockedbyHOD = 0, IsApprovedByHOD = 0,
                                    IsApprovedByDeanPGS = 0, IsApprovedByCOE = 0, IsApprovedByRegistrar = 0
                                WHERE Pk_Stumarksdtlid = ?
                            """, [existing['Pk_Stumarksdtlid']])
                            unlocked_cnt += 1
                flash(f'I-Grade marks unlocked successfully ({unlocked_cnt} entries). You can now edit and save.', 'success')
            except Exception:
                flash("Unable to unlock marks. Please try again.", 'danger')

        elif action in ['SAVE', 'SUBMIT']:
            try:
                emp_id = _get_pg_teacher_emp_id()
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                if emp_id and not _are_pg_allocs_assigned_to_teacher(emp_id, alloc_ids):
                    flash('Forbidden: You are not assigned to enter marks for one or more selected students.', 'danger')
                    return redirect(url_for('examination.student_marks_entry_igrade'))
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                is_submit = (action == 'SUBMIT')
                saved_cnt = 0

                for alloc_id in alloc_ids:
                    for emap_id in exam_map_ids:
                        mark_val = (request.form.get(f"marks_{alloc_id}_{emap_id}") or '').strip()
                        absent_code = (request.form.get(f"absent_{alloc_id}_{emap_id}") or '0').strip().upper()
                        max_val = (request.form.get(f"max_{alloc_id}_{emap_id}") or '0').strip()
                        grade_val = (request.form.get(f"grade_{alloc_id}_{emap_id}") or '').strip()
                        is_grade_only = request.form.get(f"isgrade_{alloc_id}_{emap_id}") == '1'

                        is_absent = absent_code in ('A', 'N', '1')
                        absent_str = 'N' if absent_code == 'N' else ('A' if is_absent else None)

                        existing = DB.fetch_one("""
                            SELECT Pk_Stumarksdtlid, islocked, isStudentMarksLocked,
                                   islockedbyHOD, IsApprovedByHOD, IsApprovedByDeanPGS,
                                   IsApprovedByCOE, IsApprovedByRegistrar
                            FROM SMS_StuExamMarks_Dtl
                            WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                        """, [alloc_id, emap_id])

                        if existing and any(bool(existing.get(k)) for k in (
                            'islocked', 'isStudentMarksLocked', 'islockedbyHOD',
                            'IsApprovedByHOD', 'IsApprovedByDeanPGS', 'IsApprovedByCOE', 'IsApprovedByRegistrar'
                        )):
                            continue

                        if is_grade_only:
                            rgp = int(float(mark_val)) if mark_val and not is_absent else 0
                            gid = int(grade_val) if grade_val.isdigit() else 1
                            if existing:
                                DB.execute("""
                                    UPDATE SMS_StuExamMarks_Dtl
                                    SET marks_obt = 0, maxmarks = 0, fk_gradeid = ?, ResearchGradePoints = ?,
                                        isabsentt = ?, absentt = ?, isStudentMarksLocked = ?, islocked = ?,
                                        lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                        Is_IgradeMarksFeed = 1, fk_userid = ?, feeddate = GETDATE()
                                    WHERE Pk_Stumarksdtlid = ?
                                """, [
                                    gid, rgp, 1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0,
                                    user_id, existing['Pk_Stumarksdtlid']
                                ])
                            else:
                                DB.execute("""
                                    INSERT INTO SMS_StuExamMarks_Dtl
                                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                                     fk_gradeid, ResearchGradePoints, isabsentt, absentt,
                                     isStudentMarksLocked, islocked, lock_date, Is_IgradeMarksFeed, fk_userid, feeddate)
                                    VALUES (?, ?, 0, 0, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, ?, GETDATE())
                                """, [
                                    alloc_id, emap_id, gid, rgp, 1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0, user_id
                                ])
                            saved_cnt += 1
                            continue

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

                            if existing:
                                DB.execute("""
                                    UPDATE SMS_StuExamMarks_Dtl
                                    SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                                        isStudentMarksLocked = ?, islocked = ?,
                                        lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                        Is_IgradeMarksFeed = 1, fk_userid = ?, feeddate = GETDATE()
                                    WHERE Pk_Stumarksdtlid = ?
                                """, [
                                    f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0,
                                    user_id, existing['Pk_Stumarksdtlid']
                                ])
                            else:
                                DB.execute("""
                                    INSERT INTO SMS_StuExamMarks_Dtl
                                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                                     isabsentt, absentt, isStudentMarksLocked, islocked, lock_date,
                                     Is_IgradeMarksFeed, fk_userid, feeddate)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, ?, GETDATE())
                                """, [
                                    alloc_id, emap_id, f_mark, int(round(f_max)),
                                    1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0, user_id
                                ])
                            saved_cnt += 1

                if saved_cnt > 0:
                    flash(f'I-Grade marks {"submitted and locked" if is_submit else "saved"} successfully ({saved_cnt} entries).', 'success')
                else:
                    flash('No unlocked marks were modified.', 'info')
            except Exception:
                flash("Unable to save I-Grade marks. Please verify entered values and try again.", 'danger')

        return redirect(url_for(
            'examination.student_marks_entry_igrade',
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

    degrees = _get_pg_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
    classes = []
    if filters['degree_id']:
        classes = DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semesterorder, fk_degreeyearid as year_id FROM SMS_Semester_Mst WHERE semesterorder <= 8 ORDER BY semesterorder")
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc')),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_igrade.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_courses_for_marks_entry_igrade')
def get_courses_for_marks_entry_igrade():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id]):
        return jsonify({'error': 'Missing required parameters.'})

    user_id = session.get('user_id')
    is_admin = is_portal_admin(user_id)
    teacher_filter = ""
    extra_params = []
    if not is_admin:
        emp_row = DB.fetch_one("SELECT TOP 1 fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
        emp_id = (emp_row['fk_empId'] or '').strip() if emp_row and emp_row.get('fk_empId') else ''
        if emp_id:
            teacher_filter = """
                AND EXISTS (
                    SELECT 1 FROM SMS_TCourseAlloc_Mst tcam
                    INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
                    WHERE tcam.fk_sessionid = A.fk_dgacasessionid
                      AND tcam.fk_collegeid = S.fk_collegeid
                      AND tcam.fk_degreeid = DC.fk_degreeid
                      AND tcad.fk_courseid = C.pk_courseid
                      AND ISNULL(tcad.Isactive, 1) = 1
                      AND tcam.fk_employeeid = ?
                )
                AND (
                    NOT (ISNULL(C.IsResearch, 0) = 1 OR C.coursecode LIKE '%599%' OR C.coursecode LIKE '%699%')
                    OR EXISTS (
                        SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                        INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                        WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                    )
                    OR EXISTS (
                        SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                        WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                    )
                )
            """
            extra_params = [emp_id, emp_id, emp_id]

    courses = DB.fetch_all(f"""
        SELECT DISTINCT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
               ISNULL(C.crhr_theory, 0) as crhr_theory,
               ISNULL(C.crhr_practical, 0) as crhr_practical,
               ISNULL(C.isNC, 0) as is_nc,
               ISNULL(C.IsResearch, 0) as is_research,
               ISNULL(C.Isdeficiency, 0) as is_deficiency
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND A.fk_exconfigid = ?
          AND (
              ISNULL(A.Is_Igrade, 0) = 1
              OR EXISTS (
                  SELECT 1 FROM SMS_Igrade_Mst IG
                  WHERE IG.fk_Stid = A.fk_sturegid AND IG.fk_courseid = A.fk_courseid
                    AND IG.fk_sessionid = A.fk_dgacasessionid
                    AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
                    AND ISNULL(IG.Is_finalApproved, 0) = 1
              )
          )
          {teacher_filter}
        ORDER BY C.pk_courseid
    """, [session_id, degree_id, college_id, class_id, year_id, exam_config_id] + extra_params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_marks_entry_igrade')
def get_students_for_marks_entry_igrade():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    emp_id = _get_pg_teacher_emp_id()
    if emp_id and not _is_pg_course_assigned_to_teacher(emp_id, college_id, session_id, degree_id, course_id):
        return jsonify({'error': 'Forbidden: You are not assigned to this course.'}), 403

    exam_columns, exam_map_ids, formatted_students, alloc_ids, grades, all_locked = _get_igrade_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id=exam_config_id, teacher_emp_id=emp_id
    )

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'grades': grades,
        'student_count': len(formatted_students),
        'all_locked': all_locked
    })


@examination_bp.route('/api/generate_marks_report_igrade')
def generate_marks_report_igrade():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return "Missing parameters", 400

    emp_id = _get_pg_teacher_emp_id()
    if emp_id and not _is_pg_course_assigned_to_teacher(emp_id, college_id, session_id, degree_id, course_id):
        return "Forbidden: You are not assigned to this course.", 403

    exam_columns, _, formatted_students, _, _, all_locked = _get_igrade_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id=exam_config_id, teacher_emp_id=emp_id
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

    course_info = {
        'session_name': sess_name,
        'semester_name': sem_name,
        'degree_name': deg_name,
        'dept_name': 'Dean Office',
        'instructor_name': c_row['instructor_name'] if c_row and c_row.get('instructor_name') else '',
        'course_code': c_row['coursecode'].strip() if c_row and c_row['coursecode'] else '',
        'course_name': c_row['coursename'].strip() if c_row and c_row['coursename'] else '',
        'crhr_theory': c_row['crhr_theory'] if c_row else 0,
        'crhr_practical': c_row['crhr_practical'] if c_row else 0,
        'total_max_marks': int(total_max) if float(total_max).is_integer() else total_max
    }

    from .marks_report import generate_internal_marks_report_pdf
    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, all_locked, is_pg_phd=True)
