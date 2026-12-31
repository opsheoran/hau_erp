from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
from app.security import is_portal_admin
import json


def _get_pg_teacher_emp_id():
    user_id = session.get('user_id')
    if not user_id or is_portal_admin(user_id):
        return ''
    emp_id = (session.get('emp_id') or '').strip()
    if not emp_id:
        row = DB.fetch_one("SELECT TOP 1 fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
        emp_id = (row['fk_empId'] or '').strip() if row and row.get('fk_empId') else ''
    return emp_id


def _is_pg_course_assigned_to_teacher(emp_id, college_id, session_id, degree_id, course_id):
    if not emp_id:
        return True
    row = DB.fetch_one("""
        SELECT TOP 1 1 AS ok
        FROM SMS_TCourseAlloc_Mst tcam
        INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
        WHERE tcam.fk_employeeid = ?
          AND tcam.fk_sessionid = ?
          AND tcam.fk_collegeid = ?
          AND tcam.fk_degreeid = ?
          AND tcad.fk_courseid = ?
          AND ISNULL(tcad.Isactive, 1) = 1
    """, [emp_id, session_id, college_id, degree_id, course_id])
    return bool(row)


def _are_pg_allocs_assigned_to_teacher(emp_id, alloc_ids):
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
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        WHERE A.Pk_stucourseallocid IN ({ph})
          AND (
              NOT EXISTS (
                  SELECT 1 FROM SMS_TCourseAlloc_Mst tcam
                  INNER JOIN SMS_TCourseAlloc_Dtl tcad ON tcam.pk_tcourseallocid = tcad.fk_tcourseallocid
                  WHERE tcam.fk_employeeid = ?
                    AND tcam.fk_sessionid = A.fk_dgacasessionid
                    AND tcam.fk_collegeid = S.fk_collegeid
                    AND tcam.fk_degreeid = DC.fk_degreeid
                    AND tcad.fk_courseid = A.fk_courseid
                    AND ISNULL(tcad.Isactive, 1) = 1
              )
              OR (
                  (ISNULL(C.IsResearch, 0) = 1 OR C.coursecode LIKE '%599%' OR C.coursecode LIKE '%699%')
                  AND NOT EXISTS (
                      SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                      INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                      WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                      WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                  )
              )
          )
    """, clean_ids + [emp_id, emp_id, emp_id])
    return unauth is None


def _get_pg_colleges(loc_id=None, include_college_id=None):
    from .student_marks_entry_coe import _get_coe_colleges
    return _get_coe_colleges(loc_id if loc_id is not None else session.get('selected_loc'), include_college_id)


def _get_pg_degrees(college_id):
    if not college_id:
        return []
    return DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid as id, LTRIM(RTRIM(D.degreename)) as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE M.fk_CollegeId = ?
          AND D.fk_degreetypeid <> 3
          AND D.pk_degreeid NOT IN (26, 27)
          AND D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid
    """, [college_id])


