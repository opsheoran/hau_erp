from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
from .student_marks_entry_supplementary import _get_ug_only_degrees


def _build_reg_category_sql(exam_category):
    cat = str(exam_category or '1')
    if cat == '2':
        return " AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"
    if cat == '3':
        return " AND ISNULL(A.IsRevised, 0) = 1"
    return " AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0"


@examination_bp.route('/registrar_approval', methods=['GET', 'POST'])
@permission_required('Registrar Approval')
def registrar_approval():
    if request.method == 'POST':
        action = (request.form.get('btnAction') or request.form.get('action') or '').strip().upper()
        if action == 'APPROVE & SUBMIT':
            try:
                user_id = session.get('user_id')
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                is_grade_only = request.form.get('is_grade_only') == '1'

                if not alloc_ids or not exam_map_ids:
                    flash('No student marks records found to approve.', 'warning')
                else:
                    updated_cnt = 0
                    for alloc_id in alloc_ids:
                        for emap_id in exam_map_ids:
                            status_val = request.form.get(f"status_{alloc_id}_{emap_id}", '0').strip().upper()
                            is_absent = status_val in ('A', 'N')
                            absent_str = status_val if is_absent else None

                            if is_grade_only:
                                grade_val = request.form.get(f"grade_{alloc_id}_{emap_id}", '').strip()
                                gid = int(grade_val) if (grade_val.isdigit() and not is_absent) else None
                                DB.execute("""
                                    UPDATE SMS_StuExamMarks_Dtl
                                    SET marks_obt = 0, maxmarks = 0, fk_gradeid = ?,
                                        isabsentt = ?, absentt = ?,
                                        IsApprovedByRegistrar = 1, islockedbyRegistrar = 1,
                                        fk_userid = ?, feeddate = GETDATE()
                                    WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                """, [gid, 1 if is_absent else 0, absent_str, user_id, alloc_id, emap_id])
                                updated_cnt += 1
                            else:
                                mark_val = request.form.get(f"marks_{alloc_id}_{emap_id}", '').strip()
                                max_val = request.form.get(f"max_{alloc_id}_{emap_id}", '0').strip()
                                if is_absent:
                                    mark_val = '0'
                                if mark_val != '':
                                    try:
                                        f_mark = float(mark_val)
                                        f_max = float(max_val or 0)
                                        if f_max > 0 and (f_mark < 0 or f_mark > f_max):
                                            flash(f"Marks ({mark_val}) cannot exceed {max_val} for allocation {alloc_id}.", "danger")
                                            continue
                                    except ValueError:
                                        flash(f"Invalid marks format for allocation {alloc_id}.", "danger")
                                        continue
                                    DB.execute("""
                                        UPDATE SMS_StuExamMarks_Dtl
                                        SET marks_obt = ?, isabsentt = ?, absentt = ?,
                                            IsApprovedByRegistrar = 1, islockedbyRegistrar = 1,
                                            fk_userid = ?, feeddate = GETDATE()
                                        WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                    """, [f_mark, 1 if is_absent else 0, absent_str, user_id, alloc_id, emap_id])
                                    updated_cnt += 1

                    if updated_cnt > 0:
                        flash(f'Marks approved successfully by Registrar ({updated_cnt} entries).', 'success')
                    else:
                        flash('No marks entries were updated.', 'info')
            except Exception:
                flash('Unable to approve marks. Please verify the entered values and try again.', 'danger')

        elif action == 'UNLOCK':
            try:
                alloc_ids = json.loads(request.form.get('alloc_ids') or '[]')
                exam_map_ids = json.loads(request.form.get('exam_map_ids') or '[]')
                if not alloc_ids or not exam_map_ids:
                    flash('No marks records found to unlock.', 'warning')
                else:
                    for alloc_id in alloc_ids:
                        for emap_id in exam_map_ids:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Dtl
                                SET IsApprovedByRegistrar = NULL, islockedbyRegistrar = NULL,
                                    IsApprovedByCOE = NULL, islockedbyCOE = NULL,
                                    IsApprovedByHOD = NULL, islockedbyHOD = NULL,
                                    islocked = NULL, isStudentMarksLocked = NULL
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                    flash('Marks unlocked successfully. Please submit the marks again at Teacher, HOD, COE and Registrar level.', 'success')
            except Exception:
                flash('Unable to unlock marks. Please try again.', 'danger')
        else:
            flash('No valid approval action submitted.', 'warning')

        return redirect(url_for(
            'examination.registrar_approval',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            class_id=request.form.get('class_id', ''),
            department_id=request.form.get('department_id', ''),
            year_id=request.form.get('year_id', ''),
            exam_config_id=request.form.get('exam_config_id', ''),
            exam_category=request.form.get('exam_category', '1'),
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
        'exam_category': request.args.get('exam_category', '1'),
        'course_id': request.args.get('course_id', '')
    }

    degrees = _get_ug_only_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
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
    branches = _get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else []
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc'), filters['college_id']),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'branches': branches,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs
    }

    return render_template('examination/registrar_approval_form.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_registrar_courses')
