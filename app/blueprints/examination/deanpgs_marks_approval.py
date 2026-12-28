from flask import render_template, request, redirect, url_for, flash, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models import InfrastructureModel
from app.db import DB
import json
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_branches


def _get_deanpgs_degrees(college_id):
    """Return all non-UG degrees mapped to a college (PG/PhD/MBA/PG Diploma — 7 for COA, matching live)."""
    if not college_id:
        return []
    return DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid as id, LTRIM(RTRIM(D.degreename)) as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
        WHERE M.fk_CollegeId = ?
          AND ISNULL(D.fk_degreetypeid, 0) <> 3
          AND D.degreename NOT LIKE '%---%'
        ORDER BY D.pk_degreeid
    """, [college_id])


@examination_bp.route('/api/get_deanpgs_degrees')
def get_deanpgs_degrees_api():
    college_id = request.args.get('college_id', '').strip()
    return jsonify(_get_deanpgs_degrees(college_id))


def _build_dpgs_category_sql(exam_category):
    cat = str(exam_category or '1')
    if cat == '5':  # Summer Exam
        return " AND ISNULL(A.IsSummer, 0) = 1"
    if cat == '3':  # Igrade Exam
        return " AND ISNULL(D.Is_IgradeMarksFeed, 0) = 1"
    if cat == '4':  # Revised Exam
        return " AND (ISNULL(A.IsRevised, 0) = 1 OR ISNULL(D.IsRevisedMarksFeedPGPHD, 0) = 1)"
    if cat == '2':  # Supple/Summer (used on Form #24 DeanPGS Approval)
        return " AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"
    # Regular/Back Exam
    return " AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0 AND ISNULL(D.Is_IgradeMarksFeed, 0) = 0"


@examination_bp.route('/deanpgs_marks_approval', methods=['GET', 'POST'])
@permission_required('DeanPGS Marks Approval')
def deanpgs_marks_approval():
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
                cat_sql = _build_dpgs_category_sql(post_cat)

                for item in course_data:
                    parts = item.split('|')
                    if len(parts) < 3:
                        continue
                    cid, sem_id, year_id = parts[0], parts[1], parts[2]
                    eff_deg = parts[3] if len(parts) >= 4 and parts[3] else post_degree
                    excfg_id = parts[4] if len(parts) >= 5 and parts[4] else ''
                    cfg_sql = " AND A.fk_exconfigid = ?" if excfg_id else ""

                    u_params = [post_session, eff_deg, sem_id, year_id, cid, post_college]
                    if excfg_id:
                        u_params.append(excfg_id)

                    chk = DB.fetch_one(f"""
                        SELECT SUM(CASE WHEN ISNULL(D.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS already_rows,
                               SUM(CASE WHEN ISNULL(D.IsApprovedByDeanPGS, 0) = 0 AND ISNULL(D.islocked, 0) = 1
                                         AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1) THEN 1 ELSE 0 END) AS pend_rows
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(E.isinternal, 0) = 1
                          {cat_sql} {cfg_sql}
                    """, u_params) or {}

                    if (chk.get('pend_rows') or 0) > 0:
                        DB.execute(f"""
                            UPDATE D
                            SET D.IsApprovedByDeanPGS = 1, D.feeddate = GETDATE()
                            FROM SMS_StuExamMarks_Dtl D
                            INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                              AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(E.isinternal, 0) = 1
                              AND ISNULL(D.islocked, 0) = 1
                              AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                              {cat_sql} {cfg_sql}
                        """, u_params)
                        approved_cnt += 1
                    elif (chk.get('already_rows') or 0) > 0:
                        already_cnt += 1

                if approved_cnt > 0:
                    extra = f' ({already_cnt} already approved.)' if already_cnt else ''
                    flash(f'Marks approved successfully by DeanPGS for {approved_cnt} course(s).{extra}', 'success')
                elif already_cnt > 0:
                    flash(f'Selected {already_cnt} course(s) are already approved by DeanPGS.', 'warning')
                else:
                    flash('No HOD-approved pending marks records found for the selected course(s).', 'warning')

        redir = {
            'college_id': post_college,
            'session_id': post_session,
            'degree_id': post_degree,
            'semester_type': post_sem,
            'exam_type': post_etype,
            'exam_category': post_cat,
            'auto_view': '1'
        }
        return redirect(url_for('examination.deanpgs_marks_approval', **{k: v for k, v in redir.items() if v}))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'semester_type': request.args.get('semester_type', request.args.get('class_id', '')),
        'exam_type': request.args.get('exam_type', '1'),
        'exam_category': request.args.get('exam_category', '1'),
        'auto_view': request.args.get('auto_view', '')
    }

    degrees = _get_deanpgs_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc'), filters['college_id']),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': [
            {'id': '1', 'name': 'Odd Semester'},
            {'id': '2', 'name': 'Even Semester'}
        ]
    }

    return render_template('examination/deanpgs_marks_approval.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_deanpgs_courses')
def get_deanpgs_courses():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    semester_type = request.args.get('semester_type', request.args.get('class_id', '')).strip().lower()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, semester_type]):
        return jsonify({'error': 'Please select College, Academic Session, Degree, and Semester.'})

    if semester_type in ('1', 'odd'):
        sem_sql = " AND SM.semesterorder % 2 = 1"
    elif semester_type in ('2', 'even'):
        sem_sql = " AND SM.semesterorder % 2 = 0"
    else:
        return jsonify({'error': 'Invalid semester selection.'})

    cat_sql = _build_dpgs_category_sql(exam_category)

    rows = DB.fetch_all(f"""
        SELECT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename))
                 + '(' + CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) + ')' as name,
               SM.pk_semesterid as semester_id,
               LTRIM(RTRIM(SM.semester_roman)) as semester_name,
               SM.semesterorder,
               Y.pk_degreeyearid as year_id,
               LTRIM(RTRIM(Y.degreeyear_char)) as year_name,
               DC.fk_degreeid as degree_id,
               A.fk_exconfigid as exam_config_id,
               ISNULL(ECD.ExamType, CASE WHEN ISNULL(A.isbacklog, 0) = 1 THEN 'C' ELSE 'R' END) as reg_back,
               COUNT(DISTINCT A.fk_sturegid) as student_count,
               MIN(CAST(ISNULL(D.IsApprovedByDeanPGS, 0) AS INT)) as is_approved
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeYear_Mst Y ON DC.fk_degreeyearid = Y.pk_degreeyearid
        INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
        LEFT JOIN SMS_ExamConfig_Dtl ECD ON ECD.fk_exconfigid = A.fk_exconfigid AND ECD.fk_semesterid = DC.fk_semesterid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(D.islocked, 0) = 1
          AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1 OR ISNULL(D.IsApprovedByDeanPGS, 0) = 1)
          AND ISNULL(E.isinternal, 0) = 1
          {sem_sql}
          {cat_sql}
        GROUP BY C.pk_courseid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical,
                 SM.pk_semesterid, SM.semester_roman, SM.semesterorder,
                 Y.pk_degreeyearid, Y.degreeyear_char, DC.fk_degreeid, A.fk_exconfigid,
                 ISNULL(ECD.ExamType, CASE WHEN ISNULL(A.isbacklog, 0) = 1 THEN 'C' ELSE 'R' END)
        ORDER BY SM.semesterorder, C.coursecode, reg_back DESC
    """, [session_id, degree_id, college_id])

    sess_row = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) as sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['sessionname'] if sess_row else ''

    pending, approved = [], []
    for c in rows:
        c['session_name'] = sess_name
        if c['is_approved'] == 1:
            approved.append(c)
        else:
            pending.append(c)

    return jsonify({'pending': pending, 'approved': approved})


@examination_bp.route('/deanpgs_approval_form', methods=['GET', 'POST'])
@permission_required('DeanPGS Approval')
def deanpgs_approval_form():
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
                    ph_a = ','.join(['?'] * len(alloc_ids))
                    already_chk = DB.fetch_one(f"""
                        SELECT COUNT(*) AS tot,
                               SUM(CASE WHEN ISNULL(D.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS app
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE D.fk_stucourseallocid IN ({ph_a}) AND ISNULL(E.isinternal, 0) = 1
                    """, alloc_ids) or {}

                    if (already_chk.get('tot') or 0) == 0:
                        flash('No marks records found for the selected sheet.', 'warning')
                    elif already_chk.get('tot') == already_chk.get('app'):
                        flash('Marks for this course are already approved by DeanPGS.', 'warning')
                    else:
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
                                        SET fk_gradeid = ?, isabsentt = ?, absentt = ?,
                                            IsApprovedByDeanPGS = 1, fk_userid = ?, feeddate = GETDATE()
                                        WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                    """, [gid, 1 if is_absent else 0, absent_str, user_id, alloc_id, emap_id])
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
                                                IsApprovedByDeanPGS = 1, fk_userid = ?, feeddate = GETDATE()
                                            WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                                        """, [f_mark, 1 if is_absent else 0, absent_str, user_id, alloc_id, emap_id])
                            DB.execute("""
                                UPDATE D
                                SET D.IsApprovedByDeanPGS = 1, D.feeddate = GETDATE()
                                FROM SMS_StuExamMarks_Dtl D
                                INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                                INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                                WHERE D.fk_stucourseallocid = ? AND ISNULL(E.isinternal, 0) = 1
                                  AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                            """, [alloc_id])
                        flash('Marks approved successfully by DeanPGS.', 'success')
            except Exception:
                flash("Unable to approve marks. Please verify and try again.", 'danger')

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
                                SET IsApprovedByDeanPGS = NULL,
                                    IsApprovedByCOE = NULL, islockedbyCOE = NULL,
                                    IsApprovedByHOD = NULL, islockedbyHOD = NULL,
                                    islocked = NULL, isStudentMarksLocked = NULL
                                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                            """, [alloc_id, emap_id])
                    flash('Marks unlocked successfully. Please submit the marks again at Teacher, HOD, COE and Dean PGS level.', 'success')
            except Exception:
                flash("Unable to unlock marks. Please try again.", 'danger')

        return redirect(url_for(
            'examination.deanpgs_approval_form',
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

    degrees = _get_deanpgs_degrees(filters['college_id']) if (filters['college_id'] and filters['session_id']) else []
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

    return render_template('examination/deanpgs_approval_form.html', lookups=lookups, filters=filters)


@examination_bp.route('/api/get_courses_for_deanpgs_approval')
@examination_bp.route('/api/get_deanpgs_approval_courses')
def get_courses_for_deanpgs_approval():
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    degree_id = request.args.get('degree_id', '').strip()
    class_id = request.args.get('class_id', '').strip()
    year_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()
    department_id = request.args.get('department_id', '').strip()
    exam_category = request.args.get('exam_category', '1').strip()

    if not all([college_id, session_id, degree_id, class_id]):
        return jsonify({'error': 'Please select all mandatory fields.'})

    cat_sql = _build_dpgs_category_sql(exam_category)
    year_sql = " AND DC.fk_degreeyearid = ?" if year_id else ""
    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
    branch_sql = " AND S.fk_branchid = ?" if department_id else ""

    params = [session_id, degree_id, college_id, class_id]
    if year_id:
        params.append(year_id)
    if exam_config_id:
        params.append(exam_config_id)
    if department_id:
        params.append(department_id)

    courses = DB.fetch_all(f"""
        SELECT DISTINCT C.pk_courseid as id,
               LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename)) as name,
               ISNULL(C.crhr_theory, 0) as crhr_theory,
               ISNULL(C.crhr_practical, 0) as crhr_practical,
               ISNULL(C.isNC, 0) as is_nc,
               ISNULL(C.IsResearch, 0) as is_research
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ? AND DC.fk_semesterid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(D.islocked, 0) = 1
          AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1 OR ISNULL(D.IsApprovedByDeanPGS, 0) = 1)
          AND ISNULL(E.isinternal, 0) = 1
          {year_sql} {cfg_sql} {branch_sql} {cat_sql}
        ORDER BY LTRIM(RTRIM(C.coursecode)) + ' || ' + LTRIM(RTRIM(C.coursename))
    """, params)

    return jsonify({'courses': courses})


@examination_bp.route('/api/get_students_for_deanpgs_approval')
def get_students_for_deanpgs_approval():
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
        SELECT pk_courseid, ISNULL(isNC, 0) as is_nc, ISNULL(IsResearch, 0) as is_research
        FROM SMS_Course_Mst WHERE pk_courseid = ?
    """, [course_id])

    cat_sql = _build_dpgs_category_sql(exam_category)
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
            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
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
              AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1 OR ISNULL(D.IsApprovedByDeanPGS, 0) = 1)
              AND ISNULL(E.isinternal, 0) = 1
              {cat_sql} {cfg_sql} {branch_sql}
        )
        SELECT * FROM StuList
        ORDER BY LEN(enrollmentno), enrollmentno
    """, params)

    alloc_ids = [s['Pk_stucourseallocid'] for s in students]
    columns, exam_map_ids = [], []
    marks_by_alloc = {}
    all_approved = True

    if alloc_ids:
        ph = ','.join(['?'] * len(alloc_ids))
        raw_marks = DB.fetch_all(f"""
            SELECT D.fk_stucourseallocid, D.fk_dgexammapid,
                   LTRIM(RTRIM(E.exam)) as exam_name, E.examorder,
                   D.marks_obt, D.maxmarks, D.fk_gradeid, D.ResearchGradePoints,
                   D.isabsentt, LTRIM(RTRIM(ISNULL(D.absentt, ''))) as absentt,
                   ISNULL(D.IsApprovedByDeanPGS, 0) as IsApprovedByDeanPGS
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
            approved = bool(m['IsApprovedByDeanPGS'])
            if not approved:
                all_approved = False

            val_str = ''
            if m['marks_obt'] is not None:
                f = float(m['marks_obt'])
                val_str = str(int(f)) if f.is_integer() else f"{f:g}"

            marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[str(cid_key)] = {
                'val': val_str,
                'max_val': int(m['maxmarks']) if m['maxmarks'] is not None else 0,
                'grade_id': str(m['fk_gradeid']) if m['fk_gradeid'] else '1',
                'rgp': '' if m['ResearchGradePoints'] is None else str(m['ResearchGradePoints']),
                'status': status,
                'approved': approved
            }
    else:
        all_approved = False

    is_grade_only = bool(course_row and (course_row.get('is_research') or course_row.get('is_nc'))) or (bool(columns) and all((c['max_val'] or 0) == 0 for c in columns))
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
        'all_approved': all_approved,
        'grades': grades
    })