def _get_pg_students_and_marks(college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id='', teacher_emp_id=''):
    course_row = DB.fetch_one("""
        SELECT pk_courseid, LTRIM(RTRIM(coursecode)) as coursecode, LTRIM(RTRIM(coursename)) as coursename,
               ISNULL(crhr_theory, 0) as crhr_theory, ISNULL(crhr_practical, 0) as crhr_practical,
               ISNULL(isNC, 0) as is_nc, ISNULL(IsResearch, 0) as is_research,
               ISNULL(Isdeficiency, 0) as is_deficiency
        FROM SMS_Course_Mst
        WHERE pk_courseid = ?
    """, [course_id])
    is_research = bool(course_row and course_row.get('is_research'))

    # Determine semester parity (Odd vs Even) based on selected class / Exam Config Regular semesters
    sem_ids = []
    if exam_config_id:
        # Match selected class's ExamType (R or C) inside this ExamConfig, or all Regular ('R') semesters
        cfg_rows = DB.fetch_all("""
            SELECT fk_semesterid, LTRIM(RTRIM(ISNULL(ExamType, 'R'))) as ExamType
            FROM SMS_ExamConfig_Dtl
            WHERE fk_exconfigid = ?
        """, [exam_config_id])
        selected_type = 'R'
        for r in cfg_rows:
            if str(r['fk_semesterid']) == str(class_id):
                selected_type = r['ExamType'] or 'R'
                break
        sem_ids = [r['fk_semesterid'] for r in cfg_rows if (r['ExamType'] or 'R') == selected_type]

    if not sem_ids:
        sem_row = DB.fetch_one("SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
        if sem_row and sem_row.get('semesterorder') is not None:
            mod_val = int(sem_row['semesterorder']) % 2
            sem_ids = [r['pk_semesterid'] for r in DB.fetch_all(
                "SELECT pk_semesterid FROM SMS_Semester_Mst WHERE semesterorder % 2 = ?", [mod_val]
            )]
        else:
            sem_ids = [int(class_id)]

    sem_ph = ','.join(['?'] * len(sem_ids))

    # Fetch exams configured for this PG/PhD course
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

    # Research / NC grade-only courses (e.g. AEC 599 BSMA): single Final Theory PG column with ResearchGradePoints + S/US grade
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

    # Fetch students across all matching Regular semesters in this Exam Config (e.g. Sem I + Sem III together in PG)
    rn_config_sql = "AND M.fk_exconfigid = ?" if exam_config_id else ""
    rn_params = [exam_config_id] if exam_config_id else []

    students = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid, S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
               SEM.semester_roman, SEM.semesterorder, DC.fk_semesterid,
               A.crhrth1, A.crhrpr1,
               RND.originalRollNo
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
        OUTER APPLY (
            SELECT TOP 1 D.originalRollNo, D.RollNumber
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            WHERE D.fk_sturegid = S.pk_sid
              AND M.fk_sessionid = A.fk_dgacasessionid
              AND M.fk_collegeid = S.fk_collegeid
              {rn_config_sql}
            ORDER BY D.pk_rollnodtlid DESC
        ) RND
        WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND S.fk_collegeid = ? AND DC.fk_semesterid IN ({sem_ph})
          AND ISNULL(S.IsRegCancel, 0) = 0
        ORDER BY S.fullname, S.enrollmentno
    """, rn_params + [course_id, session_id, degree_id, college_id] + sem_ids)

    # For 599 (M.Sc. Research) & 699 (Ph.D. Research), strictly filter to this guide's Major Advisees (non-admin)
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

    deg_row = DB.fetch_one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
    deg_name = deg_row['degreename'].strip() if deg_row and deg_row['degreename'] else ''

    # Build multi-semester summary rows (exact live format: Degree | Semester | Student Count)
    sem_counts = {}
    sem_order_map = {}
    for s in students:
        sr = (s.get('semester_roman') or '').strip()
        sem_counts[sr] = sem_counts.get(sr, 0) + 1
        sem_order_map[sr] = s.get('semesterorder') or 99
    summary_rows = [
        {'degree_name': deg_name, 'semester_name': sr, 'student_count': sem_counts[sr]}
        for sr in sorted(sem_counts.keys(), key=lambda x: sem_order_map.get(x, 99))
    ]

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
                if abs_char == 'N':
                    absent_code = 'N'
                elif abs_char == 'A' or is_abs_bit:
                    absent_code = 'A'
                else:
                    absent_code = '0'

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
            'semester_roman': (s.get('semester_roman') or '').strip(),
            'marks': s_marks,
            'is_locked': s_locked
        })

    all_locked = bool(has_any_mark_row and not any_unlocked and len(formatted_students) > 0)
    return exam_columns, exam_map_ids, formatted_students, alloc_ids, summary_rows, grades, all_locked, deg_name


@examination_bp.route('/student_marks_entry_pg_phd', methods=['GET', 'POST'])
@permission_required('Student Marks Entry(PG/PHD) By Teacher')
def student_marks_entry_pg_phd():
    if request.method == 'POST':
        action = request.form.get('action', '').strip().upper()

        if action in ['SAVE', 'SUBMIT']:
            try:
                user_id = session.get('user_id')
                emp_id = _get_pg_teacher_emp_id()
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                if emp_id and not _are_pg_allocs_assigned_to_teacher(emp_id, alloc_ids):
                    flash('Forbidden: You are not assigned to enter marks for one or more selected students.', 'danger')
                    return redirect(url_for('examination.student_marks_entry_pg_phd'))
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
                                        IsmarksfeedforPG_PHD = 1, fk_userid = ?, feeddate = GETDATE()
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
                                     isStudentMarksLocked, islocked, lock_date, IsmarksfeedforPG_PHD, fk_userid, feeddate)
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
                                        IsmarksfeedforPG_PHD = 1, fk_userid = ?, feeddate = GETDATE()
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
                                     IsmarksfeedforPG_PHD, fk_userid, feeddate)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, ?, GETDATE())
                                """, [
                                    alloc_id, emap_id, f_mark, int(round(f_max)),
                                    1 if is_absent else 0, absent_str,
                                    1 if is_submit else 0, 1 if is_submit else 0, 1 if is_submit else 0, user_id
                                ])
                            saved_cnt += 1

                if saved_cnt > 0:
                    flash(f'Marks {"submitted and locked" if is_submit else "saved"} successfully ({saved_cnt} entries).', 'success')
                else:
                    flash('No unlocked marks were modified.', 'info')
            except Exception:
                flash("Unable to save marks. Please verify the entered values and try again.", 'danger')

        return redirect(url_for(
            'examination.student_marks_entry_pg_phd',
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

    colleges = _get_pg_colleges(session.get('selected_loc'), filters.get('college_id'))
    if len(colleges) == 1 and not filters['college_id']:
        filters['college_id'] = str(colleges[0]['id'])

    degrees = _get_pg_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
    classes = []
    if filters['degree_id']:
        classes = DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semesterorder, fk_degreeyearid as year_id FROM SMS_Semester_Mst WHERE semesterorder <= 8 ORDER BY semesterorder")
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/student_marks_entry_pg_phd.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_degrees_for_pg_phd')
def get_degrees_for_pg_phd():
    college_id = request.args.get('college_id', '').strip()
    if not college_id:
        return jsonify([])
    return jsonify(_get_pg_degrees(college_id))


@examination_bp.route('/api/get_semesters_for_pg_phd')
def get_semesters_for_pg_phd():
    sems = DB.fetch_all("""
        SELECT pk_semesterid as id, semester_roman as name, semesterorder, fk_degreeyearid as year_id
        FROM SMS_Semester_Mst
        WHERE semesterorder <= 8
        ORDER BY semesterorder
    """)
    return jsonify(sems)


@examination_bp.route('/api/get_courses_for_marks_entry_pg_phd')
def get_courses_for_marks_entry_pg_phd():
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

    # Admin sees all PG/PhD courses for that college/session/degree/semester (exact live University Admin parity);
    # Non-admin teachers are scoped to their assigned courses in SMS_TCourseAlloc_Mst/Dtl if they have assignments.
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

    # Resolve all Regular/Back semesters matching the selected class inside this Exam Config
    # (exact parity with _get_pg_students_and_marks so PG/PhD Odd courses like STAT 602 BSMA
    # with Sem III students appear whether the teacher selects Class I or Class III!)
    sem_ids = []
    if exam_config_id:
        cfg_rows = DB.fetch_all("""
            SELECT fk_semesterid, LTRIM(RTRIM(ISNULL(ExamType, 'R'))) as ExamType
            FROM SMS_ExamConfig_Dtl
            WHERE fk_exconfigid = ?
        """, [exam_config_id])
        selected_type = 'R'
        for r in cfg_rows:
            if str(r['fk_semesterid']) == str(class_id):
                selected_type = r['ExamType'] or 'R'
                break
        sem_ids = [int(r['fk_semesterid']) for r in cfg_rows if (r['ExamType'] or 'R') == selected_type]

    if not sem_ids:
        sem_row = DB.fetch_one("SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
        if sem_row and sem_row.get('semesterorder') is not None:
            mod_val = int(sem_row['semesterorder']) % 2
            sem_ids = [int(r['pk_semesterid']) for r in DB.fetch_all(
                "SELECT pk_semesterid FROM SMS_Semester_Mst WHERE semesterorder % 2 = ?", [mod_val]
            )]
        else:
            sem_ids = [int(class_id)]

    sem_ph = ','.join(['?'] * len(sem_ids))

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
          AND DC.fk_semesterid IN ({sem_ph})
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND EXISTS (
              SELECT 1 FROM SMS_DgExamWei_WithCourse W
              INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
              WHERE W.fk_courseid = C.pk_courseid
                AND M.fk_acasessionid_from = A.fk_dgacasessionid
                AND M.fk_degreeid = DC.fk_degreeid
          )
          {teacher_filter}
        ORDER BY C.pk_courseid
    """, [session_id, degree_id, college_id] + sem_ids + extra_params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_marks_entry_pg_phd')
def get_students_for_marks_entry_pg_phd():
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

    exam_columns, exam_map_ids, formatted_students, alloc_ids, summary_rows, grades, all_locked, deg_name = _get_pg_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id=exam_config_id, teacher_emp_id=emp_id
    )

    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else ''

    return jsonify({
        'columns': exam_columns,
        'students': formatted_students,
        'alloc_ids': alloc_ids,
        'exam_map_ids': exam_map_ids,
        'degree_name': deg_name,
        'semester_name': sem_name,
        'student_count': len(formatted_students),
        'summary_rows': summary_rows,
        'grades': grades,
        'all_locked': all_locked
    })


@examination_bp.route('/api/generate_marks_report_pg_phd')
def generate_marks_report_pg_phd():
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

    exam_columns, _, formatted_students, _, _, _, all_locked, deg_name = _get_pg_students_and_marks(
        college_id, session_id, degree_id, class_id, year_id, course_id, exam_config_id=exam_config_id, teacher_emp_id=emp_id
    )

    total_max = sum(float(c['max_val'] or 0) for c in exam_columns)
    report_students = [{
        'originalRollNo': s['roll_no'],
        'enrollmentno': s['enrollmentno'],
        'fullname': s['fullname'],
        'marks': s['marks']
    } for s in formatted_students]

    sem_row = DB.fetch_one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [class_id])
    sem_name = sem_row['semester_roman'].strip() if sem_row and sem_row['semester_roman'] else ''
    sess_row = DB.fetch_one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'].strip() if sess_row and sess_row['sessionname'] else ''

    c_row = DB.fetch_one("""
        SELECT TOP 1 C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical,
               E.empname as instructor_name,
               LTRIM(RTRIM(ISNULL(DPT.description, ''))) as dept_name
        FROM SMS_Course_Mst C
        LEFT JOIN Department_Mst DPT ON DPT.pk_deptid = C.fk_DeptEmpid
        LEFT JOIN SMS_TCourseAlloc_Dtl TD ON C.pk_courseid = TD.fk_courseid
        LEFT JOIN SMS_TCourseAlloc_Mst TM ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
            AND TM.fk_sessionid = ? AND TM.fk_degreeid = ? AND TM.fk_collegeid = ?
        LEFT JOIN SAL_Employee_Mst E ON TM.fk_employeeid = E.pk_empid
        WHERE C.pk_courseid = ?
    """, [session_id, degree_id, college_id, course_id])

    instructor_name = ''
    if emp_id:
        er = DB.fetch_one("SELECT LTRIM(RTRIM(empname)) AS name FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id])
        instructor_name = (er['name'] if er and er.get('name') else '')
    if not instructor_name:
        instructor_name = c_row['instructor_name'] if c_row and c_row.get('instructor_name') else ''
    if not instructor_name:
        u_row = DB.fetch_one("SELECT name FROM UM_Users_Mst WHERE pk_userId = ?", [session.get('user_id')])
        instructor_name = u_row['name'] if u_row and u_row.get('name') else ''
    dept_name = (c_row['dept_name'].strip() if c_row and c_row.get('dept_name') else '') or 'Dean Office'

    course_info = {
        'session_name': sess_name,
        'semester_name': sem_name,
        'degree_name': deg_name,
        'dept_name': dept_name,
        'instructor_name': instructor_name,
        'course_code': c_row['coursecode'].strip() if c_row and c_row['coursecode'] else '',
        'course_name': c_row['coursename'].strip() if c_row and c_row['coursename'] else '',
        'crhr_theory': c_row['crhr_theory'] if c_row else 0,
        'crhr_practical': c_row['crhr_practical'] if c_row else 0,
        'total_max_marks': int(total_max) if float(total_max).is_integer() else total_max
    }

    from .marks_report import generate_internal_marks_report_pdf
    return generate_internal_marks_report_pdf(course_info, report_students, exam_columns, all_locked, is_pg_phd=True)