def get_registrar_courses():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    department_id = request.args.get('department_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, year_id, exam_config_id]):
        return jsonify({'error': 'Please select all required fields.'})

    cat_sql = _build_reg_category_sql(exam_category)
    branch_sql = " AND S.fk_branchid = ?" if department_id else ""
    params = [session_id, degree_id, college_id, class_id, year_id, exam_config_id]
    if department_id:
        params.append(department_id)
    params.extend([session_id, degree_id])

    # Live SMS_Registrar_ApprovalForm.aspx lists UG Internal-only / Non-External / NC / Activity courses
    # (e.g., NCC, CCA, NSS, TUT 101 in Class I) that have teacher-locked & HOD-locked internal marks.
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
        INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ? AND A.fk_exconfigid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(D.islocked, 0) = 1
          AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
          AND ISNULL(E.isinternal, 0) = 1
          {cat_sql} {branch_sql}
          AND (
              ISNULL(C.isNC, 0) = 1
              OR NOT EXISTS (
                  SELECT 1 FROM SMS_DgExamWei_WithCourse W2
                  INNER JOIN SMS_DgExam_Mst M2 ON W2.fk_dgexammapid = M2.pk_dgexammapid
                  INNER JOIN SMS_Exam_Mst E2 ON M2.fk_examid = E2.pk_examid
                  WHERE W2.fk_courseid = C.pk_courseid AND M2.fk_acasessionid_from = ? AND M2.fk_degreeid = ?
                    AND ISNULL(E2.isinternal, 0) = 0
                    AND (ISNULL(W2.maxmarks_th, 0) > 0 OR ISNULL(W2.maxmarks_pr, 0) > 0)
              )
          )
        ORDER BY C.pk_courseid
    """, params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_registrar_approval')
def get_students_for_registrar_approval():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    course_id = request.args.get('course_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, class_id, course_id, year_id]):
        return jsonify({'error': 'Missing parameters'})

    course_row = DB.fetch_one("""
        SELECT pk_courseid, ISNULL(isNC, 0) as is_nc, ISNULL(crhr_theory, 0) as crhr_theory,
               ISNULL(crhr_practical, 0) as crhr_practical
        FROM SMS_Course_Mst WHERE pk_courseid = ?
    """, [course_id])

    cat_sql = _build_reg_category_sql(exam_category)
    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
    branch_sql = " AND S.fk_branchid = ?" if department_id else ""
    params = [course_id, session_id, degree_id, college_id, class_id, year_id]
    if exam_config_id:
        params.append(exam_config_id)
    if department_id:
        params.append(department_id)

    students = DB.fetch_all(f"""
        WITH StuList AS (
            SELECT DISTINCT A.Pk_stucourseallocid, S.pk_sid,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) as enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) as AdmissionNo,
                   UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) as fullname,
                   RND.RollNumber
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            OUTER APPLY (
                SELECT TOP 1 RD.RollNumber
                FROM SMS_RollNumber_Dtl RD
                INNER JOIN SMS_RollNumber_Mst RM ON RD.fk_RollNoid = RM.Pk_rollnoid
                WHERE RD.fk_sturegid = S.pk_sid AND RM.fk_collegeid = S.fk_collegeid
                ORDER BY CASE WHEN RM.fk_exconfigid = A.fk_exconfigid AND RM.pk_semesterid = DC.fk_semesterid THEN 0
                              WHEN RM.fk_exconfigid = A.fk_exconfigid THEN 1
                              WHEN RM.fk_sessionid = A.fk_dgacasessionid THEN 2 ELSE 3 END,
                         RD.pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
              AND S.fk_collegeid = ? AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND ISNULL(D.islocked, 0) = 1
              AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
              AND ISNULL(E.isinternal, 0) = 1
              {cat_sql} {cfg_sql} {branch_sql}
        )
        SELECT * FROM StuList
        ORDER BY ISNULL(RollNumber, 999999), enrollmentno
    """, params)

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    columns = []
    exam_map_ids = []
    marks_by_alloc = {}

    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        raw_marks = DB.fetch_all(f"""
            SELECT D.fk_stucourseallocid, D.fk_dgexammapid,
                   LTRIM(RTRIM(E.exam)) as exam_name, E.examorder,
                   D.marks_obt, D.maxmarks, D.fk_gradeid,
                   D.isabsentt, LTRIM(RTRIM(ISNULL(D.absentt, ''))) as absentt,
                   ISNULL(D.IsApprovedByRegistrar, 0) as IsApprovedByRegistrar
            FROM SMS_StuExamMarks_Dtl D
            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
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
                exam_map_ids.append(cid_key)
            elif (m['maxmarks'] or 0) > (col_seen[cid_key]['max_val'] or 0):
                col_seen[cid_key]['max_val'] = int(m['maxmarks'])

            is_abs = bool(m['isabsentt'])
            ab_str = (m['absentt'] or '').upper()
            status = ab_str if (is_abs and ab_str in ('A', 'N')) else ('A' if is_abs else '0')

            val_str = ''
            if m['marks_obt'] is not None:
                f = float(m['marks_obt'])
                val_str = str(int(f)) if f.is_integer() else f"{f:g}"

            marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(cid_key)] = {
                'val': val_str,
                'max_val': int(m['maxmarks']) if m['maxmarks'] is not None else 0,
                'grade_id': str(m['fk_gradeid']) if m['fk_gradeid'] else '1',
                'status': status,
                'approved': bool(m['IsApprovedByRegistrar'])
            }

    is_grade_only = bool(course_row and course_row.get('is_nc')) or (bool(columns) and all((c['max_val'] or 0) == 0 for c in columns))
    grades = DB.fetch_all("SELECT pk_marksgradeid as id, LTRIM(RTRIM(marksgrade)) as name FROM SMS_MarksGrade_Mst ORDER BY gradeorder")

    formatted_students = []
    for s in students:
        formatted_students.append({
            'alloc_id': s['Pk_stucourseallocid'],
            'fullname': s['fullname'],
            'enrollmentno': s['enrollmentno'] or s['AdmissionNo'] or '',
            'marks': marks_by_alloc.get(s['Pk_stucourseallocid'], {})
        })

    return jsonify({
        'columns': columns,
        'exam_map_ids': exam_map_ids,
        'alloc_ids': alloc_ids,
        'students': formatted_students,
        'student_count': len(formatted_students),
        'is_grade_only': is_grade_only,
        'grades': grades
    })
